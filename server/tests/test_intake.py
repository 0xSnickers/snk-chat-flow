"""Tests for ChatFlow AI P0 diagnostics, ZIP security, parser, and P1 intake pipeline."""

from __future__ import annotations

import io
import os
import stat
import time
import zipfile
from datetime import UTC

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.intake.models import Artifact, ChatMessage, Conversation, ImportSession
from apps.intake.services.inbox_watcher import reconcile_inbox_for_owner
from apps.intake.services.zip_inspector import InspectionLimits, UnsafeArchiveError, inspect_bytes
from apps.users.models import User
from apps.users.seed import DEMO_USER


@pytest.fixture
def auth_headers(admin_token):
    return {"HTTP_AUTHORIZATION": f"Bearer {admin_token}"}


@pytest.fixture
def demo_owner(admin_token):
    return User.objects.get(email=DEMO_USER["email"])


def _make_zip(entries: dict[str, bytes | str], compress: int = zipfile.ZIP_DEFLATED) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=compress) as zf:
        for name, data in entries.items():
            payload = data.encode("utf-8") if isinstance(data, str) else data
            zf.writestr(name, payload)
    return buf.getvalue()


def _synthetic_chat_txt() -> bytes:
    # UTF-8 BOM, CRLF, Chinese, emoji, multiline, midnight rollover, merged placeholder
    text = (
        "群聊: 产品研发测试群\r\n"
        "2026-12-14 23:58:10 Alice: 晚安大家 🚀\r\n"
        "第二行补充内容，包含时间 12:00 不应被切分\r\n"
        "2026-12-15 00:02:05 Bob: 收到！跨午夜测试\r\n"
        "2026-12-15 00:03:00 Bob: 收到！跨午夜测试\r\n"
        "2026-12-15 00:04:00 Alice: [合并转发] 聊天记录\r\n"
    )
    return b"\xef\xbb\xbf" + text.encode("utf-8")


# ---- Unit tests: ZIP safety & inspection ----


def test_zip_inspector_rejects_zip_slip():
    raw = _make_zip({"../../etc/passwd": "root:x:0:0"})
    with pytest.raises(UnsafeArchiveError) as exc:
        inspect_bytes(raw, "evil.zip")
    assert exc.value.code == "ARCHIVE_PATH_TRAVERSAL"


def test_zip_inspector_rejects_absolute_path():
    raw = _make_zip({"/etc/shadow": "secret"})
    with pytest.raises(UnsafeArchiveError) as exc:
        inspect_bytes(raw, "abs.zip")
    assert exc.value.code == "ARCHIVE_PATH_TRAVERSAL"


def test_zip_inspector_rejects_symlink():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        info = zipfile.ZipInfo("link.txt")
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        zf.writestr(info, "/etc/passwd")
    with pytest.raises(UnsafeArchiveError) as exc:
        inspect_bytes(buf.getvalue(), "symlink.zip")
    assert exc.value.code == "ARCHIVE_SYMLINK"


def test_zip_inspector_rejects_encrypted_flag():
    raw = bytearray(_make_zip({"chat.txt": "hello"}))
    raw[6] |= 0x01
    cd_idx = raw.find(b"PK\x01\x02")
    raw[cd_idx + 8] |= 0x01
    with pytest.raises(UnsafeArchiveError) as exc:
        inspect_bytes(bytes(raw), "enc.zip")
    assert exc.value.code == "ARCHIVE_ENCRYPTED"


def test_zip_inspector_rejects_corrupted_zip():
    with pytest.raises(UnsafeArchiveError) as exc:
        inspect_bytes(b"PK\x03\x04corrupted-not-real-zip", "broken.zip")
    assert exc.value.code == "ARCHIVE_CORRUPTED"


def test_zip_inspector_rejects_compression_ratio_bomb():
    raw = _make_zip({"zeros.txt": b"0" * (2 * 1024 * 1024)})
    limits = InspectionLimits(max_compression_ratio=50)
    with pytest.raises(UnsafeArchiveError) as exc:
        inspect_bytes(raw, "bomb.zip", limits=limits)
    assert exc.value.code == "ARCHIVE_COMPRESSION_RATIO"


