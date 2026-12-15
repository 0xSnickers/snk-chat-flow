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
from .zip_inspector import UnsafeArchiveError, compute_sha256_bytes

logger = logging.getLogger(__name__)

_FAILED_FILE_CACHE: dict[tuple[str, int, int], str] = {}
_FAILED_FILE_CACHE_MAX = 1000


def _record_failed_file(key: tuple[str, int, int], error: str) -> None:
    if len(_FAILED_FILE_CACHE) >= _FAILED_FILE_CACHE_MAX:
        _FAILED_FILE_CACHE.pop(next(iter(_FAILED_FILE_CACHE)))
    _FAILED_FILE_CACHE[key] = error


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
    if st1.st_size <= 0:
        return False
    if stability_seconds > 0:
        if time.time() - st1.st_mtime < stability_seconds:
            time.sleep(min(0.2, stability_seconds))
            try:
                st2 = path.stat()
            except OSError:
                return False
            if st1.st_size != st2.st_size or st1.st_mtime != st2.st_mtime:
                return False
            return (time.time() - st2.st_mtime) >= stability_seconds
    try:
        st2 = path.stat()
    except OSError:
        return False
    return st1.st_size == st2.st_size and st1.st_mtime == st2.st_mtime and st2.st_size > 0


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
    max_zip_bytes = getattr(settings, "CHATFLOW_MAX_ZIP_BYTES", 100 * 1024 * 1024)

    ingested: list[str] = []
    skipped_already: list[str] = []
    skipped_unstable: list[str] = []
    skipped_unsupported: list[str] = []
    failed: list[dict] = []
    scanned = 0
    caller_session = session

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
            st = entry.stat()
        except OSError as exc:
            failed.append({"filename": entry.name, "error": str(exc)})
            continue

        cache_key = (str(entry), st.st_size, st.st_mtime_ns)
        if cache_key in _FAILED_FILE_CACHE:
            skipped_unsupported.append(entry.name)
            continue

        if st.st_size > max_zip_bytes:
            msg = f"File size ({st.st_size} bytes) exceeds limit ({max_zip_bytes} bytes)."
            logger.warning("Skipping oversized inbox file %s: %s", entry.name, msg)
            _record_failed_file(cache_key, msg)
            failed.append({"filename": entry.name, "code": "FILE_TOO_LARGE", "error": msg})
            continue

        try:
            raw = entry.read_bytes()
        except OSError as exc:
            _record_failed_file(cache_key, str(exc))
            failed.append({"filename": entry.name, "error": str(exc)})
            continue

        file_hash = compute_sha256_bytes(raw)
        if Artifact.objects.filter(owner=owner, sha256=file_hash).exists():
            skipped_already.append(entry.name)
            continue

        active_session = session
        if active_session is None:
            active_session = ImportSession.objects.create(
                owner=owner,
                title=f"LocalSend Inbox Import ({entry.name})",
                state=ImportState.CREATED,
            )

        try:
            ingest_bytes_into_session(
                session=active_session,
                raw=raw,
                filename=entry.name,
                source_channel=SourceChannel.INBOX_WATCHER,
            )
            session = active_session
            ingested.append(entry.name)
        except UnsafeArchiveError as exc:
            logger.warning("Inbox file %s failed validation: %s", entry.name, exc.message)
            _record_failed_file(cache_key, exc.message)
            failed.append({"filename": entry.name, "code": exc.code, "error": exc.message})
            if caller_session is None and active_session.state == ImportState.FAILED:
                session = None
        except Exception as exc:  # noqa: BLE001
            logger.exception("Unexpected error ingesting inbox file %s", entry.name)
            _record_failed_file(cache_key, str(exc))
            failed.append({"filename": entry.name, "error": str(exc)})
            if caller_session is None and active_session.state == ImportState.FAILED:
                session = None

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
