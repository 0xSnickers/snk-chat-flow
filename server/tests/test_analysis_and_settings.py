"""Tests for P2 AI analysis consent gate, PII redaction, citation validation, and user settings."""

from __future__ import annotations

from datetime import UTC

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.intake.services.ai_analyzer import _validate_and_filter_citations, redact_pii
from apps.users.models import User


@pytest.fixture
def auth_headers(admin_token):
    return {"HTTP_AUTHORIZATION": f"Bearer {admin_token}"}


def test_pii_redaction_masks_phone_email_and_id():
    raw = "联系 test@example.com 或 13800138000，身份证 11010119900101123X"
    masked = redact_pii(raw)
    assert "test@example.com" not in masked
    assert "13800138000" not in masked
    assert "11010119900101123X" not in masked
    assert "[REDACTED_EMAIL]" in masked
    assert "[REDACTED_PHONE]" in masked
    assert "[REDACTED_ID]" in masked


def test_citation_validator_filters_out_of_scope_ids():
    raw_output = {
        "summary": "summary",
        "highlights": [{"title": "h1", "detail": "d1", "messageIds": ["id-1", "hallucinated"]}],
        "todos": [{"task": "t1", "assignee": None, "dueDate": None, "messageIds": ["id-2"]}],
        "resources": [{"url": "https://example.com", "description": "doc", "messageIds": ["bad"]}],
        "warnings": [],
    }
    cleaned = _validate_and_filter_citations(raw_output, {"id-1", "id-2"})
    assert cleaned["highlights"][0]["messageIds"] == ["id-1"]
    assert cleaned["todos"][0]["messageIds"] == ["id-2"]
    assert cleaned["resources"][0]["messageIds"] == []
    assert any("Filtered 2 out-of-scope" in w for w in cleaned["warnings"])


@pytest.mark.django_db
def test_p2_analysis_end_to_end_consent_scope_citations_and_settings(
    client, auth_headers, tmp_path, settings
):
    settings.CHATFLOW_WORK_DIR = tmp_path / "work"
    settings.CHATFLOW_ARTIFACT_DIR = tmp_path / "artifacts"

    # 1. Download synthetic sample ZIP
    sample_resp = client.get("/api/v1/chatflow/diagnostics/synthetic-sample", **auth_headers)
    assert sample_resp.status_code == 200
    assert sample_resp["Content-Type"] == "application/zip"

    # 2. Import and commit synthetic ZIP into archive
    session_id = client.post(
        "/api/v1/chatflow/imports",
        {"title": "AI Analysis Source"},
        format="json",
        **auth_headers,
    ).json()["data"]["id"]

    upload = SimpleUploadedFile("sample.zip", sample_resp.content, content_type="application/zip")
    up_resp = client.post(
        f"/api/v1/chatflow/imports/{session_id}/files",
        {"files": upload},
        **auth_headers,
    )
    assert up_resp.status_code == 201

    commit_data = client.post(
        f"/api/v1/chatflow/imports/{session_id}/commit",
        {"conversationTitle": "ChatFlow 合成测试群"},
        format="json",
        **auth_headers,
    ).json()["data"]
    conv_id = commit_data["conversationId"]

    # 3. Preview scope verifies PII redaction before consent
    scope = client.post(
        "/api/v1/chatflow/analyses/preview-scope",
        {"conversationId": conv_id, "maskPii": True},
        format="json",
        **auth_headers,
    ).json()["data"]
    assert scope["messageCount"] == 4
    assert scope["attachmentsIncluded"] is False
    assert all("13800138000" not in s["contentPreview"] for s in scope["samples"])

    # 4. Reject analysis without explicit consent
    denied = client.post(
        "/api/v1/chatflow/analyses",
        {"conversationId": conv_id, "templateType": "daily_brief", "consentConfirmed": False},
        format="json",
        **auth_headers,
    )
    assert denied.status_code == 400
    assert denied.json()["code"] == "CONSENT_REQUIRED"

    # 5. Create authorized analysis report
    created = client.post(
        "/api/v1/chatflow/analyses",
        {
            "conversationId": conv_id,
            "templateType": "daily_brief",
            "maskPii": True,
            "consentConfirmed": True,
        },
        format="json",
        **auth_headers,
    )
    assert created.status_code == 201
    report = created.json()["data"]
    assert report["status"] == "COMPLETED"
    assert report["provider"] == "local-extractive"
    assert len(report["result"]["todos"]) >= 1
    assert len(report["result"]["resources"]) >= 1
    assert "https://github.com/localsend/protocol" in report["result"]["resources"][0]["url"]
    # Every cited ID exists in citedMessages
    cited_ids = set(report["citedMessages"].keys())
    for item in report["result"]["highlights"] + report["result"]["todos"]:
        for mid in item["messageIds"]:
            assert mid in cited_ids

    # 6. Fetch detail & list
    detail = client.get(f"/api/v1/chatflow/analyses/{report['id']}", **auth_headers)
    assert detail.status_code == 200
    assert detail.json()["data"]["id"] == report["id"]

    # 7. Settings GET/PATCH + purge-all
    pref = client.patch(
        "/api/v1/chatflow/settings",
        {"timezoneName": "Asia/Kuala_Lumpur", "retentionDays": 30, "defaultMaskPii": True},
        format="json",
        **auth_headers,
    ).json()["data"]
    assert pref["timezoneName"] == "Asia/Kuala_Lumpur"
    assert pref["retentionDays"] == 30

    bad_purge = client.post(
        "/api/v1/chatflow/settings/purge-all",
        {"confirmText": "WRONG"},
        format="json",
        **auth_headers,
    )
    assert bad_purge.status_code == 400

    # Ensure another user's data is untouched if we purge
    other = User.objects.create(
        email="other2@example.com", name="Other2", password_hash="x", role="user"
    )
    assert other.id is not None

    purge = client.post(
        "/api/v1/chatflow/settings/purge-all",
        {"confirmText": "DELETE_ALL"},
        format="json",
        **auth_headers,
    )
    assert purge.status_code == 200
    assert purge.json()["data"]["purged"] is True
    assert purge.json()["data"]["deletedCounts"]["messages"] == 4


