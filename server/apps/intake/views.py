"""ChatFlow AI REST & SSE views."""

from __future__ import annotations

import io
import json
import re
import uuid
import zipfile
from datetime import UTC, date, datetime, timedelta, tzinfo
from pathlib import Path
from zoneinfo import available_timezones

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponse, StreamingHttpResponse
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.renderers import BaseRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.auth.authentication import IsAdmin
from apps.core.exceptions import AppError
from apps.core.responses import error_body, ok, page_result
from apps.intake.models import (
    AnalysisReport,
    AnalysisStatus,
    AnalysisTemplate,
    Artifact,
    ChatMessage,
    Conversation,
    ImportEvent,
    ImportFile,
    ImportSession,
    ImportState,
    SourceChannel,
    UserPreference,
)
from apps.intake.serializers import (
    serialize_analysis_report,
    serialize_conversation,
    serialize_import_file,
    serialize_import_session,
    serialize_message,
    serialize_preference,
)
from apps.intake.services.ai_analyzer import execute_analysis_report, preview_analysis_scope
from apps.intake.services.inbox_watcher import reconcile_inbox_for_owner
from apps.intake.services.pipeline import (
    _get_owner_tz,
    commit_import_session,
    delete_import_session,
    emit_event,
    ingest_bytes_into_session,
    inspect_diagnostic_upload,
)
from apps.intake.services.zip_inspector import UnsafeArchiveError
from apps.users.models import User


class EventStreamRenderer(BaseRenderer):
    """Allow DRF content negotiation for text/event-stream (SSE) requests."""

    media_type = "text/event-stream"
    format = "sse"
    charset = "utf-8"

    def render(self, data, accepted_media_type=None, renderer_context=None):
        return data


def _parse_int(value: str | None, default: int, minimum: int = 1, maximum: int = 100) -> int:
    try:
        parsed = int(value or default)
    except ValueError:
        return default
    return max(minimum, min(maximum, parsed))


def _parse_non_negative_int(value: str | None, default: int = 0) -> int:
    if value is None or value == "":
        return default
    try:
        return max(0, int(value))
    except (ValueError, TypeError):
        return default


def _parse_strict_bool(value, field_name: str, default: bool | None = None) -> bool:
    if value is None:
        if default is not None:
            return default
        raise AppError.bad_request("VALIDATION_ERROR", f"Field '{field_name}' must be a boolean.")
    if isinstance(value, bool):
        return value
    raise AppError.bad_request("VALIDATION_ERROR", f"Field '{field_name}' must be a boolean.")


def _parse_uuid(value, field_name: str) -> str | None:
    if value is None or value == "":
        return None
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError, AttributeError) as exc:
        raise AppError.bad_request(
            "VALIDATION_ERROR", f"Field '{field_name}' must be a valid UUID."
        ) from exc


_DATE_ONLY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _parse_date_bound(
    raw: str | None, user_tz: tzinfo, *, is_end: bool = False
) -> tuple[datetime | None, bool]:
    """Parse a date/datetime query bound in user_tz and return (utc_dt, is_exclusive).

    Date-only strings (YYYY-MM-DD) are interpreted as half-open intervals in user_tz:
    - start: >= YYYY-MM-DD 00:00:00 in user_tz (UTC), exclusive=False
    - end:   < (YYYY-MM-DD + 1 day) 00:00:00 in user_tz (UTC), exclusive=True
    Full ISO timestamps preserve inclusive >= / <= bounds, attaching user_tz if naive.
    """
    if not raw:
        return None, False
    cleaned = str(raw).strip()
    if not cleaned:
        return None, False
    if _DATE_ONLY_RE.match(cleaned):
        try:
            d = date.fromisoformat(cleaned)
        except ValueError:
            return None, False
        if is_end:
            d = d + timedelta(days=1)
        dt = datetime(d.year, d.month, d.day, 0, 0, 0, tzinfo=user_tz).astimezone(UTC)
        return dt, is_end
    try:
        dt = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
    except ValueError:
        return None, False
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=user_tz)
    return dt.astimezone(UTC), False


