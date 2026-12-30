import { mkdirSync, writeFileSync } from "node:fs";

import AxeBuilder from "@axe-core/playwright";
import type { Page } from "@playwright/test";

import { expect, ID, test } from "../browser/fixtures";

const OUT = "/work/evidence/look";
const SERIOUS = ["serious", "critical"];

/** Serious and critical problems fail. Smaller ones are listed. */
async function expectAccessible(page: Page, name: string) {
  const { passes, violations } = await new AxeBuilder({ page }).analyze();
  const found = violations.map(({ id, impact, help, nodes }) => ({
    page: name,
    impact,
    rule: id,
    help,
    places: nodes.map((node) => node.target.join(" ")),
  }));
  mkdirSync(OUT, { recursive: true });
  const file = `${OUT}/axe-${name.replaceAll(" ", "-")}.json`;
  writeFileSync(file, JSON.stringify({ rulesPassed: passes.length, found }, null, 2));
  for (const { impact, rule, help, places } of found) {
    console.log(`axe, ${name}: ${impact}, ${rule}: ${help} (${places.length} places)`);
  }
  // Without rules that passed, axe has not looked at anything.
  expect(passes.length, `${name}: rules that passed`).toBeGreaterThan(5);
  expect.soft(found.filter(({ impact }) => SERIOUS.includes(impact ?? "")), name).toEqual([]);
}

test("sign in, also after a wrong password", async ({ page, signInPage }) => {
  await signInPage.open();
  await expect(page.getByRole("button", { name: "Sign in" })).toBeEnabled();
  await expectAccessible(page, "sign in");

  await signInPage.send("engineer", "wrong");
  await expect(signInPage.error).toBeVisible();
  await expect(page.getByRole("button", { name: "Sign in" })).toBeEnabled();
  await expectAccessible(page, "sign in with an error");
});

test("fleet, sensor, files and audit", async ({
  api: _,
  page,
  signInPage,
  fleetPage,
  sensorPage,
  filesPage,
  auditPage,
}) => {
  await signInPage.signIn("engineer");
  await expect(fleetPage.table).toBeVisible();
  await expectAccessible(page, "fleet");

  await sensorPage.open(ID);
  await expect(sensorPage.check("Disk")).toBeVisible();
  await expectAccessible(page, "sensor");

  await filesPage.open(ID);
  await expect(filesPage.row("impeller-design.enc")).toBeVisible();
  await expectAccessible(page, "files");

  await auditPage.open();
  await expect(page.getByRole("table", { name: "Audit entries" })).toBeVisible();
  await expectAccessible(page, "audit");
});

test("a case, from open to its report", async ({
  api: _,
  page,
  signInPage,
  sensorPage,
  casePage,
}) => {
  await signInPage.signIn("engineer");
  await sensorPage.open(ID);
  await sensorPage.openCase("Looked at by axe");
  await expect(casePage.play).toBeEnabled();
  await expectAccessible(page, "case open");

  await casePage.play.click();
  await expect(casePage.approve(1)).toBeEnabled();
  await expectAccessible(page, "case waiting for approval");

  await casePage.approve(1).click();
  await casePage.playOn.click();
  await casePage.approve(2).click();
  await casePage.playOn.click();
  await expect(casePage.report).toContainText("Wrong entropy");
  await expectAccessible(page, "case with its report");
});

// These states are rare. The answers are changed here, because in this app the clock
// stands still and nothing is broken.
test("what a page looks like when something is wrong", async ({
  api: _,
  page,
  signInPage,
  fleetPage,
  sensorPage,
}) => {
  await signInPage.signIn("viewer");
  await page.route(`**/api/sensors/${ID}`, async (route) => {
    const response = await route.fetch();
    const sensor = await response.json();
    const checks = sensor.checks.map((check: object) => ({ ...check, result: "failed" }));
    await route.fulfill({ json: { ...sensor, status: "offline", checks } });
  });
  await sensorPage.open(ID);
  await expect(sensorPage.fact("Status")).toHaveText("✕ Offline");
  await expectAccessible(page, "sensor offline");

  await page.route("**/api/sensors", (route) => route.fulfill({ status: 500, body: "no" }));
  await fleetPage.open();
  await expect(fleetPage.error).toBeVisible();
  await expectAccessible(page, "fleet without the API");

  await page.goto("/no-such-page");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expectAccessible(page, "no such page");
});
