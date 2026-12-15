"""Unified import pipeline serving both H5 uploads and LocalSend inbox watcher."""

from __future__ import annotations

import os
import re
import secrets
from datetime import datetime, tzinfo
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from apps.intake.models import (
    Artifact,
    ChatMessage,
    Conversation,
    ImportEvent,
    ImportFile,
    ImportSession,
    ImportState,
    MessageType,
    SourceChannel,
    UserPreference,
)

from .parser_sdk import _resolve_tz, get_default_parser
from .zip_inspector import InspectionLimits, UnsafeArchiveError, inspect_bytes

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")


def sanitize_filename(filename: str | None) -> str:
    """Strip path components and control characters and bound filename length to 255 chars."""
    base = Path(str(filename or "upload")).name
    cleaned = _CONTROL_CHARS_RE.sub("", base).strip()
    return (cleaned or "upload")[:255]


def _ensure_storage_dirs() -> tuple[Path, Path]:
    work_dir = Path(settings.CHATFLOW_WORK_DIR)
    artifact_dir = Path(settings.CHATFLOW_ARTIFACT_DIR)
    work_dir.mkdir(parents=True, exist_ok=True)
    artifact_dir.mkdir(parents=True, exist_ok=True)
    return work_dir, artifact_dir


def _atomic_store_artifact(owner_id: str, sha256: str, raw: bytes) -> str:
    """Persist artifact bytes atomically via temp file in owner_dir (same filesystem as dest)."""
    _, artifact_dir = _ensure_storage_dirs()
    owner_dir = artifact_dir / str(owner_id)
    owner_dir.mkdir(parents=True, exist_ok=True)
    dest = owner_dir / f"{sha256}.bin"
    if dest.exists():
        return str(dest)

    tmp = owner_dir / f".tmp-{sha256[:12]}-{secrets.token_hex(6)}"
    try:
        tmp.write_bytes(raw)
        os.replace(tmp, dest)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)
    return str(dest)


def emit_event(session: ImportSession, event_type: str, payload: dict) -> ImportEvent:
    """Record an owner-scoped import event for SSE streaming (metadata only, no message bodies)."""
    return ImportEvent.objects.create(
        owner_id=session.owner_id,
        import_session=session,
        event_type=event_type,
        payload={
            "importId": str(session.id),
            "state": session.state,
            **payload,
        },
    )


def _get_owner_tz(owner_id) -> tzinfo:
    """Resolve the owner's configured IANA timezone (default Asia/Shanghai)."""
    tz_name = (
        UserPreference.objects.filter(owner_id=owner_id)
        .values_list("timezone_name", flat=True)
        .first()
        if owner_id
        else None
    )
    return _resolve_tz(tz_name or "Asia/Shanghai")


def inspect_diagnostic_upload(raw: bytes, filename: str, owner_id=None) -> dict:
    """P0 diagnostic endpoint: safe ZIP/text inspection + synthetic preview without persisting."""
    safe_filename = sanitize_filename(filename)
    limits = InspectionLimits.from_settings()
    inspection = inspect_bytes(raw, safe_filename, limits=limits)
    parser = get_default_parser()
    default_tz = _get_owner_tz(owner_id)

    metadata: dict = {}
    warnings: list[dict] = []
    messages: list[dict] = []
    for event in parser.parse(inspection, default_tz=default_tz):
        if event.kind == "metadata":
            metadata = event.data
        elif event.kind == "warning":
            warnings.append(event.data)
        elif event.kind == "message":
            messages.append(event.data)

    return {
        "inspection": inspection.to_report_dict(),
        "parser": metadata,
        "warnings": warnings,
        "parsedCount": len(messages),
        "sampleMessages": messages[:50],
        "p0Notice": (
            "Synthetic/generic diagnostic check only. Real Android/iOS WeChat export "
            "samples must be verified via P0 test matrix before finalizing format adapters."
        ),
    }


