"use client";

import { useMemo, useRef, useState } from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import Card, { Status } from "@/components/Card";
import {
  getStatement,
  getTone,
  getToneBaseline,
  getToneQuality,
  type StatementDetail,
  type ToneBaseline,
  type ToneRow,
} from "@/lib/api";
import { DECISION_COLORS, fmt, fmtP, pct, tickDate } from "@/lib/format";
import { useApi } from "@/lib/useApi";

type DotProps = { cx?: number; cy?: number; payload?: ToneRow };

const DICT_COLOR = "#0d9488"; // teal: distinct from the decision colors

// How the LLM compares with simple word counting (SPEC 8.6).
function BaselineCard({ b }: { b: ToneBaseline }) {
  const m = b.metrics;
  const ag = m.sign_agreement;
  const share = (a: { agreement: number | null; agree: number; n: number }) =>
    a.agreement === null ? "n/a" : `${pct(a.agreement, 1)} (${a.agree}/${a.n})`;
  return (
    <Card
      title="LLM vs word counting"
      subtitle={`Pre-registered check: does the LLM beat counting ${b.params.hawkish.length} hawkish and ${b.params.dovish.length} dovish phrases? Same numbers in reports/tone_baseline.md.`}
    >
      <ul className="mb-3 space-y-1 text-sm">
        <li>
          Statements with at least one listed phrase: {m.coverage.matched} of {m.statements} (
          {pct(m.coverage.share, 0)})
        </li>
        <li>
          Rank correlation between the two scores: {fmt(m.spearman.rho, 3)} (p {fmtP(m.spearman.p)})
        </li>
        <li>
          Sign matches the actual decision ({m.decisions.hike} hikes, {m.decisions.cut} cuts from
          FRED): LLM {share(ag.llm)}, word count {share(ag.dictionary)}
        </li>
      </ul>
      <div className="overflow-x-auto">
        <table className="data">
          <thead>
            <tr>
              <th>Tone shift vs 2-year move</th>
              <th className="num">n</th>
              <th className="num">r (LLM)</th>
              <th className="num">r (word count)</th>
              <th className="num">Difference</th>
              <th className="num">95% CI</th>
              <th>LLM better?</th>
            </tr>
          </thead>
          <tbody>
            {(["next_day", "same_day"] as const).map((w) => {
              const c = m.prediction[w];
              return (
                <tr key={w}>
                  <td>{w === "next_day" ? "Next day" : "Same day"}</td>
                  <td className="num">{c.n}</td>
                  <td className="num">{fmt(c.r_llm, 3)}</td>
                  <td className="num">{fmt(c.r_dict, 3)}</td>
                  <td className="num">{fmt(c.difference, 3)}</td>
                  <td className="num whitespace-nowrap">
                    [{fmt(c.ci_low, 3)}, {fmt(c.ci_high, 3)}]
                  </td>
                  <td>{c.llm_beats_dictionary === null ? "n/a" : c.llm_beats_dictionary ? "yes" : "no"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

export default function TonePage() {
  const { data, error, loading } = useApi(
    async () => ({
      rows: await getTone(),
      quality: await getToneQuality(),
      // The baseline is optional: the page still works before `marketpulse baseline` has run.
      baseline: await getToneBaseline().catch(() => null),
    }),
    [],
  );
  const [selected, setSelected] = useState<StatementDetail | null>(null);
  const [query, setQuery] = useState("");
  const [showDict, setShowDict] = useState(false);

  const detailRef = useRef<HTMLDivElement>(null);
  // Load the statement, show it, and scroll it into view (it sits above the table).
  const open = (id: number) =>
    getStatement(id).then((s) => {
      setSelected(s);
      requestAnimationFrame(() => detailRef.current?.scrollIntoView({ behavior: "smooth" }));
    });

  const filtered = useMemo(() => {
    const q = query.toLowerCase();
    return (data?.rows ?? [])
      .filter((r) =>
        [r.meeting_date, r.rate_decision ?? "", r.reason ?? ""].some((f) => f.toLowerCase().includes(q)),
      )
      .slice()
      .reverse(); // newest first in the table
  }, [data, query]);

  // A colored dot per statement; clicking it opens the statement below the chart.
  const Dot = ({ cx, cy, payload }: DotProps) =>
    cx === undefined || cy === undefined || !payload ? null : (
      <circle
        cx={cx}
        cy={cy}
        r={4}
        fill={DECISION_COLORS[payload.rate_decision ?? "other"]}
        stroke={payload.is_scheduled ? "none" : "#111"}
        style={{ cursor: "pointer" }}
        onClick={() => open(payload.statement_id)}
      />
    );

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold">Fed tone</h1>
        <p className="text-sm text-[var(--muted)]">
          An LLM scores every FOMC statement from -1 (leans toward cutting) to +1 (leans toward
          raising). Click a dot to read the statement and the model&apos;s reason.
        </p>
      </header>
      <Status loading={loading} error={error} />
      {data && data.rows.length === 0 && (
        <p className="text-sm">No scores yet. Run <code>python -m marketpulse score --dry-run</code>.</p>
      )}
      {data && data.rows.length > 0 && (
        <>
          <Card
            title="Tone over time"
            subtitle={`${data.rows.length} statements. Dot color is the rate decision; outlined dots were unscheduled.`}
            latest={{
              label: fmt(data.rows[data.rows.length - 1].score),
              date: data.rows[data.rows.length - 1].meeting_date,
            }}
          >
            <ResponsiveContainer width="100%" height={340}>
              <LineChart data={data.rows}>
                <CartesianGrid stroke="var(--grid)" />
                <XAxis dataKey="meeting_date" tickFormatter={tickDate} minTickGap={40} fontSize={12} />
                <YAxis domain={[-1, 1]} fontSize={12} />
                <ReferenceLine y={0} stroke="#9ca3af" />
                <Tooltip
                  formatter={(v: number) => fmt(v)}
                  labelFormatter={(l: string) => `Statement ${l}`}
                />
                <Line dataKey="score" name="LLM" stroke="#94a3b8" strokeWidth={1} dot={<Dot />} activeDot={false} isAnimationActive={false} />
                {showDict && (
                  <Line dataKey="dict_score" name="Word count" stroke={DICT_COLOR} strokeWidth={1.5} dot={false} isAnimationActive={false} />
                )}
              </LineChart>
            </ResponsiveContainer>
            <div className="mt-2 flex flex-wrap gap-4 text-xs">
              {Object.entries(DECISION_COLORS).map(([k, c]) => (
                <span key={k} className="flex items-center gap-1">
                  <span className="inline-block h-3 w-3 rounded-full" style={{ background: c }} /> {k}
                </span>
              ))}
              <span className="text-[var(--muted)]">
                Sign agreement with hikes/cuts: {pct(data.quality.sign_agreement, 1)} of{" "}
                {data.quality.sign_agreement_n}
              </span>
              {data.rows.some((r) => r.dict_score !== null) && (
                <label className="flex cursor-pointer items-center gap-1">
                  <input type="checkbox" checked={showDict} onChange={(e) => setShowDict(e.target.checked)} />
                  <span style={{ color: DICT_COLOR }}>Show word-count score</span>
                </label>
              )}
            </div>
          </Card>

          {data.baseline && <BaselineCard b={data.baseline} />}

          <div ref={detailRef} />
          {selected && (
            <Card
              title={`Statement of ${selected.meeting_date}${selected.is_scheduled ? "" : " (unscheduled)"}`}
              subtitle={`Score ${fmt(selected.score)} | confidence ${fmt(selected.confidence)} | decision ${selected.rate_decision} | model ${selected.model}`}
            >
              <p className="mb-3 rounded bg-[var(--bg)] p-3 text-sm">
                <span className="font-medium">Reason: </span>
                {selected.reason}
              </p>
              {selected.dict_score !== null && (
                <p className="mb-3 text-sm">
                  <span className="font-medium" style={{ color: DICT_COLOR }}>
                    Word-count score {fmt(selected.dict_score)}:
                  </span>{" "}
                  {Object.entries(selected.dict_terms ?? {})
                    .map(([term, n]) => (n > 1 ? `${term} (${n})` : term))
                    .join(", ") || "no listed phrases"}
                </p>
              )}
              <div className="max-h-80 space-y-2 overflow-y-auto text-sm leading-relaxed">
                {selected.clean_text.split("\n\n").map((p, i) => (
                  <p key={i}>{p}</p>
                ))}
              </div>
              <a href={selected.url} target="_blank" rel="noreferrer" className="mt-3 inline-block text-sm text-[var(--accent)]">
                Original on federalreserve.gov
              </a>
            </Card>
          )}

          <Card title="All statements" subtitle="Search by date, decision or words in the reason">
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search, e.g. 2008, cut, inflation"
              className="mb-3 w-full rounded border border-[var(--border)] bg-[var(--bg)] px-3 py-2 text-sm"
            />
            <div className="max-h-[32rem] overflow-y-auto">
              <table className="data">
                <thead>
                  <tr>
                    <th>Date</th>
                    <th className="num">Score</th>
                    <th>Decision</th>
                    <th>Reason</th>
                  </tr>
                </thead>
                <tbody>
                  {filtered.map((r) => (
                    <tr key={r.statement_id} className="cursor-pointer hover:bg-[var(--bg)]" onClick={() => open(r.statement_id)}>
                      <td className="whitespace-nowrap">
                        {r.meeting_date}
                        {!r.is_scheduled && <span className="text-[var(--muted)]"> *</span>}
                      </td>
                      <td className="num">{fmt(r.score)}</td>
                      <td style={{ color: DECISION_COLORS[r.rate_decision ?? "other"] }}>{r.rate_decision}</td>
                      <td>{r.reason}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="mt-2 text-xs text-[var(--muted)]">* unscheduled meeting or conference call</p>
          </Card>
        </>
      )}
    </div>
  );
}
