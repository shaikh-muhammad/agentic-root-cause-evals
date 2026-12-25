import { expect, test } from "@playwright/test";

import { ConsolePage } from "../pages/console.page";

test("the console shows that the API is healthy", { tag: "@smoke" }, async ({ page }) => {
  const consolePage = new ConsolePage(page);

  await consolePage.open();

  await expect(consolePage.heading).toHaveText("API is healthy");
});