def test_zip_inspector_enforces_shared_budget_and_depth():
    inner = _make_zip({"deep.txt": "hi"})
    lvl2 = _make_zip({"inner.zip": inner})
    lvl3 = _make_zip({"lvl2.zip": lvl2})
    with pytest.raises(UnsafeArchiveError) as exc:
        inspect_bytes(lvl3, "nested.zip", limits=InspectionLimits(max_depth=2))
    assert exc.value.code == "ARCHIVE_MAX_DEPTH"

    with pytest.raises(UnsafeArchiveError) as exc2:
        inspect_bytes(lvl3, "nested.zip", limits=InspectionLimits(max_entries=2))
    assert exc2.value.code == "ARCHIVE_MAX_ENTRIES"


# ---- API & End-to-End Pipeline Tests ----


@pytest.mark.django_db
def test_system_status_endpoint(client):
    resp = client.get("/api/v1/chatflow/system/status")
    assert resp.status_code == 200
    body = resp.json()
    assert body["code"] == 0
    assert body["data"]["p0GateStatus"] == "PENDING_REAL_DEVICE_SAMPLES"
    assert body["data"]["receiver"]["publicUploadEnabled"] is False


@pytest.mark.django_db
def test_p0_diagnostics_inspect_synthetic_zip(client, auth_headers):
    archive = _make_zip({"batch1/chat.txt": _synthetic_chat_txt()})
    upload = SimpleUploadedFile("synthetic-p0.zip", archive, content_type="application/zip")
    resp = client.post("/api/v1/chatflow/diagnostics/inspect", {"file": upload}, **auth_headers)
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["inspection"]["safe"] is True
    assert data["inspection"]["detectedKind"] == "zip"
    assert data["parser"]["isSyntheticAdapter"] is True
    assert data["parsedCount"] == 4
    first = data["sampleMessages"][0]
    assert first["senderName"] == "Alice"
    assert "第二行补充内容" in first["content"]
    last = data["sampleMessages"][3]
    assert last["type"] == "merged"
    assert "NESTED_CONTENT_UNAVAILABLE" in last["warnings"]


@pytest.mark.django_db
def test_h5_upload_preview_commit_export_and_idempotency(client, auth_headers, tmp_path, settings):
    settings.CHATFLOW_WORK_DIR = tmp_path / "work"
    settings.CHATFLOW_ARTIFACT_DIR = tmp_path / "artifacts"

    create_resp = client.post(
        "/api/v1/chatflow/imports",
        {"title": "P0 Synthetic Batch"},
        format="json",
        **auth_headers,
    )
    assert create_resp.status_code == 201
    import_id = create_resp.json()["data"]["id"]

    archive = _make_zip({"chat.txt": _synthetic_chat_txt()})
    upload = SimpleUploadedFile("batch.zip", archive, content_type="application/zip")
    up_resp = client.post(
        f"/api/v1/chatflow/imports/{import_id}/files",
        {"files": upload},
        **auth_headers,
    )
    assert up_resp.status_code == 201
    assert up_resp.json()["data"]["session"]["state"] == "REVIEW_REQUIRED"
    assert up_resp.json()["data"]["session"]["processedMessages"] == 4

    prev_resp = client.get(f"/api/v1/chatflow/imports/{import_id}/preview", **auth_headers)
    assert prev_resp.status_code == 200
    prev_data = prev_resp.json()["data"]
    assert prev_data["detectedConversations"] == ["产品研发测试群"]
    assert prev_data["messages"]["pagination"]["total"] == 4

    commit_resp = client.post(
        f"/api/v1/chatflow/imports/{import_id}/commit",
        {"conversationTitle": "产品研发测试群"},
        format="json",
        **auth_headers,
    )
    assert commit_resp.status_code == 200
    assert commit_resp.json()["data"]["committedMessages"] == 4

    commit_again = client.post(
        f"/api/v1/chatflow/imports/{import_id}/commit",
        {"conversationTitle": "产品研发测试群"},
        format="json",
        **auth_headers,
    )
    assert commit_again.status_code == 200
    assert commit_again.json()["data"]["idempotent"] is True

    convs = client.get("/api/v1/chatflow/conversations", **auth_headers).json()["data"]
    assert len(convs) == 1
    assert convs[0]["messageCount"] == 4

    msgs = client.get(
        "/api/v1/chatflow/messages",
        {"conversationId": convs[0]["id"], "query": "跨午夜"},
        **auth_headers,
    ).json()["data"]
    assert msgs["pagination"]["total"] == 2

    md_resp = client.get("/api/v1/chatflow/messages/export?exportFormat=markdown", **auth_headers)
    assert md_resp.status_code == 200
    assert "产品研发测试群" in md_resp.content.decode("utf-8")

    sse_resp = client.get("/api/v1/chatflow/events", **auth_headers)
    assert sse_resp.status_code == 200
    stream_text = b"".join(sse_resp.streaming_content).decode("utf-8")
    assert "event: import.completed" in stream_text


