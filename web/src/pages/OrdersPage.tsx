import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, type OrderRow, type Status } from "../api";
import { formatCents } from "../format";
import { Badge, Card, ConfidenceBadge, ErrorBox, Spinner, StatusBadge, statusLabel } from "../components/ui";

const STATUSES: Status[] = ["PAID", "UNPAID", "PARTIALLY_PAID", "PARTIALLY_REFUNDED", "REFUNDED", "DISPUTED", "UNKNOWN"];
type SortKey = "order" | "status" | "issues";

export function OrdersPage() {
  const { ds = "default" } = useParams();
  const [rows, setRows] = useState<OrderRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState<Status | "ALL">("ALL");
  const [tenant, setTenant] = useState("ALL");
  const [sort, setSort] = useState<SortKey>("issues");

  useEffect(() => {
    setRows(null);
    setError(null);
    api.orders(ds).then(setRows).catch((e: Error) => setError(e.message));
  }, [ds]);

  const tenants = useMemo(() => [...new Set((rows ?? []).map((r) => r.tenant_id))].sort(), [rows]);
  const counts = useMemo(() => {
    const c: Partial<Record<Status, number>> = {};
    for (const r of rows ?? []) c[r.status] = (c[r.status] ?? 0) + 1;
    return c;
  }, [rows]);

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    const out = (rows ?? []).filter(
      (r) =>
        (status === "ALL" || r.status === status) &&
        (tenant === "ALL" || r.tenant_id === tenant) &&
        (!q || `${r.tenant_id} ${r.order_id} ${r.codes.join(" ")}`.toLowerCase().includes(q)),
    );
    const byOrder = (a: OrderRow, b: OrderRow) => a.tenant_id.localeCompare(b.tenant_id) || a.order_id.localeCompare(b.order_id);
    if (sort === "order") out.sort(byOrder);
    if (sort === "status") out.sort((a, b) => STATUSES.indexOf(a.status) - STATUSES.indexOf(b.status) || byOrder(a, b));
    if (sort === "issues") out.sort((a, b) => b.errors - a.errors || b.warnings - a.warnings || byOrder(a, b));
    return out;
  }, [rows, query, status, tenant, sort]);

  if (error) return <ErrorBox message={`Could not load orders: ${error}`} />;
  if (!rows) return <Spinner label="Reconciling orders" />;

  return (
    <div className="flex flex-col gap-5">
      <div>
        <h1 className="text-xl font-semibold">Orders</h1>
        <p className="mt-1 text-sm text-muted">
          Every status below is computed from validated payment records. Select an order to investigate it.
        </p>
      </div>

      <div className="flex flex-wrap gap-2" role="group" aria-label="Filter by status">
        <button
          type="button"
          onClick={() => setStatus("ALL")}
          aria-pressed={status === "ALL"}
          className={`rounded-lg border px-3 py-1.5 text-sm ${status === "ALL" ? "border-accent bg-accent-soft" : "border-line bg-surface"}`}
        >
          All <span className="tabular text-muted">{rows.length}</span>
        </button>
        {STATUSES.filter((s) => counts[s]).map((s) => (
          <button
            key={s}
            type="button"
            onClick={() => setStatus(s)}
            aria-pressed={status === s}
            className={`rounded-lg border px-3 py-1.5 text-sm ${status === s ? "border-accent bg-accent-soft" : "border-line bg-surface"}`}
          >
            {statusLabel(s)} <span className="tabular text-muted">{counts[s]}</span>
          </button>
        ))}
      </div>

      <div className="flex flex-wrap gap-2">
        <input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search order, tenant or anomaly code"
          aria-label="Search orders"
          className="min-w-0 flex-1 rounded-lg border border-line bg-surface px-3 py-2 text-sm"
        />
        <select value={tenant} onChange={(e) => setTenant(e.target.value)} aria-label="Tenant"
          className="rounded-lg border border-line bg-surface px-3 py-2 text-sm">
          <option value="ALL">All tenants</option>
          {tenants.map((t) => <option key={t}>{t}</option>)}
        </select>
        <select value={sort} onChange={(e) => setSort(e.target.value as SortKey)} aria-label="Sort"
          className="rounded-lg border border-line bg-surface px-3 py-2 text-sm">
          <option value="issues">Most issues first</option>
          <option value="order">Order id</option>
          <option value="status">Status</option>
        </select>
      </div>

      <Card className="overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="border-b border-line bg-surface-2 text-left text-xs text-muted">
              <tr>
                <th className="px-4 py-2 font-medium">Order</th>
                <th className="px-4 py-2 font-medium">Status</th>
                <th className="px-4 py-2 text-right font-medium">Expected</th>
                <th className="px-4 py-2 text-right font-medium">Net paid</th>
                <th className="px-4 py-2 font-medium">Issues</th>
                <th className="hidden px-4 py-2 font-medium md:table-cell">Confidence</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {visible.map((r) => (
                <tr key={`${r.tenant_id}/${r.order_id}`} className="hover:bg-surface-2">
                  <td className="px-4 py-2.5">
                    <Link
                      to={`/d/${ds}/orders/${encodeURIComponent(r.tenant_id)}/${encodeURIComponent(r.order_id)}`}
                      className="font-mono font-medium hover:text-accent hover:underline"
                    >
                      {r.order_id}
                    </Link>
                    <span className="ml-2 text-xs text-muted">{r.tenant_id}</span>
                  </td>
                  <td className="px-4 py-2.5"><StatusBadge status={r.status} /></td>
                  <td className="tabular px-4 py-2.5 text-right font-mono">{formatCents(r.expected_cents, r.currency)}</td>
                  <td className="tabular px-4 py-2.5 text-right font-mono">{formatCents(r.net_paid_cents, r.currency)}</td>
                  <td className="px-4 py-2.5">
                    <div className="flex flex-wrap gap-1">
                      {r.errors > 0 && <Badge tone="bad">{r.errors} error{r.errors > 1 ? "s" : ""}</Badge>}
                      {r.warnings > 0 && <Badge tone="warn">{r.warnings} warning{r.warnings > 1 ? "s" : ""}</Badge>}
                      {r.errors + r.warnings === 0 && <span className="text-xs text-muted">—</span>}
                    </div>
                  </td>
                  <td className="hidden px-4 py-2.5 md:table-cell"><ConfidenceBadge confidence={r.confidence} /></td>
                </tr>
              ))}
              {visible.length === 0 && (
                <tr><td colSpan={6} className="px-4 py-6 text-center text-muted">No orders match these filters.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
