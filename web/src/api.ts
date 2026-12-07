export type Status =
  | "PAID" | "UNPAID" | "PARTIALLY_PAID" | "PARTIALLY_REFUNDED"
  | "REFUNDED" | "DISPUTED" | "UNKNOWN";
export type Confidence = "HIGH" | "MEDIUM" | "LOW";

export interface Anomaly {
  code: string;
  severity: "ERROR" | "WARNING";
  message: string;
  event_ids: string[];
}

export interface DatasetSummary {
  id: string;
  name: string;
  events: number;
  invalid_lines: number;
  orders: number;
}

export interface InvalidLine {
  line_no: number;
  reason: string;
  tenant_id: string | null;
  order_id: string | null;
  event_id: string | null;
  raw: string;
}

export interface OrderRow {
  tenant_id: string;
  order_id: string;
  status: Status;
  confidence: Confidence;
  expected_cents: number | null;
  currency: string | null;
  captured_cents: number | null;
  refunded_cents: number | null;
  net_paid_cents: number | null;
  errors: number;
  warnings: number;
  codes: string[];
}

export interface TimelineEvent {
  line_no: number;
  event_id: string | null;
  type: string | null;
  source: string | null;
  occurred_at?: string;
  ingested_at?: string | null;
  attempt_id?: string | null;
  capture_id?: string | null;
  refund_id?: string | null;
  amount_cents?: number | null;
  currency?: string | null;
  text?: string | null;
  reason?: string;
  raw?: string;
  tag: string;
  suspicious?: boolean;
}

export interface InvestigationResult {
  status: Status;
  captured_cents: number | null;
  refunded_cents: number | null;
  net_paid_cents: number | null;
  anomalies: Anomaly[];
  evidence_event_ids: string[];
  explanation: string;
  confidence: Confidence;
}

export interface ToolCall {
  tool: string;
  attempt: number;
  outcome: "ok" | "error" | "timeout" | "invalid_response";
  detail: string;
  elapsed_ms: number;
}

export interface InvestigationResponse {
  result: InvestigationResult;
  intent: string;
  model: string;
  explanation_source: string;
  expected_cents: number | null;
  currency: string | null;
  trace: ToolCall[];
  notes: { event_id: string; text: string | null; suspicious: boolean; occurred_at: string }[];
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, init);
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      if (body?.detail) detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch { /* keep status text */ }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  datasets: () => request<DatasetSummary[]>("/api/datasets"),
  simulations: () => request<string[]>("/api/simulations"),
  orders: (ds: string) => request<OrderRow[]>(`/api/datasets/${encodeURIComponent(ds)}/orders`),
  events: (ds: string, t: string, o: string) =>
    request<{ events: TimelineEvent[] }>(
      `/api/datasets/${encodeURIComponent(ds)}/orders/${encodeURIComponent(t)}/${encodeURIComponent(o)}/events`,
    ),
  investigate: (body: {
    dataset: string; tenant_id: string; order_id: string; question: string;
    simulate_failure?: string | null; model?: string;
  }) =>
    request<InvestigationResponse>("/api/investigate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  upload: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<DatasetSummary & { invalid: InvalidLine[] }>("/api/datasets", { method: "POST", body: form });
  },
};