@pytest.mark.django_db
def test_p0_05_h5_and_inbox_watcher_produce_identical_parse(
    client, auth_headers, demo_owner, tmp_path, settings
):
    """P0-05: Same raw file via H5 upload and inbox watcher produces identical messages."""
    inbox_dir = tmp_path / "inbox"
    inbox_dir.mkdir()
    settings.CHATFLOW_INBOX_DIR = inbox_dir
    settings.CHATFLOW_WORK_DIR = tmp_path / "work"
    settings.CHATFLOW_ARTIFACT_DIR = tmp_path / "artifacts"

    archive = _make_zip({"chat.txt": _synthetic_chat_txt()})
    inbox_file = inbox_dir / "wechat-synthetic.zip"
    inbox_file.write_bytes(archive)
    old_ts = time.time() - 10
    os.utime(inbox_file, (old_ts, old_ts))

    symlink_path = inbox_dir / "bad-link.zip"
    symlink_path.symlink_to(inbox_file)

    report = reconcile_inbox_for_owner(owner=demo_owner, inbox_dir=inbox_dir, stability_seconds=1.0)
    assert report.ingested == ["wechat-synthetic.zip"]
    assert "bad-link.zip" in report.skipped_unsupported
    assert inbox_file.exists()

    report2 = reconcile_inbox_for_owner(
        owner=demo_owner, inbox_dir=inbox_dir, stability_seconds=1.0
    )
    assert report2.ingested == []
    assert "wechat-synthetic.zip" in report2.skipped_already_imported

    inbox_session = ImportSession.objects.get(id=report.import_session_id)
    upload = SimpleUploadedFile("wechat-synthetic.zip", archive, content_type="application/zip")
    diag = client.post(
        "/api/v1/chatflow/diagnostics/inspect",
        {"file": upload},
        **auth_headers,
    ).json()["data"]

    inbox_msgs = inbox_session.preview_payload["messages"]
    assert len(inbox_msgs) == diag["parsedCount"]
    for m_inbox, m_h5 in zip(inbox_msgs, diag["sampleMessages"], strict=True):
        assert m_inbox["senderName"] == m_h5["senderName"]
        assert m_inbox["timestamp"] == m_h5["timestamp"]
        assert m_inbox["content"] == m_h5["content"]


@pytest.mark.django_db
def test_owner_isolation_blocks_cross_user_access(client, auth_headers):
    other = User.objects.create(
        email="other@example.com", name="Other", password_hash="x", role="user"
    )
    other_session = ImportSession.objects.create(owner=other, title="Private Session")
    resp = client.get(f"/api/v1/chatflow/imports/{other_session.id}", **auth_headers)
    assert resp.status_code == 404
    assert Artifact.objects.filter(owner=other).count() == 0
    assert Conversation.objects.filter(owner=other).count() == 0
    assert ChatMessage.objects.filter(owner=other).count() == 0


