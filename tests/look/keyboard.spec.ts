import type { Locator, Page } from "@playwright/test";

import { expect, NAME, test } from "../browser/fixtures";

const MOST_TABS = 80;

/** Presses Tab until the target has the focus, as a person without a mouse does. */
async function tabTo(page: Page, target: Locator) {
  await target.waitFor();
  for (let presses = 0; presses < MOST_TABS; presses++) {
    await page.keyboard.press("Tab");
    if (await target.evaluate((element) => element === document.activeElement)) {
      const outline = await target.evaluate((element) => {
        const { outlineStyle, outlineWidth } = getComputedStyle(element);
        return { style: outlineStyle, width: parseFloat(outlineWidth) };
      });
      expect(outline.style, "a person can see where the focus is").not.toBe("none");
      expect(outline.width).toBeGreaterThanOrEqual(2);
      return;
    }
  }
  throw new Error(`${target} did not get the focus in ${MOST_TABS} presses of Tab`);
}

async function press(page: Page, target: Locator) {
  await tabTo(page, target);
  await page.keyboard.press("Enter");
}

test(
  "an engineer signs in, opens a case, approves two repairs and reads the audit log by keyboard",
  { tag: ["@R1", "@R5"] },
  async ({ api: _, page, signInPage, fleetPage, sensorPage, casePage, auditPage }) => {
    await signInPage.open();
    await expect(page.getByRole("button", { name: "Sign in" })).toBeEnabled();
    await tabTo(page, page.getByLabel("Username"));
    await page.keyboard.type("engineer");
    await tabTo(page, page.getByLabel("Password"));
    await page.keyboard.type("engineer-demo");
    await press(page, page.getByRole("button", { name: "Sign in" }));

    await expect(fleetPage.user).toHaveText("Signed in as engineer, role engineer");
    await press(page, fleetPage.table.getByRole("link", { name: NAME }));

    await tabTo(page, sensorPage.description);
    await page.keyboard.type("Opened without a mouse");
    await press(page, page.getByRole("button", { name: "Open case" }));
    await expect(casePage.state).toHaveText("○ Open");
    await expect(casePage.description).toHaveText("Opened without a mouse");

    // The arrow keys change the choice, and back again.
    const chosen = casePage.choice("Round 1, without the runbook");
    await tabTo(page, chosen);
    await page.keyboard.press("ArrowUp");
    await expect(casePage.choice("Round 1, with the runbook")).toBeChecked();
    await page.keyboard.press("ArrowDown");
    await expect(chosen).toBeChecked();
    await press(page, casePage.play);
    for (const proposal of [1, 2]) {
      await expect(casePage.state).toHaveText("! Waiting for approval");
      // The pressed button is gone, and the focus is where the news is.
      await expect(casePage.state).toBeFocused();
      await press(page, casePage.approve(proposal));
      await expect(casePage.state).toHaveText("→ Investigating");
      await press(page, casePage.playOn);
    }
    await expect(casePage.state).toHaveText("✓ Resolved");
    await expect(casePage.report).toContainText("Wrong entropy");

    const id = casePage.id();
    await press(page, page.getByRole("link", { name: "Audit" }));
    await expect(auditPage.heading).toBeVisible();
    expect(await auditPage.rowsOfCase(id)).toHaveLength(9);
    await press(page, page.getByRole("link", { name: "Switch user" }));
    await expect(signInPage.heading).toBeVisible();
  },
);
