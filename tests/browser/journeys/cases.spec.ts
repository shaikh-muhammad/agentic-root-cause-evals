import { readFileSync } from "node:fs";
import { join } from "node:path";

import { signIn } from "../../api/session";
import { expect, ID, SCRIPTED, send, test, utc, UTC } from "../fixtures";

function saved(id: string) {
  const file = join(__dirname, "../../fixtures/attempts", `${id}.json`);
  return JSON.parse(readFileSync(file, "utf8"));
}

/** What the page must show as the result of each step. */
const results = (attempt: any, count?: number) =>
  attempt.steps.slice(0, count).map((step: any) => utc(step.result));

test(
  "a first repair fails, a second works, and the audit page has every action",
  { tag: ["@R5", "@R6"] },
  async ({ api: _, signInPage, sensorPage, casePage, auditPage }) => {
    const attempt = saved("scripted-second-repair-works");
    await signInPage.signIn("engineer");
    await sensorPage.open(ID);
    await sensorPage.openCase("Entropy looks too low");
    await expect(casePage.state).toHaveText("○ Open");
    await expect(casePage.description).toHaveText("Entropy looks too low");
    await expect(casePage.attempts.getByText(SCRIPTED)).toHaveCount(2);
    await expect(casePage.choice("Round 1, without the runbook")).toBeChecked();

    await casePage.play.click();
    await expect(casePage.state).toHaveText("! Waiting for approval");
    await expect(casePage.state).toBeFocused();
    await expect(casePage.attempt).toHaveText(`Round 1, without the runbook ${SCRIPTED}`);
    expect(await casePage.order()).toEqual(["1", "2", "Proposal 1"]);
    expect(await casePage.stepResults()).toEqual(results(attempt, 2));
    await expect(casePage.proposal(1)).toContainText(
      'restart_service {"service":"analysis"}',
    );

    await casePage.approve(1).click();
    await expect(casePage.state).toHaveText("→ Investigating");
    await expect(casePage.proposal(1)).toContainText("✓ Approved");
    await casePage.playOn.click();
    await expect(casePage.state).toHaveText("! Waiting for approval");
    expect(await casePage.order()).toEqual([
      "1", "2", "Proposal 1", "3", "4", "5", "Proposal 2",
    ]);

    await casePage.approve(2).click();
    await expect(casePage.proposal(2)).toContainText("✓ Approved");
    await expect(casePage.report).toBeHidden();
    await casePage.playOn.click();
    await expect(casePage.state).toHaveText("✓ Resolved");
    expect(await casePage.stepResults()).toEqual(results(attempt));
    for (const text of [
      SCRIPTED,
      "Fixed",
      "Wrong entropy",
      "Repair",
      'change_setting {"entropy_mode":"whole_file"}',
      "log-0007, file-0002 ✓ Verified",
    ]) {
      await expect(casePage.report).toContainText(text);
    }
    await expect(casePage.playOn).toBeHidden();

    const id = casePage.id();
    await auditPage.open();
    const rows = await auditPage.rowsOfCase(id);
    expect(rows.map(([, who, what]) => `${who}: ${what}`)).toEqual([
      "engineer: Case resolved",
      "engineer: Playback continued",
      "engineer: Repair approved",
      "agent: Repair proposed",
      "engineer: Playback continued",
      "engineer: Repair approved",
      "agent: Repair proposed",
      "engineer: Playback started",
      "engineer: Case opened",
    ]);
    for (const [time] of rows) expect(time).toMatch(UTC);
    expect(rows.at(-1)![4]).toBe(`${ID}: Entropy looks too low`);
  },
);

test(
  "the escalation example ends as Escalated and says what to check first",
  { tag: "@R5" },
  async ({ api: _, signInPage, sensorPage, casePage }) => {
    const attempt = saved("scripted-escalation");
    await signInPage.signIn("engineer");
    await sensorPage.open(ID);
    await sensorPage.openCase("Entropy looks too low");

    await casePage.choice("Round 1, with the runbook").check();
    await casePage.play.click();

    await expect(casePage.state).toHaveText("↑ Escalated");
    await expect(casePage.attempt).toHaveText(`Round 1, with the runbook ${SCRIPTED}`);
    expect(await casePage.stepResults()).toEqual(results(attempt));
    for (const text of [SCRIPTED, "Handed over", attempt.report.check_first]) {
      await expect(casePage.report).toContainText(text);
    }
  },
);

test(
  "the no-fault example ends as No fault found",
  { tag: "@R5" },
  async ({ api: _, signInPage, sensorPage, casePage }) => {
    const attempt = saved("scripted-no-fault");
    await signInPage.signIn("engineer");
    await sensorPage.open("sensor-02");
    await sensorPage.openCase("A routine check");

    await casePage.play.click();

    await expect(casePage.state).toHaveText("✓ No fault found");
    expect(await casePage.stepResults()).toEqual(results(attempt));
    await expect(casePage.report).toContainText(SCRIPTED);
    await expect(casePage.report).toContainText("No fault");
  },
);

test(
  "when somebody else approved first, the page says so and shows the new state",
  { tag: "@R5" },
  async ({ api, signInPage, casePage }) => {
    await signIn(api, "engineer");
    const { id } = await send(api, "/cases", { sensor_id: ID, description: "Two people" });
    await send(api, `/cases/${id}/investigate`, {});
    await signInPage.signIn("engineer");
    await casePage.open(id);
    await expect(casePage.approve(1)).toBeVisible();
    await send(api, `/cases/${id}/approve`, { proposal: 1 });

    await casePage.approve(1).click();

    await expect(casePage.error).toHaveText(
      "This is not possible while the case is investigating.",
    );
    await expect(casePage.state).toHaveText("→ Investigating");
    await expect(casePage.approve(1)).toBeHidden();
  },
);
