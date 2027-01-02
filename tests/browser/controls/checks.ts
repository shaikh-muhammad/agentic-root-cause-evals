import { expect, type Locator } from "@playwright/test";

import { USERS } from "../../api/session";
import { ID, NAME, send } from "../fixtures";
import { CasePage } from "../pages/case.page";
import type { Visit } from "./states";

/** What is done with one control, and what has to come of it. */
export type Check = {
  page: string;
  element: string;
  /** Without it, both. A control that only the engineer may have has no check for others. */
  user?: string;
  /** For report/ui-coverage.md. */
  says: string;
  /** More than one control on the page can have this name. */
  many?: boolean;
  run: (visit: Visit) => Promise<void>;
};

const PASSWORDS = Object.fromEntries(USERS.map((user) => [user.username, user.password]));
const LONGEST = 500;

async function expectPage({ page, user }: Visit, path: string, title: string) {
  await expect(page).toHaveURL(path);
  await expect(page.getByRole("heading", { level: 1, name: title, exact: true })).toBeVisible();
  if (path !== "/") {
    await expect(page.getByText("Signed in as")).toHaveText(
      `Signed in as ${user}, role ${user}`,
    );
  }
}

const link = ({ page }: Visit, name: string) => page.getByRole("link", { name, exact: true });
const button = ({ page }: Visit, name: string) =>
  page.getByRole("button", { name, exact: true });

const opens = (name: string, path: string, title: string) => async (visit: Visit) => {
  await link(visit, name).click();
  await expectPage(visit, path, title);
};

const SENSOR_PAGE = `${NAME} (${ID})`;
const other = { id: "sensor-02", name: "Engine Test Center" };

/** The browser itself does not let an empty field go out. */
async function expectEmptyIsRefused(visit: Visit, field: Locator, press: Locator) {
  const before = visit.sent.length;
  const url = visit.page.url();
  await field.fill("");
  await press.click();
  expect(await field.evaluate((e: HTMLInputElement) => e.validity.valueMissing)).toBe(true);
  await expect(field).toBeFocused();
  expect(visit.sent.slice(before), "nothing was sent").toEqual([]);
  await expect(visit.page).toHaveURL(url);
}

const wrongIsRefused = async (visit: Visit, username: string, password: string) => {
  const { page, causes } = visit;
  causes(/status of 401 .*\/api\/login/);
  await page.getByLabel("Username").fill(username);
  await page.getByLabel("Password").fill(password);
  await button(visit, "Sign in").click();
  const error = page.getByRole("main").getByRole("alert");
  await expect(error).toHaveText("Wrong username or password.");
  await expectPage(visit, "/", "Sensor console: sign in");
};

/** The case as the API knows it, which the page must show too. */
const truth = ({ api, caseId }: Visit) => send(api, `/cases/${caseId}`);

/** The top menu is on every page after sign-in. */
const menu = (page: string): Check[] => [
  {
    page,
    element: "link Fleet",
    says: page === "Fleet" ? "Stays on the fleet page, with its table" : "Opens the fleet page",
    run: async (visit) => {
      await opens("Fleet", "/sensors", "Fleet")(visit);
      await expect(visit.page.getByRole("table", { name: "Sensors" })).toBeVisible();
    },
  },
  {
    page,
    element: "link Audit",
    says: page === "Audit" ? "Stays on the audit log, with its table" : "Opens the audit log",
    run: async (visit) => {
      await opens("Audit", "/audit", "Audit log")(visit);
      await expect(visit.page.getByRole("table", { name: "Audit entries" })).toBeVisible();
    },
  },
  {
    page,
    element: "link Switch user",
    says: "Opens the sign-in page",
    run: opens("Switch user", "/", "Sensor console: sign in"),
  },
];

const SIGN_IN: Check[] = [
  {
    page: "Sign in",
    element: "field Username",
    says: "Takes text. Empty is refused, and nothing is sent. An unknown user is refused",
    run: async (visit) => {
      const field = visit.page.getByLabel("Username");
      await visit.page.getByLabel("Password").fill(PASSWORDS[visit.user]);
      await expectEmptyIsRefused(visit, field, button(visit, "Sign in"));
      await field.pressSequentially("nobody");
      await expect(field).toHaveValue("nobody");
      await wrongIsRefused(visit, "nobody", PASSWORDS[visit.user]);
    },
  },
  {
    page: "Sign in",
    element: "field Password",
    says: "Takes text and hides it. Empty is refused, and nothing is sent. A wrong one is refused",
    run: async (visit) => {
      const field = visit.page.getByLabel("Password");
      await expect(field).toHaveAttribute("type", "password");
      await visit.page.getByLabel("Username").fill(visit.user);
      await expectEmptyIsRefused(visit, field, button(visit, "Sign in"));
      await field.pressSequentially("wrong");
      await expect(field).toHaveValue("wrong");
      await wrongIsRefused(visit, visit.user, "wrong");
    },
  },
  {
    page: "Sign in",
    element: "button Sign in",
    says: "Signs in, and the fleet page shows the user and the role",
    run: async (visit) => {
      await visit.page.getByLabel("Username").fill(visit.user);
      await visit.page.getByLabel("Password").fill(PASSWORDS[visit.user]);
      await button(visit, "Sign in").click();
      await expectPage(visit, "/sensors", "Fleet");
    },
  },
];

