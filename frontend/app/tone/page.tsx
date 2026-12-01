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
import { getStatement, getTone, getToneQuality, type StatementDetail, type ToneRow } from "@/lib/api";
import { DECISION_COLORS, fmt, pct, tickDate } from "@/lib/format";
import { useApi } from "@/lib/useApi";

type DotProps = { cx?: number; cy?: number; payload?: ToneRow };

export default function TonePage() {
  const { data, error, loading } = useApi(
    async () => ({ rows: await getTone(), quality: await getToneQuality() }),
    [],
  );
  const [selected, setSelected] = useState<StatementDetail | null>(null);
  const [query, setQuery] = useState("");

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
                <Line dataKey="score" stroke="#94a3b8" strokeWidth={1} dot={<Dot />} activeDot={false} isAnimationActive={false} />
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
            </div>
          </Card>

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
