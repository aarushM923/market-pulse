import type { Metadata } from "next";
import Nav from "@/components/Nav";
import "./globals.css";

export const metadata: Metadata = {
  title: "Market Pulse",
  description: "Fed, rates and yield curve tracker for personal investing research",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body className="min-h-screen antialiased">
        <Nav />
        <main className="mx-auto max-w-6xl px-4 py-6">{children}</main>
        <footer className="mx-auto max-w-6xl px-4 pb-8 text-xs text-[var(--muted)]">
          Data: FRED (St. Louis Fed) and federalreserve.gov. Research tool, not investment advice.
        </footer>
      </body>
    </html>
  );
}
