import { readFileSync, writeFileSync } from "node:fs";

import { type APIRequestContext, expect, test } from "@playwright/test";

import { shannonEntropy } from "../acceptance/entropy";
import {
  allLogs,
  changeSettings,
  deleteFile,
  diskFiles,
  health,
  maintenance,
  plant,
  putBack,
  remember,
  runCase,
  sensor,
  waitForStatus,
} from "./live";
import { signIn, waitForNewReport } from "./session";

// Each step waits for a report, and a sensor sends one every 5 seconds.
test.describe.configure({ timeout: 90_000 });

const ID = "sensor-01";
let before: Awaited<ReturnType<typeof remember>>;

test.beforeEach(async ({ request }) => {
  before = await remember(ID);
  await signIn(request);
  await waitForNewReport(request, ID);
});

test.afterEach(async ({ request }) => {
  // Nothing the sensor holds may say that a fault was planted.
  const held = JSON.stringify([await allLogs(ID), await diskFiles(ID)]);
  expect.soft(held).not.toMatch(/fault|plant|break/i);
  await putBack(request, ID, before);
});

const checks = (state: any) =>
  Object.fromEntries(state.checks.map((check: any) => [check.name, check.result]));

async function files(request: APIRequestContext): Promise<any[]> {
  return (await request.get(`/sensors/${ID}/files`)).json();
}

test(
  "disk full: collection stops, files are missed, and it recovers with space",
  { tag: ["@R2", "@R12"] },
  async ({ request }, testInfo) => {
    const healthy = await sensor(request, ID);
    expect(healthy.status).toBe("healthy");
    const file = testInfo.outputPath("shift-report.txt");
    writeFileSync(file, "all quiet\n".repeat(100));
    const sendFile = () =>
      runCase("send_traffic.py", "--sensor", ID, "--type", "text/plain", file);

    plant("disk", ID);
    const full = await waitForStatus(request, ID, "degraded");
    expect(full.disk_used_percent).toBeGreaterThanOrEqual(90);
    expect(checks(full)).toEqual({ disk: "failed", "dropped traffic": "ok" });

    sendFile();
    await expect
      .poll(async () => (await sensor(request, ID)).missed_files, { timeout: 20_000 })
      .toBe(healthy.missed_files + 1);
    expect((await files(request)).map((f) => f.name)).not.toContain("shift-report.txt");

    for (const { path } of await diskFiles(ID)) {
      if (/^(debug|updates)\//.test(path)) await deleteFile(ID, path);
    }
    await waitForStatus(request, ID, "healthy");
    sendFile();
    await expect
      .poll(async () => (await files(request)).find((f) => f.name === "shift-report.txt"), {
        timeout: 20_000,
      })
      .toMatchObject({ complete: true, size: 1000 });
  },
);

test(
  "too much traffic: the excess is dropped and counted, and a source limit helps",
  { tag: ["@R2", "@R13"] },
  async ({ request }) => {
    const healthy = await sensor(request, ID);
    expect(healthy.status).toBe("healthy");

    plant("traffic", ID);
    const busy = await waitForStatus(request, ID, "degraded");
    // 250 pieces a second for 10 seconds, and room for 50 of them.
    expect(busy.dropped_recent).toBe(2000);
    expect(busy.dropped_total).toBe(healthy.dropped_total + 2000);
    expect(busy.limited_pieces).toBe(healthy.limited_pieces);
    expect(checks(busy)).toEqual({ disk: "ok", "dropped traffic": "failed" });
    const noisy = (await files(request)).filter((f) => f.name.startsWith("telemetry-"));
    expect(noisy).toHaveLength(10);
    for (const file of noisy) {
      expect(file).toMatchObject({ complete: false, size: 50 * 128, entropy: null });
    }

    // Raising the setting above the real capacity still loses the same traffic.
    await changeSettings(ID, { capacity: 1000 });
    plant("traffic", ID);
    expect(await health(ID)).toMatchObject({
      dropped_total: healthy.dropped_total + 4000,
      limited_pieces: healthy.limited_pieces,
    });

    await changeSettings(ID, { capacity: 50, source_limits: { "10.20.0.66": 5 } });
    plant("traffic", ID);
    expect(await health(ID)).toMatchObject({
      dropped_total: healthy.dropped_total + 4000,
      limited_pieces: healthy.limited_pieces + 2450,
    });
  },
);

test(
  "wrong entropy: the score is too low, no alert is raised, and all looks healthy",
  { tag: ["@R2", "@R10", "@R11"] },
  async ({ request }) => {
    const name = "rotor-assembly.enc";
    const find = async () => (await files(request)).find((file) => file.name === name);

    plant("entropy", ID);
    await expect.poll(find, { timeout: 20_000 }).toBeDefined();
    const wrong = await find();
    expect(wrong).toMatchObject({ complete: true, size: 200 * 1024, alert: null });
    expect(wrong.entropy).toBeGreaterThanOrEqual(7.15);
    expect(wrong.entropy).toBeLessThanOrEqual(7.19);

    const original = readFileSync(`/work/evidence/planted/${ID}/${name}`);
    expect(shannonEntropy(original)).toBe(8);
    const { body } = await maintenance(ID, `/score?file=${wrong.id}`);
    expect(body).toEqual({ file: wrong.id, entropy: 8 });
    expect(await find()).toEqual(wrong);

    // The wrong score is already in a report, so this status comes with it.
    const state = await sensor(request, ID);
    expect(state.status).toBe("healthy");
    expect(checks(state)).toEqual({ disk: "ok", "dropped traffic": "ok" });

    await changeSettings(ID, { entropy_mode: "whole_file" });
    await expect
      .poll(find, { timeout: 20_000 })
      .toEqual({ ...wrong, entropy: 8, alert: "high_entropy" });
  },
);