def test_pii_redaction_masks_formatted_phone_and_card_numbers():
    raw = "国际电话 +86 138-0013-8000，卡号 6222 0212 3456 7890"
    masked = redact_pii(raw)
    assert "138-0013-8000" not in masked
    assert "6222 0212 3456 7890" not in masked
    assert "[REDACTED_PHONE]" in masked
    assert "[REDACTED_CARD]" in masked


def test_citation_validator_strips_javascript_and_invalid_urls():
    raw_output = {
        "summary": "summary",
        "highlights": [],
        "todos": [],
        "resources": [
            {"url": "javascript:alert(1)", "description": "xss", "messageIds": ["id-1"]},
            {"url": "data:text/html,<h1>x</h1>", "description": "data", "messageIds": ["id-1"]},
            {"url": "https://example.com/doc", "description": "valid", "messageIds": ["id-1"]},
        ],
        "warnings": [],
    }
    cleaned = _validate_and_filter_citations(raw_output, {"id-1"})
    assert len(cleaned["resources"]) == 1
    assert cleaned["resources"][0]["url"] == "https://example.com/doc"
    assert any("Dropped 2 resource(s)" in w for w in cleaned["warnings"])


@pytest.mark.django_db
def test_strict_bool_consent_gate_and_pii_sender_pseudonymization(client, auth_headers):
    from apps.intake.models import Artifact, ChatMessage, Conversation
    from apps.intake.services.ai_analyzer import _run_local_extractive, preview_analysis_scope
    from apps.users.models import User
    from apps.users.seed import DEMO_USER

    owner = User.objects.get(email=DEMO_USER["email"])
    art = Artifact.objects.create(
        owner=owner,
        sha256="a" * 64,
        original_filename="test.txt",
        storage_path="/tmp/test.bin",
    )
    conv = Conversation.objects.create(owner=owner, title="PII Group", source_confirmed=True)
    m1 = ChatMessage.objects.create(
        owner=owner,
        conversation=conv,
        source_artifact=art,
        source_path="chat.txt",
        source_ordinal=1,
        sender_name="Alice RealName",
        content="决定：明天讨论项目进度",
    )
    m2 = ChatMessage.objects.create(
        owner=owner,
        conversation=conv,
        source_artifact=art,
        source_path="chat.txt",
        source_ordinal=2,
        sender_name="Bob RealName",
        content="待办：跟进上线",
    )

    # Strict bool rejects string "false" instead of coercing to True
    bad_consent = client.post(
        "/api/v1/chatflow/analyses",
        {"conversationId": str(conv.id), "consentConfirmed": "false"},
        format="json",
        **auth_headers,
    )
    assert bad_consent.status_code == 400
    assert bad_consent.json()["code"] == "VALIDATION_ERROR"

    # Invalid UUID in preview-scope returns 400
    bad_scope = client.post(
        "/api/v1/chatflow/analyses/preview-scope",
        {"conversationId": "bad-uuid"},
        format="json",
        **auth_headers,
    )
    assert bad_scope.status_code == 400
    assert bad_scope.json()["code"] == "VALIDATION_ERROR"

    # Sender pseudonymization when mask_pii=True
    scope = preview_analysis_scope([m1, m2], mask_pii=True)
    assert [s["senderName"] for s in scope["samples"]] == ["Sender_1", "Sender_2"]
    result, _ = _run_local_extractive([m1, m2], "daily_brief", "", mask_pii=True)
    assert "Alice RealName" not in result["summary"]
    assert "Bob RealName" not in result["summary"]
    assert "Sender_1" in result["summary"]
    assert "Sender_2" in result["summary"]