def _get_owner_session(user_id: str, import_id) -> ImportSession | None:
    return ImportSession.objects.filter(id=import_id, owner_id=user_id).first()


def _ai_status_summary() -> dict:
    provider = getattr(settings, "CHATFLOW_AI_PROVIDER", "local-extractive")
    api_key = getattr(settings, "CHATFLOW_AI_API_KEY", "")
    base_url = getattr(settings, "CHATFLOW_AI_BASE_URL", "")
    cloud_ready = provider == "openai-compatible" and bool(api_key) and bool(base_url)
    return {
        "provider": "openai-compatible" if cloud_ready else "local-extractive",
        "modelName": settings.CHATFLOW_AI_MODEL if cloud_ready else "local-extractive-v1",
        "cloudKeyConfigured": bool(api_key),
    }


def _receiver_status_summary() -> dict:
    inbox_path = Path(settings.CHATFLOW_INBOX_DIR)
    return {
        "alias": settings.CHATFLOW_RECEIVER_ALIAS,
        "localsendPort": settings.CHATFLOW_LOCALSEND_PORT,
        "inboxReady": inbox_path.exists() and inbox_path.is_dir(),
        "publicUploadEnabled": False,
    }


class SystemStatusView(APIView):
    """Non-sensitive LAN receiver & P0 gate status for dashboard guidance."""

    permission_classes = [AllowAny]

    def get(self, request):
        return ok(
            {
                "product": "ChatFlow AI",
                "version": "2.0.0-p2",
                "p0GateStatus": "PENDING_REAL_DEVICE_SAMPLES",
                "receiver": _receiver_status_summary(),
                "ai": _ai_status_summary(),
                "limits": {
                    "maxZipBytes": settings.CHATFLOW_MAX_ZIP_BYTES,
                    "maxUncompressedBytes": settings.CHATFLOW_MAX_UNCOMPRESSED_BYTES,
                    "maxEntries": settings.CHATFLOW_MAX_ZIP_ENTRIES,
                    "maxDepth": settings.CHATFLOW_MAX_NESTING_DEPTH,
                    "maxCompressionRatio": settings.CHATFLOW_MAX_COMPRESSION_RATIO,
                },
            }
        )


class DiagnosticInspectView(APIView):
    """P0 H5 upload diagnostic tool: safe ZIP/TXT inspection without archiving."""

    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        uploaded = request.FILES.get("file")
        if uploaded is None:
            return Response(
                error_body("VALIDATION_ERROR", "Missing multipart field 'file'."),
                status=400,
            )
        if uploaded.size is not None and uploaded.size > settings.CHATFLOW_MAX_ZIP_BYTES:
            return Response(
                error_body(
                    "FILE_TOO_LARGE",
                    f"File size ({uploaded.size} bytes) exceeds limit "
                    f"({settings.CHATFLOW_MAX_ZIP_BYTES} bytes).",
                ),
                status=400,
            )
        raw = uploaded.read()
        try:
            report = inspect_diagnostic_upload(raw, uploaded.name, owner_id=request.user.user_id)
        except UnsafeArchiveError as exc:
            return Response(error_body(exc.code, exc.message), status=400)
        return ok(report)


