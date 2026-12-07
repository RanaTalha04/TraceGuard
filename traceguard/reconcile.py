"""Deterministic reconciliation engine.

`reconcile` is a pure function of its inputs. It never looks at NOTE records
or at anything produced by a language model. Every collection is sorted by a
stable key before use, so the order in which records arrive cannot change the
result (rule 08).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Iterable

from .models import (
    CHECKOUT_SOURCE,
    FINANCIAL_TYPES,
    PAYMENTS_SOURCE,
    Anomaly,
    Event,
    EventType,
    InvalidRecord,
    Reconciliation,
    Severity,
    Status,
)

E = Severity.ERROR
W = Severity.WARNING

# Timeline tags (keyed by input line number).
TAG_COUNTED = "counted"
TAG_DUPLICATE = "duplicate"
TAG_CONFLICT = "conflict"
TAG_IGNORED_SOURCE = "ignored_source"
TAG_INVALID = "invalid"
TAG_REJECTED = "rejected"
TAG_NOTE = "note"
TAG_OTHER_ORDER = "other_order"


@dataclass
class _Capture:
    capture_id: str
    attempt_id: str | None
    amount: int
    currency: str
    event_ids: list[str]


class _Builder:
    def __init__(self) -> None:
        self.anomalies: list[Anomaly] = []
        self.tags: dict[int, str] = {}

    def add(self, code: str, sev: Severity, msg: str, ids: Iterable[str | None] = ()) -> None:
        clean = tuple(sorted({i for i in ids if i}))
        self.anomalies.append(Anomaly(code, sev, msg, clean))

    def tag(self, events: Iterable[Event], tag: str) -> None:
        for e in events:
            # A stronger tag (conflict/rejected) is never downgraded.
            if self.tags.get(e.line_no) in (TAG_CONFLICT, TAG_REJECTED, TAG_INVALID):
                continue
            self.tags[e.line_no] = tag


def _dedupe(records: list[Event], order_id: str, b: _Builder) -> list[Event]:
    """Collapse identical copies of an event id (rule 04) and drop event ids
    whose copies disagree on substance (rule 05). `records` may include
    records from other orders of the same tenant that reuse one of this
    order's event ids, so cross-order identity clashes are detected too."""
    by_id: dict[str, list[Event]] = defaultdict(list)
    for e in records:
        by_id[e.event_id].append(e)

    kept: list[Event] = []
    for event_id in sorted(by_id):
        copies = sorted(by_id[event_id], key=Event.sort_key)
        if not any(c.order_id == order_id for c in copies):
            continue
        variants = {c.substantive() for c in copies}
        if len(variants) > 1:
            b.add(
                "EVENT_ID_CONFLICT",
                E,
                f"Event id {event_id} appears {len(copies)} times with different content.",
                [event_id],
            )
            b.tag(copies, TAG_CONFLICT)
            continue
        canonical = min(copies, key=lambda c: (c.ingested_at or "", c.line_no))
        if len(copies) > 1:
            b.add(
                "DUPLICATE_EVENT",
                W,
                f"Event {event_id} was delivered {len(copies)} times; counted once.",
                [event_id],
            )
            b.tag([c for c in copies if c is not canonical], TAG_DUPLICATE)
        kept.append(canonical)
    return [e for e in kept if e.order_id == order_id]


def _classify_invalid(rec: InvalidRecord, b: _Builder) -> None:
    supported = {t.value for t in EventType}
    if rec.type == EventType.NOTE.value:
        severity, code = W, "IGNORED_RECORD"
    elif rec.type is not None and rec.type not in supported:
        severity, code = W, "UNSUPPORTED_TYPE"
    elif rec.source is not None and rec.source not in (PAYMENTS_SOURCE, CHECKOUT_SOURCE):
        severity, code = W, "IGNORED_RECORD"
    else:
        # A broken order or payment record means the history is incomplete.
        severity, code = E, "INVALID_RECORD"
    b.add(code, severity, f"Line {rec.line_no}: {rec.reason}.", [rec.event_id])