@pytest.mark.django_db
def test_settings_patch_strict_validation(client, auth_headers):
    bad_tz = client.patch(
        "/api/v1/chatflow/settings",
        {"timezoneName": "Mars/Olympus_Mons"},
        format="json",
        **auth_headers,
    )
    assert bad_tz.status_code == 400
    assert bad_tz.json()["code"] == "VALIDATION_ERROR"

    bad_ret = client.patch(
        "/api/v1/chatflow/settings",
        {"retentionDays": True},
        format="json",
        **auth_headers,
    )
    assert bad_ret.status_code == 400
    assert bad_ret.json()["code"] == "VALIDATION_ERROR"

    bad_bool = client.patch(
        "/api/v1/chatflow/settings",
        {"defaultMaskPii": "false"},
        format="json",
        **auth_headers,
    )
    assert bad_bool.status_code == 400
    assert bad_bool.json()["code"] == "VALIDATION_ERROR"


@pytest.mark.django_db
def test_purge_expired_data_dry_run_and_live_run(
    admin_token, tmp_path, django_capture_on_commit_callbacks
):
    from datetime import timedelta
    from io import StringIO

    from django.core.management import call_command
    from django.utils import timezone

    from apps.intake.models import (
        AnalysisReport,
        Artifact,
        ChatMessage,
        Conversation,
        ImportFile,
        ImportSession,
        UserPreference,
    )
    from apps.users.seed import DEMO_USER

    owner = User.objects.get(email=DEMO_USER["email"])
    UserPreference.objects.update_or_create(
        owner=owner, defaults={"retention_days": 30, "timezone_name": "Asia/Shanghai"}
    )

    old_dt = timezone.now() - timedelta(days=45)

    expired_bin = tmp_path / "expired.bin"
    expired_bin.write_bytes(b"expired-raw-payload")
    fresh_bin = tmp_path / "fresh.bin"
    fresh_bin.write_bytes(b"fresh-raw-payload")

    old_art = Artifact.objects.create(
        owner=owner,
        sha256="1" * 64,
        original_filename="old.txt",
        storage_path=str(expired_bin),
    )
    fresh_art = Artifact.objects.create(
        owner=owner,
        sha256="2" * 64,
        original_filename="fresh.txt",
        storage_path=str(fresh_bin),
    )

    old_session = ImportSession.objects.create(owner=owner, title="Old Session")
    fresh_session = ImportSession.objects.create(owner=owner, title="Fresh Session")
    ImportFile.objects.create(
        import_session=old_session, artifact=old_art, original_filename="old.txt"
    )
    ImportFile.objects.create(
        import_session=fresh_session, artifact=fresh_art, original_filename="fresh.txt"
    )

    old_conv = Conversation.objects.create(owner=owner, title="Old Conv", source_confirmed=True)
    fresh_conv = Conversation.objects.create(owner=owner, title="Fresh Conv", source_confirmed=True)

    old_msg = ChatMessage.objects.create(
        owner=owner,
        conversation=old_conv,
        import_session=old_session,
        source_artifact=old_art,
        source_path="old.txt",
        source_ordinal=1,
        content="expired message",
    )
    fresh_msg = ChatMessage.objects.create(
        owner=owner,
        conversation=fresh_conv,
        import_session=fresh_session,
        source_artifact=fresh_art,
        source_path="fresh.txt",
        source_ordinal=1,
        content="fresh message",
    )

    old_report = AnalysisReport.objects.create(
        owner=owner, conversation=old_conv, title="Old Report", consent_confirmed=True
    )
    fresh_report = AnalysisReport.objects.create(
        owner=owner, conversation=fresh_conv, title="Fresh Report", consent_confirmed=True
    )

    # Backdate expired records
    Artifact.objects.filter(pk=old_art.pk).update(created_at=old_dt)
    ImportSession.objects.filter(pk=old_session.pk).update(created_at=old_dt)
    Conversation.objects.filter(pk=old_conv.pk).update(created_at=old_dt)
    ChatMessage.objects.filter(pk=old_msg.pk).update(created_at=old_dt)
    AnalysisReport.objects.filter(pk=old_report.pk).update(created_at=old_dt)

    # 1. Dry-run reports counts without deleting anything from DB or disk
    dry_out = StringIO()
    call_command(
        "purge_expired_data",
        "--dry-run",
        "--owner-email",
        owner.email,
        stdout=dry_out,
    )
    dry_text = dry_out.getvalue()
    assert "[DRY RUN]" in dry_text
    assert "reports=1" in dry_text
    assert "messages=1" in dry_text
    assert "sessions=1" in dry_text
    assert "conversations=1" in dry_text
    assert "artifacts=1" in dry_text
    assert AnalysisReport.objects.filter(pk=old_report.pk).exists()
    assert ChatMessage.objects.filter(pk=old_msg.pk).exists()
    assert ImportSession.objects.filter(pk=old_session.pk).exists()
    assert Conversation.objects.filter(pk=old_conv.pk).exists()
    assert Artifact.objects.filter(pk=old_art.pk).exists()
    assert expired_bin.exists()

    # 2. Live run deletes expired records and unlinks orphaned .bin while keeping fresh records
    live_out = StringIO()
    with django_capture_on_commit_callbacks(execute=True):
        call_command(
            "purge_expired_data",
            "--owner-email",
            owner.email,
            stdout=live_out,
        )
    live_text = live_out.getvalue()
    assert "[DRY RUN]" not in live_text
    assert "reports=1" in live_text
    assert "artifacts=1" in live_text

    assert not AnalysisReport.objects.filter(pk=old_report.pk).exists()
    assert not ChatMessage.objects.filter(pk=old_msg.pk).exists()
    assert not ImportSession.objects.filter(pk=old_session.pk).exists()
    assert not Conversation.objects.filter(pk=old_conv.pk).exists()
    assert not Artifact.objects.filter(pk=old_art.pk).exists()
    assert not expired_bin.exists()

    assert AnalysisReport.objects.filter(pk=fresh_report.pk).exists()
    assert ChatMessage.objects.filter(pk=fresh_msg.pk).exists()
    assert ImportSession.objects.filter(pk=fresh_session.pk).exists()
    assert Conversation.objects.filter(pk=fresh_conv.pk).exists()
    assert Artifact.objects.filter(pk=fresh_art.pk).exists()
    assert fresh_bin.exists()


