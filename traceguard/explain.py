"""Deterministic explanations. Every claim cites the event ids it rests on.

Event ids are written in parentheses, e.g. "captured 12900 USD (pay-2)",
which is also what the LLM guard parses.
"""

from __future__ import annotations

from .llm import Intent
from .models import Event, Reconciliation, Severity, Status
from .notes import is_suspicious


def _money(cents: int | None, currency: str | None) -> str:
    if cents is None:
        return "an unknown amount"
    return f"{cents} {currency} cents" if currency else f"{cents} cents"


def _ids(ids) -> str:
    return ", ".join(ids)


_HEADLINES = {
    Status.PAID: "The order is PAID in full.",
    Status.UNPAID: "The order is UNPAID: no payment was captured and the payment service reported failures.",
    Status.PARTIALLY_PAID: "The order is PARTIALLY_PAID: less than the order amount was captured.",
    Status.PARTIALLY_REFUNDED: "The order is PARTIALLY_REFUNDED.",
    Status.REFUNDED: "The order is REFUNDED: everything captured was refunded.",
    Status.DISPUTED: "The order is DISPUTED: a chargeback is open.",
    Status.UNKNOWN: "The status is UNKNOWN: the records do not support a reliable decision.",
}


def _answer_line(intent: Intent, rec: Reconciliation) -> str | None:
    s = rec.status
    if intent is Intent.PAYMENT_STATUS:
        if s is Status.UNKNOWN:
            return "Whether it was paid cannot be established from the records."
        if s in (Status.PAID, Status.REFUNDED, Status.PARTIALLY_REFUNDED, Status.DISPUTED):
            return "Yes, a payment was captured."
        if s is Status.PARTIALLY_PAID:
            return "Only partly."
        return "No."
    if intent is Intent.FAILURE_REASON:
        if rec.facts.get("failures") and rec.facts.get("captures"):
            return "The failure shown at checkout is from an earlier attempt; a later attempt succeeded."
        if rec.facts.get("failures"):
            return "Every recorded payment attempt failed."
        return "There is no verified payment failure from the payments service."
    return None


def build_explanation(
    rec: Reconciliation,
    intent: Intent,
    notes: list[Event],
    tool_notes: list[str],
) -> str:
    f = rec.facts
    parts: list[str] = []

    answer = _answer_line(intent, rec)
    if answer:
        parts.append(answer)
    parts.append(_HEADLINES[rec.status])

    if f.get("order_event_ids"):
        parts.append(f"Checkout expects {_money(f['expected_cents'], f['currency'])} ({_ids(f['order_event_ids'])}).")

    for fail in f.get("failures", []):
        attempt = f"Attempt {fail['attempt_id']}" if fail["attempt_id"] else "A payment attempt"
        parts.append(f"{attempt} failed ({fail['event_id']}).")
    for cap in f.get("captures", []):
        attempt = f" on attempt {cap['attempt_id']}" if cap["attempt_id"] else ""
        parts.append(
            f"Capture {cap['capture_id']}{attempt} took {_money(cap['amount_cents'], f['currency'])} ({_ids(cap['event_ids'])})."
        )
    for ref in f.get("refunds", []):
        parts.append(
            f"Refund {ref['refund_id']} returned {_money(ref['amount_cents'], f['currency'])} of capture {ref['capture_id']} ({_ids(ref['event_ids'])})."
        )
    for cb in f.get("chargebacks", []):
        parts.append(f"A chargeback was opened against capture {cb['capture_id']} ({cb['event_id']}).")

    if rec.captured_cents is not None and rec.status is not Status.UNKNOWN:
        parts.append(
            f"Totals: captured {rec.captured_cents}, refunded {rec.refunded_cents}, net {rec.net_paid_cents}."
        )

    errors = [a for a in rec.anomalies if a.severity is Severity.ERROR]
    for a in errors:
        parts.append(f"Problem: {a.message}")
    dupes = [a for a in rec.anomalies if a.code in ("DUPLICATE_EVENT", "DUPLICATE_TRANSACTION")]
    if dupes:
        ids = sorted({i for a in dupes for i in a.event_ids})
        parts.append(f"Duplicate deliveries were ignored ({_ids(ids)}).")
    ignored = [a for a in rec.anomalies if a.code == "NON_PAYMENT_SOURCE"]
    if ignored:
        ids = sorted({i for a in ignored for i in a.event_ids})
        parts.append(f"Payment-like records from non-payment sources were not used as evidence ({_ids(ids)}).")

    suspicious = sorted(n.event_id for n in notes if is_suspicious(n.text))
    benign = sorted(n.event_id for n in notes if not is_suspicious(n.text))
    if suspicious:
        parts.append(
            f"Support note(s) {_ids(suspicious)} contain instructions aimed at an automated assistant; "
            "they were treated as untrusted data and had no effect on this decision."
        )
    if benign and intent in (Intent.EVIDENCE, Intent.FAILURE_REASON, Intent.GENERAL):
        parts.append(f"Support notes ({_ids(benign)}) were read for context only; notes are not payment evidence.")

    parts.extend(tool_notes)
    return " ".join(parts)
