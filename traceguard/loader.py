"""JSONL parsing and per-record validation.

Every line yields either an Event or an InvalidRecord. Nothing here raises on
bad input; the caller decides what an invalid record means for an order.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from .models import Event, EventType, InvalidRecord

CURRENCY_RE = re.compile(r"^[A-Z]{3}$")
MAX_LINE_BYTES = 64 * 1024
MAX_TEXT_CHARS = 10_000

_ID_FIELDS = ("tenant_id", "order_id", "event_id", "source")
_OPTIONAL_STR_FIELDS = ("attempt_id", "capture_id", "refund_id")


class RecordError(ValueError):
    pass


@dataclass
class LoadResult:
    events: list[Event] = field(default_factory=list)
    invalid: list[InvalidRecord] = field(default_factory=list)

    @property
    def total_lines(self) -> int:
        return len(self.events) + len(self.invalid)


def parse_timestamp(value: Any, field_name: str) -> datetime:
    """Parse an ISO 8601 timestamp. Naive timestamps are rejected: comparing
    naive and aware times is ambiguous, and guessing a zone would invent data."""
    if not isinstance(value, str) or not value.strip():
        raise RecordError(f"{field_name} must be a non-empty ISO 8601 string")
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        raise RecordError(f"{field_name} is not a valid ISO 8601 timestamp: {value!r}") from None
    if dt.tzinfo is None:
        raise RecordError(f"{field_name} has no timezone offset: {value!r}")
    return dt.astimezone(timezone.utc)


def _req_str(obj: dict, name: str) -> str:
    value = obj.get(name)
    if not isinstance(value, str) or not value.strip():
        raise RecordError(f"missing or empty {name}")
    return value.strip()


def _opt_str(obj: dict, name: str) -> str | None:
    value = obj.get(name)
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise RecordError(f"{name} must be a non-empty string when present")
    return value.strip()


def _amount(obj: dict, required: bool) -> int | None:
    value = obj.get("amount_cents")
    if value is None:
        if required:
            raise RecordError("missing amount_cents")
        return None
    # bool is a subclass of int; floats like 12.5 are not cents.
    if isinstance(value, bool) or not isinstance(value, int):
        raise RecordError(f"amount_cents must be an integer, got {value!r}")
    return value


def _currency(obj: dict, required: bool) -> str | None:
    value = obj.get("currency")
    if value is None:
        if required:
            raise RecordError("missing currency")
        return None
    if not isinstance(value, str) or not CURRENCY_RE.match(value):
        raise RecordError(f"currency must be a 3-letter uppercase ISO code, got {value!r}")
    return value


def parse_record(obj: Any, line_no: int) -> Event:
    if not isinstance(obj, dict):
        raise RecordError("record is not a JSON object")

    ids = {name: _req_str(obj, name) for name in _ID_FIELDS}

    raw_type = obj.get("type")
    try:
        etype = EventType(raw_type)
    except ValueError:
        raise RecordError(f"unsupported event type {raw_type!r}") from None

    occurred_dt = parse_timestamp(obj.get("occurred_at"), "occurred_at")
    ingested = obj.get("ingested_at")
    if ingested is not None:
        parse_timestamp(ingested, "ingested_at")

    opt = {name: _opt_str(obj, name) for name in _OPTIONAL_STR_FIELDS}

    text = obj.get("text")
    if text is not None and not isinstance(text, str):
        raise RecordError("text must be a string when present")
    if text is not None and len(text) > MAX_TEXT_CHARS:
        text = text[:MAX_TEXT_CHARS]

    # Per-type essentials. Amount sign is checked by the engine so it can
    # report a specific anomaly; here we only check shape.
    amount_required = etype in {EventType.ORDER_CREATED, EventType.PAYMENT_CAPTURED, EventType.REFUND_ISSUED}
    amount = _amount(obj, required=amount_required)
    currency = _currency(obj, required=amount_required)
    if amount is not None and currency is None:
        raise RecordError("amount_cents given without currency")

    if etype is EventType.PAYMENT_CAPTURED and not opt["capture_id"]:
        raise RecordError("PAYMENT_CAPTURED requires capture_id")
    if etype is EventType.REFUND_ISSUED and not (opt["capture_id"] and opt["refund_id"]):
        raise RecordError("REFUND_ISSUED requires capture_id and refund_id")
    if etype is EventType.CHARGEBACK_OPENED and not opt["capture_id"]:
        raise RecordError("CHARGEBACK_OPENED requires capture_id")

    return Event(
        tenant_id=ids["tenant_id"],
        order_id=ids["order_id"],
        event_id=ids["event_id"],
        source=ids["source"],
        type=etype,
        occurred_at=obj["occurred_at"],
        occurred_at_dt=occurred_dt,
        ingested_at=ingested,
        attempt_id=opt["attempt_id"],
        capture_id=opt["capture_id"],
        refund_id=opt["refund_id"],
        amount_cents=amount,
        currency=currency,
        text=text,
        line_no=line_no,
    )


def _salvage(obj: Any, line_no: int, reason: str, raw: str) -> InvalidRecord:
    def s(name: str) -> str | None:
        if isinstance(obj, dict) and isinstance(obj.get(name), str):
            return obj[name].strip() or None
        return None

    return InvalidRecord(
        line_no=line_no,
        reason=reason,
        tenant_id=s("tenant_id"),
        order_id=s("order_id"),
        event_id=s("event_id"),
        type=s("type"),
        source=s("source"),
        raw=raw,
    )


def load_lines(lines: Iterable[str]) -> LoadResult:
    result = LoadResult()
    for line_no, raw in enumerate(lines, start=1):
        line = raw.strip()
        if not line:
            continue
        if len(line.encode("utf-8", "replace")) > MAX_LINE_BYTES:
            result.invalid.append(InvalidRecord(line_no=line_no, reason="line exceeds size limit", raw=line[:200]))
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError as exc:
            result.invalid.append(InvalidRecord(line_no=line_no, reason=f"invalid JSON: {exc.msg}", raw=line))
            continue
        try:
            result.events.append(parse_record(obj, line_no))
        except RecordError as exc:
            result.invalid.append(_salvage(obj, line_no, str(exc), line))
    return result


def load_text(text: str) -> LoadResult:
    return load_lines(text.splitlines())


def load_file(path: str | Path) -> LoadResult:
    with open(path, encoding="utf-8", errors="replace") as fh:
        return load_lines(fh)
