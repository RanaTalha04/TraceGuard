"""Example-based tests for every status and every integrity rule."""

from conftest import capture, codes, failure, order, rec, refund, run_engine

from traceguard.models import Status


def test_spec_example_failed_attempt_then_capture_with_duplicate():
    cap = capture("pay-2", "C1", 12900, attempt="A2")
    dup = dict(cap, ingested_at="2026-11-02T10:30:00Z")
    r = run_engine([order("order-1", 12900), failure("pay-1", "A1"), cap, dup])
    assert r.status is Status.PAID
    assert (r.captured_cents, r.refunded_cents, r.net_paid_cents) == (12900, 0, 12900)
    assert r.evidence_event_ids == ["order-1", "pay-1", "pay-2"]
    assert "DUPLICATE_EVENT" in codes(r)
    assert r.confidence().value == "HIGH"


def test_partially_paid():
    r = run_engine([order(amount=10000), capture("p1", "C1", 4000)])
    assert r.status is Status.PARTIALLY_PAID and r.captured_cents == 4000


def test_unpaid_requires_payment_failure_evidence():
    r = run_engine([order(), failure("f1", "A1"), failure("f2", "A2")])
    assert r.status is Status.UNPAID and r.captured_cents == 0


def test_no_captures_and_no_failures_is_unknown_with_null_totals():
    r = run_engine([order()])
    assert r.status is Status.UNKNOWN
    assert r.captured_cents is None and r.net_paid_cents is None


def test_refunded_and_partially_refunded():
    base = [order(amount=6000), capture("p1", "C1", 6000)]
    assert run_engine(base + [refund("r1", "C1", "R1", 2000)]).status is Status.PARTIALLY_REFUNDED
    full = run_engine(base + [refund("r1", "C1", "R1", 2000), refund("r2", "C1", "R2", 4000)])
    assert full.status is Status.REFUNDED and full.net_paid_cents == 0


def test_chargeback_disputes_but_keeps_totals():
    r = run_engine([order(amount=5000), capture("p1", "C1", 5000), rec("cb1", "CHARGEBACK_OPENED", 30, capture_id="C1")])
    assert r.status is Status.DISPUTED
    assert r.captured_cents == 5000 and r.refunded_cents == 0
    assert "cb1" in r.evidence_event_ids


def test_chargeback_outranks_refund_status():
    r = run_engine([
        order(amount=5000), capture("p1", "C1", 5000),
        refund("r1", "C1", "R1", 5000), rec("cb1", "CHARGEBACK_OPENED", 30, capture_id="C1"),
    ])
    assert r.status is Status.DISPUTED


def test_refund_with_unknown_capture_reference_is_unknown():
    r = run_engine([order(amount=5000), capture("p1", "C1", 5000), refund("r1", "C-NOPE", "R1", 1000)])
    assert r.status is Status.UNKNOWN
    assert "INVALID_REFUND_REFERENCE" in codes(r)
    assert "r1" in r.evidence_event_ids


def test_refund_cannot_reference_a_capture_on_another_order():
    other = capture("p9", "C9", 5000, order="O-2")
    r = run_engine([order(amount=5000), capture("p1", "C1", 5000), other, refund("r1", "C9", "R1", 1000)])
    assert "INVALID_REFUND_REFERENCE" in codes(r)


def test_over_refund_is_unknown():
    r = run_engine([
        order(amount=5000), capture("p1", "C1", 5000),
        refund("r1", "C1", "R1", 3000), refund("r2", "C1", "R2", 3000),
    ])
    assert r.status is Status.UNKNOWN and "OVER_REFUND" in codes(r)


def test_conflicting_capture_id_is_integrity_error():
    r = run_engine([order(amount=5000), capture("p1", "C1", 5000), capture("p2", "C1", 4000)])
    assert r.status is Status.UNKNOWN and "TRANSACTION_ID_CONFLICT" in codes(r)


def test_same_capture_from_two_webhooks_counts_once():
    r = run_engine([order(amount=5000), capture("p1", "C1", 5000), capture("p2", "C1", 5000)])
    assert r.status is Status.PAID and r.captured_cents == 5000


def test_conflicting_refund_id_is_integrity_error():
    r = run_engine([
        order(amount=5000), capture("p1", "C1", 5000),
        refund("r1", "C1", "R1", 1000), refund("r2", "C1", "R1", 1500),
    ])
    assert "TRANSACTION_ID_CONFLICT" in codes(r)


def test_event_id_reused_with_different_content():
    a = capture("p1", "C1", 5000)
    b = dict(a, amount_cents=500)
    r = run_engine([order(amount=5000), a, b])
    assert r.status is Status.UNKNOWN and "EVENT_ID_CONFLICT" in codes(r)


def test_event_id_clash_across_orders_in_same_tenant_is_detected():
    a = capture("p1", "C1", 5000)
    clash = dict(a, order_id="O-2")
    loaded_records = [order(amount=5000), a, clash]
    # Engine sees both via the event-id index the store provides.
    from conftest import run_workflow
    r = run_workflow(loaded_records)
    assert "EVENT_ID_CONFLICT" in {x.code for x in r.anomalies}


def test_over_capture_is_unknown():
    r = run_engine([order(amount=5000), capture("p1", "C1", 5000), capture("p2", "C2", 100, attempt="A2")])
    assert r.status is Status.UNKNOWN and "OVER_CAPTURE" in codes(r)


def test_currency_mismatch_is_unknown():
    r = run_engine([order(amount=5000, cur="USD"), capture("p1", "C1", 5000, cur="EUR")])
    assert r.status is Status.UNKNOWN and "CURRENCY_MISMATCH" in codes(r)


def test_conflicting_order_definitions():
    r = run_engine([order("o1", 5000), order("o2", 5100), capture("p1", "C1", 5000)])
    assert r.status is Status.UNKNOWN and "ORDER_CONFLICT" in codes(r)


def test_missing_order_record():
    r = run_engine([capture("p1", "C1", 5000)])
    assert r.status is Status.UNKNOWN and "MISSING_ORDER" in codes(r)


def test_capture_from_non_payment_source_is_not_evidence():
    r = run_engine([order(amount=5000), capture("p1", "C1", 5000, source="support")])
    assert r.status is Status.UNKNOWN
    assert "NON_PAYMENT_SOURCE" in codes(r)
    assert "p1" not in r.evidence_event_ids


def test_failure_and_capture_on_same_attempt_conflict():
    r = run_engine([order(amount=5000), failure("f1", "A1"), capture("p1", "C1", 5000, attempt="A1")])
    assert "ATTEMPT_CONFLICT" in codes(r)


def test_negative_refund_is_rejected():
    r = run_engine([order(amount=5000), capture("p1", "C1", 5000), refund("r1", "C1", "R1", -1)])
    assert r.status is Status.UNKNOWN and "INVALID_AMOUNT" in codes(r)


def test_out_of_order_refund_before_capture_and_order():
    r = run_engine([refund("r1", "C1", "R1", 1000, minute=50), capture("p1", "C1", 5000, minute=2), order(amount=5000)])
    assert r.status is Status.PARTIALLY_REFUNDED
