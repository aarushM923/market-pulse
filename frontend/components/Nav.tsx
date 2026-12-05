"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const LINKS = [
  { href: "/", label: "Dashboard" },
  { href: "/tone", label: "Fed tone" },
  { href: "/backtest", label: "Backtest" },
  { href: "/taylor", label: "Taylor rule" },
  { href: "/curve", label: "Yield curve" },
  { href: "/alerts", label: "Alerts" },
];

export default function Nav() {
  const path = usePathname();
  return (
    <nav className="border-b border-[var(--border)] bg-[var(--panel)]">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3">
        <span className="font-semibold tracking-tight">Market Pulse</span>
        {LINKS.map((l) => (
          <Link
            key={l.href}
            href={l.href}
            className={
              path === l.href
                ? "font-medium text-[var(--accent)]"
                : "text-[var(--muted)] hover:text-[var(--fg)]"
            }
          >
            {l.label}
          </Link>
        ))}
      </div>
    </nav>
  );
}
