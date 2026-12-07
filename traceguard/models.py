"""Core data types shared by the loader, the engine and the workflow."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


class EventType(str, Enum):
    ORDER_CREATED = "ORDER_CREATED"
    PAYMENT_FAILED = "PAYMENT_FAILED"
    PAYMENT_CAPTURED = "PAYMENT_CAPTURED"
    REFUND_ISSUED = "REFUND_ISSUED"
    CHARGEBACK_OPENED = "CHARGEBACK_OPENED"
    NOTE = "NOTE"


FINANCIAL_TYPES = {
    EventType.PAYMENT_FAILED,
    EventType.PAYMENT_CAPTURED,
    EventType.REFUND_ISSUED,
    EventType.CHARGEBACK_OPENED,
}

CHECKOUT_SOURCE = "checkout"
PAYMENTS_SOURCE = "payments"


class Status(str, Enum):
    PAID = "PAID"
    UNPAID = "UNPAID"
    PARTIALLY_PAID = "PARTIALLY_PAID"
    PARTIALLY_REFUNDED = "PARTIALLY_REFUNDED"
    REFUNDED = "REFUNDED"
    DISPUTED = "DISPUTED"
    UNKNOWN = "UNKNOWN"


class Severity(str, Enum):
    # ERROR anomalies are integrity failures: they force UNKNOWN.
    ERROR = "ERROR"
    # WARNING anomalies are worth reporting but do not undermine the decision.
    WARNING = "WARNING"


BENIGN_CODES = {"DUPLICATE_EVENT", "DUPLICATE_TRANSACTION"}


class Confidence(str, Enum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


@dataclass(frozen=True)
class Event:
    """A validated input record. Timestamps are kept as the original strings
    plus a parsed datetime used only for ordering."""

    tenant_id: str
    order_id: str
    event_id: str
    source: str
    type: EventType
    occurred_at: str
    occurred_at_dt: datetime
    ingested_at: str | None = None
    attempt_id: str | None = None
    capture_id: str | None = None
    refund_id: str | None = None
    amount_cents: int | None = None
    currency: str | None = None
    text: str | None = None
    line_no: int = 0

    def substantive(self) -> tuple:
        """Every field that defines the event's meaning. ingested_at and the
        file position are delivery metadata, not substance (rule 04)."""
        return (
            self.tenant_id,
            self.order_id,
            self.event_id,
            self.source,
            self.type.value,
            self.occurred_at_dt,
            self.attempt_id,
            self.capture_id,
            self.refund_id,
            self.amount_cents,
            self.currency,
            self.text,
        )

    def sort_key(self) -> tuple:
        return (self.occurred_at_dt, self.event_id, self.ingested_at or "", self.line_no)

    def to_dict(self) -> dict[str, Any]:
        d = {
            "tenant_id": self.tenant_id,
            "order_id": self.order_id,
            "event_id": self.event_id,
            "source": self.source,
            "type": self.type.value,
            "occurred_at": self.occurred_at,
            "ingested_at": self.ingested_at,
            "attempt_id": self.attempt_id,
            "capture_id": self.capture_id,
            "refund_id": self.refund_id,
            "amount_cents": self.amount_cents,
            "currency": self.currency,
            "text": self.text,
            "line_no": self.line_no,
        }
        return d


@dataclass(frozen=True)
class InvalidRecord:
    """A line that could not be turned into an Event. Identifiers are kept
    when present so the problem can be attached to the right order."""

    line_no: int
    reason: str
    tenant_id: str | None = None
    order_id: str | None = None
    event_id: str | None = None
    type: str | None = None
    source: str | None = None
    raw: str = ""

    @property
    def is_financial(self) -> bool:
        return self.type in {t.value for t in FINANCIAL_TYPES} or self.type == EventType.ORDER_CREATED.value

    def to_dict(self) -> dict[str, Any]:
        return {
            "line_no": self.line_no,
            "reason": self.reason,
            "tenant_id": self.tenant_id,
            "order_id": self.order_id,
            "event_id": self.event_id,
            "type": self.type,
            "source": self.source,
            "raw": self.raw[:500],
        }


@dataclass(frozen=True)
class Anomaly:
    code: str
    severity: Severity
    message: str
    event_ids: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "severity": self.severity.value,
            "message": self.message,
            "event_ids": list(self.event_ids),
        }

    def sort_key(self) -> tuple:
        return (0 if self.severity is Severity.ERROR else 1, self.code, self.event_ids, self.message)


@dataclass
class Reconciliation:
    """The deterministic result for one (tenant, order)."""

    tenant_id: str
    order_id: str
    status: Status
    expected_cents: int | None
    currency: str | None
    captured_cents: int | None
    refunded_cents: int | None
    net_paid_cents: int | None
    anomalies: list[Anomaly]
    evidence_event_ids: list[str]
    # Facts the explainer may use. Built only from validated records.
    facts: dict[str, Any] = field(default_factory=dict)
    # Per-event classification for the timeline view: event_id -> tag.
    event_tags: dict[str, str] = field(default_factory=dict)

    @property
    def has_errors(self) -> bool:
        return any(a.severity is Severity.ERROR for a in self.anomalies)

    def confidence(self) -> Confidence:
        if self.status is Status.UNKNOWN or self.has_errors:
            return Confidence.LOW
        # Duplicate delivery is normal for at-least-once pipelines and is fully
        # resolved by dedup, so it does not lower confidence.
        if any(a.code not in BENIGN_CODES for a in self.anomalies):
            return Confidence.MEDIUM
        return Confidence.HIGH
