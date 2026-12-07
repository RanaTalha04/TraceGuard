import { useCallback, useEffect, useState } from "react";
import { BrowserRouter, Link, Navigate, Route, Routes, useLocation, useNavigate, useParams } from "react-router-dom";
import { api, type DatasetSummary } from "./api";
import { OrderPage } from "./pages/OrderPage";
import { OrdersPage } from "./pages/OrdersPage";
import { UploadPage } from "./pages/UploadPage";

function Logo() {
  return (
    <svg width="22" height="22" viewBox="0 0 32 32" aria-hidden>
      <path d="M16 2 4 7v8c0 7.5 5.1 13.4 12 15 6.9-1.6 12-7.5 12-15V7z" fill="var(--accent)" />
      <path d="m11 16 3.5 3.5L21 13" stroke="var(--surface)" strokeWidth="2.6" fill="none" strokeLinecap="round" />
    </svg>
  );
}

function DatasetPicker({ datasets }: { datasets: DatasetSummary[] }) {
  const navigate = useNavigate();
  const location = useLocation();
  const current = location.pathname.match(/^\/d\/([^/]+)/)?.[1] ?? "";
  if (datasets.length === 0) return null;
  return (
    <select
      aria-label="Dataset"
      value={current}
      onChange={(e) => navigate(`/d/${e.target.value}`)}
      className="max-w-48 truncate rounded-lg border border-line bg-surface px-2 py-1.5 text-sm"
    >
      {!current && <option value="">Select dataset</option>}
      {datasets.map((d) => (
        <option key={d.id} value={d.id}>{d.name}</option>
      ))}
    </select>
  );
}

function DatasetGuard({ children }: { children: React.ReactNode }) {
  const { ds } = useParams();
  return <div key={ds}>{children}</div>;
}

export default function App() {
  const [datasets, setDatasets] = useState<DatasetSummary[]>([]);
  const refresh = useCallback(() => {
    api.datasets().then(setDatasets).catch(() => setDatasets([]));
  }, []);
  useEffect(refresh, [refresh]);

  return (
    <BrowserRouter>
      <header className="sticky top-0 z-10 border-b border-line bg-bg/90 backdrop-blur">
        <div className="mx-auto flex max-w-7xl items-center gap-3 px-4 py-3">
          <Link to="/d/default" className="flex items-center gap-2 font-semibold">
            <Logo /> TraceGuard
          </Link>
          <span className="hidden text-xs text-muted sm:inline">payment incident investigation</span>
          <div className="ml-auto flex items-center gap-2">
            <DatasetPicker datasets={datasets} />
            <Link to="/upload" className="rounded-lg border border-line px-3 py-1.5 text-sm hover:border-accent hover:text-accent">
              Upload
            </Link>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-7xl px-4 py-6">
        <Routes>
          <Route path="/" element={<Navigate to="/d/default" replace />} />
          <Route path="/d/:ds" element={<DatasetGuard><OrdersPage /></DatasetGuard>} />
          <Route path="/d/:ds/orders/:tenant/:order" element={<OrderPage />} />
          <Route path="/upload" element={<UploadPage onUploaded={refresh} />} />
          <Route path="*" element={<p className="text-muted">Page not found. <Link className="underline" to="/">Go home</Link></p>} />
        </Routes>
      </main>
    </BrowserRouter>
  );
}
