"""Streaming-safe ZIP and plain-text inspector for ChatFlow AI (PRD V2.0 §8)."""

from __future__ import annotations

import hashlib
import io
import mimetypes
import posixpath
import stat
import zipfile
import zlib
from dataclasses import dataclass, field
from pathlib import Path

from django.conf import settings

ZIP_MAGIC = b"PK\x03\x04"
ZIP_EMPTY_MAGIC = b"PK\x05\x06"
CHUNK_SIZE = 64 * 1024


class UnsafeArchiveError(ValueError):
    """Raised when an archive violates security or integrity constraints."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class InspectionLimits:
    max_zip_bytes: int = 100 * 1024 * 1024
    max_uncompressed_bytes: int = 500 * 1024 * 1024
    max_entries: int = 5000
    max_depth: int = 8
    max_compression_ratio: int = 100
    max_text_bytes: int = 50 * 1024 * 1024

    @classmethod
    def from_settings(cls) -> InspectionLimits:
        return cls(
            max_zip_bytes=getattr(settings, "CHATFLOW_MAX_ZIP_BYTES", 100 * 1024 * 1024),
            max_uncompressed_bytes=getattr(
                settings, "CHATFLOW_MAX_UNCOMPRESSED_BYTES", 500 * 1024 * 1024
            ),
            max_entries=getattr(settings, "CHATFLOW_MAX_ZIP_ENTRIES", 5000),
            max_depth=getattr(settings, "CHATFLOW_MAX_NESTING_DEPTH", 8),
            max_compression_ratio=getattr(settings, "CHATFLOW_MAX_COMPRESSION_RATIO", 100),
            max_text_bytes=getattr(settings, "CHATFLOW_MAX_TEXT_BYTES", 50 * 1024 * 1024),
        )


@dataclass
class _SharedBudget:
    """Shared resource budget across all nested archives (never reset per level)."""

    total_entries: int = 0
    total_uncompressed_bytes: int = 0
    total_text_bytes: int = 0
    max_depth_seen: int = 0


@dataclass
class InspectedEntry:
    path: str
    depth: int
    is_dir: bool
    compressed_bytes: int
    uncompressed_bytes: int
    crc32: int
    is_nested_zip: bool = False
    encoding: str | None = None
    content_preview: str | None = None

    def to_dict(self) -> dict:
        return {
            "path": self.path,
            "depth": self.depth,
            "isDir": self.is_dir,
            "compressedBytes": self.compressed_bytes,
            "uncompressedBytes": self.uncompressed_bytes,
            "crc32": f"{self.crc32:08x}",
            "isNestedZip": self.is_nested_zip,
            "encoding": self.encoding,
            "contentPreview": self.content_preview,
        }


@dataclass
class ExtractedTextUnit:
    source_path: str
    text: str
    encoding: str
    depth: int


@dataclass
class InspectionResult:
    filename: str
    size_bytes: int
    sha256: str
    mime_type: str
    detected_kind: str  # "zip" | "text" | "json" | "unknown"
    encoding: str | None
    safe: bool
    checks: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    entries: list[InspectedEntry] = field(default_factory=list)
    total_entries: int = 0
    total_uncompressed_bytes: int = 0
    max_depth_seen: int = 0
    text_units: list[ExtractedTextUnit] = field(default_factory=list)

    def to_report_dict(self) -> dict:
        return {
            "filename": self.filename,
            "sizeBytes": self.size_bytes,
            "sha256": self.sha256,
            "mimeType": self.mime_type,
            "detectedKind": self.detected_kind,
            "encoding": self.encoding,
            "safe": self.safe,
            "checks": self.checks,
            "warnings": self.warnings,
            "totalEntries": self.total_entries,
            "totalUncompressedBytes": self.total_uncompressed_bytes,
            "maxDepthSeen": self.max_depth_seen,
            "entries": [e.to_dict() for e in self.entries[:500]],
            "entriesTruncated": len(self.entries) > 500,
        }


def compute_sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def compute_sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(CHUNK_SIZE), b""):
            h.update(chunk)
    return h.hexdigest()


def detect_encoding(raw: bytes) -> tuple[str | None, str | None]:
    """Detect text encoding supporting UTF-8 BOM, UTF-8, UTF-16, and GB18030."""
    if not raw:
        return "utf-8", ""
    if raw.startswith(b"\xef\xbb\xbf"):
        try:
            return "utf-8-sig", raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            pass
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return "utf-16", raw.decode("utf-16")
        except UnicodeDecodeError:
            pass
    for enc in ("utf-8", "gb18030"):
        try:
            return enc, raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return None, None


def _is_unsafe_entry_path(name: str) -> str | None:
    """Validate archive entry path against Zip-Slip and absolute paths."""
    if not name:
        return "Empty archive entry path"
    if "\x00" in name:
        return f"Null byte in entry path: {name!r}"
    normalized_slashes = name.replace("\\", "/")
    if normalized_slashes.startswith("/"):
        return f"Absolute path rejected: {name}"
    if (
        len(normalized_slashes) >= 2
        and normalized_slashes[1] == ":"
        and normalized_slashes[0].isalpha()
    ):
        return f"Windows drive path rejected: {name}"
    parts = [p for p in normalized_slashes.split("/") if p]
    if any(p == ".." for p in parts):
        return f"Path traversal (Zip-Slip) rejected: {name}"
    norm = posixpath.normpath(normalized_slashes)
    if norm == ".." or norm.startswith("../"):
        return f"Normalized path escapes root: {name}"
    return None


def _is_symlink(info: zipfile.ZipInfo) -> bool:
    unix_mode = info.external_attr >> 16
    return stat.S_ISLNK(unix_mode)


def _is_encrypted(info: zipfile.ZipInfo) -> bool:
    return bool(info.flag_bits & 0x1)


def _looks_like_zip(raw: bytes, filename: str) -> bool:
    if raw.startswith((ZIP_MAGIC, ZIP_EMPTY_MAGIC)):
        return True
    return filename.lower().endswith(".zip")


def _is_text_candidate(name: str) -> bool:
    lower = name.lower()
    return lower.endswith((".txt", ".json", ".md", ".csv", ".log", ".xml", ".html", ".htm"))


def _read_entry_bounded(
    zf: zipfile.ZipFile,
    info: zipfile.ZipInfo,
    budget: _SharedBudget,
    limits: InspectionLimits,
) -> bytes:
    """Stream-read a ZIP entry while enforcing total uncompressed bytes & ratio limits."""
    out = bytearray()
    entry_read = 0
    try:
        with zf.open(info, "r") as stream:
            while True:
                chunk = stream.read(CHUNK_SIZE)
                if not chunk:
                    break
                entry_read += len(chunk)
                budget.total_uncompressed_bytes += len(chunk)
                if budget.total_uncompressed_bytes > limits.max_uncompressed_bytes:
                    raise UnsafeArchiveError(
                        "ARCHIVE_UNCOMPRESSED_LIMIT",
                        f"Cumulative uncompressed size exceeds limit "
                        f"({limits.max_uncompressed_bytes} bytes).",
                    )
                if info.compress_size == 0 and entry_read > 0:
                    raise UnsafeArchiveError(
                        "ARCHIVE_COMPRESSION_RATIO",
                        f"Non-empty entry '{info.filename}' has zero compressed size.",
                    )
                if info.compress_size > 0 and entry_read > 1024:
                    ratio = entry_read / info.compress_size
                    if ratio > limits.max_compression_ratio:
                        raise UnsafeArchiveError(
                            "ARCHIVE_COMPRESSION_RATIO",
                            f"Compression ratio {ratio:.1f}:1 exceeds limit "
                            f"({limits.max_compression_ratio}:1) for {info.filename}.",
                        )
                out.extend(chunk)
    except (zipfile.BadZipFile, zlib.error, RuntimeError) as exc:
        raise UnsafeArchiveError(
            "ARCHIVE_CORRUPTED",
            f"Corrupted or unreadable ZIP entry '{info.filename}': {exc}",
        ) from exc
    return bytes(out)


def _inspect_zip_bytes(
    raw: bytes,
    prefix: str,
    depth: int,
    budget: _SharedBudget,
    limits: InspectionLimits,
    entries: list[InspectedEntry],
    text_units: list[ExtractedTextUnit],
    warnings: list[str],
) -> None:
    if depth > limits.max_depth:
        raise UnsafeArchiveError(
            "ARCHIVE_MAX_DEPTH",
            f"Nested archive depth {depth} exceeds limit ({limits.max_depth}).",
        )
    budget.max_depth_seen = max(budget.max_depth_seen, depth)

    try:
        zf = zipfile.ZipFile(io.BytesIO(raw), "r")
    except zipfile.BadZipFile as exc:
        raise UnsafeArchiveError("ARCHIVE_CORRUPTED", f"Invalid ZIP archive: {exc}") from exc

    with zf:
        for info in zf.infolist():
            budget.total_entries += 1
            if budget.total_entries > limits.max_entries:
                raise UnsafeArchiveError(
                    "ARCHIVE_MAX_ENTRIES",
                    f"Archive entry count exceeds limit ({limits.max_entries}).",
                )

            path_error = _is_unsafe_entry_path(info.filename)
            if path_error:
                raise UnsafeArchiveError("ARCHIVE_PATH_TRAVERSAL", path_error)

            if _is_symlink(info):
                raise UnsafeArchiveError(
                    "ARCHIVE_SYMLINK",
                    f"Symbolic link entry rejected: {info.filename}",
                )

            if _is_encrypted(info):
                raise UnsafeArchiveError(
                    "ARCHIVE_ENCRYPTED",
                    f"Encrypted ZIP entry rejected: {info.filename}",
                )

            display_path = f"{prefix}/{info.filename}" if prefix else info.filename

            if info.is_dir():
                entries.append(
                    InspectedEntry(
                        path=display_path,
                        depth=depth,
                        is_dir=True,
                        compressed_bytes=info.compress_size,
                        uncompressed_bytes=info.file_size,
                        crc32=info.CRC,
                    )
                )
                continue

            # Pre-check declared header size & ratio before reading
            if info.file_size > limits.max_uncompressed_bytes:
                raise UnsafeArchiveError(
                    "ARCHIVE_UNCOMPRESSED_LIMIT",
                    f"Declared entry size exceeds uncompressed limit for {info.filename}.",
                )
            if info.compress_size == 0 and info.file_size > 0:
                raise UnsafeArchiveError(
                    "ARCHIVE_COMPRESSION_RATIO",
                    f"Non-empty entry '{info.filename}' has zero compressed size.",
                )
            if info.compress_size > 0 and info.file_size > 1024:
                declared_ratio = info.file_size / info.compress_size
                if declared_ratio > limits.max_compression_ratio:
                    raise UnsafeArchiveError(
                        "ARCHIVE_COMPRESSION_RATIO",
                        f"Declared compression ratio {declared_ratio:.1f}:1 exceeds limit "
                        f"({limits.max_compression_ratio}:1) for {info.filename}.",
                    )

            entry_bytes = _read_entry_bounded(zf, info, budget, limits)
            is_nested = entry_bytes.startswith(
                (ZIP_MAGIC, ZIP_EMPTY_MAGIC)
            ) or info.filename.lower().endswith(".zip")

            encoding = None
            preview = None
            if is_nested:
                entries.append(
                    InspectedEntry(
                        path=display_path,
                        depth=depth,
                        is_dir=False,
                        compressed_bytes=info.compress_size,
                        uncompressed_bytes=len(entry_bytes),
                        crc32=info.CRC,
                        is_nested_zip=True,
                    )
                )
                _inspect_zip_bytes(
                    raw=entry_bytes,
                    prefix=display_path,
                    depth=depth + 1,
                    budget=budget,
                    limits=limits,
                    entries=entries,
                    text_units=text_units,
                    warnings=warnings,
                )
            else:
                if _is_text_candidate(info.filename):
                    encoding, decoded = detect_encoding(entry_bytes)
                    if decoded is not None:
                        budget.total_text_bytes += len(decoded.encode("utf-8"))
                        if budget.total_text_bytes > limits.max_text_bytes:
                            raise UnsafeArchiveError(
                                "ARCHIVE_TEXT_MEMORY_LIMIT",
                                f"Cumulative extracted text exceeds limit "
                                f"({limits.max_text_bytes} bytes).",
                            )
                        preview = decoded[:240]
                        text_units.append(
                            ExtractedTextUnit(
                                source_path=display_path,
                                text=decoded,
                                encoding=encoding or "utf-8",
                                depth=depth,
                            )
                        )
                    else:
                        warnings.append(
                            f"Text candidate '{display_path}' could not be decoded "
                            "as UTF-8/UTF-16/GB18030."
                        )
                entries.append(
                    InspectedEntry(
                        path=display_path,
                        depth=depth,
                        is_dir=False,
                        compressed_bytes=info.compress_size,
                        uncompressed_bytes=len(entry_bytes),
                        crc32=info.CRC,
                        is_nested_zip=False,
                        encoding=encoding,
                        content_preview=preview,
                    )
                )


def inspect_bytes(
    raw: bytes,
    filename: str,
    limits: InspectionLimits | None = None,
) -> InspectionResult:
    """Inspect a raw ZIP or text file safely without writing untrusted paths to disk."""
    limits = limits or InspectionLimits.from_settings()
    size_bytes = len(raw)
    sha256 = compute_sha256_bytes(raw)
    guessed_mime, _ = mimetypes.guess_type(filename)
    mime_type = guessed_mime or "application/octet-stream"
    checks: list[dict] = []
    warnings: list[str] = []

    if size_bytes == 0:
        raise UnsafeArchiveError("FILE_EMPTY", "Uploaded file is empty.")

    if size_bytes > limits.max_zip_bytes:
        raise UnsafeArchiveError(
            "FILE_TOO_LARGE",
            f"File size ({size_bytes} bytes) exceeds limit ({limits.max_zip_bytes} bytes).",
        )
    checks.append(
        {
            "name": "max_file_size",
            "passed": True,
            "detail": f"{size_bytes} / {limits.max_zip_bytes} bytes",
        }
    )

    if _looks_like_zip(raw, filename):
        if not raw.startswith((ZIP_MAGIC, ZIP_EMPTY_MAGIC)):
            raise UnsafeArchiveError(
                "ARCHIVE_CORRUPTED",
                "File has .zip extension but lacks valid ZIP magic header (PK\\x03\\x04).",
            )
        budget = _SharedBudget()
        entries: list[InspectedEntry] = []
        text_units: list[ExtractedTextUnit] = []
        _inspect_zip_bytes(
            raw=raw,
            prefix="",
            depth=1,
            budget=budget,
            limits=limits,
            entries=entries,
            text_units=text_units,
            warnings=warnings,
        )
        checks.extend(
            [
                {
                    "name": "zip_signature_and_crc",
                    "passed": True,
                    "detail": "Valid ZIP structure and entry CRCs",
                },
                {
                    "name": "path_traversal_and_symlinks",
                    "passed": True,
                    "detail": "No Zip-Slip, absolute paths, or symlinks",
                },
                {"name": "encryption_check", "passed": True, "detail": "No encrypted entries"},
                {
                    "name": "resource_budgets",
                    "passed": True,
                    "detail": f"entries={budget.total_entries}/{limits.max_entries}, "
                    f"uncompressed={budget.total_uncompressed_bytes}/"
                    f"{limits.max_uncompressed_bytes}, "
                    f"depth={budget.max_depth_seen}/{limits.max_depth}",
                },
            ]
        )
        if not text_units:
            warnings.append(
                "ZIP contains no readable text/JSON entries; "
                "may contain only media or unknown binary format."
            )
        return InspectionResult(
            filename=filename,
            size_bytes=size_bytes,
            sha256=sha256,
            mime_type="application/zip",
            detected_kind="zip",
            encoding=None,
            safe=True,
            checks=checks,
            warnings=warnings,
            entries=entries,
            total_entries=budget.total_entries,
            total_uncompressed_bytes=budget.total_uncompressed_bytes,
            max_depth_seen=budget.max_depth_seen,
            text_units=text_units,
        )

    # Plain text / JSON fallback
    encoding, decoded = detect_encoding(raw)
    if decoded is None:
        raise UnsafeArchiveError(
            "UNSUPPORTED_FORMAT",
            "File is neither a valid ZIP archive nor a supported UTF-8/UTF-16/GB18030 text file.",
        )

    if len(decoded.encode("utf-8")) > limits.max_text_bytes:
        raise UnsafeArchiveError(
            "ARCHIVE_TEXT_MEMORY_LIMIT",
            f"Extracted text exceeds limit ({limits.max_text_bytes} bytes).",
        )

    detected_kind = "json" if filename.lower().endswith(".json") else "text"
    if detected_kind == "json":
        mime_type = "application/json"
    elif mime_type == "application/octet-stream":
        mime_type = "text/plain"

    checks.append(
        {"name": "text_encoding", "passed": True, "detail": f"Decoded cleanly as {encoding}"}
    )
    unit = ExtractedTextUnit(
        source_path=filename, text=decoded, encoding=encoding or "utf-8", depth=0
    )
    return InspectionResult(
        filename=filename,
        size_bytes=size_bytes,
        sha256=sha256,
        mime_type=mime_type,
        detected_kind=detected_kind,
        encoding=encoding,
        safe=True,
        checks=checks,
        warnings=warnings,
        entries=[
            InspectedEntry(
                path=filename,
                depth=0,
                is_dir=False,
                compressed_bytes=size_bytes,
                uncompressed_bytes=size_bytes,
                crc32=zlib.crc32(raw) & 0xFFFFFFFF,
                is_nested_zip=False,
                encoding=encoding,
                content_preview=decoded[:240],
            )
        ],
        total_entries=1,
        total_uncompressed_bytes=size_bytes,
        max_depth_seen=0,
        text_units=[unit],
    )