def test_zip_inspector_rejects_zero_compressed_size_non_empty_entry():
    raw = bytearray(_make_zip({"payload.txt": b"hello world" * 100}))
    # Zero out compressed_size (bytes 18..22 in local header and bytes 20..24 in central directory)
    raw[18:22] = b"\x00\x00\x00\x00"
    cd_idx = raw.find(b"PK\x01\x02")
    raw[cd_idx + 20 : cd_idx + 24] = b"\x00\x00\x00\x00"
    with pytest.raises(UnsafeArchiveError) as exc:
        inspect_bytes(bytes(raw), "zero-comp.zip")
    assert exc.value.code == "ARCHIVE_COMPRESSION_RATIO"


@pytest.mark.django_db
def test_inbox_reconcile_requires_admin_and_validates_import_id(
    client, member_token, admin_token, tmp_path, settings
):
    settings.CHATFLOW_INBOX_DIR = tmp_path / "empty_inbox"
    settings.CHATFLOW_INBOX_DIR.mkdir()

    forbidden = client.post(
        "/api/v1/chatflow/inbox/reconcile",
        {},
        format="json",
        HTTP_AUTHORIZATION=f"Bearer {member_token}",
    )
    assert forbidden.status_code == 403

    bad_uuid = client.post(
        "/api/v1/chatflow/inbox/reconcile",
        {"importId": "not-a-uuid"},
        format="json",
        HTTP_AUTHORIZATION=f"Bearer {admin_token}",
    )
    assert bad_uuid.status_code == 400
    assert bad_uuid.json()["code"] == "VALIDATION_ERROR"

    ok_resp = client.post(
        "/api/v1/chatflow/inbox/reconcile",
        {},
        format="json",
        HTTP_AUTHORIZATION=f"Bearer {admin_token}",
    )
    assert ok_resp.status_code == 200


@pytest.mark.django_db
def test_sse_accept_event_stream_and_last_event_id_header(client, auth_headers):
    resp = client.get(
        "/api/v1/chatflow/events",
        HTTP_ACCEPT="text/event-stream",
        HTTP_LAST_EVENT_ID="0",
        **auth_headers,
    )
    assert resp.status_code == 200
    assert resp["Content-Type"].startswith("text/event-stream")
    body = b"".join(resp.streaming_content).decode("utf-8")
    assert "retry: 3000" in body


@pytest.mark.django_db
def test_invalid_uuid_query_param_returns_400(client, auth_headers):
    resp = client.get(
        "/api/v1/chatflow/messages",
        {"conversationId": "not-a-uuid"},
        **auth_headers,
    )
    assert resp.status_code == 400
    assert resp.json()["code"] == "VALIDATION_ERROR"


@pytest.mark.django_db
def test_public_registration_disabled_returns_403(client, settings):
    settings.ALLOW_PUBLIC_REGISTRATION = False
    resp = client.post(
        "/api/v1/auth/register",
        {"name": "Blocked", "email": "blocked@example.com", "password": "password123"},
        format="json",
    )
    assert resp.status_code == 403
    assert resp.json()["code"] == "REGISTRATION_DISABLED"


