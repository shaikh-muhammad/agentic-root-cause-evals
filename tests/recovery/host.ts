import { existsSync, readdirSync, readFileSync, renameSync, writeFileSync } from "node:fs";

import { expect } from "@playwright/test";

const CONTROL = "/work/evidence/recovery-control";

/** Asks scripts/own-app.sh to stop or start a container. "kill" gives it no warning. */
export async function host(action: "kill" | "start", service: "sensor-01" | "api") {
  const file = `${CONTROL}/${readdirSync(CONTROL).length}-${action}-${service}`;
  writeFileSync(`${file}.new`, `${action} ${service}`);
  renameSync(`${file}.new`, `${file}.request`);
  await expect
    .poll(() => existsSync(`${file}.done`), {
      message: `${action} ${service}`,
      timeout: 60_000,
      intervals: [20],
    })
    .toBe(true);
  expect(readFileSync(`${file}.done`, "utf8").trim(), `${action} ${service}`).toBe("0");
}
