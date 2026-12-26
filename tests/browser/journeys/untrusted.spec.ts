import { mkdtempSync, writeFileSync } from "node:fs";

import { runCase } from "../../api/live";
import { expect, ID, test } from "../fixtures";

const HTML = '<img src=x onerror="window.hacked=1">';

test(
  "HTML in a file name, a file type and a description is shown as text and runs nothing",
  { tag: "@R4" },
  async ({
    api: _,
    changesSensor: __,
    page,
    signInPage,
    sensorPage,
    filesPage,
    casePage,
    auditPage,
  }) => {
    // In /tmp, because saved evidence cannot have such a name.
    const name = `${HTML}.txt`;
    const file = `${mkdtempSync("/tmp/untrusted-")}/${name}`;
    writeFileSync(file, "all quiet\n");
    runCase("send_traffic.py", "--sensor", ID, "--type", `<b>${HTML}</b>`, file);
    const expectHarmless = async () => {
      await expect(page.locator("main").locator("img, b, script")).toHaveCount(0);
      expect(await page.evaluate(() => "hacked" in window)).toBe(false);
    };
    await signInPage.signIn("engineer");

    await filesPage.open(ID);
    await expect(filesPage.row(name)).toContainText(`<b>${HTML}</b>`);
    await expectHarmless();

    await sensorPage.open(ID);
    await sensorPage.openCase(HTML);
    await expect(casePage.description).toHaveText(HTML);
    await expectHarmless();

    const id = casePage.id();
    await sensorPage.open(ID);
    await expect(sensorPage.latestCase).toContainText(HTML);
    await expectHarmless();

    await auditPage.open();
    expect((await auditPage.rowsOfCase(id))[0][4]).toBe(`${ID}: ${HTML}`);
    await expectHarmless();
  },
);