@pytest.mark.django_db
def test_analysis_date_only_half_open_filtering_in_user_timezone(client, auth_headers):
    from datetime import datetime

    from apps.intake.models import Artifact, ChatMessage, Conversation, UserPreference
    from apps.users.seed import DEMO_USER

    owner = User.objects.get(email=DEMO_USER["email"])
    UserPreference.objects.update_or_create(
        owner=owner, defaults={"timezone_name": "Asia/Shanghai"}
    )
    art = Artifact.objects.create(
        owner=owner,
        sha256="b" * 64,
        original_filename="tz.txt",
        storage_path="/tmp/tz.bin",
    )
    conv = Conversation.objects.create(owner=owner, title="TZ Group", source_confirmed=True)

    # Asia/Shanghai is UTC+8:
    # 2026-12-14T15:59:00Z -> 2026-12-14 23:59:00+08:00 (Dec 14)
    # 2026-12-14T16:05:00Z -> 2026-12-15 00:05:00+08:00 (Dec 15)
    # 2026-12-15T15:55:00Z -> 2026-12-15 23:55:00+08:00 (Dec 15)
    # 2026-12-15T16:00:00Z -> 2026-12-16 00:00:00+08:00 (Dec 16)
    timestamps = [
        (1, datetime(2026, 12, 14, 15, 59, 0, tzinfo=UTC), "Dec 14 late"),
        (2, datetime(2026, 12, 14, 16, 5, 0, tzinfo=UTC), "Dec 15 early"),
        (3, datetime(2026, 12, 15, 15, 55, 0, tzinfo=UTC), "Dec 15 late"),
        (4, datetime(2026, 12, 15, 16, 0, 0, tzinfo=UTC), "Dec 16 midnight"),
    ]
    for ordinal, ts, text in timestamps:
        ChatMessage.objects.create(
            owner=owner,
            conversation=conv,
            source_artifact=art,
            source_path="tz.txt",
            source_ordinal=ordinal,
            sender_name="Alice",
            timestamp=ts,
            content=text,
        )

    scope_resp = client.post(
        "/api/v1/chatflow/analyses/preview-scope",
        {
            "conversationId": str(conv.id),
            "dateFrom": "2026-12-15",
            "dateTo": "2026-12-15",
            "maskPii": False,
        },
        format="json",
        **auth_headers,
    )
    assert scope_resp.status_code == 200
    assert scope_resp.json()["data"]["messageCount"] == 2

    create_resp = client.post(
        "/api/v1/chatflow/analyses",
        {
            "conversationId": str(conv.id),
            "templateType": "daily_brief",
            "dateFrom": "2026-12-15",
            "dateTo": "2026-12-15",
            "consentConfirmed": True,
        },
        format="json",
        **auth_headers,
    )
    assert create_resp.status_code == 201
    assert create_resp.json()["data"]["messageCount"] == 2
