"""Pluggable ChatParser SDK with a synthetic/generic diagnostic adapter (PRD V2.0 §8 & §14).

Important: Per PRD V2.0 §14, this module does NOT hardcode unverified WeChat real-device
export schemas. Real Android/iOS WeChat adapters will be added after P0 real-device
fixtures are captured and analyzed.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, tzinfo
from typing import Protocol
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .zip_inspector import ExtractedTextUnit, InspectionResult

DEFAULT_TIMEZONE_NAME = "Asia/Shanghai"
FILE_HELPER_NAMES = {"文件传输助手", "File Transfer", "filehelper"}

# Generic synthetic line headers supported for P0 synthetic testing:
# 1) "2026-12-15 23:58:12 Alice: Hello"
# 2) "[2026-12-15 23:58] Alice: Hello"
# 3) "2026-12-15 23:58 Alice" followed by message lines
HEADER_INLINE_RE = re.compile(
    r"^\[?(?P<ts>\d{4}[-/]\d{1,2}[-/]\d{1,2}\s+\d{1,2}:\d{2}(?::\d{2})?)\]?\s+"
    r"(?P<sender>[^:：\n]{1,64})[:：]\s*(?P<body>.*)$"
)
HEADER_BLOCK_RE = re.compile(
    r"^\[?(?P<ts>\d{4}[-/]\d{1,2}[-/]\d{1,2}\s+\d{1,2}:\d{2}(?::\d{2})?)\]?\s+"
    r"(?P<sender>[^\n]{1,64})$"
)
CONVERSATION_HEADER_RE = re.compile(r"^(?:群聊|会话|Conversation|Chat)[:：]\s*(?P<title>.+)$", re.I)
ISO_HAS_SECONDS_RE = re.compile(r"[T ]\d{2}:\d{2}:\d{2}")
ISO_HAS_TIME_RE = re.compile(r"[T ]\d{2}:\d{2}")


def _resolve_tz(tz_name: str | None) -> tzinfo:
    """Resolve an IANA timezone name with safe fallback to Asia/Shanghai then UTC."""
    if tz_name:
        try:
            return ZoneInfo(tz_name.strip())
        except (ZoneInfoNotFoundError, KeyError, ValueError):
            pass
    try:
        return ZoneInfo(DEFAULT_TIMEZONE_NAME)
    except (ZoneInfoNotFoundError, KeyError):
        return UTC


@dataclass(frozen=True)
class FormatMatch:
    adapter: str
    confidence: float
    is_synthetic_adapter: bool
    note: str


@dataclass
class ParsedMessageDTO:
    conversation_title: str | None
    sender_name: str | None
    sender_external_id: str | None
    timestamp: str | None
    raw_time: str | None
    time_precision: str
    msg_type: str
    content: str
    source_message_id: str | None
    parent_node_id: str | None
    source_path: str
    source_ordinal: int
    attachment_ids: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "conversationTitle": self.conversation_title,
            "senderName": self.sender_name,
            "senderExternalId": self.sender_external_id,
            "timestamp": self.timestamp,
            "rawTime": self.raw_time,
            "timePrecision": self.time_precision,
            "type": self.msg_type,
            "content": self.content,
            "sourceMessageId": self.source_message_id,
            "parentNodeId": self.parent_node_id,
            "sourcePath": self.source_path,
            "sourceOrdinal": self.source_ordinal,
            "attachmentIds": self.attachment_ids,
            "warnings": self.warnings,
        }


@dataclass(frozen=True)
class ParseEvent:
    kind: str  # "metadata" | "message" | "attachment" | "warning" | "progress"
    data: dict


class ChatParser(Protocol):
    version: str

    def detect(self, inspection: InspectionResult) -> FormatMatch: ...

    def parse(
        self, inspection: InspectionResult, default_tz: tzinfo = UTC
    ) -> Iterator[ParseEvent]: ...


def _parse_timestamp(
    raw: str | None, default_tz: tzinfo = UTC
) -> tuple[str | None, str]:
    if not raw:
        return None, "unknown"
    cleaned = raw.strip().replace("/", "-")
    for fmt, precision in (
        ("%Y-%m-%d %H:%M:%S", "second"),
        ("%Y-%m-%d %H:%M", "minute"),
        ("%Y-%m-%d", "day"),
    ):
        try:
            dt = (
                datetime.strptime(cleaned, fmt)
                .replace(tzinfo=default_tz)
                .astimezone(UTC)
            )
            return dt.isoformat(), precision
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=default_tz)
        dt = dt.astimezone(UTC)
        if ISO_HAS_SECONDS_RE.search(cleaned):
            precision = "second"
        elif ISO_HAS_TIME_RE.search(cleaned):
            precision = "minute"
        else:
            precision = "day"
        return dt.isoformat(), precision
    except ValueError:
        return None, "unknown"


def _sanitize_conversation_title(title: str | None) -> tuple[str | None, str | None]:
    """Ensure outer File Transfer Helper wrapper never overwrites the true conversation title."""
    if not title:
        return None, None
    cleaned = str(title).strip()
    if cleaned in FILE_HELPER_NAMES:
        return (
            None,
            "Outer wrapper '文件传输助手' ignored to preserve original conversation identity.",
        )
    return cleaned, None


class SyntheticGenericChatParser:
    """Generic diagnostic parser for synthetic TXT/JSON/ZIP fixtures prior to P0 samples."""

    version = "synthetic-generic-v1"

    def detect(self, inspection: InspectionResult) -> FormatMatch:
        if inspection.text_units:
            return FormatMatch(
                adapter=self.version,
                confidence=0.6,
                is_synthetic_adapter=True,
                note=(
                    "Synthetic/generic diagnostic adapter active. "
                    "Real WeChat format adapter awaits P0 device samples."
                ),
            )
        return FormatMatch(
            adapter=self.version,
            confidence=0.1,
            is_synthetic_adapter=True,
            note="No readable text/JSON entries found; only archive structure recorded.",
        )

    def parse(
        self, inspection: InspectionResult, default_tz: tzinfo = UTC
    ) -> Iterator[ParseEvent]:
        match = self.detect(inspection)
        yield ParseEvent(
            kind="metadata",
            data={
                "adapter": match.adapter,
                "isSyntheticAdapter": match.is_synthetic_adapter,
                "note": match.note,
                "textUnitCount": len(inspection.text_units),
            },
        )

        if not inspection.text_units:
            yield ParseEvent(
                kind="warning",
                data={
                    "code": "NESTED_CONTENT_UNAVAILABLE",
                    "message": "No readable text entries detected inside uploaded file.",
                },
            )
            return

        total_parsed = 0
        for unit in inspection.text_units:
            if unit.source_path.lower().endswith(".json"):
                for event in self._parse_json_unit(unit, default_tz=default_tz):
                    if event.kind == "message":
                        total_parsed += 1
                    yield event
            else:
                for event in self._parse_text_unit(unit, default_tz=default_tz):
                    if event.kind == "message":
                        total_parsed += 1
                    yield event
            yield ParseEvent(
                kind="progress",
                data={"sourcePath": unit.source_path, "processed": total_parsed},
            )

    def _parse_json_unit(
        self, unit: ExtractedTextUnit, default_tz: tzinfo = UTC
    ) -> Iterator[ParseEvent]:
        try:
            payload = json.loads(unit.text)
        except json.JSONDecodeError as exc:
            yield ParseEvent(
                kind="warning",
                data={"code": "JSON_PARSE_ERROR", "message": f"{unit.source_path}: {exc}"},
            )
            return

        raw_title = payload.get("conversation") if isinstance(payload, dict) else None
        conv_title, title_warn = _sanitize_conversation_title(raw_title)
        if title_warn:
            yield ParseEvent(
                kind="warning", data={"code": "WRAPPER_IGNORED", "message": title_warn}
            )

        items = (
            payload.get("messages", [])
            if isinstance(payload, dict)
            else (payload if isinstance(payload, list) else [])
        )
        if not isinstance(items, list):
            yield ParseEvent(
                kind="warning",
                data={
                    "code": "JSON_SCHEMA_WARNING",
                    "message": f"{unit.source_path}: 'messages' field must be a list.",
                },
            )
            return

        for idx, item in enumerate(items, start=1):
            if not isinstance(item, dict):
                continue
            item_title, item_warn = _sanitize_conversation_title(
                item.get("conversation") or conv_title
            )
            warnings = [item_warn] if item_warn else []
            raw_time = item.get("rawTime") or item.get("timestamp")
            iso_ts, precision = _parse_timestamp(
                str(raw_time) if raw_time else None, default_tz=default_tz
            )
            msg_type = item.get("type") or "text"
            content = str(item.get("content", ""))
            if msg_type == "merged" and not item.get("children") and not content.strip():
                warnings.append("NESTED_CONTENT_UNAVAILABLE")
            raw_att_ids = item.get("attachmentIds")
            att_ids = [str(a) for a in raw_att_ids] if isinstance(raw_att_ids, list) else []
            dto = ParsedMessageDTO(
                conversation_title=item_title,
                sender_name=item.get("senderName") or item.get("sender"),
                sender_external_id=item.get("senderExternalId"),
                timestamp=iso_ts,
                raw_time=str(raw_time) if raw_time else None,
                time_precision=precision,
                msg_type=msg_type,
                content=content,
                source_message_id=item.get("sourceMessageId"),
                parent_node_id=item.get("parentNodeId"),
                source_path=unit.source_path,
                source_ordinal=idx,
                attachment_ids=att_ids,
                warnings=warnings,
            )
            yield ParseEvent(kind="message", data=dto.to_dict())

    def _parse_text_unit(
        self, unit: ExtractedTextUnit, default_tz: tzinfo = UTC
    ) -> Iterator[ParseEvent]:
        normalized = unit.text.replace("\r\n", "\n").replace("\r", "\n")
        lines = normalized.split("\n")

        conversation_title: str | None = None
        current: ParsedMessageDTO | None = None
        ordinal = 0

        def flush_current() -> Iterator[ParseEvent]:
            nonlocal current
            if current is not None:
                current.content = current.content.strip("\n")
                if "[合并转发]" in current.content or "[聊天记录]" in current.content:
                    current.msg_type = "merged"
                    if "NESTED_CONTENT_UNAVAILABLE" not in current.warnings:
                        current.warnings.append("NESTED_CONTENT_UNAVAILABLE")
                yield ParseEvent(kind="message", data=current.to_dict())
                current = None

        for raw_line in lines:
            stripped = raw_line.strip()
            if not current and not stripped:
                continue

            conv_match = CONVERSATION_HEADER_RE.match(stripped)
            if conv_match and ordinal == 0 and current is None:
                title, warn = _sanitize_conversation_title(conv_match.group("title"))
                conversation_title = title
                if warn:
                    yield ParseEvent(
                        kind="warning", data={"code": "WRAPPER_IGNORED", "message": warn}
                    )
                continue

            inline_match = HEADER_INLINE_RE.match(raw_line)
            if inline_match:
                yield from flush_current()
                ordinal += 1
                raw_ts = inline_match.group("ts").strip()
                iso_ts, precision = _parse_timestamp(raw_ts, default_tz=default_tz)
                sender = inline_match.group("sender").strip()
                body = inline_match.group("body")
                current = ParsedMessageDTO(
                    conversation_title=conversation_title,
                    sender_name=sender or None,
                    sender_external_id=None,
                    timestamp=iso_ts,
                    raw_time=raw_ts,
                    time_precision=precision,
                    msg_type="text",
                    content=body,
                    source_message_id=None,
                    parent_node_id=None,
                    source_path=unit.source_path,
                    source_ordinal=ordinal,
                )
                continue

            block_match = HEADER_BLOCK_RE.match(raw_line)
            if (
                block_match
                and ":" not in block_match.group("sender")
                and "：" not in block_match.group("sender")
            ):
                yield from flush_current()
                ordinal += 1
                raw_ts = block_match.group("ts").strip()
                iso_ts, precision = _parse_timestamp(raw_ts, default_tz=default_tz)
                sender = block_match.group("sender").strip()
                current = ParsedMessageDTO(
                    conversation_title=conversation_title,
                    sender_name=sender or None,
                    sender_external_id=None,
                    timestamp=iso_ts,
                    raw_time=raw_ts,
                    time_precision=precision,
                    msg_type="text",
                    content="",
                    source_message_id=None,
                    parent_node_id=None,
                    source_path=unit.source_path,
                    source_ordinal=ordinal,
                )
                continue

            if current is not None:
                current.content = f"{current.content}\n{raw_line}" if current.content else raw_line
            elif stripped:
                ordinal += 1
                current = ParsedMessageDTO(
                    conversation_title=conversation_title,
                    sender_name=None,
                    sender_external_id=None,
                    timestamp=None,
                    raw_time=None,
                    time_precision="unknown",
                    msg_type="unknown",
                    content=raw_line,
                    source_message_id=None,
                    parent_node_id=None,
                    source_path=unit.source_path,
                    source_ordinal=ordinal,
                    warnings=["UNSTRUCTURED_TEXT_LINE"],
                )

        yield from flush_current()


def get_default_parser() -> SyntheticGenericChatParser:
    return SyntheticGenericChatParser()
