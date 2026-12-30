import { writeFileSync } from "node:fs";

import type { TestInfo } from "@playwright/test";

/** One request and its answer, to a service that a test calls. */
export type Exchange = {
  service: "api" | "maintenance" | "intake";
  method: string;
  path: string;
  sent?: unknown;
  status?: number;
  answer?: unknown;
};

export const EVERYTHING = process.env.EVIDENCE === "yes";
export const EXCHANGES = "requests and responses";

const LONGEST = 20_000;
let exchanges: Exchange[] = [];

/** JSON as it is, so that a person can read it. Session cookies are never noted. */
export function note(exchange: Exchange) {
  if (EVERYTHING) exchanges.push(exchange);
}

export function readable(text: string): unknown {
  if (text.length > LONGEST) return `${text.slice(0, LONGEST)}... (${text.length} characters)`;
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

/** Attaches everything since the last call, for "make test-evidence". */
export async function attachExchanges(testInfo: TestInfo) {
  const noted = exchanges;
  exchanges = [];
  if (noted.length === 0) return;
  const path = testInfo.outputPath("requests-and-responses.json");
  writeFileSync(path, JSON.stringify(noted, null, 2));
  await testInfo.attach(EXCHANGES, { path, contentType: "application/json" });
}
