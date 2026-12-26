import { readFileSync } from "node:fs";

import type { Page } from "@playwright/test";

import { shannonEntropy } from "../../acceptance/entropy";
import { expectOffline, plant } from "../../api/live";
import { expect, ID, test } from "../fixtures";
import type { SensorPage } from "../pages/sensor.page";

const CHECKS = ["Disk", "Dropped traffic", "Version", "Certificate", "Link"];
const OFFLINE_NOTE =
  "No report for 60 seconds or more. Everything here is from the last report.";

const GREEN = "rgb(23, 101, 58)";
const RED = "rgb(174, 28, 28)";
const AMBER = "rgb(135, 70, 0)";
const GREY = "rgb(82, 96, 109)";

const save = (page: Page, name: string) =>
  page.screenshot({ path: `/work/evidence/faults/${name}.png` });

/** Every check is OK, except the failed one if there is one. */
async function expectChecks(sensorPage: SensorPage, failed?: string) {
  for (const name of CHECKS) {
    const result = name === failed ? "✕ Failed" : "✓ OK";
    await expect(sensorPage.check(name)).toContainText(result);
  }
}

test.beforeEach(async ({ changesSensor: _, signInPage, sensorPage }) => {
  await signInPage.signIn("viewer");
  await sensorPage.open(ID);
  await expect(sensorPage.fact("Status")).toHaveText("✓ Healthy");
  await expectChecks(sensorPage);
});

for (const { fault, options, check, reading, screenshot } of [
  {
    fault: "disk",
    options: [],
    check: "Disk",
    reading: /9\d% used, collection stopped$/,
    screenshot: "disk",
  },
  {
    fault: "traffic",
    options: [],
    check: "Dropped traffic",
    reading: /2000 pieces in the last 5 minutes, \d+ in total$/,
    screenshot: "traffic",
  },
  {
    fault: "upgrade",
    options: [],
    check: "Version",
    reading: /1\.0\.0, the upgrade to 1\.1\.0 failed: .* is damaged/,
    screenshot: "upgrade",
  },
  {
    fault: "connection",
    options: ["--link", "loose"],
    check: "Link",
    reading: /loose, \d+ pieces lost in total$/,
    screenshot: "connection-loose",
  },
]) {
  test(
    `${screenshot}: the sensor page shows Degraded and the failed check`,
    { tag: ["@R2", "@R3"] },
    async ({ page, sensorPage, filesPage }) => {
      plant(fault, ID, ...options);

      await expect(sensorPage.check(check)).toHaveText(reading);
      await expect(sensorPage.fact("Status")).toHaveText("! Degraded");
      await expectChecks(sensorPage, check);
      expect(await sensorPage.look()).toEqual({
        heading: "Checks",
        connection: "Connection",
        colors: {
          status: AMBER,
          connection: GREEN,
          checks: CHECKS.map((name) => (name === check ? RED : GREEN)),
        },
      });
      if (screenshot === "connection-loose") {
        await sensorPage.openFiles();
        await expect(filesPage.row("shift-log.txt")).toContainText("! Incomplete");
        await expect(filesPage.entropy("shift-log.txt")).toHaveText("No score");
        await page.goBack();
        await expect(sensorPage.check(check)).toHaveText(reading);
      }
      await save(page, screenshot);
    },
  );
}

// Its last report arrived before the problem, so the checks in it are still OK.
for (const { fault, reason } of [
  { fault: "connection", reason: /: the link is down$/ },
  { fault: "certificate", reason: /the API refused it. The certificate expired at / },
]) {
  test(
    `${fault}: the sensor page shows Offline, and that its readings are old`,
    { tag: "@R2" },
    async ({ api, page, sensorPage }) => {
      plant(fault, ID);
      await expectOffline(api, ID, reason);

      await expect(sensorPage.fact("Status")).toHaveText("✕ Offline");
      await expect(sensorPage.main).toContainText(OFFLINE_NOTE);
      await expectChecks(sensorPage);
      // Green would read as "good right now".
      expect(await sensorPage.look()).toEqual({
        heading: "Checks at the last report",
        connection: "Connection at the last report",
        colors: { status: RED, connection: GREY, checks: CHECKS.map(() => GREY) },
      });
      await save(page, fault);
    },
  );
}

test(
  "entropy: the score is too low, and the status stays Healthy",
  { tag: ["@R2", "@R4"] },
  async ({ page, sensorPage, filesPage }) => {
    const OLD = "impeller-design.enc";
    const NEW = "rotor-assembly.enc";
    await filesPage.open(ID);
    await expect(filesPage.entropy(OLD)).toHaveText("8.00");
    await expect(filesPage.alert(OLD)).toHaveText("▲ High entropy");
    await expect(filesPage.row(NEW)).toHaveCount(0);
    await save(page, "entropy-files-before");

    plant("entropy", ID);

    for (const name of [NEW, OLD]) {
      await expect(filesPage.entropy(name)).toHaveText(/^7\.1\d$/);
      await expect(filesPage.alert(name)).toHaveText("None");
    }
    const original = readFileSync(`/work/evidence/planted/${ID}/${NEW}`);
    expect(shannonEntropy(original)).toBe(8);
    // The console cannot know this, so it must not hint at it.
    await expect(filesPage.main).not.toContainText(/wrong|plant|fault/i);
    await save(page, "entropy-files-after");

    // These scores are already in a report, so this status comes with them.
    await sensorPage.open(ID);
    await expect(sensorPage.fact("Status")).toHaveText("✓ Healthy");
    await expectChecks(sensorPage);
    await save(page, "entropy");
  },
);
