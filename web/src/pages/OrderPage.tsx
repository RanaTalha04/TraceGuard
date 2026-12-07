import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { api, type InvestigationResponse, type TimelineEvent } from "../api";
import { InvestigationPanel } from "../components/InvestigationPanel";
import { Timeline } from "../components/Timeline";
import { Card, CardHeader, ErrorBox, Spinner } from "../components/ui";

const QUICK = [
  "Was this order actually paid?",
  "Why does checkout show a failure?",
  "What evidence supports the current status?",
  "Was anything refunded?",
];

const SIM_LABELS: Record<string, string> = {
  "payments-once": "Payments fails once",
  "payments-timeout-once": "Payments times out once",
  "payments-down": "Payments down",
  "notes-down": "Notes service hangs",
  "order-garbage-once": "Order returns garbage once",
};

export function OrderPage() {
  const { ds = "default", tenant = "", order = "" } = useParams();
  const [events, setEvents] = useState<TimelineEvent[] | null>(null);
  const [eventsError, setEventsError] = useState<string | null>(null);
  const [question, setQuestion] = useState(QUICK[0]);
  const [simulation, setSimulation] = useState("");
  const [sims, setSims] = useState<string[]>([]);
  const [result, setResult] = useState<InvestigationResponse | null>(null);
  const [running, setRunning] = useState(false);
  const [runError, setRunError] = useState<string | null>(null);
  const [highlight, setHighlight] = useState<string | null>(null);

  const run = useCallback(
    async (q: string, sim: string) => {
      setRunning(true);
      setRunError(null);
      try {
        setResult(await api.investigate({ dataset: ds, tenant_id: tenant, order_id: order, question: q, simulate_failure: sim || null }));
      } catch (e) {
        setRunError((e as Error).message);
      } finally {
        setRunning(false);
      }
    },
    [ds, tenant, order],
  );

  useEffect(() => {
    setEvents(null);
    setResult(null);
    api.events(ds, tenant, order).then((r) => setEvents(r.events)).catch((e: Error) => setEventsError(e.message));
    api.simulations().then(setSims).catch(() => setSims([]));
    run(QUICK[0], "");
  }, [ds, tenant, order, run]);

  const knownIds = useMemo(() => new Set((events ?? []).map((e) => e.event_id).filter(Boolean) as string[]), [events]);
  const evidence = useMemo(() => new Set(result?.result.evidence_event_ids ?? []), [result]);

  const select = (id: string) => {
    setHighlight(null);
    requestAnimationFrame(() => {
      setHighlight(id);
      document.getElementById(`ev-${id}`)?.scrollIntoView({ behavior: "smooth", block: "center" });
    });
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (question.trim()) run(question, simulation);
  };

  return (
    <div className="flex flex-col gap-5">
      <div>
        <Link to={`/d/${ds}`} className="text-sm text-muted hover:text-accent">← All orders</Link>
        <h1 className="mt-1 text-xl font-semibold">
          <span className="font-mono">{order}</span>
          <span className="ml-2 text-base font-normal text-muted">tenant {tenant}</span>
        </h1>
      </div>

      <Card>
        <form onSubmit={submit} className="flex flex-col gap-3 p-4">
          <label htmlFor="q" className="text-sm font-medium">Ask about this order</label>
          <div className="flex flex-col gap-2 sm:flex-row">
            <input
              id="q"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              maxLength={1000}
              className="min-w-0 flex-1 rounded-lg border border-line bg-bg px-3 py-2 text-sm"
            />
            <button
              type="submit"
              disabled={running}
              className="rounded-lg bg-accent px-4 py-2 text-sm font-semibold text-white disabled:opacity-60 dark:text-black"
            >
              {running ? "Investigating…" : "Investigate"}
            </button>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {QUICK.map((q) => (
              <button
                key={q}
                type="button"
                onClick={() => { setQuestion(q); run(q, simulation); }}
                className="rounded-full border border-line px-3 py-1 text-xs text-muted hover:border-accent hover:text-accent"
              >
                {q}
              </button>
            ))}
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
            <label htmlFor="sim">Fault injection:</label>
            <select
              id="sim"
              value={simulation}
              onChange={(e) => setSimulation(e.target.value)}
              className="rounded-md border border-line bg-bg px-2 py-1"
            >
              <option value="">None</option>
              {sims.map((s) => <option key={s} value={s}>{SIM_LABELS[s] ?? s}</option>)}
            </select>
            <span>Applies to the next investigation.</span>
          </div>
        </form>
      </Card>

      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <div className="min-w-0">
          {runError && <ErrorBox message={`Investigation failed: ${runError}`} />}
          {!result && !runError && <Spinner label="Investigating" />}
          {result && <InvestigationPanel data={result} knownIds={knownIds} onSelect={select} />}
        </div>
        <Card className="min-w-0 self-start">
          <CardHeader title="Event timeline" aside={<span className="text-xs text-muted">raw records, as received</span>} />
          {eventsError && <div className="p-4"><ErrorBox message={eventsError} /></div>}
          {!events && !eventsError && <div className="p-4"><Spinner /></div>}
          {events && <Timeline events={events} highlight={highlight} evidence={evidence} />}
        </Card>
      </div>
    </div>
  );
}