const FLEET: Check[] = [
  ...menu("Fleet"),
  {
    page: "Fleet",
    element: `link ${NAME}`,
    says: "Opens the page of this sensor",
    run: opens(NAME, `/sensors/${ID}`, SENSOR_PAGE),
  },
  {
    page: "Fleet",
    element: `link ${other.name}`,
    says: "Opens the page of this sensor",
    run: opens(other.name, `/sensors/${other.id}`, `${other.name} (${other.id})`),
  },
];

const SENSOR: Check[] = [
  ...menu("Sensor"),
  {
    page: "Sensor",
    element: "link Files of this sensor",
    says: "Opens the files of this sensor",
    run: async (visit) => {
      await opens("Files of this sensor", `/sensors/${ID}/files`, `Files of ${ID}`)(visit);
      await expect(visit.page.getByRole("table", { name: "Files" })).toBeVisible();
    },
  },
  {
    page: "Sensor",
    element: "link Case N",
    says: "The latest case: opens that case, with its description",
    run: async (visit) => {
      const name = `Case ${visit.caseId}`;
      await opens(name, `/cases/${visit.caseId}`, name)(visit);
      const { description } = await truth(visit);
      await expect(new CasePage(visit.page).description).toHaveText(description);
    },
  },
  {
    page: "Sensor",
    element: "field Short description",
    user: "engineer",
    says: `Takes text, at most ${LONGEST} letters. Empty is refused, and nothing is sent. Only spaces are refused`,
    run: async (visit) => {
      const { page, causes } = visit;
      const field = page.getByLabel("Short description");
      const open = button(visit, "Open case");
      await expectEmptyIsRefused(visit, field, open);
      await field.pressSequentially("Is it right?");
      await expect(field).toHaveValue("Is it right?");
      await field.fill("");
      await field.focus();
      await page.keyboard.insertText("x".repeat(LONGEST + 1));
      await expect(field).toHaveValue("x".repeat(LONGEST));

      causes(/status of 422 .*\/api\/cases/);
      await field.fill("   ");
      await open.click();
      await expect(page.getByRole("main").getByRole("alert")).toContainText("description");
      await expect(page).toHaveURL(`/sensors/${ID}`);
      expect((await send(visit.api, `/sensors/${ID}`)).latest_case_id).toBe(visit.caseId);
    },
  },
  {
    page: "Sensor",
    element: "button Open case",
    user: "engineer",
    says: "Opens a new case with the typed description, and shows it",
    run: async (visit) => {
      const description = "Opened with the button";
      await visit.page.getByLabel("Short description").fill(description);
      await button(visit, "Open case").click();
      await visit.page.waitForURL("**/cases/*");
      const casePage = new CasePage(visit.page);
      expect(casePage.id()).toBeGreaterThan(visit.caseId);
      visit.caseId = casePage.id();
      await expectPage(visit, `/cases/${visit.caseId}`, `Case ${visit.caseId}`);
      await expect(casePage.state).toHaveText("○ Open");
      expect(await truth(visit)).toMatchObject({ description, sensor_id: ID, state: "open" });
    },
  },
];

const FILES: Check[] = [
  ...menu("Files"),
  {
    page: "Files",
    element: "link Back to the sensor",
    says: "Opens the page of this sensor",
    run: opens("Back to the sensor", `/sensors/${ID}`, SENSOR_PAGE),
  },
];

const WITH = "Round 1, with the runbook";
const WITHOUT = "Round 1, without the runbook";

/** Plays the chosen attempt, and looks at which one it was. */
async function playsAttempt(visit: Visit, name: string, state: string, id: string) {
  const casePage = new CasePage(visit.page);
  await casePage.play.click();
  await expect(casePage.state).toHaveText(state);
  await expect(casePage.attempt).toContainText(name);
  expect((await truth(visit)).attempt.id).toBe(id);
}

/** Approves one proposal, and nothing else. */
const approves = (number: number) => async (visit: Visit) => {
  const casePage = new CasePage(visit.page);
  const before = (await truth(visit)).proposals;
  await casePage.approve(number).click();
  await expect(casePage.state).toHaveText("→ Investigating");
  await expect(casePage.proposal(number)).toContainText("✓ Approved");
  await expect(casePage.approve(number)).toHaveCount(0);
  const { state, proposals } = await truth(visit);
  expect(state).toBe("investigating");
  expect(proposals).toEqual(
    before.map((one: any) => (one.number === number ? { ...one, approved: true } : one)),
  );
  expect(before.find((one: any) => one.number === number).approved).toBe(false);
};

