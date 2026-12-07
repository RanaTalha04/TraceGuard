import type { Anomaly } from "../api";
import { EventIdChip } from "./EventId";
import { Badge } from "./ui";

export function AnomalyList({ anomalies, onSelect }: { anomalies: Anomaly[]; onSelect: (id: string) => void }) {
  if (anomalies.length === 0) {
    return <p className="px-4 py-3 text-sm text-muted">No anomalies. Records are consistent.</p>;
  }
  return (
    <ul className="divide-y divide-line">
      {anomalies.map((a, i) => (
        <li key={i} className="flex flex-col gap-1.5 px-4 py-3">
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={a.severity === "ERROR" ? "bad" : "warn"}>{a.severity === "ERROR" ? "integrity error" : "warning"}</Badge>
            <code className="font-mono text-xs text-muted">{a.code}</code>
          </div>
          <p className="text-sm">{a.message}</p>
          {a.event_ids.length > 0 && (
            <div className="flex flex-wrap gap-1">
              {a.event_ids.map((id) => <EventIdChip key={id} id={id} onSelect={onSelect} />)}
            </div>
          )}
        </li>
      ))}
    </ul>
  );
}
