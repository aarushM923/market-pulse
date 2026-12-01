// Display helpers shared by every page.

export const fmt = (v: number | null | undefined, digits = 2) =>
  v === null || v === undefined || Number.isNaN(v) ? "n/a" : v.toFixed(digits);

export const fmtP = (p: number | null | undefined) =>
  p === null || p === undefined ? "n/a" : p < 0.001 ? "<0.001" : p.toFixed(3);

export const pct = (v: number | null | undefined, digits = 0) =>
  v === null || v === undefined ? "n/a" : `${(v * 100).toFixed(digits)}%`;

/** Date string `years` years before today, or undefined for "Max". */
export function startFor(range: "1Y" | "5Y" | "Max"): string | undefined {
  if (range === "Max") return undefined;
  const d = new Date();
  d.setFullYear(d.getFullYear() - (range === "1Y" ? 1 : 5));
  return d.toISOString().slice(0, 10);
}

/** Shorter tick labels: "2024-06-12" -> "Jun 2024". */
export function tickDate(iso: string): string {
  const [y, m] = iso.split("-");
  const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  return `${months[Number(m) - 1]} ${y}`;
}

export const DECISION_COLORS: Record<string, string> = {
  hike: "#dc2626",
  cut: "#2563eb",
  hold: "#6b7280",
  other: "#d97706",
};
