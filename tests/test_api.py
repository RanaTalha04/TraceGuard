from fastapi.testclient import TestClient

from traceguard.api import app

client = TestClient(app)


def test_orders_overview_lists_default_dataset():
    rows = client.get("/api/datasets/default/orders").json()
    by_key = {(r["tenant_id"], r["order_id"]): r for r in rows}
    assert by_key[("T1", "O-201")]["status"] == "PAID"
    assert by_key[("T2", "O-201")]["status"] == "UNPAID"


def test_investigate_matches_cli_contract():
    body = client.post("/api/investigate", json={"tenant_id": "T1", "order_id": "O-207", "question": "evidence?"}).json()
    assert body["result"]["status"] == "PAID"
    assert any(n["suspicious"] for n in body["notes"])


def test_upload_malformed_file_is_controlled():
    files = {"file": ("bad.jsonl", b"not json\n{\"tenant_id\": 1}\n", "application/json")}
    resp = client.post("/api/datasets", files=files)
    assert resp.status_code == 200
    assert resp.json()["invalid_lines"] == 2


def test_timeline_tags_duplicates():
    events = client.get("/api/datasets/default/orders/T1/O-201/events").json()["events"]
    assert "duplicate" in {e["tag"] for e in events}


def test_unknown_dataset_and_order_404():
    assert client.get("/api/datasets/nope/orders").status_code == 404
    assert client.get("/api/datasets/default/orders/T9/X/events").status_code == 404


def test_simulated_outage_via_api():
    body = client.post("/api/investigate", json={"tenant_id": "T1", "order_id": "O-201", "simulate_failure": "payments-once"}).json()
    assert body["result"]["status"] == "PAID"
    assert [c["outcome"] for c in body["trace"] if c["tool"] == "get_payment_events"] == ["error", "ok"]
