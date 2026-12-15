"""Management command: purge expired ChatFlow AI data per user retentionDays preference."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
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
from apps.users.models import User

DEFAULT_RETENTION_DAYS = 90


def _purge_for_user(user: User, *, dry_run: bool) -> dict[str, int]:
    """Identify and optionally purge expired records and orphaned artifacts for one user."""
    retention_days = (
        UserPreference.objects.filter(owner=user)
        .values_list("retention_days", flat=True)
        .first()
    )
    if retention_days is None:
        retention_days = DEFAULT_RETENTION_DAYS

    cutoff = timezone.now() - timedelta(days=retention_days)

    expired_reports_qs = AnalysisReport.objects.filter(owner=user, created_at__lt=cutoff)
    expired_messages_qs = ChatMessage.objects.filter(owner=user, created_at__lt=cutoff)
    expired_sessions_qs = ImportSession.objects.filter(owner=user, created_at__lt=cutoff)

    if dry_run:
        remaining_conv_ids = ChatMessage.objects.filter(
            owner=user, created_at__gte=cutoff, conversation__isnull=False
        ).values_list("conversation_id", flat=True)
        expired_empty_convs_qs = Conversation.objects.filter(
            owner=user, created_at__lt=cutoff
        ).exclude(id__in=remaining_conv_ids)

        remaining_file_artifact_ids = ImportFile.objects.filter(
            import_session__owner=user, import_session__created_at__gte=cutoff
        ).values_list("artifact_id", flat=True)
        remaining_msg_artifact_ids = ChatMessage.objects.filter(
            owner=user, created_at__gte=cutoff
        ).values_list("source_artifact_id", flat=True)
        orphaned_artifacts_qs = (
            Artifact.objects.filter(owner=user, created_at__lt=cutoff)
            .exclude(id__in=remaining_file_artifact_ids)
            .exclude(id__in=remaining_msg_artifact_ids)
        )
        return {
            "retention_days": retention_days,
            "reports": expired_reports_qs.count(),
            "messages": expired_messages_qs.count(),
            "sessions": expired_sessions_qs.count(),
            "conversations": expired_empty_convs_qs.count(),
            "artifacts": orphaned_artifacts_qs.count(),
        }

    with transaction.atomic():
        _, reports_map = expired_reports_qs.delete()
        _, messages_map = expired_messages_qs.delete()
        _, sessions_map = expired_sessions_qs.delete()

        active_conv_ids = ChatMessage.objects.filter(
            owner=user, conversation__isnull=False
        ).values_list("conversation_id", flat=True)
        _, convs_map = (
            Conversation.objects.filter(owner=user, created_at__lt=cutoff)
            .exclude(id__in=active_conv_ids)
            .delete()
        )

        referenced_by_file = ImportFile.objects.filter(artifact__owner=user).values_list(
            "artifact_id", flat=True
        )
        referenced_by_msg = ChatMessage.objects.filter(owner=user).values_list(
            "source_artifact_id", flat=True
        )
        orphaned_artifacts_qs = (
            Artifact.objects.filter(owner=user, created_at__lt=cutoff)
            .exclude(id__in=referenced_by_file)
            .exclude(id__in=referenced_by_msg)
        )
        artifact_paths = [
            p for p in orphaned_artifacts_qs.values_list("storage_path", flat=True) if p
        ]
        _, artifacts_map = orphaned_artifacts_qs.delete()

        if artifact_paths:
            transaction.on_commit(
                lambda paths=artifact_paths: [Path(p).unlink(missing_ok=True) for p in paths]
            )

    return {
        "retention_days": retention_days,
        "reports": reports_map.get(AnalysisReport._meta.label, 0),
        "messages": messages_map.get(ChatMessage._meta.label, 0),
        "sessions": sessions_map.get(ImportSession._meta.label, 0),
        "conversations": convs_map.get(Conversation._meta.label, 0),
        "artifacts": artifacts_map.get(Artifact._meta.label, 0),
    }


class Command(BaseCommand):
    help = "Purge expired ChatFlow AI records and orphaned artifact files per user retentionDays."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Report what would be deleted without modifying the database or disk.",
        )
        parser.add_argument(
            "--owner-email",
            type=str,
            default=None,
            help="Optional user email to scope cleanup to a single owner.",
        )

    def handle(self, *args, **options):
        dry_run: bool = bool(options["dry_run"])
        owner_email: str | None = options["owner_email"]

        if owner_email:
            user = User.objects.filter(email=owner_email).first()
            if user is None:
                raise CommandError(f"User with email '{owner_email}' not found.")
            users = [user]
        else:
            users = list(User.objects.all().order_by("email"))

        totals = {
            "reports": 0,
            "messages": 0,
            "sessions": 0,
            "conversations": 0,
            "artifacts": 0,
        }
        prefix = "[DRY RUN] " if dry_run else ""

        for user in users:
            counts = _purge_for_user(user, dry_run=dry_run)
            for key in totals:
                totals[key] += counts[key]
            self.stdout.write(
                f"{prefix}owner={user.email} retention_days={counts['retention_days']}: "
                f"reports={counts['reports']}, messages={counts['messages']}, "
                f"sessions={counts['sessions']}, conversations={counts['conversations']}, "
                f"artifacts={counts['artifacts']}"
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"{prefix}Total ({len(users)} user(s)): "
                f"reports={totals['reports']}, messages={totals['messages']}, "
                f"sessions={totals['sessions']}, conversations={totals['conversations']}, "
                f"artifacts={totals['artifacts']}"
            )
        )
