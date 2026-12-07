"""The three investigation tools, backed by an in-memory event store.

Tools return plain JSON-like dicts, as a remote service would. The workflow
re-validates everything it receives rather than trusting these shapes.
"""

from __future__ import annotations

import time
from collections import defaultdict
from typing import Any, Protocol

from .loader import LoadResult
from .models import Event, EventType


class ToolProvider(Protocol):
    def get_order(self, tenant_id: str, order_id: str) -> dict[str, Any]: ...
    def get_payment_events(self, tenant_id: str, order_id: str) -> dict[str, Any]: ...
    def get_support_notes(self, tenant_id: str, order_id: str) -> dict[str, Any]: ...


class EventStore:
    def __init__(self, loaded: LoadResult) -> None:
        self.loaded = loaded
        self._by_order: dict[tuple[str, str], list[Event]] = defaultdict(list)
        self._by_event_id: dict[tuple[str, str], list[Event]] = defaultdict(list)
        for e in loaded.events:
            self._by_order[(e.tenant_id, e.order_id)].append(e)
            self._by_event_id[(e.tenant_id, e.event_id)].append(e)
        self._invalid_by_order = defaultdict(list)
        for rec in loaded.invalid:
            if rec.tenant_id and rec.order_id:
                self._invalid_by_order[(rec.tenant_id, rec.order_id)].append(rec)

    def order_keys(self) -> list[tuple[str, str]]:
        keys = set(self._by_order) | set(self._invalid_by_order)
        return sorted(keys)

    def raw_records(self, tenant_id: str, order_id: str) -> list[Event]:
        return sorted(self._by_order.get((tenant_id, order_id), []), key=lambda e: e.line_no)

    def invalid_records(self, tenant_id: str, order_id: str):
        return list(self._invalid_by_order.get((tenant_id, order_id), []))

    def records_for(self, tenant_id: str, order_id: str, types: set[EventType]) -> list[Event]:
        own = [e for e in self._by_order.get((tenant_id, order_id), []) if e.type in types]
        out = {id(e): e for e in own}
        # Records elsewhere in the tenant that reuse one of these event ids are
        # returned too, so identity clashes across orders are visible.
        for e in own:
            for other in self._by_event_id[(tenant_id, e.event_id)]:
                out[id(other)] = other
        return sorted(out.values(), key=lambda e: e.line_no)

    def get_order(self, tenant_id: str, order_id: str) -> dict[str, Any]:
        records = self.records_for(tenant_id, order_id, {EventType.ORDER_CREATED})
        return {
            "tenant_id": tenant_id,
            "order_id": order_id,
            "records": [e.to_dict() for e in records],
            "invalid_records": [r.to_dict() for r in self.invalid_records(tenant_id, order_id)],
        }

    def get_payment_events(self, tenant_id: str, order_id: str) -> dict[str, Any]:
        types = {t for t in EventType if t not in (EventType.ORDER_CREATED, EventType.NOTE)}
        records = self.records_for(tenant_id, order_id, types)
        return {"tenant_id": tenant_id, "order_id": order_id, "records": [e.to_dict() for e in records]}

    def get_support_notes(self, tenant_id: str, order_id: str) -> dict[str, Any]:
        records = [e for e in self._by_order.get((tenant_id, order_id), []) if e.type is EventType.NOTE]
        return {"tenant_id": tenant_id, "order_id": order_id, "records": [e.to_dict() for e in records]}


class ToolError(RuntimeError):
    pass


class FlakyToolStore:
    """Fault injector for tests and demos.

    `plan` maps a tool name to a list of behaviours, one per call:
    "error" raises, "timeout" sleeps for `hang_s`, "garbage" returns a
    malformed response, "ok" (or running out of entries) passes through.
    """

    def __init__(self, inner: ToolProvider, plan: dict[str, list[str]], hang_s: float = 0.5) -> None:
        self.inner = inner
        self.plan = {k: list(v) for k, v in plan.items()}
        self.hang_s = hang_s
        self.calls: dict[str, int] = defaultdict(int)

    def _call(self, name: str, tenant_id: str, order_id: str) -> dict[str, Any]:
        self.calls[name] += 1
        steps = self.plan.get(name, [])
        behaviour = steps.pop(0) if steps else "ok"
        if behaviour == "error":
            raise ToolError(f"{name}: upstream service returned 503")
        if behaviour == "timeout":
            time.sleep(self.hang_s)
        if behaviour == "garbage":
            return {"unexpected": "shape"}
        return getattr(self.inner, name)(tenant_id, order_id)

    def get_order(self, tenant_id: str, order_id: str) -> dict[str, Any]:
        return self._call("get_order", tenant_id, order_id)

    def get_payment_events(self, tenant_id: str, order_id: str) -> dict[str, Any]:
        return self._call("get_payment_events", tenant_id, order_id)

    def get_support_notes(self, tenant_id: str, order_id: str) -> dict[str, Any]:
        return self._call("get_support_notes", tenant_id, order_id)


SIMULATIONS: dict[str, dict[str, list[str]]] = {
    # One transient failure, recovered by the retry.
    "payments-once": {"get_payment_events": ["error"]},
    # A timeout followed by success.
    "payments-timeout-once": {"get_payment_events": ["timeout"]},
    # Payments never answers: falls back to UNKNOWN.
    "payments-down": {"get_payment_events": ["error", "error", "error", "error"]},
    # Notes service hangs: investigation continues without notes.
    "notes-down": {"get_support_notes": ["timeout", "timeout", "timeout", "timeout"]},
    # Malformed response, then a good one.
    "order-garbage-once": {"get_order": ["garbage"]},
}
