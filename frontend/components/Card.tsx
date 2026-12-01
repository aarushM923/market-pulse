// A titled panel. `latest` shows the most recent value and its date, as SPEC R1 requires.

import type { ReactNode } from "react";

type Props = {
  title: string;
  subtitle?: string;
  latest?: { label: string; date: string } | null;
  children: ReactNode;
};

export default function Card({ title, subtitle, latest, children }: Props) {
  return (
    <section className="rounded-lg border border-[var(--border)] bg-[var(--panel)] p-4">
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h2 className="font-semibold">{title}</h2>
          {subtitle && <p className="text-sm text-[var(--muted)]">{subtitle}</p>}
        </div>
        {latest && (
          <p className="text-sm text-[var(--muted)]">
            Latest <span className="font-medium text-[var(--fg)]">{latest.label}</span> on{" "}
            {latest.date}
          </p>
        )}
      </div>
      {children}
    </section>
  );
}

export function Status({ loading, error }: { loading: boolean; error: string | null }) {
  if (error)
    return (
      <p className="rounded bg-red-50 p-3 text-sm text-red-700 dark:bg-red-950 dark:text-red-300">
        Could not load data: {error}. Is the API running (make dev)?
      </p>
    );
  if (loading) return <p className="text-sm text-[var(--muted)]">Loading...</p>;
  return null;
}
