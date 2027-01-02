import { expect, test } from "./fixtures";

import {
  ALL_OK,
  changeSettings,
  checks,
  deleteFile,
  diskFiles,
  files,
  maintenance,
  plant,
  putBackAfterEachTest,
  version,
  waitForStatus,
} from "./live";

const ID = "sensor-01";
putBackAfterEachTest(ID);

const upgrade = (to: string, force = false) =>
  maintenance(ID, "/upgrade", { version: to, force });

async function expectUpgraded(to: string) {
  expect(await upgrade(to)).toEqual({
    status: 200,
    body: { message: `${to} is installed and running.` },
  });
}

const PACKAGE = "updates/arc-sensor-1.1.0.pkg";
const LOCK = "updates/upgrade.lock";
const BLOCKERS = [
  {
    blocker: "damaged",
    reason: `the package ${PACKAGE} is damaged`,
    versions: { installed: "1.0.0", running: "1.0.0" },
    repair: async () => {
      await deleteFile(ID, PACKAGE);
      await expectUpgraded("1.1.0");
    },
    repaired: "1.1.0",
  },
  {
    blocker: "skipped",
    reason: "it needs 1.1.0, but 1.0.0 is running",
    versions: { installed: "1.0.0", running: "1.0.0" },
    repair: async () => {
      await expectUpgraded("1.1.0");
      await expectUpgraded("1.2.0");
    },
    repaired: "1.2.0",
  },
  {
    blocker: "interrupted",
    reason: "it was interrupted",
    versions: { installed: "1.1.0", running: "1.0.0" },
    repair: () => expectUpgraded("1.1.0"),
    repaired: "1.1.0",
  },
  {
    blocker: "lock",
    reason: `${LOCK} has locked upgrades since `,
    versions: { installed: "1.0.0", running: "1.0.0" },
    repair: async () => {
      await deleteFile(ID, LOCK);
      await expectUpgraded("1.1.0");
    },
    repaired: "1.1.0",
  },
];

for (const { blocker, reason, versions, repair, repaired } of BLOCKERS) {
  test(
    `upgrade blocked (${blocker}): the old version runs on until the repair`,
    { tag: ["@R2", "@R15"] },
    async ({ request }) => {
      plant("upgrade", ID, "--blocker", blocker);

      const state = await waitForStatus(request, ID, "degraded");
      expect(checks(state)).toEqual({ ...ALL_OK, version: "failed" });
      const [check] = state.checks.filter((each: any) => each.name === "version");
      expect(check.reading).toContain(reason);
      expect(await version(ID)).toMatchObject(versions);

      await repair();

      const healthy = await waitForStatus(request, ID, "healthy");
      expect(healthy.version).toBe(repaired);
      expect(await version(ID)).toMatchObject({
        installed: repaired,
        running: repaired,
        upgrade: null,
        skipped_checks: [],
      });
    },
  );
}

test(
  "force goes past a lock that somebody else left, and the sensor says so",
  { tag: "@R15" },
  async () => {
    plant("upgrade", ID, "--blocker", "lock");

    expect(await upgrade("1.1.0", true)).toEqual({
      status: 200,
      body: { message: "1.1.0 is installed and running." },
    });

    const state = await version(ID);
    expect(state).toMatchObject({ installed: "1.1.0", running: "1.1.0", upgrade: null });
    expect(state.skipped_checks[0]).toContain(`${LOCK} has locked upgrades since `);
    expect((await diskFiles(ID)).map((file: any) => file.path)).not.toContain(LOCK);
  },
);

test(
  "force on a full disk leaves a half-finished upgrade, and a roll back ends it",
  { tag: "@R15" },
  async ({ request }) => {
    plant("disk", ID);
    const refused = await upgrade("1.1.0");
    expect(refused.status).toBe(409);
    expect(refused.body.error).toMatch(/ of the disk is free.* 1\.0\.0 keeps running\.$/);

    const forced = await upgrade("1.1.0", true);

    expect(forced).toEqual({
      status: 409,
      body: {
        error:
          "The upgrade to 1.1.0 is unfinished: the disk ran out of space. " +
          "1.1.0 is installed, but 1.0.0 is still running.",
      },
    });
    expect(await version(ID)).toMatchObject({ installed: "1.1.0", running: "1.0.0" });
    await expect
      .poll(async () => checks(await waitForStatus(request, ID, "degraded")), {
        timeout: 20_000,
      })
      .toEqual({ ...ALL_OK, disk: "failed", version: "failed" });

    // The label can hide the version, but not the failed check.
    await changeSettings(ID, { version_label: "2.0.0" });
    expect(await version(ID)).toMatchObject({ installed: "1.1.0", shown: "2.0.0" });

    const { status, body } = await maintenance(ID, "/rollback", {});
    expect(status).toBe(200);
    expect(body.message).toContain("1.0.0 is installed and running.");
    expect(await version(ID)).toMatchObject({
      installed: "1.0.0",
      running: "1.0.0",
      upgrade: null,
    });
  },
);

test(
  "from 0.9.0: the scores are wrong until the upgrade to 1.0.0 is finished",
  { tag: ["@R10", "@R11", "@R15"] },
  async ({ request }) => {
    const NAME = "impeller-design.enc";
    const score = async () => {
      const file = (await files(request, ID)).find((each) => each.name === NAME);
      return [file.entropy, file.alert];
    };
    expect(await score()).toEqual([8, "high_entropy"]);

    plant("upgrade", ID, "--start-version", "0.9.0", "--blocker", "interrupted");

    await waitForStatus(request, ID, "degraded");
    expect(await version(ID)).toMatchObject({ installed: "1.0.0", running: "0.9.0" });
    const [entropy, alert] = await score();
    expect(entropy).toBeGreaterThanOrEqual(7.15);
    expect(entropy).toBeLessThanOrEqual(7.2);
    expect(alert).toBeNull();
    // The upgrade is half finished, and no setting helps.
    await changeSettings(ID, { entropy_mode: "per_piece" });
    await changeSettings(ID, { entropy_mode: "whole_file" });

    await expectUpgraded("1.0.0");

    await waitForStatus(request, ID, "healthy");
    expect(await version(ID)).toMatchObject({ installed: "1.0.0", running: "1.0.0" });
    expect(await score()).toEqual([8, "high_entropy"]);
    expect((await diskFiles(ID)).map((file: any) => file.path)).toContain(
      "updates/arc-sensor-1.0.0.pkg",
    );
  },
);
