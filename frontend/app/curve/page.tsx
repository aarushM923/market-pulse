"use client";

// Yield-curve factors from PCA (SPEC 8.5): what each factor looks like across maturities,
// how much of the curve's daily movement it explains, its history, and the tone tests.
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import Card, { Status } from "@/components/Card";
import { getCurve } from "@/lib/api";
import { fmt, fmtP, pct, tickDate } from "@/lib/format";
import { useApi } from "@/lib/useApi";

const FACTOR_COLORS = { level: "#2563eb", slope: "#dc2626", curvature: "#d97706" } as const;
const FACTORS = ["level", "slope", "curvature"] as const;
const FACTOR_TEXT: Record<(typeof FACTORS)[number], string> = {
  level: "Level: every maturity moves the same way",
  slope: "Slope: short and long maturities move apart",
  curvature: "Curvature: the middle moves against both ends",
};

export default function CurvePage() {
  const { data, error, loading } = useApi(getCurve, []);

  if (!data) {
    return (
      <div className="space-y-4">
        <h1 className="text-2xl font-semibold">Yield curve factors</h1>
        <Status loading={loading} error={error} />
      </div>
    );
  }
  const m = data.metrics;
  // One row per maturity with the three loadings, for the loadings chart.
  const loadingRows = data.maturities.map((label, i) => ({
    maturity: label,
    level: data.loadings.level[i],
    slope: data.loadings.slope[i],
    curvature: data.loadings.curvature[i],
  }));
  const varianceRows = data.explained_variance.slice(0, 5).map((v, i) => ({
    name: i < 3 ? FACTORS[i] : `PC${i + 1}`,
    share: v * 100,
  }));
  const last = data.history[data.history.length - 1];

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold">Yield curve factors</h1>
        <p className="text-sm text-[var(--muted)]">
          Principal component analysis of daily moves in nine Treasury yields (3 months to 20
          years), {m.first_day} to {m.last_day}. Three patterns explain{" "}
          <span className="font-medium text-[var(--fg)]">{pct(m.top3_share, 1)}</span> of all
          movement. Same numbers in <code>reports/curve_pca.md</code>.
        </p>
      </header>

      {!m.sanity_ok && (
        <p className="rounded bg-amber-50 p-3 text-sm text-amber-800 dark:bg-amber-950 dark:text-amber-200">
          {m.note}
        </p>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="What each factor looks like" subtitle="Loading on each maturity">
          <ResponsiveContainer width="100%" height={300}>
            <LineChart data={loadingRows}>
              <CartesianGrid stroke="var(--grid)" />
              <XAxis dataKey="maturity" fontSize={12} />
              <YAxis fontSize={12} />
              <ReferenceLine y={0} stroke="#9ca3af" />
              <Tooltip formatter={(v: number) => fmt(v, 3)} />
              <Legend />
              {FACTORS.map((f) => (
                <Line key={f} dataKey={f} stroke={FACTOR_COLORS[f]} isAnimationActive={false} />
              ))}
            </LineChart>
          </ResponsiveContainer>
        </Card>

        <Card title="Share of daily movement explained" subtitle="First five components">
          <ResponsiveContainer width="100%" height={300}>
            <BarChart data={varianceRows}>
              <CartesianGrid stroke="var(--grid)" />
              <XAxis dataKey="name" fontSize={12} />
              <YAxis fontSize={12} unit="%" />
              <Tooltip formatter={(v: number) => `${fmt(v, 1)}%`} />
              <Bar dataKey="share" name="Explained" fill="#2563eb" isAnimationActive={false} />
            </BarChart>
          </ResponsiveContainer>
          <ul className="mt-2 space-y-1 text-xs text-[var(--muted)]">
            {FACTORS.map((f) => (
              <li key={f}>
                {FACTOR_TEXT[f]}. Same shape when fitted on data up to {m.subsample_end} only:
                cosine {fmt(m.subsample_cosine[f], 3)} (1 = identical)
              </li>
            ))}
          </ul>
        </Card>
      </div>

      <Card
        title="Factor history"
        subtitle="Running total of each pattern's daily moves since the first day, in bps: where it has taken the curve"
        latest={last ? { label: `level ${fmt(last.level, 0)}, slope ${fmt(last.slope, 0)}`, date: last.date } : null}
      >
        <ResponsiveContainer width="100%" height={340}>
          <LineChart data={data.history}>
            <CartesianGrid stroke="var(--grid)" />
            <XAxis dataKey="date" tickFormatter={tickDate} minTickGap={40} fontSize={12} />
            <YAxis fontSize={12} />
            <ReferenceLine y={0} stroke="#9ca3af" />
            <Tooltip formatter={(v: number) => fmt(v, 1)} />
            <Legend />
            {FACTORS.map((f) => (
              <Line key={f} dataKey={f} stroke={FACTOR_COLORS[f]} dot={false} isAnimationActive={false} />
            ))}
          </LineChart>
        </ResponsiveContainer>
      </Card>

      <Card
        title="Does Fed tone move the factors?"
        subtitle="Tone shift vs each factor's score on the statement day and the next curve day. Holm correction over these 6 tests (pre-registered)."
      >
        {m.event_tests ? (
          <div className="overflow-x-auto">
            <table className="data">
              <thead>
                <tr>
                  <th>Factor</th>
                  <th>Window</th>
                  <th className="num">n</th>
                  <th className="num">Pearson r</th>
                  <th className="num">p</th>
                  <th className="num">Newey-West slope</th>
                  <th className="num">Newey-West p</th>
                  <th className="num">Holm-adjusted p</th>
                  <th>Significant after Holm</th>
                </tr>
              </thead>
              <tbody>
                {m.event_tests.map((t) => (
                  <tr key={`${t.factor}-${t.window}`}>
                    <td style={{ color: FACTOR_COLORS[t.factor] }}>{t.factor}</td>
                    <td>{t.window === "same_day" ? "same day" : "next day"}</td>
                    <td className="num">{t.n}</td>
                    <td className="num">{fmt(t.pearson_r, 3)}</td>
                    <td className="num">{fmtP(t.pearson_p)}</td>
                    <td className="num">{fmt(t.nw_slope)}</td>
                    <td className="num">{fmtP(t.nw_p)}</td>
                    <td className="num">{fmtP(t.holm_p)}</td>
                    <td>{t.significant ? "yes" : "no"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {m.skipped.length > 0 && (
              <p className="mt-2 text-xs text-[var(--muted)]">
                Skipped (not on the curve calendar): {m.skipped.map((s) => s.meeting_date).join(", ")}
              </p>
            )}
          </div>
        ) : (
          <p className="text-sm text-[var(--muted)]">{m.note ?? "Not run yet."}</p>
        )}
      </Card>
    </div>
  );
}
