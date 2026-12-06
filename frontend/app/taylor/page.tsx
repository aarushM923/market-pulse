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
import { getTaylor, getTaylorEstimate, type TaylorEstimate, type TaylorSample } from "@/lib/api";
import { fmt, tickDate } from "@/lib/format";
import { useApi } from "@/lib/useApi";

const ESTIMATED_COLOR = "#059669";
const SAMPLE_LABELS: [string, string][] = [
  ["full", "All months"],
  ["ex_zlb", "Without near-zero months (primary)"],
  ["greenspan", "Greenspan, to Jan 2006"],
  ["bernanke", "Bernanke, Feb 2006 to Jan 2014"],
  ["yellen", "Yellen, Feb 2014 to Jan 2018"],
  ["powell", "Powell, from Feb 2018"],
];
const CHAIRS = new Set(["greenspan", "bernanke", "yellen", "powell"]);

// A value with its standard error in brackets, e.g. "1.52 (0.21)".
function withSe(est: { estimate: number; se: number } | undefined, digits = 2) {
  return est ? `${fmt(est.estimate, digits)} (${fmt(est.se, digits)})` : "n/a";
}

function SampleTable({ samples }: { samples: Record<string, TaylorSample> }) {
  return (
    <div className="overflow-x-auto">
      <table className="data">
        <thead>
          <tr>
            <th>Sample</th>
            <th className="num">Months</th>
            <th className="num">rho (smoothing)</th>
            <th className="num">beta (inflation)</th>
            <th className="num">gamma (output gap)</th>
            <th className="num">alpha</th>
            <th>Note</th>
          </tr>
        </thead>
        <tbody>
          {SAMPLE_LABELS.map(([key, label]) => {
            const s = samples[key];
            if (!s) return null;
            const lr = s.long_run;
            const note = [
              CHAIRS.has(key) && s.too_few_months ? "too few months to trust" : "",
              s.undefined ? "rho >= 1: no long-run rule" : "",
            ]
              .filter(Boolean)
              .join("; ");
            return (
              <tr key={key} className={CHAIRS.has(key) && s.too_few_months ? "text-[var(--muted)]" : ""}>
                <td className="whitespace-nowrap">{label}</td>
                <td className="num">{s.n}</td>
                <td className="num">{withSe(s.reduced?.rho, 3)}</td>
                <td className="num">{s.reduced ? (lr ? withSe(lr.beta) : "undefined") : "n/a"}</td>
                <td className="num">{s.reduced ? (lr ? withSe(lr.gamma) : "undefined") : "n/a"}</td>
                <td className="num">{s.reduced ? (lr ? withSe(lr.alpha) : "undefined") : "n/a"}</td>
                <td className="text-xs">{note}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

// Rolling 10-year estimates of the response to inflation and to the output gap, with
// bands of plus or minus two standard errors.
// Every month from the first window to the last, so skipped windows (mostly the near-zero
// years) show as a gap instead of being squeezed out of the x-axis.
function everyMonth(first: string, last: string): string[] {
  const out: string[] = [];
  let [y, m] = first.split("-").map(Number);
  const [ly, lm] = last.split("-").map(Number);
  while (y < ly || (y === ly && m <= lm)) {
    out.push(`${y}-${String(m).padStart(2, "0")}-01`);
    m += 1;
    if (m > 12) [y, m] = [y + 1, 1];
  }
  return out;
}

function RollingChart({ est }: { est: TaylorEstimate }) {
  const byMonth = new Map(est.rolling.map((r) => [r.window_end, r]));
  const months = est.rolling.length ? everyMonth(est.rolling[0].window_end, est.rolling[est.rolling.length - 1].window_end) : [];
  const rows = months.map((month) => byMonth.get(month) ?? { window_end: month, beta: null, beta_se: null, gamma: null, gamma_se: null }).map((r) => ({
    ...r,
    betaBand:
      r.beta !== null && r.beta_se !== null ? ([r.beta - 2 * r.beta_se, r.beta + 2 * r.beta_se] as [number, number]) : undefined,
    gammaBand:
      r.gamma !== null && r.gamma_se !== null ? ([r.gamma - 2 * r.gamma_se, r.gamma + 2 * r.gamma_se] as [number, number]) : undefined,
  }));
  if (rows.length === 0)
    return <p className="text-sm text-[var(--muted)]">No 10-year window has enough months away from zero rates yet.</p>;
  return (
    <ResponsiveContainer width="100%" height={320}>
      <ComposedChart data={rows}>
        <CartesianGrid stroke="var(--grid)" />
        <XAxis dataKey="window_end" tickFormatter={tickDate} minTickGap={40} fontSize={12} />
        <YAxis fontSize={12} />
        <Tooltip formatter={(v: number | number[]) => (Array.isArray(v) ? v.map((x) => fmt(x)).join(" to ") : fmt(v))} />
        <Legend />
        <ReferenceLine y={1.5} stroke="#dc2626" strokeDasharray="4 4" label={{ value: "1993 beta 1.5", fontSize: 11, position: "insideTopRight" }} />
        <ReferenceLine y={0.5} stroke="#2563eb" strokeDasharray="4 4" label={{ value: "1993 gamma 0.5", fontSize: 11, position: "insideBottomLeft" }} />
        <Area dataKey="betaBand" name="beta +/- 2 SE" stroke="none" fill="#dc2626" fillOpacity={0.12} isAnimationActive={false} />
        <Area dataKey="gammaBand" name="gamma +/- 2 SE" stroke="none" fill="#2563eb" fillOpacity={0.12} isAnimationActive={false} />
        <Line dataKey="beta" name="beta (inflation)" stroke="#dc2626" dot={false} isAnimationActive={false} />
        <Line dataKey="gamma" name="gamma (output gap)" stroke="#2563eb" dot={false} isAnimationActive={false} />
      </ComposedChart>
    </ResponsiveContainer>
  );
}

export default function TaylorPage() {
  const { data, error, loading } = useApi(
    async () => ({
      rows: await getTaylor(),
      // Optional: the page still works before `marketpulse taylor-estimate` has run.
      estimate: await getTaylorEstimate().catch(() => null),
    }),
    [],
  );
  const implied = new Map((data?.estimate?.implied ?? []).map((r) => [r.month, r.implied]));
  const rows = (data?.rows ?? []).map((r) => ({
    ...r,
    estimated: implied.get(r.month) ?? undefined,
    // Shade the gap between the two lines: an Area whose value is a [low, high] pair.
    gapBand:
      r.actual_rate === null
        ? undefined
        : ([Math.min(r.actual_rate, r.taylor_rate), Math.max(r.actual_rate, r.taylor_rate)] as [number, number]),
  }));
  const last = data?.rows[data.rows.length - 1];
  const carried = data?.rows.filter((r) => r.u_star_carried).map((r) => r.month) ?? [];
  const est = data?.estimate;
  const primary = est?.samples.ex_zlb;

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
            subtitle={`Shaded area is the gap. Below the rule = policy looser than the rule suggests.${est ? " Green: the rule estimated from the Fed's own behaviour." : ""}`}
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
                <Line dataKey="taylor_rate" name="Taylor rule (1993)" stroke="#dc2626" dot={false} isAnimationActive={false} />
                <Line dataKey="actual_rate" name="Actual (monthly avg of DFF)" stroke="#2563eb" dot={false} isAnimationActive={false} />
                {est && (
                  <Line dataKey="estimated" name="Estimated rule" stroke={ESTIMATED_COLOR} strokeDasharray="5 3" dot={false} isAnimationActive={false} />
                )}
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

          {est && (
            <>
              <Card
                title="How the Fed actually behaved"
                subtitle="Estimated rule with smoothing: i = rho i(last month) + (1 - rho)(alpha + beta pi + gamma x). Standard errors in brackets. Same numbers in reports/taylor_estimate.md."
              >
                <SampleTable samples={est.samples} />
                {primary?.long_run && (
                  <p className="mt-3 text-sm">
                    Without near-zero months, the Fed raised rates by{" "}
                    <span className="font-medium">{fmt(primary.long_run.beta.estimate)}</span> points for each
                    point of inflation (the 1993 rule says 1.5; above 1 means real rates rise with
                    inflation). Near-zero months are left out because rates could not go lower.
                  </p>
                )}
              </Card>

              <Card title="Rolling 10-year estimates" subtitle="Each point uses the 120 months ending there, without near-zero months; shown only when at least 60 remain">
                <RollingChart est={est} />
              </Card>
            </>
          )}
        </>
      )}
    </div>
  );
}
