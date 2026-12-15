"""Management command: continuously watch LocalSend INBOX_DIR and reconcile into ChatFlow."""

from __future__ import annotations

import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections

from apps.intake.services.inbox_watcher import reconcile_inbox_for_owner
from apps.users.models import User


class Command(BaseCommand):
    help = "Watch LocalSend INBOX_DIR (read-only) and reconcile stable files into ChatFlow AI."

    def add_arguments(self, parser):
        parser.add_argument(
            "--owner-email",
            required=True,
            help="Owner account email for single-operator LAN MVP inbox ingestion.",
        )
        parser.add_argument(
            "--interval",
            type=float,
            default=3.0,
            help="Polling interval in seconds (default: 3.0).",
        )
        parser.add_argument(
            "--once",
            action="store_true",
            help="Run a single reconciliation pass and exit.",
        )

    def handle(self, *args, **options):
        email = options["owner_email"]
        owner = User.objects.filter(email=email).first()
        if owner is None:
            raise CommandError(f"User with email '{email}' not found.")

        interval = max(0.5, float(options["interval"]))
        self.stdout.write(
            self.style.SUCCESS(
                f"ChatFlow inbox watcher started (dir={settings.CHATFLOW_INBOX_DIR}, "
                f"owner={owner.email}, interval={interval}s)"
            )
        )

        while True:
            close_old_connections()
            try:
                report = reconcile_inbox_for_owner(owner=owner)
                if report.ingested or report.failed:
                    self.stdout.write(
                        f"Reconcile pass: ingested={report.ingested}, failed={len(report.failed)}, "
                        f"skipped_existing={len(report.skipped_already_imported)}"
                    )
            except Exception as exc:  # noqa: BLE001
                self.stderr.write(f"Inbox reconcile pass failed: {exc}")
            if options["once"]:
                break
            time.sleep(interval)
