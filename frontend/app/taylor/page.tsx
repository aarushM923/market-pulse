"use client";

import {
  Area,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import Card, { Status } from "@/components/Card";
import { getTaylor } from "@/lib/api";
import { fmt, tickDate } from "@/lib/format";
import { useApi } from "@/lib/useApi";

export default function TaylorPage() {
  const { data, error, loading } = useApi(getTaylor, []);
  const rows = (data ?? []).map((r) => ({
    ...r,
    // Shade the gap between the two lines: an Area whose value is a [low, high] pair.
    gapBand:
      r.actual_rate === null
        ? undefined
        : ([Math.min(r.actual_rate, r.taylor_rate), Math.max(r.actual_rate, r.taylor_rate)] as [number, number]),
  }));
  const last = data?.[data.length - 1];
  const carried = data?.filter((r) => r.u_star_carried).map((r) => r.month) ?? [];

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold">Taylor rule</h1>
        <p className="text-sm text-[var(--muted)]">
          Where a standard formula says the fed funds rate should be, given inflation and jobs,
          compared with the actual rate. Monthly, not floored at zero.
        </p>
      </header>
      <Status loading={loading} error={error} />
      {last && (
        <>
          <Card
            title="Taylor rule vs actual fed funds rate"
            subtitle="Shaded area is the gap. Below the rule = policy looser than the rule suggests."
            latest={{ label: `rule ${fmt(last.taylor_rate)}%, actual ${fmt(last.actual_rate)}%`, date: last.month }}
          >
            <ResponsiveContainer width="100%" height={380}>
              <ComposedChart data={rows}>
                <CartesianGrid stroke="var(--grid)" />
                <XAxis dataKey="month" tickFormatter={tickDate} minTickGap={40} fontSize={12} />
                <YAxis fontSize={12} unit="%" />
                <Tooltip formatter={(v: number | number[]) => (Array.isArray(v) ? v.map((x) => fmt(x)).join(" to ") : fmt(v))} />
                <Legend />
                <ReferenceLine y={0} stroke="#9ca3af" />
                <Area dataKey="gapBand" name="Gap" stroke="none" fill="#f59e0b" fillOpacity={0.25} isAnimationActive={false} />
                <Line dataKey="taylor_rate" name="Taylor rule" stroke="#dc2626" dot={false} isAnimationActive={false} />
                <Line dataKey="actual_rate" name="Actual (monthly avg of DFF)" stroke="#2563eb" dot={false} isAnimationActive={false} />
              </ComposedChart>
            </ResponsiveContainer>
          </Card>

          <Card title="Formula">
            <p className="font-mono text-sm">i = r* + pi + 0.5 (pi - 2) + 0.5 x 2 (u* - u)</p>
            <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-[var(--muted)]">
              <li>r* = 2 (neutral real rate), inflation target = 2 (Taylor 1993)</li>
              <li>pi = core PCE inflation, year over year (latest {fmt(last.core_pce_yoy)}%)</li>
              <li>u = unemployment rate (latest {fmt(last.unemployment, 1)}%), u* = CBO natural rate ({fmt(last.u_star, 2)}%)</li>
              <li>2 (u* - u) turns the unemployment gap into an output gap (Okun&apos;s law)</li>
            </ul>
            {carried.length > 0 && (
              <p className="mt-2 text-sm text-amber-600">
                u* carried forward from the last published quarter for: {carried.join(", ")}
              </p>
            )}
          </Card>
        </>
      )}
    </div>
  );
}