def reconcile(
    tenant_id: str,
    order_id: str,
    records: Iterable[Event],
    invalid: Iterable[InvalidRecord] = (),
) -> Reconciliation:
    b = _Builder()

    # Rule 09: never look outside the tenant. NOTE records are not evidence.
    scoped = [r for r in records if r.tenant_id == tenant_id]
    for r in scoped:
        if r.order_id != order_id:
            b.tags[r.line_no] = TAG_OTHER_ORDER
        elif r.type is EventType.NOTE:
            b.tags[r.line_no] = TAG_NOTE
    scoped = sorted((r for r in scoped if r.type is not EventType.NOTE), key=Event.sort_key)
    events = _dedupe(scoped, order_id, b)

    for rec in sorted(
        (i for i in invalid if i.tenant_id == tenant_id and i.order_id == order_id),
        key=lambda i: i.line_no,
    ):
        _classify_invalid(rec, b)

    # ---- Order definition (rule 01) --------------------------------------
    order_defs: list[Event] = []
    for e in events:
        if e.type is not EventType.ORDER_CREATED:
            continue
        if e.source != CHECKOUT_SOURCE:
            b.add("NON_CHECKOUT_ORDER", W, f"ORDER_CREATED from source '{e.source}' ignored; only checkout defines orders.", [e.event_id])
            b.tag([e], TAG_IGNORED_SOURCE)
        elif e.amount_cents is None or e.amount_cents <= 0:
            b.add("INVALID_AMOUNT", E, f"Order record {e.event_id} has a non-positive amount.", [e.event_id])
            b.tag([e], TAG_REJECTED)
        else:
            order_defs.append(e)
            b.tag([e], TAG_COUNTED)

    expected: int | None = None
    currency: str | None = None
    definitions = {(e.amount_cents, e.currency) for e in order_defs}
    if not order_defs:
        b.add("MISSING_ORDER", E, "No valid checkout ORDER_CREATED record; expected amount is unknown.")
    elif len(definitions) > 1:
        shown = ", ".join(f"{a} {c}" for a, c in sorted(definitions))
        b.add("ORDER_CONFLICT", E, f"Checkout records disagree on the order value ({shown}).", [e.event_id for e in order_defs])
        b.tag(order_defs, TAG_CONFLICT)
    else:
        expected, currency = next(iter(definitions))

    # ---- Payment evidence (rule 02) --------------------------------------
    pay: dict[EventType, list[Event]] = defaultdict(list)
    for e in events:
        if e.type not in FINANCIAL_TYPES:
            continue
        if e.source != PAYMENTS_SOURCE:
            b.add(
                "NON_PAYMENT_SOURCE",
                W,
                f"{e.type.value} {e.event_id} came from '{e.source}', not payments; not used as evidence.",
                [e.event_id],
            )
            b.tag([e], TAG_IGNORED_SOURCE)
            continue
        pay[e.type].append(e)

    failures = pay[EventType.PAYMENT_FAILED]
    b.tag(failures, TAG_COUNTED)

    # ---- Captures, keyed by capture_id (rule 06) -------------------------
    captures: dict[str, _Capture] = {}
    by_capture: dict[str, list[Event]] = defaultdict(list)
    for e in pay[EventType.PAYMENT_CAPTURED]:
        by_capture[e.capture_id].append(e)
    for cid in sorted(by_capture):
        group = by_capture[cid]
        ids = [e.event_id for e in group]
        variants = {(e.amount_cents, e.currency, e.attempt_id) for e in group}
        if len(variants) > 1:
            b.add("TRANSACTION_ID_CONFLICT", E, f"Capture {cid} is reported with conflicting details.", ids)
            b.tag(group, TAG_CONFLICT)
            continue
        e0 = group[0]
        if e0.amount_cents <= 0:
            b.add("INVALID_AMOUNT", E, f"Capture {cid} has a non-positive amount.", ids)
            b.tag(group, TAG_REJECTED)
            continue
        if currency is not None and e0.currency != currency:
            b.add("CURRENCY_MISMATCH", E, f"Capture {cid} is in {e0.currency} but the order is in {currency}.", ids)
            b.tag(group, TAG_REJECTED)
            continue
        if len(group) > 1:
            b.add("DUPLICATE_TRANSACTION", W, f"Capture {cid} was reported by {len(group)} events; counted once.", ids)
        captures[cid] = _Capture(cid, e0.attempt_id, e0.amount_cents, e0.currency, sorted(ids))
        b.tag(group, TAG_COUNTED)

    # A failure and a capture on the same attempt contradict each other.
    # Failures on *other* attempts are normal retries (rule 03).
    captured_attempts = {c.attempt_id for c in captures.values() if c.attempt_id}
    for f in failures:
        if f.attempt_id and f.attempt_id in captured_attempts:
            cap_ids = [i for c in captures.values() if c.attempt_id == f.attempt_id for i in c.event_ids]
            b.add("ATTEMPT_CONFLICT", E, f"Attempt {f.attempt_id} is reported as both failed and captured.", [f.event_id, *cap_ids])

    # ---- Refunds, keyed by refund_id (rules 06, 07) ----------------------
    refunds: dict[str, tuple[str, int, list[str]]] = {}
    by_refund: dict[str, list[Event]] = defaultdict(list)
    for e in pay[EventType.REFUND_ISSUED]:
        by_refund[e.refund_id].append(e)
    for rid in sorted(by_refund):
        group = by_refund[rid]
        ids = [e.event_id for e in group]
        variants = {(e.capture_id, e.amount_cents, e.currency) for e in group}
        if len(variants) > 1:
            b.add("TRANSACTION_ID_CONFLICT", E, f"Refund {rid} is reported with conflicting details.", ids)
            b.tag(group, TAG_CONFLICT)
            continue
        e0 = group[0]
        cap = captures.get(e0.capture_id)
        if cap is None:
            b.add("INVALID_REFUND_REFERENCE", E, f"Refund {rid} references capture {e0.capture_id}, which is not a valid capture on this order.", ids)
            b.tag(group, TAG_REJECTED)
            continue
        if e0.amount_cents <= 0:
            b.add("INVALID_AMOUNT", E, f"Refund {rid} has a non-positive amount.", ids)
            b.tag(group, TAG_REJECTED)
            continue
        if e0.currency != cap.currency:
            b.add("CURRENCY_MISMATCH", E, f"Refund {rid} is in {e0.currency} but capture {cap.capture_id} is in {cap.currency}.", ids)
            b.tag(group, TAG_REJECTED)
            continue
        if len(group) > 1:
            b.add("DUPLICATE_TRANSACTION", W, f"Refund {rid} was reported by {len(group)} events; counted once.", ids)
        refunds[rid] = (e0.capture_id, e0.amount_cents, sorted(ids))
        b.tag(group, TAG_COUNTED)

    refunded_per_capture: dict[str, int] = defaultdict(int)
    for cid, amount, _ in refunds.values():
        refunded_per_capture[cid] += amount
    for cid in sorted(refunded_per_capture):
        if refunded_per_capture[cid] > captures[cid].amount:
            ids = [i for r in refunds.values() if r[0] == cid for i in r[2]] + captures[cid].event_ids
            b.add(
                "OVER_REFUND",
                E,
                f"Refunds against capture {cid} total {refunded_per_capture[cid]}, more than the {captures[cid].amount} captured.",
                ids,
            )

    # ---- Chargebacks ------------------------------------------------------
    chargebacks: list[Event] = []
    for e in pay[EventType.CHARGEBACK_OPENED]:
        cap = captures.get(e.capture_id)
        if cap is None:
            b.add("INVALID_CHARGEBACK_REFERENCE", E, f"Chargeback {e.event_id} references capture {e.capture_id}, which is not a valid capture on this order.", [e.event_id])
            b.tag([e], TAG_REJECTED)
        elif e.currency is not None and e.currency != cap.currency:
            b.add("CURRENCY_MISMATCH", E, f"Chargeback {e.event_id} is in {e.currency} but capture {cap.capture_id} is in {cap.currency}.", [e.event_id])
            b.tag([e], TAG_REJECTED)
        elif e.amount_cents is not None and not (0 < e.amount_cents <= cap.amount):
            b.add("INVALID_AMOUNT", E, f"Chargeback {e.event_id} amount is outside (0, captured amount].", [e.event_id])
            b.tag([e], TAG_REJECTED)
        else:
            chargebacks.append(e)
            b.tag([e], TAG_COUNTED)

    # ---- Totals -----------------------------------------------------------
    captured = sum(c.amount for c in captures.values())
    refunded = sum(r[1] for r in refunds.values())
    if expected is not None and captured > expected:
        b.add(
            "OVER_CAPTURE",
            E,
            f"Captured {captured} exceeds the expected order amount {expected}.",
            [i for c in captures.values() for i in c.event_ids],
        )

    # ---- Status decision (fixed precedence) ------------------------------
    has_errors = any(a.severity is E for a in b.anomalies)
    totals_known = True
    if has_errors:
        status = Status.UNKNOWN
        totals_known = False
    elif chargebacks:
        status = Status.DISPUTED
    elif not captures and failures:
        status = Status.UNPAID
    elif captured > 0 and refunded == captured:
        status = Status.REFUNDED
    elif 0 < refunded < captured:
        status = Status.PARTIALLY_REFUNDED
    elif expected is not None and captured == expected:
        status = Status.PAID
    elif expected is not None and 0 < captured < expected:
        status = Status.PARTIALLY_PAID
    else:
        status = Status.UNKNOWN
        totals_known = False
        b.add(
            "INSUFFICIENT_EVIDENCE",
            W,
            "No captures and no verified payment failure; the payment history looks incomplete.",
        )

    # ---- Evidence ---------------------------------------------------------
    evidence: set[str] = {e.event_id for e in order_defs}
    evidence |= {e.event_id for e in failures}
    evidence |= {i for c in captures.values() for i in c.event_ids}
    evidence |= {i for r in refunds.values() for i in r[2]}
    evidence |= {e.event_id for e in chargebacks}
    if status is Status.UNKNOWN:
        # For an unknown result the evidence is what made it unknown.
        evidence |= {i for a in b.anomalies if a.severity is E for i in a.event_ids}

    facts = {
        "order_event_ids": sorted(e.event_id for e in order_defs),
        "expected_cents": expected,
        "currency": currency,
        "failures": [
            {"event_id": f.event_id, "attempt_id": f.attempt_id}
            for f in sorted(failures, key=Event.sort_key)
        ],
        "captures": [
            {"capture_id": c.capture_id, "attempt_id": c.attempt_id, "amount_cents": c.amount, "event_ids": c.event_ids}
            for c in sorted(captures.values(), key=lambda c: c.capture_id)
        ],
        "refunds": [
            {"refund_id": rid, "capture_id": r[0], "amount_cents": r[1], "event_ids": r[2]}
            for rid, r in sorted(refunds.items())
        ],
        "chargebacks": [
            {"event_id": e.event_id, "capture_id": e.capture_id} for e in sorted(chargebacks, key=Event.sort_key)
        ],
    }

    return Reconciliation(
        tenant_id=tenant_id,
        order_id=order_id,
        status=status,
        expected_cents=expected,
        currency=currency,
        captured_cents=captured if totals_known else None,
        refunded_cents=refunded if totals_known else None,
        net_paid_cents=(captured - refunded) if totals_known else None,
        anomalies=sorted(set(b.anomalies), key=Anomaly.sort_key),
        evidence_event_ids=sorted(evidence),
        facts=facts,
        event_tags=b.tags,
    )