const CASE: Check[] = [
  ...menu("Case"),
  {
    page: "Case",
    element: `link ${ID}`,
    says: "Opens the page of this sensor",
    run: opens(ID, `/sensors/${ID}`, SENSOR_PAGE),
  },
  {
    page: "Case",
    element: "status State",
    user: "engineer",
    says: "Shows the new state, and gets the focus after a button was pressed",
    run: async (visit) => {
      const casePage = new CasePage(visit.page);
      await casePage.play.click();
      await expect(casePage.state).toHaveText("! Waiting for approval");
      await expect(casePage.state).toBeFocused();
    },
  },
  {
    page: "Case",
    element: "status State",
    user: "viewer",
    says: "Shows the state. The Tab key does not stop on it",
    run: async (visit) => {
      const { state } = new CasePage(visit.page);
      await expect(state).toHaveText("○ Open");
      expect((await truth(visit)).state).toBe("open");
      expect(await state.evaluate((element: HTMLElement) => element.tabIndex)).toBe(-1);
    },
  },
  {
    page: "Case",
    element: `radio ${WITH}`,
    user: "engineer",
    says: "Can be chosen, and then Play plays this attempt",
    run: async (visit) => {
      const casePage = new CasePage(visit.page);
      await casePage.choice(WITH).check();
      await expect(casePage.choice(WITHOUT)).not.toBeChecked();
      await playsAttempt(visit, WITH, "↑ Escalated", "scripted-escalation");
    },
  },
  {
    page: "Case",
    element: `radio ${WITHOUT}`,
    user: "engineer",
    says: "Is chosen at first, can be chosen again, and then Play plays this attempt",
    run: async (visit) => {
      const casePage = new CasePage(visit.page);
      await expect(casePage.choice(WITHOUT)).toBeChecked();
      await casePage.choice(WITH).check();
      await casePage.choice(WITHOUT).check();
      await expect(casePage.choice(WITH)).not.toBeChecked();
      const id = "scripted-second-repair-works";
      await playsAttempt(visit, WITHOUT, "! Waiting for approval", id);
    },
  },
  {
    page: "Case",
    element: "button Play",
    user: "engineer",
    says: "Plays up to the first proposal, which waits for approval",
    run: async (visit) => {
      const casePage = new CasePage(visit.page);
      await casePage.play.click();
      await expect(casePage.state).toHaveText("! Waiting for approval");
      expect(await casePage.order()).toEqual(["1", "2", "Proposal 1"]);
      await expect(casePage.play).toHaveCount(0);
      const { state, steps } = await truth(visit);
      expect([state, steps.length]).toEqual(["waiting_for_approval", 2]);
    },
  },
  {
    page: "Case",
    element: "button Approve proposal 1",
    user: "engineer",
    says: "Approves this proposal and nothing else, and the case goes on",
    run: approves(1),
  },
  {
    page: "Case",
    element: "button Play on",
    user: "engineer",
    says: "Plays on up to the second proposal, which waits for approval",
    run: async (visit) => {
      const casePage = new CasePage(visit.page);
      await casePage.playOn.click();
      await expect(casePage.state).toHaveText("! Waiting for approval");
      await expect(casePage.proposal(2)).toContainText("! Waiting for approval");
      await expect(casePage.playOn).toHaveCount(0);
      const { state, steps } = await truth(visit);
      expect([state, steps.length]).toEqual(["waiting_for_approval", 5]);
    },
  },
  {
    page: "Case",
    element: "button Approve proposal 2",
    user: "engineer",
    says: "Approves this proposal and nothing else, and the case goes on",
    run: approves(2),
  },
];

const AUDIT: Check[] = [
  ...menu("Audit"),
  {
    page: "Audit",
    element: "link Case N",
    many: true,
    says: "Every one leads to the case in its text. The first and the last on the page were opened",
    run: async (visit) => {
      const { page } = visit;
      const cases = page.getByRole("link", { name: /^Case \d+$/ });
      const all = await cases.evaluateAll((links) =>
        links.map((each) => [each.textContent, each.getAttribute("href")]),
      );
      expect(all[0][0]).toBe(`Case ${visit.caseId}`);
      for (const [name, path] of all) expect(path).toBe(`/cases/${name!.split(" ")[1]}`);
      for (const [which, [name, path]] of [
        [cases.first(), all[0]],
        [cases.last(), all.at(-1)!],
      ] as const) {
        await which.click();
        await expectPage(visit, path!, name!);
        await expect(new CasePage(page).state).toBeVisible();
        await page.goBack();
        await expect(cases).toHaveCount(all.length);
      }
    },
  },
];

const ERROR: Check[] = [
  {
    page: "Error",
    element: "button Try again",
    says: "Reads the data again. It stays while the problem lasts, and then the page is back",
    run: async (visit) => {
      const { page } = visit;
      const problem = page.getByRole("heading", { level: 1, name: "This page has a problem" });
      const answer = page.waitForResponse("**/api/sensors");
      await button(visit, "Try again").click();
      await answer;
      await expect(problem).toBeVisible();

      await page.unrouteAll({ behavior: "wait" });
      await button(visit, "Try again").click();
      await expectPage(visit, "/sensors", "Fleet");
      await expect(link(visit, NAME)).toBeVisible();
      await expect(problem).toHaveCount(0);
    },
  },
];

export const CHECKS: Check[] = [
  ...SIGN_IN,
  ...FLEET,
  ...SENSOR,
  ...FILES,
  ...CASE,
  ...AUDIT,
  ...ERROR,
];
