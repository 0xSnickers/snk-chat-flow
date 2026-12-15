"""LocalSend inbox directory scanner & reconciliation service (PRD V2.0 §6).

Rules enforced:
- Inbox directory is treated as read-only (never deletes LocalSend original files).
- Regular files only; symbolic links and subdirectories are skipped.
- Verifies stability (file mtime age + consistent stat size) before reading.
- Feeds into the exact same unified pipeline as H5 uploads (P0-05 parity).
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path

from django.conf import settings

from apps.intake.models import Artifact, ImportSession, ImportState, SourceChannel
from apps.users.models import User

from .pipeline import ingest_bytes_into_session
from .zip_inspector import UnsafeArchiveError, compute_sha256_file

logger = logging.getLogger(__name__)


@dataclass
class ReconcileReport:
    inbox_dir: str
    scanned: int
    ingested: list[str]
    skipped_already_imported: list[str]
    skipped_unstable: list[str]
    skipped_unsupported: list[str]
    failed: list[dict]
    import_session_id: str | None

    def to_dict(self) -> dict:
        return {
            "inboxDir": self.inbox_dir,
            "scanned": self.scanned,
            "ingested": self.ingested,
            "skippedAlreadyImported": self.skipped_already_imported,
            "skippedUnstable": self.skipped_unstable,
            "skippedUnsupported": self.skipped_unsupported,
            "failed": self.failed,
            "importSessionId": self.import_session_id,
        }


def _is_file_stable(path: Path, stability_seconds: float) -> bool:
    """Ensure file has not been modified within stability_seconds and size is consistent."""
    try:
        st1 = path.stat()
    except OSError:
        return False
    age = time.time() - st1.st_mtime
    if age < stability_seconds:
        return False
    try:
        st2 = path.stat()
    except OSError:
        return False
    return st1.st_size == st2.st_size and st1.st_mtime == st2.st_mtime and st1.st_size > 0


def reconcile_inbox_for_owner(
    owner: User,
    session: ImportSession | None = None,
    inbox_dir: Path | None = None,
    stability_seconds: float | None = None,
) -> ReconcileReport:
    """Scan LocalSend inbox directory (read-only) and ingest new stable files."""
    target_dir = Path(inbox_dir or settings.CHATFLOW_INBOX_DIR)
    min_age = (
        getattr(settings, "CHATFLOW_STABILITY_SECONDS", 3.0)
        if stability_seconds is None
        else stability_seconds
    )

    ingested: list[str] = []
    skipped_already: list[str] = []
    skipped_unstable: list[str] = []
    skipped_unsupported: list[str] = []
    failed: list[dict] = []
    scanned = 0

    if not target_dir.exists() or not target_dir.is_dir():
        return ReconcileReport(
            inbox_dir=str(target_dir),
            scanned=0,
            ingested=[],
            skipped_already_imported=[],
            skipped_unstable=[],
            skipped_unsupported=[],
            failed=[],
            import_session_id=str(session.id) if session else None,
        )

    candidates = sorted(target_dir.iterdir(), key=lambda p: p.name)
    for entry in candidates:
        # Never follow symlinks; only accept regular files
        if entry.is_symlink() or not entry.is_file():
            skipped_unsupported.append(entry.name)
            continue
        if entry.name.startswith(".") or entry.name.endswith((".part", ".tmp", ".crdownload")):
            skipped_unstable.append(entry.name)
            continue

        scanned += 1
        if not _is_file_stable(entry, min_age):
            skipped_unstable.append(entry.name)
            continue

        try:
            file_hash = compute_sha256_file(entry)
        except OSError as exc:
            failed.append({"filename": entry.name, "error": str(exc)})
            continue

        if Artifact.objects.filter(owner=owner, sha256=file_hash).exists():
            skipped_already.append(entry.name)
            continue

        if session is None:
            session = ImportSession.objects.create(
                owner=owner,
                title=f"LocalSend Inbox Import ({entry.name})",
                state=ImportState.CREATED,
            )

        try:
            raw = entry.read_bytes()
            ingest_bytes_into_session(
                session=session,
                raw=raw,
                filename=entry.name,
                source_channel=SourceChannel.INBOX_WATCHER,
            )
            ingested.append(entry.name)
        except UnsafeArchiveError as exc:
            logger.warning("Inbox file %s failed validation: %s", entry.name, exc.message)
            failed.append({"filename": entry.name, "code": exc.code, "error": exc.message})
        except Exception as exc:  # noqa: BLE001
            logger.exception("Unexpected error ingesting inbox file %s", entry.name)
            failed.append({"filename": entry.name, "error": str(exc)})

    return ReconcileReport(
        inbox_dir=str(target_dir),
        scanned=scanned,
        ingested=ingested,
        skipped_already_imported=skipped_already,
        skipped_unstable=skipped_unstable,
        skipped_unsupported=skipped_unsupported,
        failed=failed,
        import_session_id=str(session.id) if session else None,
    )
