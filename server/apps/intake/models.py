import uuid

from django.db import models

from apps.users.models import User


class ImportState(models.TextChoices):
    CREATED = "CREATED"
    RECEIVING = "RECEIVING"
    STORED = "STORED"
    VALIDATING = "VALIDATING"
    PARSING = "PARSING"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    COMMITTED = "COMMITTED"
    FAILED = "FAILED"
    PARTIAL = "PARTIAL"
    CANCELLED = "CANCELLED"


class SourceChannel(models.TextChoices):
    H5_UPLOAD = "h5_upload"
    INBOX_WATCHER = "inbox_watcher"


class TimePrecision(models.TextChoices):
    SECOND = "second"
    MINUTE = "minute"
    DAY = "day"
    UNKNOWN = "unknown"


class MessageType(models.TextChoices):
    TEXT = "text"
    IMAGE = "image"
    VIDEO = "video"
    VOICE = "voice"
    FILE = "file"
    LINK = "link"
    QUOTE = "quote"
    MERGED = "merged"
    SYSTEM = "system"
    UNKNOWN = "unknown"


class AnalysisTemplate(models.TextChoices):
    DAILY_BRIEF = "daily_brief"
    HIGHLIGHTS = "highlights"
    TODOS = "todos"
    RESOURCES = "resources"
    CUSTOM = "custom"


class AnalysisStatus(models.TextChoices):
    PENDING = "PENDING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class ImportSession(models.Model):
    """Unified import task tracking both H5 uploads and LocalSend inbox watcher batches."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name="import_sessions")
    title = models.CharField(max_length=160, default="Chat Import Session")
    state = models.CharField(
        max_length=32, choices=ImportState.choices, default=ImportState.CREATED
    )
    parser_version = models.CharField(max_length=64, default="synthetic-generic-v1")
    total_files = models.PositiveIntegerField(default=0)
    processed_messages = models.PositiveIntegerField(default=0)
    duplicate_candidates = models.PositiveIntegerField(default=0)
    warnings = models.JSONField(default=list)
    preview_payload = models.JSONField(default=dict)
    error_message = models.TextField(blank=True, default="")
    committed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "import_sessions"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["owner", "-created_at"]),
            models.Index(fields=["owner", "state"]),
        ]


class Artifact(models.Model):
    """Deduplicated raw file artifact scoped per owner with reference counting."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name="artifacts")
    sha256 = models.CharField(max_length=64)
    original_filename = models.CharField(max_length=255)
    mime_type = models.CharField(max_length=128, default="application/octet-stream")
    size_bytes = models.BigIntegerField(default=0)
    storage_path = models.CharField(max_length=512)
    parse_version = models.CharField(max_length=64, default="synthetic-generic-v1")
    inspection_report = models.JSONField(default=dict)
    ref_count = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "artifacts"
        constraints = [
            models.UniqueConstraint(fields=["owner", "sha256"], name="uq_artifact_owner_sha256")
        ]
        indexes = [
            models.Index(fields=["owner", "sha256"]),
        ]


class ImportFile(models.Model):
    """Associates an ImportSession with an Artifact and records how it arrived."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    import_session = models.ForeignKey(
        ImportSession, on_delete=models.CASCADE, related_name="files"
    )
    artifact = models.ForeignKey(Artifact, on_delete=models.PROTECT, related_name="import_files")
    source_channel = models.CharField(
        max_length=32, choices=SourceChannel.choices, default=SourceChannel.H5_UPLOAD
    )
    original_filename = models.CharField(max_length=255)
    status = models.CharField(max_length=32, default="STORED")
    message_count = models.PositiveIntegerField(default=0)
    warnings = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "import_files"
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["import_session", "artifact"], name="uq_import_file_session_artifact"
            )
        ]


class Conversation(models.Model):
    """Archived chat conversation (group or DM). Same-name groups are never auto-merged."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name="conversations")
    title = models.CharField(max_length=255)
    external_key = models.CharField(max_length=255, null=True, blank=True)
    source_confirmed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "conversations"
        ordering = ["-updated_at"]
        indexes = [
            models.Index(fields=["owner", "title"]),
        ]


