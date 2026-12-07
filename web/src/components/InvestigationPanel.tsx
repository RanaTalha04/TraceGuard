import { useState } from "react";
import type { InvestigationResponse } from "../api";
import { formatCents } from "../format";
import { AnomalyList } from "./AnomalyList";
import { CitedText, EventIdChip } from "./EventId";
import { Badge, Card, CardHeader, ConfidenceBadge, StatusBadge } from "./ui";

function Money({ label, cents, currency }: { label: string; cents: number | null; currency: string | null }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="tabular font-mono text-base font-medium whitespace-nowrap" title={cents === null ? "Cannot be established reliably" : undefined}>
        {formatCents(cents, currency)}
      </dd>
    </div>
  );
}

export function InvestigationPanel({
  data, knownIds, onSelect,
}: { data: InvestigationResponse; knownIds: Set<string>; onSelect: (id: string) => void }) {
  const r = data.result;
  const [showJson, setShowJson] = useState(false);
  const retries = data.trace.filter((c) => c.outcome !== "ok").length;

  return (
    <div className="flex flex-col gap-4">
      <Card>
        <div className="flex flex-wrap items-center gap-2 px-4 pt-4">
          <StatusBadge status={r.status} />
          <ConfidenceBadge confidence={r.confidence} />
          <span className="text-xs text-muted">intent: {data.intent.toLowerCase().replace("_", " ")}</span>
        </div>
        <dl className="grid grid-cols-2 gap-4 px-4 py-4 sm:grid-cols-4">
          <Money label="Expected" cents={data.expected_cents} currency={data.currency} />
          <Money label="Captured" cents={r.captured_cents} currency={data.currency} />
          <Money label="Refunded" cents={r.refunded_cents} currency={data.currency} />
          <Money label="Net paid" cents={r.net_paid_cents} currency={data.currency} />
        </dl>
        <div className="border-t border-line px-4 py-4">
          <h3 className="mb-2 text-xs font-semibold tracking-wide uppercase text-muted">Explanation</h3>
          <p className="text-sm leading-7">
            <CitedText text={r.explanation} known={knownIds} onSelect={onSelect} />
          </p>
          <p className="mt-2 text-xs text-muted">Wording: {data.explanation_source}. Figures come from the deterministic engine.</p>
        </div>
        <div className="border-t border-line px-4 py-3">
          <h3 className="mb-2 text-xs font-semibold tracking-wide uppercase text-muted">Evidence</h3>
          <div className="flex flex-wrap gap-1">
            {r.evidence_event_ids.length === 0 ? (
              <span className="text-sm text-muted">None</span>
            ) : (
              r.evidence_event_ids.map((id) => <EventIdChip key={id} id={id} onSelect={onSelect} />)
            )}
          </div>
        </div>
      </Card>

      <Card>
        <CardHeader
          title={`Anomalies (${r.anomalies.length})`}
          aside={r.anomalies.some((a) => a.severity === "ERROR") ? <Badge tone="bad">decision blocked</Badge> : null}
        />
        <AnomalyList anomalies={r.anomalies} onSelect={onSelect} />
      </Card>

      <Card>
        <CardHeader
          title="Tool calls"
          aside={retries > 0 ? <Badge tone="warn">{retries} failed attempt{retries > 1 ? "s" : ""}</Badge> : <Badge tone="ok">all ok</Badge>}
        />
        <ol className="divide-y divide-line">
          {data.trace.map((c, i) => (
            <li key={i} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2 text-sm">
              <code className="font-mono">{c.tool}</code>
              <span className="text-xs text-muted">attempt {c.attempt}</span>
              <Badge tone={c.outcome === "ok" ? "ok" : c.outcome === "timeout" ? "warn" : "bad"}>{c.outcome.replace("_", " ")}</Badge>
              <span className="tabular text-xs text-muted">{c.elapsed_ms} ms</span>
              {c.detail && <span className="w-full text-xs text-muted">{c.detail}</span>}
            </li>
          ))}
        </ol>
      </Card>

      <Card>
        <button
          type="button"
          onClick={() => setShowJson((v) => !v)}
          aria-expanded={showJson}
          className="flex w-full items-center justify-between px-4 py-3 text-sm font-semibold"
        >
          Raw result JSON
          <span className="text-muted">{showJson ? "−" : "+"}</span>
        </button>
        {showJson && (
          <pre className="overflow-x-auto border-t border-line px-4 py-3 font-mono text-xs leading-5">
            {JSON.stringify(r, null, 2)}
          </pre>
        )}
      </Card>
    </div>
  );
}