@pytest.mark.django_db
def test_naive_timestamps_use_owner_timezone_asia_shanghai(
    client, auth_headers, demo_owner, tmp_path, settings
):
    from datetime import datetime

    from apps.intake.models import UserPreference
    from apps.intake.services.parser_sdk import _parse_timestamp, _resolve_tz

    shanghai_tz = _resolve_tz("Asia/Shanghai")
    iso_ts, precision = _parse_timestamp("2026-12-15 10:00:00", default_tz=shanghai_tz)
    assert precision == "second"
    assert datetime.fromisoformat(iso_ts) == datetime(2026, 12, 15, 2, 0, 0, tzinfo=UTC)

    # Aware timestamp keeps its offset and converts to UTC
    aware_iso, _ = _parse_timestamp("2026-12-15T10:00:00+09:00", default_tz=shanghai_tz)
    assert datetime.fromisoformat(aware_iso) == datetime(
        2026, 12, 15, 1, 0, 0, tzinfo=UTC
    )

    # End-to-end ingest with owner's UserPreference.timezone_name = Asia/Shanghai
    settings.CHATFLOW_WORK_DIR = tmp_path / "work"
    settings.CHATFLOW_ARTIFACT_DIR = tmp_path / "artifacts"
    UserPreference.objects.update_or_create(
        owner=demo_owner, defaults={"timezone_name": "Asia/Shanghai"}
    )

    session_id = client.post(
        "/api/v1/chatflow/imports",
        {"title": "TZ Parse Test"},
        format="json",
        **auth_headers,
    ).json()["data"]["id"]

    txt_bytes = "群聊: 时区测试\n2026-12-15 10:00:00 Alice: Morning\n".encode()
    upload = SimpleUploadedFile("tz.txt", txt_bytes, content_type="text/plain")
    up_resp = client.post(
        f"/api/v1/chatflow/imports/{session_id}/files",
        {"files": upload},
        **auth_headers,
    )
    assert up_resp.status_code == 201

    commit_resp = client.post(
        f"/api/v1/chatflow/imports/{session_id}/commit",
        {"conversationTitle": "时区测试"},
        format="json",
        **auth_headers,
    )
    assert commit_resp.status_code == 200

    msg = ChatMessage.objects.get(owner=demo_owner, content="Morning")
    assert msg.timestamp == datetime(2026, 12, 15, 2, 0, 0, tzinfo=UTC)


@pytest.mark.django_db
def test_messages_and_export_date_only_half_open_in_user_timezone(
    client, auth_headers, demo_owner
):
    from datetime import datetime

    from apps.intake.models import UserPreference

    UserPreference.objects.update_or_create(
        owner=demo_owner, defaults={"timezone_name": "Asia/Shanghai"}
    )
    art = Artifact.objects.create(
        owner=demo_owner,
        sha256="c" * 64,
        original_filename="range.txt",
        storage_path="/tmp/range.bin",
    )
    conv = Conversation.objects.create(owner=demo_owner, title="Range Group", source_confirmed=True)

    rows = [
        (1, datetime(2026, 12, 14, 15, 59, 0, tzinfo=UTC), "dec14-late"),
        (2, datetime(2026, 12, 14, 16, 5, 0, tzinfo=UTC), "dec15-early"),
        (3, datetime(2026, 12, 15, 15, 55, 0, tzinfo=UTC), "dec15-late"),
        (4, datetime(2026, 12, 15, 16, 0, 0, tzinfo=UTC), "dec16-midnight"),
    ]
    for ordinal, ts, content in rows:
        ChatMessage.objects.create(
            owner=demo_owner,
            conversation=conv,
            source_artifact=art,
            source_path="range.txt",
            source_ordinal=ordinal,
            sender_name="Alice",
            timestamp=ts,
            content=content,
        )

    # Half-open date-only interval in Asia/Shanghai: [2026-12-15 00:00+08, 2026-12-16 00:00+08)
    list_resp = client.get(
        "/api/v1/chatflow/messages",
        {"conversationId": str(conv.id), "from": "2026-12-15", "to": "2026-12-15"},
        **auth_headers,
    )
    assert list_resp.status_code == 200
    items = list_resp.json()["data"]["items"]
    assert [m["content"] for m in items] == ["dec15-early", "dec15-late"]

    export_resp = client.get(
        "/api/v1/chatflow/messages/export",
        {
            "conversationId": str(conv.id),
            "exportFormat": "json",
            "from": "2026-12-15",
            "to": "2026-12-15",
        },
        **auth_headers,
    )
    assert export_resp.status_code == 200
    exported = export_resp.json()
    assert [m["content"] for m in exported] == ["dec15-early", "dec15-late"]

    # Full ISO timestamps preserve inclusive gte/lte (attaching user tz when naive)
    iso_resp = client.get(
        "/api/v1/chatflow/messages",
        {
            "conversationId": str(conv.id),
            "from": "2026-12-15T00:05:00",
            "to": "2026-12-15T23:55:00",
        },
        **auth_headers,
    )
    assert iso_resp.status_code == 200
    assert [m["content"] for m in iso_resp.json()["data"]["items"]] == [
        "dec15-early",
        "dec15-late",
    ]
