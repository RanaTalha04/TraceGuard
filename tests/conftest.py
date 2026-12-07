import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from traceguard.loader import load_lines  # noqa: E402
from traceguard.reconcile import reconcile  # noqa: E402
from traceguard.tools import EventStore  # noqa: E402
from traceguard.workflow import investigate  # noqa: E402

T0 = "2026-11-02T09:{:02d}:00Z"


def rec(event_id, type_, minute=0, *, tenant="T1", order="O-1", source=None, **fields):
    if source is None:
        source = {"ORDER_CREATED": "checkout", "NOTE": "support"}.get(type_, "payments")
    d = {
        "tenant_id": tenant,
        "order_id": order,
        "event_id": event_id,
        "source": source,
        "type": type_,
        "occurred_at": T0.format(minute % 60),
        "ingested_at": T0.format((minute + 1) % 60),
    }
    d.update(fields)
    return d


def order(eid="o1", amount=10000, cur="USD", **kw):
    return rec(eid, "ORDER_CREATED", 0, amount_cents=amount, currency=cur, **kw)


def capture(eid, cid, amount, attempt="A1", minute=2, cur="USD", **kw):
    return rec(eid, "PAYMENT_CAPTURED", minute, attempt_id=attempt, capture_id=cid, amount_cents=amount, currency=cur, **kw)


def failure(eid, attempt, minute=1, **kw):
    return rec(eid, "PAYMENT_FAILED", minute, attempt_id=attempt, **kw)


def refund(eid, cid, rid, amount, minute=10, cur="USD", **kw):
    return rec(eid, "REFUND_ISSUED", minute, capture_id=cid, refund_id=rid, amount_cents=amount, currency=cur, **kw)


def note(eid, text, minute=5, **kw):
    return rec(eid, "NOTE", minute, text=text, **kw)


def to_lines(records):
    return [r if isinstance(r, str) else json.dumps(r) for r in records]


def run_engine(records, tenant="T1", order_id="O-1"):
    loaded = load_lines(to_lines(records))
    return reconcile(tenant, order_id, loaded.events, loaded.invalid)


def run_workflow(records, tenant="T1", order_id="O-1", question="Was this order paid?", **kw):
    store = EventStore(load_lines(to_lines(records)))
    return investigate(store, tenant, order_id, question, **kw)


def codes(result):
    return {a.code for a in result.anomalies}
