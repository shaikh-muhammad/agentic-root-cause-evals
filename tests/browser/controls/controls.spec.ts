import { signIn, USERS } from "../../api/session";
import { expect, test } from "../fixtures";
import { type Check, CHECKS } from "./checks";
import { findControls } from "./find";
import { type State, STATES, type Visit } from "./states";

/** One line of report/ui-coverage.md, which "make report" writes from the saved results. */
type Row = {
  page: string;
  element: string;
  user: string;
  says: string;
  states: string[];
  why: string | null;
};

// All of it is on a page that only reads.
const MAY_SEE = /^(link .+|status State|button Try again)$/;
const inShort = (error: unknown) =>
  String((error as Error).message ?? error).replace(/\x1b\[\d*m/g, "").split("\nCall log")[0];

for (const { username: user } of USERS) {
  test(
    `every control of the console is found and used, as the ${user}`,
    { tag: "@R1" },
    async ({ api, page, signInPage }, testInfo) => {
      test.setTimeout(300_000);
      // So that one control that does not work cannot use up the time of the others.
      page.setDefaultTimeout(10_000);
      await signIn(api, "engineer");

      const rows: Row[] = [];
      const problems: string[] = [];
      let errors: string[] = [];
      let caused: RegExp[] = [];
      const visit: Visit = {
        page,
        api,
        user,
        caseId: 0,
        sent: [],
        causes: (error) => caused.push(error),
      };
      page.on("console", (message) => {
        if (message.type() === "error") errors.push(`${message.text()} ${message.location().url}`);
      });
      page.on("pageerror", (error) => errors.push(`not caught: ${error}`));
      page.on("request", (request) => {
        const { pathname } = new URL(request.url());
        if (request.method() !== "GET") visit.sent.push(`${request.method()} ${pathname}`);
      });

      /** Opens the state new, does this there, and returns what was wrong, if anything. */
      async function at(state: State, action: () => Promise<void>): Promise<string | null> {
        errors = [];
        caused = [];
        const wrong: string[] = [];
        try {
          await state.open(visit);
          await action();
        } catch (error) {
          wrong.push(inShort(error));
        }
        // Nothing of this page can come later.
        await page.unrouteAll({ behavior: "ignoreErrors" });
        await page.goto("about:blank");
        const others = errors.filter((text) => !caused.some((cause) => cause.test(text)));
        for (const text of new Set(others)) wrong.push(`An error in the browser console: ${text}`);
        for (const cause of caused) {
          if (!errors.some((text) => cause.test(text))) wrong.push(`No error like ${cause} came`);
        }
        return wrong.length > 0 ? wrong.join(" | ") : null;
      }

      await signInPage.signIn(user);
      const mine = CHECKS.filter((check) => (check.user ?? user) === user);
      const rowOf = ({ page, element }: { page: string; element: string }) =>
        rows.find((row) => row.page === page && row.element === element);

      for (const state of STATES) {
        const place = `${state.page}, ${state.name}`;
        await test.step(place, async () => {
          let found: Awaited<ReturnType<typeof findControls>> = [];
          const wrong = await at(state, async () => {
            found = await findControls(page);
          });
          if (wrong) problems.push(`${place}: ${wrong}`);

          for (const { element, count } of found) {
            const here = { page: state.page, element };
            if (user === "viewer" && state.page !== "Sign in" && !MAY_SEE.test(element)) {
              problems.push(`${place}: the viewer sees "${element}"`);
            }
            const check = mine.find((one) => one.page === here.page && one.element === element);
            if (count > 1 && !check?.many) {
              problems.push(`${place}: "${element}" is there ${count} times`);
            }
            const known = rowOf(here);
            if (known) {
              known.states.push(state.name);
              continue;
            }
            const why = check
              ? await test.step(element, () => at(state, () => check.run(visit)))
              : "It has no check";
            const says = check?.says ?? "Nothing";
            rows.push({ ...here, user, says, states: [state.name], why });
          }
        });
      }

      // A check that is never used would look as if its control was still there.
      for (const { page, element, says } of mine.filter((check: Check) => !rowOf(check))) {
        rows.push({ page, element, user, says, states: [], why: "It is on no page" });
      }
      if (user === "viewer") {
        const changes = visit.sent.filter((request) => request !== "POST /api/login");
        if (changes.length > 0) problems.push(`The viewer's pages sent ${changes.join(", ")}`);
      }

      await testInfo.attach("controls", {
        body: JSON.stringify({ user, rows, problems }),
        contentType: "application/json",
      });
      const failed = rows
        .filter((row) => row.why)
        .map((row) => `${row.page}, "${row.element}": ${row.why}`);
      expect([...failed, ...problems], "what is wrong with the controls").toEqual([]);
    },
  );
}
