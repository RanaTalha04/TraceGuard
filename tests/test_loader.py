"""Malformed input must become controlled anomalies, never crashes."""

import json

from conftest import capture, codes, order, rec, run_engine

from traceguard.loader import load_lines
from traceguard.models import Status


def test_garbage_lines_are_collected_not_raised():
    loaded = load_lines(["not json", "[1,2]", "", '{"a":', json.dumps(order())])
    assert len(loaded.events) == 1
    assert len(loaded.invalid) == 3


def test_invalid_timestamps_rejected():
    for bad in ["yesterday", "2026-13-01T00:00:00Z", "2026-11-02T09:00:00", 12345, None]:
        loaded = load_lines([json.dumps(dict(order(), occurred_at=bad))])
        assert loaded.invalid and not loaded.events, bad


def test_type_and_amount_validation():
    cases = [
        dict(order(), type="PAYMENT_AUTHORIZED"),
        dict(order(), amount_cents="100"),
        dict(order(), amount_cents=10.5),
        dict(order(), amount_cents=True),
        dict(order(), currency="usd"),
        {k: v for k, v in capture("p", "C", 1).items() if k != "capture_id"},
        dict(rec("r", "REFUND_ISSUED", capture_id="C", amount_cents=1, currency="USD")),
    ]
    for c in cases:
        assert load_lines([json.dumps(c)]).invalid, c


def test_malformed_capture_on_order_makes_status_unknown():
    bad = dict(capture("p1", "C1", 5000), occurred_at="nope")
    r = run_engine([order(amount=5000), bad])
    assert r.status is Status.UNKNOWN and "INVALID_RECORD" in codes(r)


def test_unsupported_type_is_only_a_warning():
    r = run_engine([order(amount=5000), capture("p1", "C1", 5000), dict(rec("x", "PAYMENT_AUTHORIZED"))])
    assert r.status is Status.PAID and "UNSUPPORTED_TYPE" in codes(r)
