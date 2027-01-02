import { type APIRequestContext, expect, type Page } from "@playwright/test";

import { ID, NAME, send } from "../fixtures";
import { CasePage } from "../pages/case.page";
import { SignInPage } from "../pages/sign-in.page";

/** What a state and a check work with. */
export type Visit = {
  page: Page;
  /** The API itself, signed in as the engineer, to prepare a case and to see the truth. */
  api: APIRequestContext;
  user: string;
  /** The case that the state has prepared. */
  caseId: number;
  /** Every request that the page sent to change something, such as "POST /api/cases". */
  sent: string[];
  /** Says that this error in the browser console comes from the test itself. */
  causes: (error: RegExp) => void;
};

/** One situation of a page. There is one for each that shows other controls. */
export type State = { page: string; name: string; open: (visit: Visit) => Promise<void> };

const NOT_FOUND = "sensor-99";
const heading = (page: Page, name: string | RegExp) =>
  expect(page.getByRole("heading", { level: 1, name })).toBeVisible();

/** Changes an answer of the API on its way to the page. */
async function edited(page: Page, path: string, edit: (answer: any) => unknown) {
  await page.route(`**/api${path}`, async (route) => {
    const response = await route.fetch();
    await route.fulfill({ json: edit(await response.json()) });
  });
}

