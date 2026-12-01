"use client";

import { useState } from "react";
import Card, { Status } from "@/components/Card";
import { getAlerts } from "@/lib/api";
import { fmt } from "@/lib/format";
import { useApi } from "@/lib/useApi";

const KINDS = ["", "big_move", "inversion", "uninversion"];

export default function AlertsPage() {
  const [kind, setKind] = useState("");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const { data, error, loading } = useApi(() => getAlerts({ kind, start, end }), [kind, start, end]);

  const input = "rounded border border-[var(--border)] bg-[var(--bg)] px-2 py-1 text-sm";
  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold">2s10s alerts</h1>
        <p className="text-sm text-[var(--muted)]">
          Days when the gap between the 10-year and 2-year Treasury yields moved more than 10 bps,
          or crossed zero (inversion / uninversion). New alerts are emailed, at most 3 per run.
        </p>
      </header>
      <Card title="Filters">
        <div className="flex flex-wrap items-center gap-3 text-sm">
          <label>
            Kind{" "}
            <select value={kind} onChange={(e) => setKind(e.target.value)} className={input}>
              {KINDS.map((k) => (
                <option key={k} value={k}>{k || "all"}</option>
              ))}
            </select>
          </label>
          <label>
            From <input type="date" value={start} onChange={(e) => setStart(e.target.value)} className={input} />
          </label>
          <label>
            To <input type="date" value={end} onChange={(e) => setEnd(e.target.value)} className={input} />
          </label>
        </div>
      </Card>
      <Status loading={loading && !data} error={error} />
      {data && (
        <Card title={`${data.length} alerts`} latest={data[0] ? { label: data[0].kind, date: data[0].date } : null}>
          <div className="max-h-[40rem] overflow-y-auto">
            <table className="data">
              <thead>
                <tr>
                  <th>Date</th>
                  <th>Kind</th>
                  <th className="num">Spread (bps)</th>
                  <th className="num">Change (bps)</th>
                  <th>Notified</th>
                </tr>
              </thead>
              <tbody>
                {data.map((a) => (
                  <tr key={a.date}>
                    <td>{a.date}</td>
                    <td>{a.kind.replaceAll(",", ", ")}</td>
                    <td className="num">{fmt(a.spread_bps, 1)}</td>
                    <td className={`num ${a.change_bps > 0 ? "text-green-600" : "text-red-600"}`}>
                      {a.change_bps > 0 ? "+" : ""}
                      {fmt(a.change_bps, 1)}
                    </td>
                    <td className="text-[var(--muted)]">
                      {a.channel === "backfill" ? "history (not emailed)" : a.notified_at ? `${a.channel}, ${a.notified_at.slice(0, 10)}` : "pending"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  );
}