def _flag_duplicate_candidates(messages: list[dict], existing_signatures: set[tuple]) -> int:
    """Flag potential duplicate messages for review without deleting genuine repeated lines."""
    seen_in_batch: set[tuple] = set()
    dup_count = 0
    for msg in messages:
        # Only flag as duplicate candidate when sender + timestamp + content all match
        # (never flag solely on identical text or identical minute without sender/content).
        sig = (
            msg.get("senderName"),
            msg.get("timestamp"),
            msg.get("content"),
        )
        is_candidate = False
        if msg.get("timestamp") and msg.get("senderName"):
            if sig in existing_signatures or sig in seen_in_batch:
                is_candidate = True
            seen_in_batch.add(sig)
        msg["isDuplicateCandidate"] = is_candidate
        if is_candidate:
            dup_count += 1
    return dup_count


def _fetch_existing_signatures(owner_id, messages: list[dict]) -> set[tuple]:
    """Query existing owner messages bounded to the incoming batch's [min_ts, max_ts] window."""
    parsed_dts: list[datetime] = []
    for msg in messages:
        raw_ts = msg.get("timestamp")
        if raw_ts:
            try:
                parsed_dts.append(datetime.fromisoformat(str(raw_ts).replace("Z", "+00:00")))
            except ValueError:
                continue
    if not parsed_dts:
        return set()

    min_ts = min(parsed_dts)
    max_ts = max(parsed_dts)
    existing_sigs = ChatMessage.objects.filter(
        owner_id=owner_id,
        timestamp__gte=min_ts,
        timestamp__lte=max_ts,
    ).values_list("sender_name", "timestamp", "content")
    return {
        (sender, ts.isoformat() if ts else None, content) for sender, ts, content in existing_sigs
    }


