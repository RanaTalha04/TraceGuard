export function formatCents(cents: number | null | undefined, currency?: string | null): string {
  if (cents === null || cents === undefined) return "—";
  const value = (cents / 100).toFixed(2).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return currency ? `${value} ${currency}` : value;
}

export function formatTime(iso?: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toISOString().replace("T", " ").slice(0, 16) + "Z";
}
