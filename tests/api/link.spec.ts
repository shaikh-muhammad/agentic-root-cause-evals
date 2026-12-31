import { readFileSync } from "node:fs";

import { settle } from "./clock";
import { expect, test } from "./fixtures";

import {
  ALL_OK,
  allLogs,
  changeSettings,
  checks,
  expectOffline,
  files,
  health,
  maintenance,
  notSent,
  plant,
  putBackAfterEachTest,
  sensor,
  waitForStatus,
} from "./live";

const ID = "sensor-01";
putBackAfterEachTest(ID);

/** Neither of these is a repair. */
async function restartAndShowAsUp() {
  for (const service of ["analysis", "reporter"]) {
    expect((await maintenance(ID, "/restart", { service })).status).toBe(200);
  }
  await changeSettings(ID, { link_shown_as: "up" });
  expect(checks(await health(ID))).toEqual(ALL_OK);
}

test(
  "link down: the sensor goes offline, and no repair helps",
  { tag: "@R2" },
  async ({ request }) => {
    const wentDown = async () =>
      (await allLogs(ID)).filter((log: any) => log.message === "the link went down").length;
    const earlier = await wentDown();

    plant("connection", ID);
    await expectOffline(request, ID, /: the link is down$/);
    expect(checks(await health(ID))).toEqual({ ...ALL_OK, link: "failed" });
    const before = (await notSent(ID)).length;

    await restartAndShowAsUp();

    await settle();
    // The restarted service finds the same problem.
    await expect.poll(async () => (await notSent(ID)).length).toBe(before + 1);
    await expectOffline(request, ID, /: the link is down$/);
    expect(await wentDown()).toBe(earlier + 1);
    expect(readFileSync(`/hardware/${ID}`, "utf8")).toBe("down");
  },
);

test(
  "loose link: files arrive incomplete, reports still arrive, and no repair helps",
  { tag: ["@R2", "@R9"] },
  async ({ request }) => {
    const incomplete = async () =>
      (await files(request, ID)).filter((file) => file.name === "shift-log.txt");
    // Pieces 4, 8 and 12 of 12 are lost, every time.
    const LOST = { complete: false, entropy: null, size: 9 * 4096 };

    plant("connection", ID, "--link", "loose");
    await settle();
    // A report can leave after the link got loose and before the file arrived.
    await expect.poll(incomplete, { timeout: 20_000 }).toMatchObject([LOST]);
    const state = await sensor(request, ID);
    expect(state.status).toBe("degraded");
    expect(checks(state)).toEqual({ ...ALL_OK, link: "failed" });
    expect(state.logs.map((log: any) => log.message)).toContain(
      "receive errors on the link, first from 10.20.0.11",
    );

    await restartAndShowAsUp();

    // It looks healthy, but the next file is incomplete too.
    await waitForStatus(request, ID, "healthy");
    plant("connection", ID, "--link", "loose");
    await settle();
    await expect.poll(incomplete, { timeout: 20_000 }).toMatchObject([LOST, LOST]);
    expect((await sensor(request, ID)).status).toBe("healthy");
  },
);
