"use client";

import { useState } from "react";
import {
  Area,
  Bar,
  BarChart,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Scatter,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import Card, { Status } from "@/components/Card";
import { getAlerts, getSeries, type SeriesData } from "@/lib/api";
import { fmt, startFor, tickDate } from "@/lib/format";
import { mergeByDate } from "@/lib/merge";
import { useApi } from "@/lib/useApi";

type Range = "1Y" | "5Y" | "Max";
const MAX_POINTS = 1500; // thin long daily histories so charts stay fast

const latest = (s: SeriesData | undefined, unit: string, digits = 2) =>
  s?.latest ? { label: `${fmt(s.latest.value, digits)}${unit}`, date: s.latest.date } : null;

export default function Dashboard() {
  const [range, setRange] = useState<Range>("5Y");
  const start = startFor(range);

  const { data, error, loading } = useApi(async () => {
    const opts = { start, maxPoints: MAX_POINTS };
    const [dgs2, dgs10, dff, upper, lower, cpi, pce, unrate, payems, spread, alerts] =
      await Promise.all([
        getSeries("DGS2", opts),
        getSeries("DGS10", opts),
        getSeries("DFF", opts),
        getSeries("DFEDTARU", opts),
        getSeries("DFEDTARL", opts),
        getSeries("CPIAUCSL", { start, transform: "yoy" }),
        getSeries("PCEPILFE", { start, transform: "yoy" }),
        getSeries("UNRATE", { start }),
        getSeries("PAYEMS", { start, transform: "diff" }),
        getSeries("T10Y2Y", { start, maxPoints: 3000 }),
        getAlerts({ start }),
      ]);
    return { dgs2, dgs10, dff, upper, lower, cpi, pce, unrate, payems, spread, alerts };
  }, [range]);

  const rates = data
    ? mergeByDate({
        DGS2: data.dgs2.points,
        DGS10: data.dgs10.points,
        DFF: data.dff.points,
        upper: data.upper.points,
        lower: data.lower.points,
      }).map((r) => ({
        ...r,
        // Recharts draws a shaded band when an Area's value is a [low, high] pair.
        band:
          typeof r.lower === "number" && typeof r.upper === "number"
            ? ([r.lower, r.upper] as [number, number])
            : undefined,
      }))
    : [];
  const inflation = data ? mergeByDate({ CPI: data.cpi.points, PCE: data.pce.points }) : [];
  // Spread in basis points, plus one extra row per alert so markers survive thinning.
  const spread = data
    ? mergeByDate({
        spread: data.spread.points.map((p) => ({ date: p.date, value: p.value * 100 })),
        alert: data.alerts.map((a) => ({ date: a.date, value: a.spread_bps })),
      })
    : [];

  const axis = { tickFormatter: tickDate, minTickGap: 40, fontSize: 12 };
  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Dashboard</h1>
          <p className="text-sm text-[var(--muted)]">
            Rates, inflation and jobs from FRED. Refresh with <code>make update</code>.
          </p>
        </div>
        <div className="flex overflow-hidden rounded border border-[var(--border)]">
          {(["1Y", "5Y", "Max"] as Range[]).map((r) => (
            <button
              key={r}
              onClick={() => setRange(r)}
              className={`px-3 py-1 text-sm ${
                r === range ? "bg-[var(--accent)] text-white" : "bg-[var(--panel)]"
              }`}
            >
              {r}
            </button>
          ))}
        </div>
      </header>
      <Status loading={loading && !data} error={error} />
      {data && (
        <>
          <Card
            title="Treasury yields and the fed funds rate"
            subtitle="2-year and 10-year yields, effective fed funds rate, shaded target range (%)"
            latest={latest(data.dgs2, "% (2y)")}
          >
            <ResponsiveContainer width="100%" height={320}>
              <ComposedChart data={rates}>
                <CartesianGrid stroke="var(--grid)" />
                <XAxis dataKey="date" {...axis} />
                <YAxis fontSize={12} unit="%" />
                <Tooltip />
                <Legend />
                <Area
                  dataKey="band"
                  name="Target range"
                  stroke="none"
                  fill="#94a3b8"
                  fillOpacity={0.3}
                  connectNulls
                  isAnimationActive={false}
                />
                <Line dataKey="DFF" name="Fed funds (effective)" stroke="#6b7280" dot={false} connectNulls isAnimationActive={false} />
                <Line dataKey="DGS2" name="2-year" stroke="#2563eb" dot={false} connectNulls isAnimationActive={false} />
                <Line dataKey="DGS10" name="10-year" stroke="#16a34a" dot={false} connectNulls isAnimationActive={false} />
              </ComposedChart>
            </ResponsiveContainer>
            <p className="mt-2 text-xs text-[var(--muted)]">
              10-year latest {latest(data.dgs10, "%")?.label ?? "n/a"}; fed funds latest{" "}
              {latest(data.dff, "%")?.label ?? "n/a"} on {data.dff.latest?.date ?? "n/a"}.
            </p>
          </Card>

          <div className="grid gap-6 md:grid-cols-2">
            <Card
              title="Inflation"
              subtitle="Year-over-year % change: CPI and core PCE"
              latest={latest(data.pce, "% core PCE")}
            >
              <ResponsiveContainer width="100%" height={260}>
                <LineChart data={inflation}>
                  <CartesianGrid stroke="var(--grid)" />
                  <XAxis dataKey="date" {...axis} />
                  <YAxis fontSize={12} unit="%" />
                  <Tooltip />
                  <Legend />
                  <ReferenceLine y={2} stroke="#9ca3af" strokeDasharray="4 4" label={{ value: "2% target", fontSize: 11 }} />
                  <Line dataKey="CPI" stroke="#d97706" dot={false} connectNulls isAnimationActive={false} />
                  <Line dataKey="PCE" name="Core PCE" stroke="#7c3aed" dot={false} connectNulls isAnimationActive={false} />
                </LineChart>
              </ResponsiveContainer>
              <p className="mt-2 text-xs text-[var(--muted)]">
                CPI latest {latest(data.cpi, "%")?.label ?? "n/a"} on {data.cpi.latest?.date ?? "n/a"}.
              </p>
            </Card>

            <Card title="Unemployment rate" subtitle="Percent of the labor force" latest={latest(data.unrate, "%", 1)}>
              <ResponsiveContainer width="100%" height={260}>
                <LineChart data={data.unrate.points}>
                  <CartesianGrid stroke="var(--grid)" />
                  <XAxis dataKey="date" {...axis} />
                  <YAxis fontSize={12} unit="%" domain={["auto", "auto"]} />
                  <Tooltip />
                  <Line dataKey="value" name="Unemployment" stroke="#0891b2" dot={false} isAnimationActive={false} />
                </LineChart>
              </ResponsiveContainer>
            </Card>
          </div>

          <div className="grid gap-6 md:grid-cols-2">
            <Card
              title="Monthly payroll change"
              subtitle="Nonfarm payrolls, change from previous month (thousands of jobs)"
              latest={latest(data.payems, "k", 0)}
            >
              <ResponsiveContainer width="100%" height={260}>
                <BarChart data={data.payems.points}>
                  <CartesianGrid stroke="var(--grid)" />
                  <XAxis dataKey="date" {...axis} />
                  <YAxis fontSize={12} />
                  <Tooltip />
                  <Bar dataKey="value" name="Change (k)" fill="#16a34a" isAnimationActive={false} />
                </BarChart>
              </ResponsiveContainer>
            </Card>

            <Card
              title="2s10s spread"
              subtitle="10-year minus 2-year (bps). Red dots are alert days."
              latest={
                data.spread.latest
                  ? { label: `${fmt(data.spread.latest.value * 100, 0)} bps`, date: data.spread.latest.date }
                  : null
              }
            >
              <ResponsiveContainer width="100%" height={260}>
                <ComposedChart data={spread}>
                  <CartesianGrid stroke="var(--grid)" />
                  <XAxis dataKey="date" {...axis} />
                  <YAxis fontSize={12} />
                  <Tooltip />
                  <ReferenceLine y={0} stroke="#9ca3af" />
                  <Line dataKey="spread" name="Spread (bps)" stroke="#2563eb" dot={false} connectNulls isAnimationActive={false} />
                  <Scatter dataKey="alert" name="Alert" fill="#dc2626" isAnimationActive={false} />
                </ComposedChart>
              </ResponsiveContainer>
              <p className="mt-2 text-xs text-[var(--muted)]">
                {data.alerts.length} alert days in this range. See the Alerts page for details.
              </p>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
