import type { Point } from "./api";

export type Row = { date: string } & Record<string, number | string | [number, number] | undefined>;

/** Join several date/value series into one row per date, e.g. {date, DGS2, DGS10}. */
export function mergeByDate(series: Record<string, Point[] | undefined>): Row[] {
  const rows = new Map<string, Row>();
  for (const [key, points] of Object.entries(series)) {
    for (const p of points ?? []) {
      const row = rows.get(p.date) ?? { date: p.date };
      row[key] = p.value;
      rows.set(p.date, row);
    }
  }
  return [...rows.values()].sort((a, b) => a.date.localeCompare(b.date));
}
