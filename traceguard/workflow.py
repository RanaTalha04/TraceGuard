"""Investigation workflow: interpret -> call tools (bounded retries) ->
validate -> reconcile -> explain."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass, field
from typing import Any, Callable

from .explain import build_explanation
from .llm import Intent, LanguageModel, RuleBasedModel, guard_explanation
from .loader import RecordError, parse_record
from .models import Anomaly, Confidence, Event, EventType, InvalidRecord, Reconciliation, Severity, Status
from .notes import note_anomalies
from .reconcile import reconcile
from .tools import ToolProvider


@dataclass
class RetryPolicy:
    max_attempts: int = 3
    timeout_s: float = 2.0
    backoff_s: float = 0.05


@dataclass
class ToolCall:
    tool: str
    attempt: int
    outcome: str  # "ok" | "error" | "timeout" | "invalid_response"
    detail: str
    elapsed_ms: int

    def to_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


class ToolFailed(RuntimeError):
    pass


class InvalidResponse(ValueError):
    pass


def call_with_retry(
    name: str,
    fn: Callable[[], dict],
    validate: Callable[[dict], Any],
    policy: RetryPolicy,
    trace: list[ToolCall],
) -> Any:
    """Run `fn` up to `policy.max_attempts` times, each bounded by a timeout.
    Returns the validated value or raises ToolFailed. Never retries forever."""
    last = "no attempts made"
    for attempt in range(1, policy.max_attempts + 1):
        start = time.monotonic()
        pool = ThreadPoolExecutor(max_workers=1)
        try:
            future = pool.submit(fn)
            raw = future.result(timeout=policy.timeout_s)
            value = validate(raw)
        except FutureTimeout:
            outcome, last = "timeout", f"no response within {policy.timeout_s}s"
        except InvalidResponse as exc:
            outcome, last = "invalid_response", str(exc)
        except Exception as exc:  # tool raised: treat as a transient failure
            outcome, last = "error", f"{type(exc).__name__}: {exc}"
        else:
            trace.append(ToolCall(name, attempt, "ok", "", int((time.monotonic() - start) * 1000)))
            return value
        finally:
            # Don't block on a hung worker; its result is simply discarded.
            pool.shutdown(wait=False, cancel_futures=True)
        trace.append(ToolCall(name, attempt, outcome, last, int((time.monotonic() - start) * 1000)))
        if attempt < policy.max_attempts:
            time.sleep(policy.backoff_s * (2 ** (attempt - 1)))
    raise ToolFailed(f"{name} failed after {policy.max_attempts} attempts: {last}")


def _validator(tenant_id: str, order_id: str, allowed: set[EventType], with_invalid: bool = False):
    """Build a validator that re-parses tool output with the same rules as the
    loader. Records from another tenant are refused outright (rule 09)."""

    def validate(raw: Any) -> tuple[list[Event], list[InvalidRecord], list[Anomaly]]:
        if not isinstance(raw, dict) or not isinstance(raw.get("records"), list):
            raise InvalidResponse("response is not an object with a 'records' list")
        if raw.get("tenant_id") != tenant_id or raw.get("order_id") != order_id:
            raise InvalidResponse("response is for a different tenant or order")
        events: list[Event] = []
        problems: list[Anomaly] = []
        for item in raw["records"]:
            line_no = item.get("line_no", 0) if isinstance(item, dict) else 0
            try:
                e = parse_record(item, line_no if isinstance(line_no, int) else 0)
            except RecordError as exc:
                problems.append(Anomaly("TOOL_RECORD_INVALID", Severity.ERROR, f"Tool returned an invalid record: {exc}."))
                continue
            if e.tenant_id != tenant_id:
                problems.append(Anomaly("CROSS_TENANT_RECORD", Severity.ERROR, f"Tool returned a record from tenant {e.tenant_id}; discarded.", (e.event_id,)))
                continue
            if e.type not in allowed:
                problems.append(Anomaly("UNEXPECTED_RECORD_TYPE", Severity.WARNING, f"Tool returned unexpected {e.type.value}; discarded.", (e.event_id,)))
                continue
            events.append(e)
        invalid: list[InvalidRecord] = []
        if with_invalid:
            for item in raw.get("invalid_records") or []:
                if isinstance(item, dict):
                    invalid.append(
                        InvalidRecord(
                            line_no=int(item.get("line_no") or 0),
                            reason=str(item.get("reason") or "invalid"),
                            tenant_id=item.get("tenant_id"),
                            order_id=item.get("order_id"),
                            event_id=item.get("event_id"),
                            type=item.get("type"),
                            source=item.get("source"),
                            raw=str(item.get("raw") or ""),
                        )
                    )
        return events, invalid, problems

    return validate


@dataclass
class Investigation:
    tenant_id: str
    order_id: str
    question: str
    intent: Intent
    status: Status
    captured_cents: int | None
    refunded_cents: int | None
    net_paid_cents: int | None
    anomalies: list[Anomaly]
    evidence_event_ids: list[str]
    explanation: str
    confidence: Confidence
    trace: list[ToolCall] = field(default_factory=list)
    reconciliation: Reconciliation | None = None
    notes: list[Event] = field(default_factory=list)
    model: str = ""
    explanation_source: str = "deterministic"

    def output(self) -> dict[str, Any]:
        """The CLI contract: exactly these fields."""
        return {
            "status": self.status.value,
            "captured_cents": self.captured_cents,
            "refunded_cents": self.refunded_cents,
            "net_paid_cents": self.net_paid_cents,
            "anomalies": [a.to_dict() for a in self.anomalies],
            "evidence_event_ids": self.evidence_event_ids,
            "explanation": self.explanation,
            "confidence": self.confidence.value,
        }


_PAYMENT_TYPES = {EventType.PAYMENT_FAILED, EventType.PAYMENT_CAPTURED, EventType.REFUND_ISSUED, EventType.CHARGEBACK_OPENED}


def investigate(
    tools: ToolProvider,
    tenant_id: str,
    order_id: str,
    question: str = "",
    model: LanguageModel | None = None,
    policy: RetryPolicy | None = None,
) -> Investigation:
    model = model or RuleBasedModel()
    policy = policy or RetryPolicy()
    trace: list[ToolCall] = []
    extra: list[Anomaly] = []
    tool_notes: list[str] = []

    try:
        intent = model.classify(question)
    except Exception:
        intent = Intent.GENERAL

    def fetch(name: str, allowed: set[EventType], with_invalid: bool = False):
        fn = getattr(tools, name)
        return call_with_retry(
            name,
            lambda: fn(tenant_id, order_id),
            _validator(tenant_id, order_id, allowed, with_invalid),
            policy,
            trace,
        )

    records: list[Event] = []
    invalid: list[InvalidRecord] = []
    essential_failed = False

    for name, allowed, with_invalid in (
        ("get_order", {EventType.ORDER_CREATED}, True),
        ("get_payment_events", _PAYMENT_TYPES, False),
    ):
        try:
            evs, inv, probs = fetch(name, allowed, with_invalid)
            records += evs
            invalid += inv
            extra += probs
        except ToolFailed as exc:
            essential_failed = True
            extra.append(Anomaly("TOOL_FAILURE", Severity.ERROR, f"{exc}. Falling back to UNKNOWN."))
            tool_notes.append(f"The {name} tool was unavailable, so the decision could not be completed.")

    notes: list[Event] = []
    try:
        notes, _, probs = fetch("get_support_notes", {EventType.NOTE})
        # A broken note cannot affect money, so it is never an integrity error.
        extra += [Anomaly(p.code, Severity.WARNING, p.message, p.event_ids) for p in probs]
    except ToolFailed as exc:
        extra.append(Anomaly("TOOL_FAILURE", Severity.WARNING, f"{exc}. Continued without support notes."))
        tool_notes.append("Support notes were unavailable; they are not payment evidence, so the decision stands.")

    for name in sorted({c.tool for c in trace if c.outcome != "ok"}):
        if any(c.tool == name and c.outcome == "ok" for c in trace):
            extra.append(Anomaly("TOOL_RETRY", Severity.WARNING, f"{name} failed transiently and succeeded on retry."))

    rec = reconcile(tenant_id, order_id, records, invalid)
    anomalies = list(rec.anomalies) + extra + note_anomalies(notes)
    anomalies = sorted(set(anomalies), key=Anomaly.sort_key)

    status = rec.status
    captured, refunded, net = rec.captured_cents, rec.refunded_cents, rec.net_paid_cents
    if essential_failed or any(a.severity is Severity.ERROR for a in extra):
        status = Status.UNKNOWN
        captured = refunded = net = None

    known_ids = {e.event_id for e in records}
    evidence = [i for i in rec.evidence_event_ids if i in known_ids]

    result_rec = Reconciliation(
        tenant_id=tenant_id, order_id=order_id, status=status, expected_cents=rec.expected_cents,
        currency=rec.currency, captured_cents=captured, refunded_cents=refunded, net_paid_cents=net,
        anomalies=anomalies, evidence_event_ids=evidence, facts=rec.facts, event_tags=rec.event_tags,
    )
    draft = build_explanation(result_rec, intent, notes, tool_notes)

    explanation, source = draft, "deterministic"
    try:
        worded = model.rephrase(draft)
        ok, _reason = guard_explanation(worded, status, draft, known_ids | {n.event_id for n in notes})
        if ok and worded != draft:
            explanation, source = worded, model.name
        elif not ok:
            source = f"deterministic (model output rejected: {_reason})"
    except Exception as exc:
        source = f"deterministic (model error: {type(exc).__name__})"

    return Investigation(
        tenant_id=tenant_id,
        order_id=order_id,
        question=question,
        intent=intent,
        status=status,
        captured_cents=captured,
        refunded_cents=refunded,
        net_paid_cents=net,
        anomalies=anomalies,
        evidence_event_ids=evidence,
        explanation=explanation,
        confidence=result_rec.confidence(),
        trace=trace,
        reconciliation=rec,
        notes=notes,
        model=model.name,
        explanation_source=source,
    )
