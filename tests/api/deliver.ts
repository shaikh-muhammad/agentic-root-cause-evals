import { randomUUID } from "node:crypto";
import { existsSync, renameSync, writeFileSync } from "node:fs";

import { expect } from "@playwright/test";

import { runScript } from "./scripts";

const PIECES_PER_SECOND = 10;

export type Piece = {
  source: string;
  file_id: string;
  name: string;
  type: string;
  piece: number;
  pieces: number;
  data: string;
};

/** A file as its sender splits it. The names are not checked, like on a real network. */
export function split(name: string, data: Buffer, size: number, more: Partial<Piece> = {}) {
  const pieces = Math.ceil(data.length / size);
  const file_id = randomUUID();
  return Array.from(
    { length: pieces },
    (_, n): Piece => ({
      source: "10.20.0.11",
      file_id,
      name,
      type: "application/octet-stream",
      piece: n + 1,
      pieces,
      data: data.subarray(n * size, (n + 1) * size).toString("base64"),
      ...more,
    }),
  );
}

/**
 * Lets these pieces arrive at a sensor, and does not wait until it has read them. That is
 * what cases/send_traffic.py does, but it takes only whole files with a name that Linux
 * allows. Returns how to wait for it.
 */
export function deliver(id: string, pieces: Piece[]) {
  const seconds = Math.ceil(pieces.length / PIECES_PER_SECOND);
  // "The case clock is at 2026-12-25T09:02:00Z"
  const end = Date.parse(runScript("case_clock.py", "move", `${seconds}`).trim().split(" ").at(-1)!);
  const lines = pieces.map((piece, n) => {
    const moment = end - (seconds - Math.floor(n / PIECES_PER_SECOND)) * 1000;
    const time = new Date(moment).toISOString().replace(".000Z", "Z");
    return JSON.stringify({ time, ...piece });
  });
  const inbox = `/sensors/${id}/inbox/${end}-${randomUUID()}`;
  // Renamed into place, so the sensor never reads half of it.
  writeFileSync(`${inbox}.tmp`, `${lines.join("\n")}\n`);
  renameSync(`${inbox}.tmp`, `${inbox}.jsonl`);
  return () =>
    expect
      .poll(() => existsSync(`${inbox}.jsonl`), { message: `${id} reads it`, timeout: 30_000 })
      .toBe(false);
}
