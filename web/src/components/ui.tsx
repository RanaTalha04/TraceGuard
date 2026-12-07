import type { ReactNode } from "react";
import type { Confidence, Status } from "../api";

export type Tone = "ok" | "warn" | "bad" | "info" | "violet" | "neutral";

export function Badge({ tone, children, title }: { tone: Tone; children: ReactNode; title?: string }) {
  return (
    <span
      title={title}
      className="inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-xs font-medium whitespace-nowrap"
      style={{ color: `var(--${tone})`, background: `var(--${tone}-bg)` }}
    >
      {children}
    </span>
  );
}

const STATUS_TONE: Record<Status, Tone> = {
  PAID: "ok",
  UNPAID: "bad",
  PARTIALLY_PAID: "warn",
  PARTIALLY_REFUNDED: "info",
  REFUNDED: "info",
  DISPUTED: "violet",
  UNKNOWN: "neutral",
};

export function statusLabel(s: Status) {
  return s.replace("_", " ").toLowerCase().replace(/^\w/, (c) => c.toUpperCase());
}

export function StatusBadge({ status }: { status: Status }) {
  return (
    <Badge tone={STATUS_TONE[status]} title={status}>
      <span className="size-1.5 rounded-full" style={{ background: "currentColor" }} aria-hidden />
      {statusLabel(status)}
    </Badge>
  );
}

export function statusTone(s: Status): Tone {
  return STATUS_TONE[s];
}

const CONF_TONE: Record<Confidence, Tone> = { HIGH: "ok", MEDIUM: "warn", LOW: "bad" };

export function ConfidenceBadge({ confidence }: { confidence: Confidence }) {
  return <Badge tone={CONF_TONE[confidence]}>{confidence.toLowerCase()} confidence</Badge>;
}

export function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <section className={`rounded-xl border border-line bg-surface ${className}`}>{children}</section>;
}

export function CardHeader({ title, aside }: { title: ReactNode; aside?: ReactNode }) {
  return (
    <header className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-4 py-3">
      <h2 className="text-sm font-semibold">{title}</h2>
      {aside}
    </header>
  );
}

export function ErrorBox({ message }: { message: string }) {
  return (
    <div role="alert" className="rounded-lg px-4 py-3 text-sm" style={{ color: "var(--bad)", background: "var(--bad-bg)" }}>
      {message}
    </div>
  );
}

export function Spinner({ label = "Loading" }: { label?: string }) {
  return (
    <div className="flex items-center gap-2 text-sm text-muted" role="status">
      <span className="size-3 animate-spin rounded-full border-2 border-line border-t-accent" />
      {label}…
    </div>
  );
}
