import { plant } from "../../api/live";
import { expect, ID, test } from "../fixtures";

test(
  "new readings arrive while the typed text, the focus and the scroll position stay",
  { tag: "@R3" },
  async ({ api: _, changesSensor: __, page, signInPage, sensorPage }) => {
    // Low enough that the page has to scroll.
    await page.setViewportSize({ width: 1280, height: 400 });
    await signInPage.signIn("engineer");
    await sensorPage.open(ID);
    await sensorPage.description.pressSequentially("Half a sent");
    await page.evaluate(() => window.scrollTo(0, 120));
    const place = async () => ({
      scroll: await page.evaluate(() => window.scrollY),
      box: await sensorPage.description.boundingBox(),
    });
    const before = await place();
    expect(before.scroll).toBe(120);

    plant("disk", ID);
    await expect(sensorPage.fact("Status")).toHaveText("! Degraded");

    await expect(sensorPage.description).toHaveValue("Half a sent");
    await expect(sensorPage.description).toBeFocused();
    expect(await place()).toEqual(before);
  },
);

test("when the API fails, the page says so and keeps the last readings", async ({
  api: _,
  page,
  signInPage,
  fleetPage,
}) => {
  await signInPage.signIn("viewer");
  await expect(fleetPage.table).toBeVisible();
  const path = "**/api/sensors";

  await page.route(path, (route) =>
    route.fulfill({ status: 500, body: "Internal Server Error" }),
  );
  await expect(fleetPage.error).toHaveText(
    "The console cannot reach the API. These are the last readings it received. " +
      "It keeps trying.",
  );
  expect(await fleetPage.rows()).toHaveLength(2);

  await page.unroute(path);
  await expect(fleetPage.error).toBeHidden();
});
