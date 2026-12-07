"""HTTP API for the web UI. It holds no financial logic: every number comes
from `investigate` / `reconcile`, exactly as the CLI does."""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .llm import MockLLM, RuleBasedModel
from .loader import LoadResult, load_file, load_text
from .models import EventType
from .notes import is_suspicious
from .reconcile import TAG_INVALID, reconcile
from .tools import SIMULATIONS, EventStore, FlakyToolStore
from .workflow import RetryPolicy, investigate

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA = ROOT / "data" / "events.jsonl"
WEB_DIST = ROOT / "web" / "dist"
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_DATASETS = 20


@dataclass
class Dataset:
    id: str
    name: str
    loaded: LoadResult
    store: EventStore

    def summary(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "events": len(self.loaded.events),
            "invalid_lines": len(self.loaded.invalid),
            "orders": len(self.store.order_keys()),
        }


_datasets: dict[str, Dataset] = {}
_lock = threading.Lock()


def _register(name: str, loaded: LoadResult, ds_id: str | None = None) -> Dataset:
    ds = Dataset(ds_id or uuid.uuid4().hex[:8], name, loaded, EventStore(loaded))
    with _lock:
        _datasets[ds.id] = ds
        # Bound memory: drop the oldest uploads, never the default dataset.
        uploads = [k for k in _datasets if k != "default"]
        while len(uploads) > MAX_DATASETS:
            _datasets.pop(uploads.pop(0), None)
    return ds


def _get(ds_id: str) -> Dataset:
    ds = _datasets.get(ds_id)
    if ds is None:
        raise HTTPException(404, f"dataset {ds_id!r} not found")
    return ds


if DEFAULT_DATA.exists():
    _register("Bundled sample (data/events.jsonl)", load_file(DEFAULT_DATA), "default")

app = FastAPI(title="TraceGuard", version="0.1.0")


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/datasets")
def list_datasets() -> list[dict[str, Any]]:
    return [d.summary() for d in _datasets.values()]


@app.post("/api/datasets")
async def upload_dataset(file: UploadFile = File(...)) -> dict[str, Any]:
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, f"file exceeds {MAX_UPLOAD_BYTES // (1024 * 1024)} MB limit")
    text = data.decode("utf-8", errors="replace")
    loaded = load_text(text)
    if not loaded.events and not loaded.invalid:
        raise HTTPException(422, "file contains no records")
    ds = _register(file.filename or "upload.jsonl", loaded)
    return {**ds.summary(), "invalid": [r.to_dict() for r in loaded.invalid[:200]]}


@app.get("/api/datasets/{ds_id}/orders")
def list_orders(ds_id: str) -> list[dict[str, Any]]:
    ds = _get(ds_id)
    rows = []
    for tenant, order in ds.store.order_keys():
        r = investigate(ds.store, tenant, order)
        rows.append({
            "tenant_id": tenant,
            "order_id": order,
            "status": r.status.value,
            "confidence": r.confidence.value,
            "expected_cents": r.reconciliation.expected_cents if r.reconciliation else None,
            "currency": r.reconciliation.currency if r.reconciliation else None,
            "captured_cents": r.captured_cents,
            "refunded_cents": r.refunded_cents,
            "net_paid_cents": r.net_paid_cents,
            "errors": sum(1 for a in r.anomalies if a.severity.value == "ERROR"),
            "warnings": sum(1 for a in r.anomalies if a.severity.value == "WARNING"),
            "codes": sorted({a.code for a in r.anomalies}),
        })
    return rows


@app.get("/api/datasets/{ds_id}/orders/{tenant_id}/{order_id}/events")
def order_events(ds_id: str, tenant_id: str, order_id: str) -> dict[str, Any]:
    ds = _get(ds_id)
    raw = ds.store.raw_records(tenant_id, order_id)
    invalid = ds.store.invalid_records(tenant_id, order_id)
    if not raw and not invalid:
        raise HTTPException(404, f"no records for {tenant_id}/{order_id}")
    # Same inputs the payments/order tools would supply.
    inputs = ds.store.records_for(tenant_id, order_id, set(EventType))
    rec = reconcile(tenant_id, order_id, inputs, invalid)
    events = []
    for e in raw:
        d = e.to_dict()
        d["tag"] = rec.event_tags.get(e.line_no, "counted")
        d["suspicious"] = is_suspicious(e.text)
        events.append(d)
    for r in invalid:
        d = r.to_dict()
        d["tag"] = TAG_INVALID
        events.append(d)
    return {"tenant_id": tenant_id, "order_id": order_id, "events": events}


class InvestigateRequest(BaseModel):
    dataset: str = "default"
    tenant_id: str = Field(min_length=1, max_length=200)
    order_id: str = Field(min_length=1, max_length=200)
    question: str = Field(default="What is the status of this order?", max_length=1000)
    simulate_failure: str | None = None
    model: str = "rule-based"


@app.post("/api/investigate")
def run_investigation(req: InvestigateRequest) -> dict[str, Any]:
    ds = _get(req.dataset)
    tools = ds.store
    policy = RetryPolicy(timeout_s=1.0)
    if req.simulate_failure:
        if req.simulate_failure not in SIMULATIONS:
            raise HTTPException(422, f"unknown simulation {req.simulate_failure!r}")
        tools = FlakyToolStore(ds.store, SIMULATIONS[req.simulate_failure], hang_s=1.3)
    model = MockLLM() if req.model == "mock-llm" else RuleBasedModel()
    r = investigate(tools, req.tenant_id, req.order_id, req.question, model=model, policy=policy)
    rec = r.reconciliation
    return {
        "result": r.output(),
        "intent": r.intent.value,
        "model": r.model,
        "explanation_source": r.explanation_source,
        "expected_cents": rec.expected_cents if rec else None,
        "currency": rec.currency if rec else None,
        "trace": [c.to_dict() for c in r.trace],
        "notes": [
            {"event_id": n.event_id, "text": n.text, "suspicious": is_suspicious(n.text), "occurred_at": n.occurred_at}
            for n in r.notes
        ],
    }


@app.get("/api/simulations")
def simulations() -> list[str]:
    return sorted(SIMULATIONS)


if WEB_DIST.exists():
    app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        return FileResponse(WEB_DIST / "index.html")
