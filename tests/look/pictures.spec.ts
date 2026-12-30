import type { Page } from "@playwright/test";

import { expect, test } from "../browser/fixtures";

// The approved pictures are in approved/, and its README shows all three.
//
// Nothing in them can change by itself: the app is new, its traffic always has the same
// seed, and the case clock stands still at 09:02:00. sensor-02 is used, because no other
// test in this folder opens a case on it.
const ID = "sensor-02";

test.skip(process.arch !== "arm64", "Approved pictures are only compared on ARM (DECISIONS.md)");

async function expectAsApproved(page: Page, name: string) {
  await expect(page.locator(".time").first()).toBeVisible();
  // Not in the way of the mouse, and no blinking cursor.
  await page.mouse.move(0, 0);
  await expect(page).toHaveScreenshot(`${name}.png`, { fullPage: true, maxDiffPixels: 0 });
}

test.beforeEach(async ({ api: _, signInPage }) => {
  await signInPage.signIn("engineer");
});

test("the fleet page looks as approved", async ({ page, fleetPage }) => {
  await fleetPage.open();
  await expect(fleetPage.row("Engine Test Center")).toContainText("2026-12-25 09:02:00 UTC");
  await expectAsApproved(page, "fleet");
});

test("the sensor page looks as approved", async ({ page, sensorPage }) => {
  await sensorPage.open(ID);
  await expect(sensorPage.fact("Last report")).toHaveText("2026-12-25 09:02:00 UTC");
  await expect(sensorPage.latestCase).toContainText("This sensor has no case yet.");
  await expectAsApproved(page, "sensor");
});

test("the files page looks as approved", async ({ page, filesPage }) => {
  await filesPage.open(ID);
  await expect(filesPage.row("impeller-design.enc")).toBeVisible();
  await expectAsApproved(page, "files");
});
