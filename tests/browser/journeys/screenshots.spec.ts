import { expect, ID, test } from "../fixtures";

test("each of the six pages fits at 1280 pixels wide, and is saved at 1440 by 900", async ({
  api: _,
  page,
  signInPage,
  fleetPage,
  sensorPage,
  filesPage,
  casePage,
  auditPage,
}) => {
  async function save(name: string) {
    await page.setViewportSize({ width: 1280, height: 900 });
    const width = await page.evaluate(() => document.documentElement.scrollWidth);
    expect(width, `${name} at 1280 pixels`).toBeLessThanOrEqual(1280);
    await expect(page.getByRole("heading", { level: 1 })).toHaveCount(1);
    await expect(page).toHaveTitle(/^.+ - Sensor console$/);
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.screenshot({ path: `/work/evidence/pages/${name}.png` });
  }

  await signInPage.open();
  await expect(signInPage.demoUsers).toBeVisible();
  await save("sign-in");

  await signInPage.signIn("engineer");
  await expect(fleetPage.table).toBeVisible();
  await save("fleet");

  await sensorPage.open(ID);
  await sensorPage.openCase("Entropy looks too low");
  await casePage.play.click();
  await casePage.approve(1).click();
  await casePage.playOn.click();
  await casePage.approve(2).click();
  await casePage.playOn.click();
  await expect(casePage.report).toContainText("Wrong entropy");
  await save("case");

  await sensorPage.open(ID);
  await expect(sensorPage.latestCase).toContainText("✓ Resolved");
  await save("sensor");

  await sensorPage.openFiles();
  await expect(filesPage.row("impeller-design.enc")).toBeVisible();
  await save("files");

  await auditPage.open();
  await expect(page.getByRole("table")).toBeVisible();
  await save("audit");
});