def ingest_bytes_into_session(
    session: ImportSession,
    raw: bytes,
    filename: str,
    source_channel: str = SourceChannel.H5_UPLOAD,
) -> ImportFile:
    """Run unified validation, artifact dedup, and parsing for one uploaded or inbox file."""
    safe_filename = sanitize_filename(filename)
    if session.state in {ImportState.COMMITTED, ImportState.CANCELLED}:
        raise ValueError(f"Cannot add files to import session in state {session.state}")

    session.state = ImportState.RECEIVING
    session.error_message = ""
    session.save(update_fields=["state", "error_message", "updated_at"])
    emit_event(
        session,
        "import.received",
        {"filename": safe_filename, "sourceChannel": source_channel, "sizeBytes": len(raw)},
    )

    try:
        session.state = ImportState.VALIDATING
        session.save(update_fields=["state", "updated_at"])
        inspection = inspect_bytes(raw, safe_filename)
    except UnsafeArchiveError as exc:
        session.state = ImportState.FAILED
        session.error_message = f"[{exc.code}] {exc.message}"
        session.warnings = [*session.warnings, {"code": exc.code, "message": exc.message}]
        session.save(update_fields=["state", "error_message", "warnings", "updated_at"])
        emit_event(
            session,
            "import.failed",
            {"filename": safe_filename, "errorCode": exc.code, "error": exc.message},
        )
        raise

    storage_path = _atomic_store_artifact(str(session.owner_id), inspection.sha256, raw)
    parser = get_default_parser()

    with transaction.atomic():
        artifact, created = Artifact.objects.get_or_create(
            owner_id=session.owner_id,
            sha256=inspection.sha256,
            defaults={
                "original_filename": safe_filename,
                "mime_type": inspection.mime_type,
                "size_bytes": inspection.size_bytes,
                "storage_path": storage_path,
                "parse_version": parser.version,
                "inspection_report": inspection.to_report_dict(),
                "ref_count": 1,
            },
        )

        import_file, link_created = ImportFile.objects.get_or_create(
            import_session=session,
            artifact=artifact,
            defaults={
                "source_channel": source_channel,
                "original_filename": safe_filename,
                "status": ImportState.STORED,
            },
        )
        if not link_created:
            # Idempotent re-upload of the exact same artifact in the same session
            return import_file

        if not created:
            Artifact.objects.filter(pk=artifact.pk).update(ref_count=F("ref_count") + 1)
            artifact.refresh_from_db(fields=["ref_count"])

    session.state = ImportState.PARSING
    session.save(update_fields=["state", "updated_at"])

    parsed_messages: list[dict] = []
    file_warnings: list[dict] = [
        {"code": "INSPECTION_WARNING", "message": w} for w in inspection.warnings
    ]
    adapter_meta: dict = {}

    owner_tz = _get_owner_tz(session.owner_id)
    for event in parser.parse(inspection, default_tz=owner_tz):
        if event.kind == "metadata":
            adapter_meta = event.data
        elif event.kind == "warning":
            file_warnings.append(event.data)
        elif event.kind == "message":
            msg = event.data
            msg["artifactId"] = str(artifact.id)
            parsed_messages.append(msg)
        elif event.kind == "progress":
            emit_event(
                session,
                "import.progress",
                {"filename": safe_filename, "processed": event.data.get("processed", 0)},
            )

    with transaction.atomic():
        locked_session = ImportSession.objects.select_for_update().get(pk=session.pk)
        preview = dict(locked_session.preview_payload or {})
        all_messages = list(preview.get("messages") or [])
        all_messages.extend(parsed_messages)

        existing_iso_sigs = _fetch_existing_signatures(locked_session.owner_id, all_messages)
        dup_count = _flag_duplicate_candidates(all_messages, existing_iso_sigs)

        detected_conversations = sorted(
            {m["conversationTitle"] for m in all_messages if m.get("conversationTitle")}
        )
        timestamps = sorted(m["timestamp"] for m in all_messages if m.get("timestamp"))
        date_range = {
            "from": timestamps[0] if timestamps else None,
            "to": timestamps[-1] if timestamps else None,
        }

        import_file.status = ImportState.REVIEW_REQUIRED
        import_file.message_count = len(parsed_messages)
        import_file.warnings = file_warnings
        import_file.save(update_fields=["status", "message_count", "warnings"])

        locked_session.state = ImportState.REVIEW_REQUIRED
        locked_session.parser_version = parser.version
        locked_session.total_files = locked_session.files.count()
        locked_session.processed_messages = len(all_messages)
        locked_session.duplicate_candidates = dup_count
        locked_session.warnings = [*(locked_session.warnings or []), *file_warnings]
        locked_session.preview_payload = {
            "adapter": adapter_meta,
            "detectedConversations": detected_conversations,
            "dateRange": date_range,
            "messages": all_messages,
        }
        locked_session.save(
            update_fields=[
                "state",
                "parser_version",
                "total_files",
                "processed_messages",
                "duplicate_candidates",
                "warnings",
                "preview_payload",
                "updated_at",
            ]
        )
        session = locked_session

    emit_event(
        session,
        "import.review_required",
        {
            "filename": safe_filename,
            "totalFiles": session.total_files,
            "processed": session.processed_messages,
            "duplicateCandidates": dup_count,
        },
    )
    return import_file


