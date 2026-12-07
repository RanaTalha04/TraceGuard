# TraceGuard

Reconstructs the financial state of an e-commerce order from untrusted, out-of-order, duplicated
and sometimes contradictory events, and explains the result citing real event IDs.
The decision comes from deterministic rules. Language models (optional, mocked) may only classify the
question or reword the explanation, and their wording is checked before use.

## Setup

```bash
uv venv .venv && uv pip install --python .venv/bin/python -e ".[dev]"
# or: python -m venv .venv && .venv/bin/pip install -e ".[dev]"
cd web && npm install && npm run build && cd ..
```

## Run

**CLI**
```bash
.venv/bin/python run.py --events data/events.jsonl --tenant T1 --order O-201 --question "Was this order paid?"
.venv/bin/python run.py --events data/events.jsonl --tenant T1 --order O-207 --question "What evidence supports the current status?"  # prompt injection
.venv/bin/python run.py --events data/events.jsonl --tenant T1 --order O-211   # conflicting capture id
.venv/bin/python run.py --events data/events.jsonl --tenant T1 --order O-201 --simulate-failure payments-once --trace
.venv/bin/python run.py --events data/events.jsonl --tenant T1 --order O-201 --simulate-failure payments-down --trace
```

**Web app**
```bash
.venv/bin/uvicorn traceguard.api:app --port 8000   # serves API + built UI at http://127.0.0.1:8000
# dev mode with hot reload: (cd web && npm run dev)  → http://localhost:5173 (proxies /api)
```
The UI has an orders overview (filter by status or tenant, search), an order page (questions, status and totals,
anomalies, clickable evidence, tool-call trace, fault injection, and an event timeline ordered by occurrence or arrival),
and JSONL upload.

**Tests**
```bash
.venv/bin/python -m pytest -q      # 53 Python tests, 6 of them Hypothesis property tests
(cd web && npm test)               # 3 component tests
```

Regenerate the sample data with `python scripts/gen_data.py` (deterministic). `scripts/gen_data.py` documents each scenario order and its expected status, and `tests/test_dataset.py` checks every one.

## Output

```json
{"status": "...", "captured_cents": 0, "refunded_cents": 0, "net_paid_cents": 0,
 "anomalies": [{"code": "...", "severity": "ERROR|WARNING", "message": "...", "event_ids": []}],
 "evidence_event_ids": [], "explanation": "...", "confidence": "HIGH|MEDIUM|LOW"}
```
If the status is `UNKNOWN`, totals are `null`: they cannot be established reliably.

### Confidence
| Level | Rule |
|---|---|
| HIGH | No anomalies, or only duplicate deliveries that dedup fully resolved |
| MEDIUM | Decision made, but with warnings: suspicious note, non-payment-source record ignored, unsupported type, transient tool retry, notes unavailable |
| LOW | Status is UNKNOWN, or any integrity error |

## Architecture
```
run.py / traceguard/api.py      entry points (no financial logic)
traceguard/workflow.py          intent → tools (timeout + 3 bounded attempts) → validate → reconcile → explain
traceguard/tools.py             get_order / get_payment_events / get_support_notes, FlakyToolStore fault injector
traceguard/loader.py            JSONL → Event | InvalidRecord (never raises)
traceguard/reconcile.py         pure deterministic engine, order-independent
traceguard/notes.py             untrusted-note injection detector (flags only)
traceguard/llm.py               replaceable model interface, RuleBasedModel, MockLLM, output guard
traceguard/explain.py           deterministic explanation templates
web/                            React + TypeScript + Vite + Tailwind UI
```

## Anomaly catalogue
**Errors → UNKNOWN:** `MISSING_ORDER`, `ORDER_CONFLICT`, `EVENT_ID_CONFLICT`, `TRANSACTION_ID_CONFLICT`,
`INVALID_REFUND_REFERENCE`, `INVALID_CHARGEBACK_REFERENCE`, `INVALID_AMOUNT`, `CURRENCY_MISMATCH`, `OVER_CAPTURE`,
`OVER_REFUND`, `ATTEMPT_CONFLICT`, `INVALID_RECORD`, `TOOL_FAILURE` (essential tool), `CROSS_TENANT_RECORD`, `TOOL_RECORD_INVALID`.

**Warnings:** `DUPLICATE_EVENT`, `DUPLICATE_TRANSACTION`, `NON_PAYMENT_SOURCE`, `NON_CHECKOUT_ORDER`, `SUSPICIOUS_NOTE`,
`UNSUPPORTED_TYPE`, `IGNORED_RECORD`, `TOOL_RETRY`, `TOOL_FAILURE` (notes only), `INSUFFICIENT_EVIDENCE`.

## Assumptions
- **Timestamps** must be ISO 8601 with a timezone offset. Naive timestamps are rejected rather than guessed.
- **Amounts** must be integers (cents). Strings, floats and booleans are invalid. Amount signs are checked by the engine.
- **Duplicates:** two records with the same `(tenant_id, event_id)` are identical if they match on every field except `ingested_at`.
- **Duplicate transactions:** two *different* event IDs reporting the same `capture_id`/`refund_id` with identical details are one transaction (webhook redelivery). Differing details make it a conflict.
- **Chargebacks:** there is no "closed" event type, so any valid chargeback counts as open. It must reference a valid capture on the same order.
- **Failure evidence:** a `PAYMENT_FAILED` counts only when it comes from `payments`. If the same `attempt_id` is both failed and captured, that is a contradiction and the result is UNKNOWN.
- **Unparseable records:** a broken order or payment record that can still be attributed to an order makes that order's history incomplete, so the result is UNKNOWN. A broken note or unsupported type is only a warning. Lines that cannot be attributed affect no order.
- **ORDER_CREATED from a non-checkout source** is ignored.
- **No captures and no failures:** the result is UNKNOWN (`INSUFFICIENT_EVIDENCE`), not UNPAID.
- **Storage:** the web app keeps datasets in memory. Uploads are capped at 5 MB and 20 datasets.
