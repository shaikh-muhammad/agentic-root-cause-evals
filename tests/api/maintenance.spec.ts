import { expect, test } from "@playwright/test";

import { allLogs, diskFiles, health, maintenance, settings } from "./live";
import { signIn, waitForNewReport } from "./session";

const ID = "sensor-02";

test("restarting both services loses nothing and replays nothing", async ({ request }) => {
  await signIn(request);
  const state = async () => ({
    files: await diskFiles(ID),
    settings: await settings(ID),
    health: await health(ID),
  });
  const before = await state();
  const logs = await allLogs(ID);

  for (const service of ["analysis", "reporter"]) {
    expect((await maintenance(ID, "/restart", { service })).status).toBe(200);
  }
  await waitForNewReport(request, ID);

  expect(await state()).toEqual(before);
  const after: { message: string }[] = await allLogs(ID);
  expect(after.slice(0, logs.length)).toEqual(logs);
  expect(after.slice(logs.length).map((log) => log.message)).toEqual([
    "service analysis restarted",
    "service reporter restarted",
  ]);
  const replays = after.filter((log) => log.message.startsWith("replay finished"));
  expect(replays).toHaveLength(1);
});

test("a path outside the sensor's disk is refused and nothing changes", async () => {
  const before = [await diskFiles(ID), await allLogs(ID), await settings(ID)];

  for (const path of [
    "../state/state.db",
    "../inbox",
    "debug/../../state/state.db",
    "/data/state/state.db",
    "/data/disk/files/file-0001.bin",
    "/etc/passwd",
  ]) {
    const answer = await maintenance(ID, "/delete", { path });
    expect(answer.status, path).toBe(422);
  }

  expect([await diskFiles(ID), await allLogs(ID), await settings(ID)]).toEqual(before);
});