class SyntheticSampleDownloadView(APIView):
    """Download a synthetic ZIP fixture for end-to-end testing before real P0 samples arrive."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        sample_txt = (
            "群聊: ChatFlow 合成测试群\r\n"
            "2026-12-14 23:58:10 Alice: 重要决定：明天上午 10:00 确认 P0 真机验证清单 🚀\r\n"
            "补充说明：请勿在测试群中发送真实隐私信息，联系电话 13800138000 仅用于脱敏演示。\r\n"
            "2026-12-15 00:02:05 Bob: 收到！待办：我来跟进 LocalSend 局域网传输稳定性测试。\r\n"
            "2026-12-15 00:05:30 Carol: 协议参考文档 https://github.com/localsend/protocol\r\n"
            "2026-12-15 00:06:00 Alice: [合并转发] 聊天记录\r\n"
        )
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("synthetic-batch/chat.txt", b"\xef\xbb\xbf" + sample_txt.encode("utf-8"))
        resp = HttpResponse(buf.getvalue(), content_type="application/zip")
        resp["Content-Disposition"] = 'attachment; filename="chatflow-synthetic-sample.zip"'
        return resp


class ImportSessionListCreateView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser]

    def get(self, request):
        page = _parse_int(request.query_params.get("page"), 1, 1, 10000)
        limit = _parse_int(request.query_params.get("limit"), 20, 1, 100)
        qs = ImportSession.objects.filter(owner_id=request.user.user_id).defer("preview_payload")
        total = qs.count()
        rows = qs[(page - 1) * limit : page * limit]
        return ok(
            page_result(
                [serialize_import_session(row) for row in rows],
                total=total,
                page=page,
                limit=limit,
            )
        )

    def post(self, request):
        title = str(request.data.get("title") or "").strip()[:160] or "Chat Import Session"
        session = ImportSession.objects.create(
            owner_id=request.user.user_id,
            title=title,
            state=ImportState.CREATED,
        )
        return ok(serialize_import_session(session, include_files=True), status=201)


class ImportSessionDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, import_id):
        session = _get_owner_session(request.user.user_id, import_id)
        if session is None:
            return Response(error_body("NOT_FOUND", "Import session not found."), status=404)
        return ok(serialize_import_session(session, include_files=True))

    def delete(self, request, import_id):
        session = _get_owner_session(request.user.user_id, import_id)
        if session is None:
            return Response(error_body("NOT_FOUND", "Import session not found."), status=404)
        delete_import_session(session)
        return ok({"deleted": True, "id": str(import_id)})


class ImportFileUploadView(APIView):
    """H5 multipart upload into an existing import session."""

    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, import_id):
        session = _get_owner_session(request.user.user_id, import_id)
        if session is None:
            return Response(error_body("NOT_FOUND", "Import session not found."), status=404)

        files = request.FILES.getlist("files") or (
            [request.FILES["file"]] if "file" in request.FILES else []
        )
        if not files:
            return Response(
                error_body(
                    "VALIDATION_ERROR",
                    "Missing uploaded file(s) in field 'files' or 'file'.",
                ),
                status=400,
            )

        uploaded_items = []
        for f in files:
            if f.size is not None and f.size > settings.CHATFLOW_MAX_ZIP_BYTES:
                return Response(
                    error_body(
                        "FILE_TOO_LARGE",
                        f"File size ({f.size} bytes) exceeds limit "
                        f"({settings.CHATFLOW_MAX_ZIP_BYTES} bytes).",
                    ),
                    status=400,
                )
            try:
                import_file = ingest_bytes_into_session(
                    session=session,
                    raw=f.read(),
                    filename=f.name,
                    source_channel=SourceChannel.H5_UPLOAD,
                )
                uploaded_items.append(serialize_import_file(import_file))
            except UnsafeArchiveError as exc:
                return Response(error_body(exc.code, exc.message), status=400)
            except ValueError as exc:
                return Response(error_body("INVALID_STATE", str(exc)), status=409)

        session.refresh_from_db()
        return ok(
            {
                "session": serialize_import_session(session, include_files=True),
                "uploaded": uploaded_items,
            },
            status=201,
        )


class ImportPreviewView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, import_id):
        session = _get_owner_session(request.user.user_id, import_id)
        if session is None:
            return Response(error_body("NOT_FOUND", "Import session not found."), status=404)

        page = _parse_int(request.query_params.get("page"), 1, 1, 10000)
        limit = _parse_int(request.query_params.get("limit"), 50, 1, 200)
        preview = session.preview_payload or {}
        all_messages = list(preview.get("messages") or [])
        total = len(all_messages)
        sliced = all_messages[(page - 1) * limit : page * limit]

        return ok(
            {
                "session": serialize_import_session(session, include_files=True),
                "adapter": preview.get("adapter") or {},
                "detectedConversations": preview.get("detectedConversations") or [],
                "dateRange": preview.get("dateRange") or {"from": None, "to": None},
                "messages": page_result(sliced, total=total, page=page, limit=limit),
            }
        )


class ImportCommitView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser]

    def post(self, request, import_id):
        session = _get_owner_session(request.user.user_id, import_id)
        if session is None:
            return Response(error_body("NOT_FOUND", "Import session not found."), status=404)

        conversation_title = request.data.get("conversationTitle")
        conversation_id = _parse_uuid(request.data.get("conversationId"), "conversationId")
        skip_duplicates = _parse_strict_bool(
            request.data.get("skipDuplicates"), "skipDuplicates", default=False
        )
        try:
            result = commit_import_session(
                session=session,
                conversation_title=conversation_title,
                conversation_id=conversation_id,
                skip_duplicates=skip_duplicates,
            )
        except ValueError as exc:
            return Response(error_body("COMMIT_REJECTED", str(exc)), status=400)
        return ok(result)


class ImportCancelView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, import_id):
        session = _get_owner_session(request.user.user_id, import_id)
        if session is None:
            return Response(error_body("NOT_FOUND", "Import session not found."), status=404)
        if session.state == ImportState.COMMITTED:
            return Response(
                error_body("INVALID_STATE", "Committed import session cannot be cancelled."),
                status=409,
            )
        session.state = ImportState.CANCELLED
        session.save(update_fields=["state", "updated_at"])
        emit_event(session, "import.failed", {"reason": "CANCELLED"})
        return ok(serialize_import_session(session))


class ImportRetryView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, import_id):
        session = _get_owner_session(request.user.user_id, import_id)
        if session is None:
            return Response(error_body("NOT_FOUND", "Import session not found."), status=404)
        if session.state not in {ImportState.FAILED, ImportState.CANCELLED}:
            return Response(
                error_body("INVALID_STATE", "Only FAILED or CANCELLED sessions can be retried."),
                status=409,
            )
        session.state = ImportState.CREATED
        session.error_message = ""
        session.save(update_fields=["state", "error_message", "updated_at"])
        return ok(serialize_import_session(session, include_files=True))


class InboxReconcileView(APIView):
    """Trigger an on-demand read-only LocalSend inbox scan for the authenticated admin."""

    permission_classes = [IsAuthenticated, IsAdmin]
    parser_classes = [JSONParser]

    def post(self, request):
        owner = User.objects.filter(id=request.user.user_id).first()
        if owner is None:
            return Response(error_body("UNAUTHORIZED", "User not found."), status=401)
        session = None
        import_id = _parse_uuid(request.data.get("importId"), "importId")
        if import_id:
            session = _get_owner_session(request.user.user_id, import_id)
            if session is None:
                return Response(error_body("NOT_FOUND", "Import session not found."), status=404)

        report = reconcile_inbox_for_owner(owner=owner, session=session)
        return ok(report.to_dict())


class ImportEventsStreamView(APIView):
    """Authenticated SSE stream of owner-scoped import status metadata."""

    permission_classes = [IsAuthenticated]
    renderer_classes = [EventStreamRenderer]

    def get(self, request):
        raw_last_id = request.headers.get("Last-Event-ID") or request.query_params.get(
            "lastEventId"
        )
        last_id = _parse_non_negative_int(raw_last_id, 0)
        events = list(
            ImportEvent.objects.filter(owner_id=request.user.user_id, id__gt=last_id).order_by(
                "id"
            )[:100]
        )

        def event_stream():
            yield "retry: 3000\n\n"
            for ev in events:
                payload_json = json.dumps(ev.payload, ensure_ascii=False)
                yield f"id: {ev.id}\nevent: {ev.event_type}\ndata: {payload_json}\n\n"
            yield ": heartbeat\n\n"

        response = StreamingHttpResponse(event_stream(), content_type="text/event-stream")
        response["Cache-Control"] = "no-cache"
        response["X-Accel-Buffering"] = "no"
        return response


class ConversationListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        rows = (
            Conversation.objects.filter(owner_id=request.user.user_id)
            .annotate(msg_count=Count("messages"))
            .order_by("-updated_at")
        )
        return ok([serialize_conversation(c, message_count=c.msg_count) for c in rows])


def _filter_messages_by_params(
    owner_id: str,
    conversation_id: str | None = None,
    query: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    date_to_exclusive: bool = False,
):
    qs = ChatMessage.objects.filter(owner_id=owner_id).select_related("conversation")
    if conversation_id:
        qs = qs.filter(conversation_id=conversation_id)
    cleaned_q = (query or "").strip()
    if cleaned_q:
        qs = qs.filter(Q(content__icontains=cleaned_q) | Q(sender_name__icontains=cleaned_q))
    if date_from:
        qs = qs.filter(timestamp__gte=date_from)
    if date_to:
        if date_to_exclusive:
            qs = qs.filter(timestamp__lt=date_to)
        else:
            qs = qs.filter(timestamp__lte=date_to)
    return qs


def _filter_messages(request):
    conversation_id = _parse_uuid(request.query_params.get("conversationId"), "conversationId")
    user_tz = _get_owner_tz(request.user.user_id)
    date_from, _ = _parse_date_bound(request.query_params.get("from"), user_tz, is_end=False)
    date_to, date_to_exclusive = _parse_date_bound(
        request.query_params.get("to"), user_tz, is_end=True
    )
    return _filter_messages_by_params(
        owner_id=request.user.user_id,
        conversation_id=conversation_id,
        query=request.query_params.get("query"),
        date_from=date_from,
        date_to=date_to,
        date_to_exclusive=date_to_exclusive,
    )


class MessageListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        page = _parse_int(request.query_params.get("page"), 1, 1, 10000)
        limit = _parse_int(request.query_params.get("limit"), 50, 1, 200)
        qs = _filter_messages(request)
        total = qs.count()
        rows = qs[(page - 1) * limit : page * limit]
        return ok(
            page_result(
                [serialize_message(m) for m in rows],
                total=total,
                page=page,
                limit=limit,
            )
        )


class MessageExportView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        fmt = (request.query_params.get("exportFormat") or "json").lower()
        rows = list(_filter_messages(request)[:5000])
        serialized = [serialize_message(m) for m in rows]

        if fmt == "json":
            content = json.dumps(serialized, ensure_ascii=False, indent=2)
            resp = HttpResponse(content, content_type="application/json; charset=utf-8")
            resp["Content-Disposition"] = 'attachment; filename="chatflow-export.json"'
            return resp

        if fmt in {"markdown", "md"}:
            lines = ["# ChatFlow AI Archive Export", ""]
            for m in serialized:
                ts = m["rawTime"] or m["timestamp"] or "unknown-time"
                sender = m["senderName"] or "Unknown"
                conv = m["conversationTitle"] or "Unassigned"
                lines.append(f"### [{ts}] {sender} ({conv})")
                lines.append("")
                lines.append(m["content"])
                lines.append("")
            resp = HttpResponse("\n".join(lines), content_type="text/markdown; charset=utf-8")
            resp["Content-Disposition"] = 'attachment; filename="chatflow-export.md"'
            return resp

        if fmt == "txt":
            lines = []
            for m in serialized:
                ts = m["rawTime"] or m["timestamp"] or "unknown-time"
                sender = m["senderName"] or "Unknown"
                lines.append(f"[{ts}] {sender}: {m['content']}")
            resp = HttpResponse("\n".join(lines), content_type="text/plain; charset=utf-8")
            resp["Content-Disposition"] = 'attachment; filename="chatflow-export.txt"'
            return resp

        return Response(
            error_body(
                "VALIDATION_ERROR", "Unsupported export format. Use json, markdown, or txt."
            ),
            status=400,
        )


# ---- P2 AI Analysis Endpoints ----


class AnalysisScopePreviewView(APIView):
    """Preview exact message scope & redacted samples before the user grants AI consent."""

    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser]

    def post(self, request):
        conv_id = _parse_uuid(request.data.get("conversationId"), "conversationId")
        user_tz = _get_owner_tz(request.user.user_id)
        date_from, _ = _parse_date_bound(request.data.get("dateFrom"), user_tz, is_end=False)
        date_to, date_to_exclusive = _parse_date_bound(
            request.data.get("dateTo"), user_tz, is_end=True
        )
        mask_pii = _parse_strict_bool(request.data.get("maskPii"), "maskPii", default=True)

        qs = _filter_messages_by_params(
            owner_id=request.user.user_id,
            conversation_id=conv_id,
            date_from=date_from,
            date_to=date_to,
            date_to_exclusive=date_to_exclusive,
        )
        total_matching = qs.count()
        messages = list(qs[:500])
        preview = preview_analysis_scope(messages, mask_pii=mask_pii)
        preview["totalMatching"] = total_matching
        preview["truncated"] = total_matching > len(messages)
        return ok(preview)


class AnalysisListCreateView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser]

    def get(self, request):
        rows = AnalysisReport.objects.filter(owner_id=request.user.user_id).select_related(
            "conversation"
        )[:50]
        return ok([serialize_analysis_report(r) for r in rows])

    def post(self, request):
        consent = _parse_strict_bool(
            request.data.get("consentConfirmed"), "consentConfirmed", default=False
        )
        if not consent:
            return Response(
                error_body(
                    "CONSENT_REQUIRED",
                    "Explicit user authorization (consentConfirmed=true) is required.",
                ),
                status=400,
            )

        conv_id = _parse_uuid(request.data.get("conversationId"), "conversationId")
        conversation = None
        if conv_id:
            conversation = Conversation.objects.filter(
                id=conv_id, owner_id=request.user.user_id
            ).first()
            if conversation is None:
                return Response(error_body("NOT_FOUND", "Conversation not found."), status=404)

        template = str(request.data.get("templateType") or AnalysisTemplate.DAILY_BRIEF)
        if template not in AnalysisTemplate.values:
            return Response(error_body("VALIDATION_ERROR", "Invalid templateType."), status=400)

        user_tz = _get_owner_tz(request.user.user_id)
        date_from, _ = _parse_date_bound(request.data.get("dateFrom"), user_tz, is_end=False)
        date_to, date_to_exclusive = _parse_date_bound(
            request.data.get("dateTo"), user_tz, is_end=True
        )
        mask_pii = _parse_strict_bool(request.data.get("maskPii"), "maskPii", default=True)
        custom_prompt = str(request.data.get("customPrompt") or "").strip()[:1000]
        title = (
            str(request.data.get("title") or "").strip()[:160]
            or f"{conversation.title if conversation else '全部会话'} - {template}"
        )

        messages = list(
            _filter_messages_by_params(
                owner_id=request.user.user_id,
                conversation_id=str(conversation.id) if conversation else None,
                date_from=date_from,
                date_to=date_to,
                date_to_exclusive=date_to_exclusive,
            )[:500]
        )
        if not messages:
            return Response(
                error_body("EMPTY_SCOPE", "No archived messages found in the selected scope."),
                status=400,
            )

        report = AnalysisReport.objects.create(
            owner_id=request.user.user_id,
            conversation=conversation,
            title=title,
            template_type=template,
            custom_prompt=custom_prompt,
            date_from=date_from,
            date_to=date_to,
            mask_pii=mask_pii,
            consent_confirmed=True,
            status=AnalysisStatus.PENDING,
        )
        execute_analysis_report(report, messages)
        cited_map = {str(m.id): serialize_message(m) for m in messages}
        return ok(serialize_analysis_report(report, cited_messages=cited_map), status=201)


class AnalysisDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, analysis_id):
        report = (
            AnalysisReport.objects.filter(id=analysis_id, owner_id=request.user.user_id)
            .select_related("conversation")
            .first()
        )
        if report is None:
            return Response(error_body("NOT_FOUND", "Analysis report not found."), status=404)

        cited_ids = set(report.scoped_message_ids or [])
        msgs = ChatMessage.objects.filter(
            owner_id=request.user.user_id, id__in=cited_ids
        ).select_related("conversation")
        cited_map = {str(m.id): serialize_message(m) for m in msgs}
        return ok(serialize_analysis_report(report, cited_messages=cited_map))

    def delete(self, request, analysis_id):
        report = AnalysisReport.objects.filter(
            id=analysis_id, owner_id=request.user.user_id
        ).first()
        if report is None:
            return Response(error_body("NOT_FOUND", "Analysis report not found."), status=404)
        report.delete()
        return ok({"deleted": True, "id": str(analysis_id)})


class AnalysisRetryView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, analysis_id):
        report = (
            AnalysisReport.objects.filter(id=analysis_id, owner_id=request.user.user_id)
            .select_related("conversation")
            .first()
        )
        if report is None:
            return Response(error_body("NOT_FOUND", "Analysis report not found."), status=404)
        if report.status != AnalysisStatus.FAILED:
            return Response(
                error_body("INVALID_STATE", "Only FAILED reports can be retried."),
                status=409,
            )
        messages = list(
            ChatMessage.objects.filter(
                owner_id=request.user.user_id, id__in=report.scoped_message_ids or []
            ).select_related("conversation")
        )
        if not messages:
            return Response(
                error_body("EMPTY_SCOPE", "No archived messages found in the report scope."),
                status=400,
            )
        execute_analysis_report(report, messages)
        cited_map = {str(m.id): serialize_message(m) for m in messages}
        return ok(serialize_analysis_report(report, cited_messages=cited_map))


# ---- Settings & Data Governance Endpoints ----


class UserSettingsView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser]

    def _get_or_create_pref(self, user_id: str) -> UserPreference:
        pref, _ = UserPreference.objects.get_or_create(owner_id=user_id)
        return pref

    def get(self, request):
        pref = self._get_or_create_pref(request.user.user_id)
        return ok(serialize_preference(pref, _ai_status_summary(), _receiver_status_summary()))

    def patch(self, request):
        pref = self._get_or_create_pref(request.user.user_id)
        if "timezoneName" in request.data:
            raw_tz = request.data["timezoneName"]
            if not isinstance(raw_tz, str) or raw_tz.strip() not in available_timezones():
                raise AppError.bad_request("VALIDATION_ERROR", "Invalid timezoneName.")
            pref.timezone_name = raw_tz.strip()
        if "retentionDays" in request.data:
            raw_ret = request.data["retentionDays"]
            if (
                isinstance(raw_ret, bool)
                or not isinstance(raw_ret, int)
                or not (1 <= raw_ret <= 3650)
            ):
                raise AppError.bad_request(
                    "VALIDATION_ERROR",
                    "Field 'retentionDays' must be an integer between 1 and 3650.",
                )
            pref.retention_days = raw_ret
        if "defaultMaskPii" in request.data:
            pref.default_mask_pii = _parse_strict_bool(
                request.data["defaultMaskPii"], "defaultMaskPii"
            )
        pref.save()
        return ok(serialize_preference(pref, _ai_status_summary(), _receiver_status_summary()))


class PurgeUserDataView(APIView):
    """Delete all archived messages, imports, artifacts, and reports owned by current user."""

    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser]

    def post(self, request):
        if request.data.get("confirmText") != "DELETE_ALL":
            return Response(
                error_body(
                    "CONFIRMATION_REQUIRED",
                    "Please pass confirmText='DELETE_ALL' to purge your ChatFlow data.",
                ),
                status=400,
            )

        owner_id = request.user.user_id
        with transaction.atomic():
            reports_deleted, _ = AnalysisReport.objects.filter(owner_id=owner_id).delete()
            messages_deleted, _ = ChatMessage.objects.filter(owner_id=owner_id).delete()
            ImportFile.objects.filter(import_session__owner_id=owner_id).delete()
            sessions_deleted, _ = ImportSession.objects.filter(owner_id=owner_id).delete()
            convs_deleted, _ = Conversation.objects.filter(owner_id=owner_id).delete()
            artifact_paths = list(
                Artifact.objects.filter(owner_id=owner_id).values_list("storage_path", flat=True)
            )
            artifacts_deleted, _ = Artifact.objects.filter(owner_id=owner_id).delete()
            if artifact_paths:
                transaction.on_commit(
                    lambda: [Path(p).unlink(missing_ok=True) for p in artifact_paths if p]
                )

        return ok(
            {
                "purged": True,
                "deletedCounts": {
                    "reports": reports_deleted,
                    "messages": messages_deleted,
                    "sessions": sessions_deleted,
                    "conversations": convs_deleted,
                    "artifacts": artifacts_deleted,
                },
            }
        )