async function broken({ page, causes }: Visit, path: string) {
  causes(/status of 500 .*\/api\//);
  await page.route(`**/api${path}`, (route) => route.fulfill({ status: 500, body: "no" }));
}

const noData = (page: Page) =>
  expect(page.getByRole("main").getByRole("alert")).toContainText("cannot reach the API");

/** Opens a case, and plays and approves up to the state that is wanted. */
async function openCase(visit: Visit, state: string, ...moves: [string, object][]) {
  const { api, page } = visit;
  const description = `Every control, as the ${visit.user}`;
  visit.caseId = (await send(api, "/cases", { sensor_id: ID, description })).id;
  for (const [move, body] of moves) await send(api, `/cases/${visit.caseId}/${move}`, body);
  await page.goto(`/cases/${visit.caseId}`);
  await expect(new CasePage(page).state).toHaveText(state);
}

const PLAY: [string, object] = ["investigate", {}];
const approve = (proposal: number): [string, object] => ["approve", { proposal }];

async function openSensor(visit: Visit) {
  const { api, page } = visit;
  const description = `The latest case, for the ${visit.user}`;
  visit.caseId = (await send(api, "/cases", { sensor_id: ID, description })).id;
  await page.goto(`/sensors/${ID}`);
  await expect(page.getByRole("table", { name: "Checks" })).toBeVisible();
}

export const STATES: State[] = [
  {
    page: "Sign in",
    name: "first visit",
    open: async ({ page }) => {
      await new SignInPage(page).open();
      await expect(page.getByRole("button", { name: "Sign in" })).toBeEnabled();
    },
  },
  {
    page: "Sign in",
    name: "after a wrong password",
    open: async ({ page, causes }) => {
      causes(/status of 401 .*\/api\/login/);
      const signInPage = new SignInPage(page);
      await signInPage.open();
      await signInPage.send("engineer", "wrong");
      await expect(signInPage.error).toHaveText("Wrong username or password.");
      await expect(page.getByRole("button", { name: "Sign in" })).toBeEnabled();
    },
  },
  {
    page: "Sign in",
    name: "after the session ended",
    open: async ({ page }) => {
      await page.goto("/?ended");
      await expect(new SignInPage(page).error).toContainText("Your session has ended.");
      await expect(page.getByRole("button", { name: "Sign in" })).toBeEnabled();
    },
  },
  {
    page: "Fleet",
    name: "with sensors",
    open: async ({ page }) => {
      await page.goto("/sensors");
      await expect(page.getByRole("link", { name: NAME })).toBeVisible();
    },
  },
  {
    page: "Fleet",
    name: "without a sensor",
    open: async ({ page }) => {
      await edited(page, "/sensors", () => []);
      await page.goto("/sensors");
      await expect(page.getByText("No sensor has reported yet.")).toBeVisible();
    },
  },
  {
    page: "Fleet",
    name: "without the API",
    open: async (visit) => {
      await broken(visit, "/sensors");
      await visit.page.goto("/sensors");
      await noData(visit.page);
    },
  },
  { page: "Sensor", name: "with a case", open: openSensor },
  {
    page: "Sensor",
    name: "without a case",
    open: async (visit) => {
      const none = (sensor: object) => ({ ...sensor, latest_case_id: null });
      await edited(visit.page, `/sensors/${ID}`, none);
      await openSensor(visit);
      await expect(visit.page.getByText("This sensor has no case yet.")).toBeVisible();
    },
  },
  {
    page: "Sensor",
    name: "offline",
    open: async (visit) => {
      const offline = (sensor: object) => ({ ...sensor, status: "offline" });
      await edited(visit.page, `/sensors/${ID}`, offline);
      await openSensor(visit);
      await expect(visit.page.getByText("No report for 60 seconds or more.")).toBeVisible();
    },
  },
  {
    page: "Sensor",
    name: "no such sensor",
    open: async ({ page, causes }) => {
      causes(/status of 404 .*\/api\/sensors/);
      await page.goto(`/sensors/${NOT_FOUND}`);
      await expect(page.getByRole("main").getByRole("alert")).toBeVisible();
    },
  },
  {
    page: "Files",
    name: "with files",
    open: async ({ page }) => {
      await page.goto(`/sensors/${ID}/files`);
      await expect(page.getByRole("table", { name: "Files" })).toBeVisible();
    },
  },
  {
    page: "Files",
    name: "without files",
    open: async ({ page }) => {
      await edited(page, `/sensors/${ID}/files`, () => []);
      await page.goto(`/sensors/${ID}/files`);
      await expect(page.getByText("This sensor has no files.")).toBeVisible();
    },
  },
  {
    page: "Files",
    name: "without the API",
    open: async (visit) => {
      await broken(visit, `/sensors/${ID}/files`);
      await visit.page.goto(`/sensors/${ID}/files`);
      await noData(visit.page);
    },
  },
  { page: "Case", name: "open", open: (visit) => openCase(visit, "○ Open") },
  {
    page: "Case",
    name: "waiting for the first approval",
    open: (visit) => openCase(visit, "! Waiting for approval", PLAY),
  },
  {
    page: "Case",
    name: "investigating",
    open: (visit) => openCase(visit, "→ Investigating", PLAY, approve(1)),
  },
  {
    page: "Case",
    name: "waiting for the second approval",
    open: (visit) => openCase(visit, "! Waiting for approval", PLAY, approve(1), PLAY),
  },
  {
    page: "Case",
    name: "ended, with its report",
    open: async (visit) => {
      await openCase(visit, "✓ Resolved", PLAY, approve(1), PLAY, approve(2), PLAY);
      await expect(new CasePage(visit.page).report).toContainText("Wrong entropy");
    },
  },
  {
    page: "Case",
    name: "without a saved attempt",
    open: async (visit) => {
      await edited(visit.page, "/cases/*", (one) => ({ ...one, attempts: [] }));
      await openCase(visit, "○ Open");
      await expect(visit.page.getByText("There is no saved attempt")).toBeVisible();
    },
  },
  {
    page: "Case",
    name: "no such case",
    open: async ({ page, causes }) => {
      causes(/status of 404 .*\/api\/cases/);
      await page.goto("/cases/999999999");
      await expect(page.getByRole("main").getByRole("alert")).toBeVisible();
    },
  },
  {
    page: "Audit",
    name: "with entries",
    open: async (visit) => {
      const description = `For the audit log, as the ${visit.user}`;
      visit.caseId = (await send(visit.api, "/cases", { sensor_id: ID, description })).id;
      await visit.page.goto("/audit");
      const newest = visit.page.getByRole("link", { name: `Case ${visit.caseId}`, exact: true });
      await expect(newest.first()).toBeVisible();
    },
  },
  {
    page: "Audit",
    name: "without the API",
    open: async (visit) => {
      await broken(visit, "/audit?*");
      await visit.page.goto("/audit");
      await noData(visit.page);
    },
  },
  {
    page: "Error",
    name: "a page that cannot be shown",
    open: async ({ page, causes }) => {
      causes(/TypeError/);
      // No page knows this status, so showing it fails.
      await edited(page, "/sensors", (all) => [{ ...all[0], status: "unheard of" }]);
      await page.goto("/sensors");
      await heading(page, "This page has a problem");
    },
  },
];
