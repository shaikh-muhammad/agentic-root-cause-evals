/** The parts that every page shares. */

import Link from "next/link";
import type { ReactNode } from "react";

import type { Attempt, ToolCall, User } from "./api";

export function Page({
  user,
  title,
  children,
}: {
  user: User | null;
  title: string;
  children: ReactNode;
}) {
  return (
    <>
      <title>{`${title} - Sensor console`}</title>
      <header>
        <strong>Sensor console</strong>
        <nav aria-label="Main">
          <Link href="/sensors">Fleet</Link>
          <Link href="/audit">Audit</Link>
        </nav>
        <span className="user">
          {user && `Signed in as ${user.username}, role ${user.role}`}
        </span>
        <Link href="/">Switch user</Link>
      </header>
      <main>
        <h1>{title}</h1>
        {children}
      </main>
    </>
  );
}

// Always a symbol and a word. The color only repeats them.
const MARKS = {
  healthy: ["good", "✓", "Healthy"],
  degraded: ["warn", "!", "Degraded"],
  offline: ["bad", "✕", "Offline"],
  ok: ["good", "✓", "OK"],
  failed: ["bad", "✕", "Failed"],
  verified: ["good", "✓", "Verified"],
  not_verified: ["bad", "✕", "Not verified"],
  complete: ["good", "✓", "Complete"],
  incomplete: ["warn", "!", "Incomplete"],
  high_entropy: ["warn", "▲", "High entropy"],
  approved: ["good", "✓", "Approved"],
  open: ["plain", "○", "Open"],
  investigating: ["plain", "→", "Investigating"],
  waiting_for_approval: ["warn", "!", "Waiting for approval"],
  resolved: ["good", "✓", "Resolved"],
  escalated: ["warn", "↑", "Escalated"],
  no_fault_found: ["good", "✓", "No fault found"],
} as const;

/** With old, it is grey: true at the last report, and maybe not now. */
export function Mark({ of, old = false }: { of: keyof typeof MARKS; old?: boolean }) {
  const [tone, symbol, word] = MARKS[of];
  return (
    <span className={`mark ${old ? "old" : tone}`}>
      <span aria-hidden="true">{symbol}</span> {word}
    </span>
  );
}

export function ErrorMessage({ children }: { children?: ReactNode }) {
  return children ? (
    <p role="alert" className="error">
      {children}
    </p>
  ) : null;
}

/** What a page shows around its data: an error, or that it is still loading. */
export function Loading({
  data,
  error,
  refresh = false,
}: {
  data: unknown;
  error?: string;
  refresh?: boolean;
}) {
  if (!error) return data === undefined ? <p>Loading…</p> : null;
  return (
    <ErrorMessage>
      {error}
      {refresh && data !== undefined && " These are the last readings it received."}
      {refresh && " It keeps trying."}
    </ErrorMessage>
  );
}

/** Says so when nobody should take this for the work of an AI. */
export function Source({ attempt }: { attempt: Attempt }) {
  return attempt.source === "scripted" ? (
    <span className="source">Scripted example, not an AI result</span>
  ) : (
    <span className="source">Recording</span>
  );
}

/** Writes each time in a text as "2026-12-25 09:02:00 UTC". Changes nothing else. */
export function utc(text: string): string {
  return text.replace(/(\d{4}-\d\d-\d\d)T(\d\d:\d\d:\d\d)Z/g, "$1 $2 UTC");
}

/** For example: dropped_traffic becomes "Dropped traffic". */
export function words(code: string): string {
  const text = code.replaceAll("_", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export function condition(attempt: Attempt): string {
  const runbook = attempt.condition === "with_runbook" ? "with" : "without";
  return `Round ${attempt.round}, ${runbook} the runbook`;
}

export function Call({ call }: { call: ToolCall }) {
  return (
    <code>
      {call.tool} {JSON.stringify(call.arguments)}
    </code>
  );
}
