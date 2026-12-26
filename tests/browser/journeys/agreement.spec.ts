import { mkdtempSync, writeFileSync } from "node:fs";

import type { APIRequestContext } from "@playwright/test";

import { plant, runCase } from "../../api/live";
import { expect, ID, send, test, utc } from "../fixtures";

const STATUS: Record<string, string> = {
  healthy: "✓ Healthy",
  degraded: "! Degraded",
  offline: "✕ Offline",
};
const number = (value: number) => value.toLocaleString("en-US");

/**
 * Compares a freshly opened page with the API. If a report arrives in between, the two
 * API answers differ and it tries again. A real difference stays, and fails.
 */
async function expectSame(
  api: APIRequestContext,
  path: string,
  read: () => Promise<unknown>,
  expected: (answer: any) => unknown,
) {
  await expect(async () => {
    const answer = await send(api, path);
    const shown = await read();
    expect(await send(api, path)).toEqual(answer);
    expect(shown).toEqual(expected(answer));
  }).toPass({ timeout: 30_000 });
}

test(
  "the fleet, sensor and files pages show the same values as the API",
  { tag: ["@R2", "@R3", "@R4"] },
  async ({ api, changesSensor: _, signInPage, fleetPage, sensorPage, filesPage }) => {
    // A score of 0, which must not look like no score.
    const same = `${mkdtempSync("/tmp/agreement-")}/one-value.bin`;
    writeFileSync(same, "a".repeat(5000));
    runCase("send_traffic.py", "--sensor", ID, "--type", "application/octet-stream", same);
    // Dropped traffic that is no longer recent. Otherwise the total and the recent count
    // could be equal, and a page that shows the wrong one would pass.
    plant("traffic", ID);
    runCase("case_clock.py", "move", "301");
    await expect
      .poll(async () => {
        const sensor = await send(api, `/sensors/${ID}`);
        return sensor.dropped_recent === 0 && sensor.dropped_total >= 2000;
      })
      .toBe(true);

    await signInPage.signIn("viewer");

    await expectSame(
      api,
      "/sensors",
      async () => {
        await fleetPage.open();
        return fleetPage.rows();
      },
      (sensors: any[]) =>
        sensors.map((sensor) => [
          sensor.name,
          STATUS[sensor.status],
          sensor.version,
          `${sensor.disk_used_percent}%`,
          number(sensor.dropped_total),
          utc(sensor.last_report_at),
        ]),
    );

    for (const id of ["sensor-01", "sensor-02"]) {
      await expectSame(
        api,
        `/sensors/${id}`,
        async () => {
          await sensorPage.open(id);
          return {
            checks: await sensorPage.checkRows(),
            logs: await sensorPage.logRows(),
            heading: await sensorPage.heading.innerText(),
            status: await sensorPage.fact("Status").innerText(),
            version: await sensorPage.fact("Version").innerText(),
            lastReport: await sensorPage.fact("Last report").innerText(),
            connection: await sensorPage.fact("Connection").innerText(),
          };
        },
        (sensor) => ({
          checks: sensor.checks.map((check: any) => [
            check.name[0].toUpperCase() + check.name.slice(1),
            check.result === "ok" ? "✓ OK" : "✕ Failed",
            utc(check.reading),
          ]),
          logs: sensor.logs
            .map((log: any) => [utc(log.time), log.level, log.id, utc(log.message)])
            .reverse(),
          heading: `${sensor.name} (${id})`,
          status: STATUS[sensor.status],
          version: sensor.version,
          lastReport: utc(sensor.last_report_at),
          connection: sensor.connection_verified ? "✓ Verified" : "✕ Not verified",
        }),
      );

      await expectSame(
        api,
        `/sensors/${id}/files`,
        async () => {
          await filesPage.open(id);
          return filesPage.rows();
        },
        (files: any[]) =>
          files.map((file) => [
            file.id,
            file.name,
            file.type,
            number(file.size),
            file.complete ? "✓ Complete" : "! Incomplete",
            file.entropy === null ? "No score" : file.entropy.toFixed(2),
            file.alert === "high_entropy" ? "▲ High entropy" : "None",
          ]),
      );
    }

    await filesPage.open(ID);
    await expect(filesPage.entropy("one-value.bin")).toHaveText("0.00");
    await expect(filesPage.entropy("pump-readings.csv")).toHaveText("No score");
  },
);
