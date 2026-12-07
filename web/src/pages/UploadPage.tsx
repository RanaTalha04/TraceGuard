import { useRef, useState, type DragEvent } from "react";
import { Link } from "react-router-dom";
import { api, type DatasetSummary, type InvalidLine } from "../api";
import { Badge, Card, CardHeader, ErrorBox } from "../components/ui";

export function UploadPage({ onUploaded }: { onUploaded: () => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<(DatasetSummary & { invalid: InvalidLine[] }) | null>(null);

  const send = async (file: File | undefined) => {
    if (!file) return;
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      setResult(await api.upload(file));
      onUploaded();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setDragging(false);
    send(e.dataTransfer.files[0]);
  };

  return (
    <div className="flex max-w-3xl flex-col gap-5">
      <div>
        <h1 className="text-xl font-semibold">Upload events</h1>
        <p className="mt-1 text-sm text-muted">
          A JSON Lines file, one event per line, up to 5 MB. Malformed lines are reported, never fatal.
        </p>
      </div>

      <div
        onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        className={`flex flex-col items-center gap-3 rounded-xl border-2 border-dashed px-6 py-12 text-center transition-colors ${
          dragging ? "border-accent bg-accent-soft" : "border-line bg-surface"
        }`}
      >
        <svg width="36" height="36" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" className="text-muted" aria-hidden>
          <path d="M12 16V4m0 0-4 4m4-4 4 4M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
        <p className="text-sm">{busy ? "Uploading and validating…" : "Drop a .jsonl file here"}</p>
        <button
          type="button"
          onClick={() => input.current?.click()}
          disabled={busy}
          className="rounded-lg border border-line bg-surface-2 px-4 py-2 text-sm font-medium hover:border-accent"
        >
          Choose file
        </button>
        <input ref={input} type="file" accept=".jsonl,.json,.txt,application/json" hidden onChange={(e) => send(e.target.files?.[0])} />
      </div>

      {error && <ErrorBox message={`Upload rejected: ${error}`} />}

      {result && (
        <Card>
          <CardHeader
            title={result.name}
            aside={
              <Link to={`/d/${result.id}`} className="rounded-lg bg-accent px-3 py-1.5 text-sm font-semibold text-white dark:text-black">
                Open orders →
              </Link>
            }
          />
          <div className="flex flex-wrap gap-2 px-4 py-3">
            <Badge tone="ok">{result.events} valid events</Badge>
            <Badge tone={result.invalid_lines ? "bad" : "ok"}>{result.invalid_lines} invalid lines</Badge>
            <Badge tone="info">{result.orders} orders</Badge>
          </div>
          {result.invalid.length > 0 && (
            <ul className="divide-y divide-line border-t border-line">
              {result.invalid.map((r) => (
                <li key={r.line_no} className="px-4 py-2 text-sm">
                  <span className="font-mono text-xs text-muted">line {r.line_no}</span>
                  {r.event_id && <span className="ml-2 font-mono text-xs">{r.event_id}</span>}
                  <p>{r.reason}</p>
                </li>
              ))}
            </ul>
          )}
        </Card>
      )}
    </div>
  );
}
