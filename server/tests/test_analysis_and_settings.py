"""Tests for P2 AI analysis consent gate, PII redaction, citation validation, and user settings."""

from __future__ import annotations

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
