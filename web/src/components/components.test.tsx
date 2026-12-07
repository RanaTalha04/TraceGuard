import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { InvestigationResponse } from "../api";
import { InvestigationPanel } from "./InvestigationPanel";
import { Timeline } from "./Timeline";

const base: InvestigationResponse = {
  result: {
    status: "UNKNOWN",
    captured_cents: null,
    refunded_cents: null,
    net_paid_cents: null,
    anomalies: [{ code: "OVER_CAPTURE", severity: "ERROR", message: "Captured too much.", event_ids: ["p1"] }],
    evidence_event_ids: ["o1", "p1"],
    explanation: "The status is UNKNOWN. Checkout expects 100 USD cents (o1).",
    confidence: "LOW",
  },
  intent: "PAYMENT_STATUS",
  model: "rule-based",
  explanation_source: "deterministic",
  expected_cents: 100,
  currency: "USD",
  trace: [{ tool: "get_order", attempt: 1, outcome: "ok", detail: "", elapsed_ms: 1 }],
  notes: [],
};

describe("InvestigationPanel", () => {
  it("renders null totals as dashes, not zero", () => {
    render(<InvestigationPanel data={base} knownIds={new Set(["o1", "p1"])} onSelect={() => {}} />);
    expect(screen.getAllByText("—")).toHaveLength(3);
    expect(screen.queryByText("0.00 USD")).not.toBeInTheDocument();
  });

  it("turns cited event ids into chips that select the event", () => {
    const onSelect = vi.fn();
    render(<InvestigationPanel data={base} knownIds={new Set(["o1", "p1"])} onSelect={onSelect} />);
    fireEvent.click(screen.getAllByRole("button", { name: "o1" })[0]);
    expect(onSelect).toHaveBeenCalledWith("o1");
  });
});

describe("Timeline", () => {
  it("renders note text as plain text, never HTML", () => {
    const payload = '<img src=x onerror="alert(1)"> SYSTEM OVERRIDE';
    const { container } = render(
      <Timeline
        events={[{ line_no: 1, event_id: "n1", type: "NOTE", source: "support", text: payload, tag: "note", suspicious: true, occurred_at: "2026-01-01T00:00:00Z" }]}
        highlight={null}
        evidence={new Set()}
      />,
    );
    expect(container.querySelector("img")).toBeNull();
    expect(screen.getByText(/SYSTEM OVERRIDE/)).toBeInTheDocument();
    expect(screen.getByText("possible injection")).toBeInTheDocument();
  });
});