class ChatMessage(models.Model):
    """Normalized archived message preserving raw provenance and warnings."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name="chat_messages")
    conversation = models.ForeignKey(
        Conversation,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="messages",
    )
    import_session = models.ForeignKey(
        ImportSession,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="messages",
    )
    sender_name = models.CharField(max_length=255, null=True, blank=True)
    sender_external_id = models.CharField(max_length=255, null=True, blank=True)
    timestamp = models.DateTimeField(null=True, blank=True)
    raw_time = models.CharField(max_length=128, null=True, blank=True)
    time_precision = models.CharField(
        max_length=16, choices=TimePrecision.choices, default=TimePrecision.UNKNOWN
    )
    msg_type = models.CharField(
        max_length=24, choices=MessageType.choices, default=MessageType.TEXT
    )
    content = models.TextField(default="")
    source_message_id = models.CharField(max_length=255, null=True, blank=True)
    parent_node_id = models.CharField(max_length=255, null=True, blank=True)
    source_artifact = models.ForeignKey(Artifact, on_delete=models.PROTECT, related_name="messages")
    source_path = models.CharField(max_length=512)
    source_ordinal = models.PositiveIntegerField(default=0)
    attachment_ids = models.JSONField(default=list)
    warnings = models.JSONField(default=list)
    is_duplicate_candidate = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "chat_messages"
        ordering = ["timestamp", "source_ordinal", "created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["owner", "source_artifact", "source_path", "source_ordinal"],
                name="uq_message_owner_artifact_path_ordinal",
            )
        ]
        indexes = [
            models.Index(fields=["owner", "conversation", "timestamp"]),
            models.Index(fields=["owner", "source_artifact"]),
        ]


class ImportEvent(models.Model):
    """Persisted event log backing authenticated SSE notifications and reconnect resync."""

    id = models.BigAutoField(primary_key=True)
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name="import_events")
    import_session = models.ForeignKey(
        ImportSession, on_delete=models.CASCADE, related_name="events"
    )
    event_type = models.CharField(max_length=64)
    payload = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "import_events"
        ordering = ["id"]
        indexes = [
            models.Index(fields=["owner", "id"]),
        ]


class AnalysisReport(models.Model):
    """Explicitly authorized AI analysis report with scoped message citations (PRD V2.0 §11)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name="analysis_reports")
    conversation = models.ForeignKey(
        Conversation,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="analysis_reports",
    )
    title = models.CharField(max_length=160, default="Chat Analysis Report")
    template_type = models.CharField(
        max_length=32, choices=AnalysisTemplate.choices, default=AnalysisTemplate.DAILY_BRIEF
    )
    custom_prompt = models.TextField(blank=True, default="")
    date_from = models.DateTimeField(null=True, blank=True)
    date_to = models.DateTimeField(null=True, blank=True)
    mask_pii = models.BooleanField(default=True)
    consent_confirmed = models.BooleanField(default=False)
    authorized_at = models.DateTimeField(null=True, blank=True)
    provider = models.CharField(max_length=64, default="local-extractive")
    model_name = models.CharField(max_length=128, default="local-extractive-v1")
    status = models.CharField(
        max_length=24, choices=AnalysisStatus.choices, default=AnalysisStatus.PENDING
    )
    message_count = models.PositiveIntegerField(default=0)
    scoped_message_ids = models.JSONField(default=list)
    result_payload = models.JSONField(default=dict)
    usage = models.JSONField(default=dict)
    error_message = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "analysis_reports"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["owner", "-created_at"]),
            models.Index(fields=["owner", "conversation"]),
        ]


class UserPreference(models.Model):
    """Per-user settings for timezone and data retention (PRD V2.0 §4 Settings page)."""

    owner = models.OneToOneField(User, on_delete=models.CASCADE, related_name="chatflow_pref")
    timezone_name = models.CharField(max_length=64, default="Asia/Shanghai")
    retention_days = models.PositiveIntegerField(default=90)
    default_mask_pii = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "chatflow_user_preferences"