def commit_import_session(
    session: ImportSession,
    conversation_title: str | None = None,
    conversation_id: str | None = None,
    skip_duplicates: bool = False,
) -> dict:
    """Idempotently commit parsed preview messages into the owner's chat archive."""
    with transaction.atomic():
        session = ImportSession.objects.select_for_update().get(pk=session.pk)
        if session.state == ImportState.COMMITTED:
            return {
                "importId": str(session.id),
                "state": session.state,
                "committedMessages": session.messages.count(),
                "idempotent": True,
            }
        if session.state not in {ImportState.REVIEW_REQUIRED, ImportState.PARTIAL}:
            raise ValueError(f"Import session in state {session.state} cannot be committed.")

        preview = session.preview_payload or {}
        messages = list(preview.get("messages") or [])
        if not messages:
            raise ValueError("No parsed messages available to commit.")

        target_conversation: Conversation | None = None
        if conversation_id:
            target_conversation = Conversation.objects.filter(
                id=conversation_id, owner_id=session.owner_id
            ).first()
            if target_conversation is None:
                raise ValueError("Target conversation not found.")
        else:
            # Never auto-merge same-name groups: create a confirmed conversation per session
            # unless user explicitly picks an existing conversation_id.
            detected = preview.get("detectedConversations") or []
            resolved_title = (
                (conversation_title or "").strip()
                or (detected[0] if len(detected) == 1 else "")
                or session.title
                or "Untitled Chat"
            )[:255]
            target_conversation = Conversation.objects.create(
                owner_id=session.owner_id,
                title=resolved_title,
                source_confirmed=True,
            )

        committed = 0
        skipped = 0
        valid_msg_types = set(MessageType.values)
        for msg in messages:
            if skip_duplicates and msg.get("isDuplicateCandidate"):
                skipped += 1
                continue

            parsed_dt = None
            raw_iso = msg.get("timestamp")
            if raw_iso:
                try:
                    parsed_dt = datetime.fromisoformat(str(raw_iso).replace("Z", "+00:00"))
                except ValueError:
                    parsed_dt = None

            raw_sender = msg.get("senderName")
            sender_name = str(raw_sender)[:128] if raw_sender is not None else None
            raw_time_val = msg.get("rawTime")
            raw_time = str(raw_time_val)[:64] if raw_time_val is not None else None
            source_path = str(msg.get("sourcePath") or "")[:512]
            raw_type = msg.get("type")
            msg_type = raw_type if raw_type in valid_msg_types else MessageType.TEXT

            _, created = ChatMessage.objects.get_or_create(
                owner_id=session.owner_id,
                source_artifact_id=msg["artifactId"],
                source_path=source_path,
                source_ordinal=int(msg.get("sourceOrdinal") or 0),
                defaults={
                    "conversation": target_conversation,
                    "import_session": session,
                    "sender_name": sender_name,
                    "sender_external_id": msg.get("senderExternalId"),
                    "timestamp": parsed_dt,
                    "raw_time": raw_time,
                    "time_precision": msg.get("timePrecision") or "unknown",
                    "msg_type": msg_type,
                    "content": msg.get("content") or "",
                    "source_message_id": msg.get("sourceMessageId"),
                    "parent_node_id": msg.get("parentNodeId"),
                    "attachment_ids": msg.get("attachmentIds") or [],
                    "warnings": msg.get("warnings") or [],
                    "is_duplicate_candidate": bool(msg.get("isDuplicateCandidate")),
                },
            )
            if created:
                committed += 1

        session.state = ImportState.COMMITTED
        session.committed_at = timezone.now()
        session.save(update_fields=["state", "committed_at", "updated_at"])
        emit_event(
            session,
            "import.completed",
            {
                "conversationId": str(target_conversation.id),
                "conversationTitle": target_conversation.title,
                "committedMessages": committed,
                "skippedDuplicates": skipped,
            },
        )

    return {
        "importId": str(session.id),
        "state": session.state,
        "conversationId": str(target_conversation.id),
        "conversationTitle": target_conversation.title,
        "committedMessages": committed,
        "skippedDuplicates": skipped,
        "idempotent": False,
    }


def delete_import_session(session: ImportSession) -> None:
    """Delete an import session and decrement artifact ref_counts safely."""
    paths_to_unlink: list[str] = []
    with transaction.atomic():
        linked_artifacts = list(
            Artifact.objects.filter(import_files__import_session=session).distinct()
        )
        ChatMessage.objects.filter(import_session=session).delete()
        session.delete()
        for artifact in linked_artifacts:
            still_referenced = (
                ImportFile.objects.filter(artifact=artifact).exists()
                or ChatMessage.objects.filter(source_artifact=artifact).exists()
            )
            if not still_referenced:
                if artifact.storage_path:
                    paths_to_unlink.append(artifact.storage_path)
                artifact.delete()
            else:
                artifact.ref_count = ImportFile.objects.filter(artifact=artifact).count()
                artifact.save(update_fields=["ref_count"])
        if paths_to_unlink:
            transaction.on_commit(
                lambda: [Path(p).unlink(missing_ok=True) for p in paths_to_unlink]
            )
