"use client";

import {
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Scatter,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import Card, { Status } from "@/components/Card";
import { getBacktest, type Backtest, type Metrics } from "@/lib/api";
import { fmt, fmtP, pct } from "@/lib/format";
import { useApi } from "@/lib/useApi";

function MetricsTable({ rows }: { rows: [string, Metrics][] }) {
  return (
    <div className="overflow-x-auto">
      <table className="data">
        <thead>
          <tr>
            <th>Sample</th>
            <th className="num">n</th>
            <th className="num">Pearson r</th>
            <th className="num">p</th>
            <th className="num">Spearman rho</th>
            <th className="num">p</th>
            <th className="num">Hit rate</th>
            <th className="num">Binomial p</th>
            <th className="num">Slope (bps per unit)</th>
            <th className="num">95% CI</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([label, m]) => (
            <tr key={label}>
              <td className="whitespace-nowrap">{label}</td>
              <td className="num">{m.n}</td>
              <td className="num">{fmt(m.pearson_r, 3)}</td>
              <td className="num">{fmtP(m.pearson_p)}</td>
              <td className="num">{fmt(m.spearman_rho, 3)}</td>
              <td className="num">{fmtP(m.spearman_p)}</td>
              <td className="num">
                {pct(m.hit_rate, 1)} ({m.hits}/{m.hit_n})
              </td>
              <td className="num">{fmtP(m.hit_rate_p)}</td>
              <td className="num">{fmt(m.slope_bps_per_unit)}</td>
              <td className="num whitespace-nowrap">
                [{fmt(m.slope_ci_low)}, {fmt(m.slope_ci_high)}]
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// Pre-registered robustness tests (SPEC 8.2.1): Newey-West, permutation, Holm, out of sample.
function Robustness({ m }: { m: Backtest["metrics"] }) {
  const samples: [string, Metrics][] = [
    ["All meetings, next day", m.next_day],
    ["All meetings, same day", m.same_day],
    ...Object.entries(m.subperiods).flatMap(([name, s]) => [
      [`${name}, next day`, s.next_day] as [string, Metrics],
      [`${name}, same day`, s.same_day] as [string, Metrics],
    ]),
  ];
  const holm = new Map((m.holm ?? []).map((h) => [`${h.sample}|${h.window}`, h]));
  const keyFor = (label: string) => {
    const [sample, window] = label.split(", ");
    return `${sample === "All meetings" ? "all" : sample}|${window === "next day" ? "next_day" : "same_day"}`;
  };
  const o = m.out_of_sample;
  return (
    <>
      <Card
        title="Robustness tests"
        subtitle={`Pre-registered on 2026-12-05. Newey-West lag ${m.next_day.nw_lag} for the full sample; 10,000 shuffles (seed 42) for the permutation test; Holm over these 8 Pearson tests.`}
      >
        <div className="overflow-x-auto">
          <table className="data">
            <thead>
              <tr>
                <th>Sample</th>
                <th className="num">n</th>
                <th className="num">Newey-West SE</th>
                <th className="num">Newey-West p</th>
                <th className="num">Permutation p</th>
                <th className="num">Pearson p</th>
                <th className="num">Holm-adjusted p</th>
                <th>Significant after Holm</th>
              </tr>
            </thead>
            <tbody>
              {samples.map(([label, s]) => {
                const h = holm.get(keyFor(label));
                return (
                  <tr key={label}>
                    <td className="whitespace-nowrap">{label}</td>
                    <td className="num">{s.n}</td>
                    <td className="num">{fmt(s.nw_se)}</td>
                    <td className="num">{fmtP(s.nw_p)}</td>
                    <td className="num">{fmtP(s.permutation_p)}</td>
                    <td className="num">{fmtP(s.pearson_p)}</td>
                    <td className="num">{fmtP(h?.holm_p)}</td>
                    <td>{h ? (h.significant ? "yes" : "no") : "n/a"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Card>

      <Card
        title="Out of sample"
        subtitle={o ? `Fit on meetings up to ${o.train_end}, test on the rest with the same intercept and slope` : undefined}
      >
        {!o || o.r2_oos === null ? (
          <p className="text-sm text-[var(--muted)]">Not enough meetings on both sides of the split.</p>
        ) : (
          <ul className="space-y-1 text-sm">
            <li>
              Training: {o.n_train} meetings, slope {fmt(o.slope)} bps per unit of tone shift. Test: {o.n_test} meetings.
            </li>
            <li>
              Out-of-sample R squared: <span className="font-medium">{fmt(o.r2_oos, 4)}</span>{" "}
              ({o.r2_oos > 0 ? "beat" : "did not beat"} guessing the training-period average move)
            </li>
            <li>
              Hit rate: {pct(o.hit_rate, 1)} ({o.hits}/{o.hit_n}), binomial p {fmtP(o.hit_rate_p)}
            </li>
          </ul>
        )}
      </Card>
    </>
  );
}

export default function BacktestPage() {
  const { data, error, loading } = useApi(getBacktest, []);

  if (!data) {
    return (
      <div className="space-y-4">
        <h1 className="text-2xl font-semibold">Backtest</h1>
        <Status loading={loading} error={error} />
      </div>
    );
  }
  const m = data.metrics;
  const nd = m.next_day;
  const points = data.rows
    .filter((r) => r.next_day_bps !== null)
    .map((r) => ({ x: r.tone_shift, y: r.next_day_bps as number, date: r.meeting_date }));
  // Fitted line through the means with the OLS slope: y = mean_y + slope * (x - mean_x).
  const meanX = points.reduce((s, p) => s + p.x, 0) / (points.length || 1);
  const meanY = points.reduce((s, p) => s + p.y, 0) / (points.length || 1);
  const xs = points.map((p) => p.x);
  const slope = nd.slope_bps_per_unit ?? 0;
  const fit = [Math.min(...xs), Math.max(...xs)].map((x) => ({ x, fit: meanY + slope * (x - meanX) }));

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold">Backtest: does Fed tone predict the 2-year yield?</h1>
        <p className="text-sm text-[var(--muted)]">
          Tone shift = this statement&apos;s score minus the previous one. Next-day move = 2-year
          close on the next trading day minus the close on the statement day, in basis points.
          The same numbers are in <code>reports/backtest.md</code>. Last run {new Date(data.run_at).toLocaleString()}.
        </p>
      </header>

      <Card title="Headline numbers" subtitle={`n = ${nd.n} meetings`}>
        <MetricsTable
          rows={[
            ["Next day (primary)", nd],
            ["Same day (comparison)", m.same_day],
          ]}
        />
      </Card>

      <Card title="Tone shift vs next-day move" subtitle="Each dot is one meeting; red line is the OLS fit">
        <ResponsiveContainer width="100%" height={380}>
          <ComposedChart>
            <CartesianGrid stroke="var(--grid)" />
            <XAxis type="number" dataKey="x" name="Tone shift" fontSize={12} domain={["auto", "auto"]} label={{ value: "Tone shift", position: "insideBottom", offset: -2, fontSize: 12 }} />
            <YAxis type="number" dataKey="y" name="Next-day move (bps)" fontSize={12} />
            <ReferenceLine x={0} stroke="#9ca3af" />
            <ReferenceLine y={0} stroke="#9ca3af" />
            <Tooltip cursor={{ strokeDasharray: "3 3" }} />
            <Scatter data={points} fill="#2563eb" fillOpacity={0.6} isAnimationActive={false} />
            <Line data={fit} dataKey="fit" stroke="#dc2626" dot={false} strokeWidth={2} isAnimationActive={false} />
          </ComposedChart>
        </ResponsiveContainer>
      </Card>

      <Card title="Subperiods">
        <MetricsTable
          rows={Object.entries(m.subperiods).flatMap(([name, s]) => [
            [`${name}, next day`, s.next_day] as [string, Metrics],
            [`${name}, same day`, s.same_day] as [string, Metrics],
          ])}
        />
      </Card>

      <Robustness m={m} />

      <Card title={`Every meeting used (${data.rows.length})`} subtitle={`${m.skipped.length} skipped for missing closes: ${m.skipped.map((s) => s.meeting_date).join(", ") || "none"}`}>
        <div className="max-h-[32rem] overflow-y-auto">
          <table className="data">
            <thead>
              <tr>
                <th>Date</th>
                <th className="num">Tone</th>
                <th className="num">Previous</th>
                <th className="num">Shift</th>
                <th className="num">Same-day bps</th>
                <th className="num">Next-day bps</th>
                <th>Next trading day</th>
              </tr>
            </thead>
            <tbody>
              {data.rows.map((r) => (
                <tr key={r.meeting_date}>
                  <td>{r.meeting_date}{!r.is_scheduled && " *"}</td>
                  <td className="num">{fmt(r.tone)}</td>
                  <td className="num">{fmt(r.prev_tone)}</td>
                  <td className="num">{fmt(r.tone_shift)}</td>
                  <td className="num">{fmt(r.same_day_bps, 1)}</td>
                  <td className="num">{fmt(r.next_day_bps, 1)}</td>
                  <td>{r.next_trading_day}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
