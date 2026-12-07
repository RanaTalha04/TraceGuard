import { useMemo, useState } from "react";
import type { TimelineEvent } from "../api";
import { formatCents, formatTime } from "../format";
import { Badge, type Tone } from "./ui";

const TAGS: Record<string, { tone: Tone; label: string; hint: string }> = {
  counted: { tone: "ok", label: "counted", hint: "Used to establish financial state" },
  duplicate: { tone: "neutral", label: "duplicate", hint: "Identical redelivery; ignored" },
  conflict: { tone: "bad", label: "conflict", hint: "Shares an identity with a contradicting record" },
  rejected: { tone: "bad", label: "rejected", hint: "Failed a validation rule" },
  invalid: { tone: "bad", label: "invalid", hint: "Could not be parsed or validated" },
  ignored_source: { tone: "warn", label: "not evidence", hint: "Not from the authoritative source" },
  note: { tone: "info", label: "note", hint: "Support note: context only, never evidence" },
  other_order: { tone: "neutral", label: "other order", hint: "Belongs to a different order" },
};

function Detail({ label, value }: { label: string; value: string | null | undefined }) {
  if (!value) return null;
  return (
    <span className="whitespace-nowrap">
      <span className="text-muted">{label} </span>
      <span className="font-mono">{value}</span>
    </span>
  );
}

export function Timeline({
  events, highlight, evidence,
}: { events: TimelineEvent[]; highlight: string | null; evidence: Set<string> }) {
  const [order, setOrder] = useState<"occurred" | "arrival">("occurred");

  const sorted = useMemo(() => {
    const copy = [...events];
    if (order === "arrival") copy.sort((a, b) => a.line_no - b.line_no);
    else copy.sort((a, b) => (a.occurred_at ?? "~").localeCompare(b.occurred_at ?? "~") || a.line_no - b.line_no);
    return copy;
  }, [events, order]);

  return (
    <div>
      <div className="flex items-center justify-between gap-2 border-b border-line px-4 py-2 text-xs">
        <span className="text-muted">{events.length} records</span>
        <div className="flex rounded-md border border-line p-0.5" role="group" aria-label="Sort order">
          {(["occurred", "arrival"] as const).map((o) => (
            <button
              key={o}
              type="button"
              onClick={() => setOrder(o)}
              aria-pressed={order === o}
              className={`rounded px-2 py-0.5 ${order === o ? "bg-surface-2 font-medium" : "text-muted"}`}
            >
              {o === "occurred" ? "By occurrence" : "By arrival"}
            </button>
          ))}
        </div>
      </div>
      <ol className="divide-y divide-line">
        {sorted.map((e) => {
          const tag = TAGS[e.tag] ?? { tone: "neutral" as Tone, label: e.tag, hint: "" };
          const isEvidence = e.event_id ? evidence.has(e.event_id) : false;
          const flashing = highlight !== null && e.event_id === highlight;
          return (
            <li
              key={`${e.line_no}-${flashing ? highlight : ""}`}
              id={e.event_id ? `ev-${e.event_id}` : undefined}
              className={`relative px-4 py-3 ${flashing ? "flash" : ""}`}
            >
              {isEvidence && <span className="absolute inset-y-2 left-0 w-0.5 rounded bg-accent" aria-label="evidence" />}
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <span className="font-mono text-sm font-medium">{e.event_id ?? `line ${e.line_no}`}</span>
                <span className="text-sm">{e.type ?? "?"}</span>
                <span className="text-xs text-muted">via {e.source ?? "?"}</span>
                <span className="ml-auto flex gap-1">
                  {isEvidence && <Badge tone="ok">evidence</Badge>}
                  {e.suspicious && <Badge tone="bad">possible injection</Badge>}
                  <Badge tone={tag.tone} title={tag.hint}>{tag.label}</Badge>
                </span>
              </div>
              <div className="mt-1 flex flex-wrap gap-x-4 gap-y-0.5 text-xs">
                <span className="tabular text-muted">{formatTime(e.occurred_at)}</span>
                <Detail label="attempt" value={e.attempt_id} />
                <Detail label="capture" value={e.capture_id} />
                <Detail label="refund" value={e.refund_id} />
                {e.amount_cents !== undefined && e.amount_cents !== null && (
                  <span className="tabular font-mono">{formatCents(e.amount_cents, e.currency)}</span>
                )}
                <span className="text-muted">line {e.line_no}</span>
              </div>
              {e.text && (
                <blockquote
                  className="mt-2 rounded-md border-l-2 px-3 py-2 text-sm whitespace-pre-wrap"
                  style={{
                    borderColor: e.suspicious ? "var(--bad)" : "var(--border)",
                    background: e.suspicious ? "var(--bad-bg)" : "var(--surface-2)",
                  }}
                >
                  <span className="mb-1 block text-[11px] font-semibold tracking-wide uppercase text-muted">
                    Untrusted support note
                  </span>
                  {e.text}
                </blockquote>
              )}
              {e.reason && (
                <p className="mt-1 text-xs" style={{ color: "var(--bad)" }}>
                  {e.reason}
                </p>
              )}
            </li>
          );
        })}
      </ol>
    </div>
  );
}
