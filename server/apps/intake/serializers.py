"""Serializers for ChatFlow AI intake, archive, analysis, and settings API."""

from apps.intake.models import (
    AnalysisReport,
    ChatMessage,
    Conversation,
    ImportFile,
    ImportSession,
    UserPreference,
)


def serialize_import_file(f: ImportFile) -> dict:
    return {
        "id": str(f.id),
        "artifactId": str(f.artifact_id),
        "sha256": f.artifact.sha256,
        "originalFilename": f.original_filename,
        "mimeType": f.artifact.mime_type,
        "sizeBytes": f.artifact.size_bytes,
        "sourceChannel": f.source_channel,
        "status": f.status,
        "messageCount": f.message_count,
        "warnings": f.warnings,
        "createdAt": f.created_at.isoformat(),
    }


def serialize_import_session(session: ImportSession, include_files: bool = False) -> dict:
    data = {
        "id": str(session.id),
        "title": session.title,
        "state": session.state,
        "parserVersion": session.parser_version,
        "totalFiles": session.total_files,
        "processedMessages": session.processed_messages,
        "duplicateCandidates": session.duplicate_candidates,
        "warnings": session.warnings,
        "errorMessage": session.error_message,
        "committedAt": session.committed_at.isoformat() if session.committed_at else None,
        "createdAt": session.created_at.isoformat(),
        "updatedAt": session.updated_at.isoformat(),
    }
    if include_files:
        data["files"] = [
            serialize_import_file(f) for f in session.files.select_related("artifact").all()
        ]
    return data


def serialize_conversation(conv: Conversation, message_count: int | None = None) -> dict:
    data = {
        "id": str(conv.id),
        "title": conv.title,
        "externalKey": conv.external_key,
        "sourceConfirmed": conv.source_confirmed,
        "createdAt": conv.created_at.isoformat(),
        "updatedAt": conv.updated_at.isoformat(),
    }
    if message_count is not None:
        data["messageCount"] = message_count
    return data


def serialize_message(msg: ChatMessage) -> dict:
    return {
        "id": str(msg.id),
        "conversationId": str(msg.conversation_id) if msg.conversation_id else None,
        "conversationTitle": msg.conversation.title if msg.conversation_id else None,
        "senderName": msg.sender_name,
        "senderExternalId": msg.sender_external_id,
        "timestamp": msg.timestamp.isoformat() if msg.timestamp else None,
        "rawTime": msg.raw_time,
        "timePrecision": msg.time_precision,
        "type": msg.msg_type,
        "content": msg.content,
        "sourceMessageId": msg.source_message_id,
        "parentNodeId": msg.parent_node_id,
        "sourceArtifactId": str(msg.source_artifact_id),
        "sourcePath": msg.source_path,
        "sourceOrdinal": msg.source_ordinal,
        "attachmentIds": msg.attachment_ids,
        "warnings": msg.warnings,
        "isDuplicateCandidate": msg.is_duplicate_candidate,
    }


def serialize_analysis_report(
    report: AnalysisReport,
    cited_messages: dict[str, dict] | None = None,
) -> dict:
    data = {
        "id": str(report.id),
        "title": report.title,
        "conversationId": str(report.conversation_id) if report.conversation_id else None,
        "conversationTitle": report.conversation.title if report.conversation_id else None,
        "templateType": report.template_type,
        "customPrompt": report.custom_prompt,
        "dateFrom": report.date_from.isoformat() if report.date_from else None,
        "dateTo": report.date_to.isoformat() if report.date_to else None,
        "maskPii": report.mask_pii,
        "consentConfirmed": report.consent_confirmed,
        "authorizedAt": report.authorized_at.isoformat() if report.authorized_at else None,
        "provider": report.provider,
        "modelName": report.model_name,
        "status": report.status,
        "messageCount": report.message_count,
        "result": report.result_payload,
        "usage": report.usage,
        "errorMessage": report.error_message,
        "createdAt": report.created_at.isoformat(),
        "updatedAt": report.updated_at.isoformat(),
    }
    if cited_messages is not None:
        data["citedMessages"] = cited_messages
    return data


def serialize_preference(pref: UserPreference, ai_info: dict, receiver_info: dict) -> dict:
    return {
        "timezoneName": pref.timezone_name,
        "retentionDays": pref.retention_days,
        "defaultMaskPii": pref.default_mask_pii,
        "updatedAt": pref.updated_at.isoformat(),
        "ai": ai_info,
        "receiver": receiver_info,
    }
