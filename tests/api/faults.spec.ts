import { readFileSync, writeFileSync } from "node:fs";

import { expect, test } from "./fixtures";

import { shannonEntropy } from "../acceptance/entropy";
import { settle } from "./clock";
import {
  ALL_OK,
  changeSettings,
  checks,
  deleteFile,
  diskFiles,
  files,
  health,
  maintenance,
  plant,
  putBackAfterEachTest,
  runCase,
  sensor,
  waitForStatus,
} from "./live";

const ID = "sensor-01";
putBackAfterEachTest(ID);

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
    await settle();
    // A report can leave while the fault is still being planted, so wait for all of it.
    await expect
      .poll(async () => (await sensor(request, ID)).disk_used_percent, { timeout: 20_000 })
      .toBeGreaterThanOrEqual(90);
    const full = await sensor(request, ID);
    expect(full.status).toBe("degraded");
    expect(checks(full)).toEqual({ ...ALL_OK, disk: "failed" });

    sendFile();
    await settle();
    await expect
      .poll(async () => (await sensor(request, ID)).missed_files, { timeout: 20_000 })
      .toBe(healthy.missed_files + 1);
    expect((await files(request, ID)).map((f) => f.name)).not.toContain("shift-report.txt");

    for (const { path } of await diskFiles(ID)) {
      if (/^(debug|updates)\//.test(path)) await deleteFile(ID, path);
    }
    await waitForStatus(request, ID, "healthy");
    sendFile();
    await settle();
    await expect
      .poll(async () => (await files(request, ID)).find((f) => f.name === "shift-report.txt"), {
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
    await settle();
    // 250 pieces a second for 10 seconds, and room for 50 of them.
    await expect
      .poll(async () => (await sensor(request, ID)).dropped_recent, { timeout: 20_000 })
      .toBe(2000);
    const busy = await sensor(request, ID);
    expect(busy.status).toBe("degraded");
    expect(busy.dropped_total).toBe(healthy.dropped_total + 2000);
    expect(busy.limited_pieces).toBe(healthy.limited_pieces);
    expect(checks(busy)).toEqual({ ...ALL_OK, "dropped traffic": "failed" });
    const noisy = (await files(request, ID)).filter((f) => f.name.startsWith("telemetry-"));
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
    const find = async () => (await files(request, ID)).find((file) => file.name === name);

    plant("entropy", ID);
    await settle();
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
    expect(checks(state)).toEqual(ALL_OK);

    await changeSettings(ID, { entropy_mode: "whole_file" });
    await settle();
    await expect
      .poll(find, { timeout: 20_000 })
      .toEqual({ ...wrong, entropy: 8, alert: "high_entropy" });
  },
);
