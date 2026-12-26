import { signIn } from "../../api/session";
import { expect, ID, send, test } from "../fixtures";

test(
  "the viewer sees everything, but no button to open, play or approve",
  { tag: "@R1" },
  async ({ api, page, signInPage, fleetPage, sensorPage, filesPage, casePage, auditPage }) => {
    // An engineer has one case in each situation where a button could appear.
    await signIn(api, "engineer");
    const open = async () =>
      (await send(api, "/cases", { sensor_id: ID, description: "For the viewer" })).id;
    const investigate = (id: number, body = {}) =>
      send(api, `/cases/${id}/investigate`, body);
    const [unplayed, waiting, investigating, ended] = [
      await open(),
      await open(),
      await open(),
      await open(),
    ];
    await investigate(waiting);
    await investigate(investigating);
    await send(api, `/cases/${investigating}/approve`, { proposal: 1 });
    await investigate(ended, { attempt: "scripted-escalation" });
    const noButtons = () => expect(page.getByRole("button")).toHaveCount(0);

    await signInPage.signIn("viewer");
    await expect(fleetPage.table).toBeVisible();
    await noButtons();

    await sensorPage.open(ID);
    await expect(sensorPage.check("Disk")).toBeVisible();
    await expect(sensorPage.latestCase).toContainText("For the viewer");
    await expect(sensorPage.description).toHaveCount(0);
    await noButtons();

    await sensorPage.openFiles();
    await expect(filesPage.row("impeller-design.enc")).toBeVisible();
    await noButtons();

    await casePage.open(unplayed);
    await expect(casePage.attempts).toContainText("Round 1, without the runbook");
    await expect(casePage.attempts.getByRole("radio")).toHaveCount(0);
    await noButtons();

    await casePage.open(waiting);
    await expect(casePage.proposal(1)).toContainText("! Waiting for approval");
    await noButtons();

    await casePage.open(investigating);
    await expect(casePage.state).toHaveText("→ Investigating");
    await noButtons();

    await casePage.open(ended);
    await expect(casePage.report).toContainText("Handed over");
    await noButtons();

    await auditPage.open();
    expect(await auditPage.rowsOfCase(ended)).toHaveLength(3);
    await noButtons();
  },
);
