import { existsSync, readFileSync, renameSync, rmSync, writeFileSync } from "node:fs";

import { type APIRequestContext, expect } from "@playwright/test";

import { settle } from "./clock";
import { test } from "./fixtures";
import { note } from "./record";
import { runScript } from "./scripts";
import { signIn, waitForNewReport } from "./session";

/** Calls a sensor's maintenance service, which only this container can reach. */
export async function maintenance(id: string, path: string, body?: object) {
  const response = await fetch(`http://${id}-maintenance:9000${path}`, {
    method: body ? "POST" : "GET",
    body: body && JSON.stringify(body),
  });
  const status = response.status;
  const answer = (await response.json()) as any;
  const method = body ? "POST" : "GET";
  note({ service: "maintenance", method, path: `${id}${path}`, sent: body, status, answer });
  return { status, body: answer };
}

async function read(id: string, path: string) {
  const answer = await maintenance(id, path);
  expect(answer.status, path).toBe(200);
  return answer.body;
}

async function change(id: string, path: string, body: object) {
  expect((await maintenance(id, path, body)).status, JSON.stringify(body)).toBe(200);
}

export const settings = (id: string) => read(id, "/settings");
export const health = (id: string) => read(id, "/health");
export const diskFiles = (id: string) => read(id, "/files");
export const allLogs = (id: string) => read(id, "/logs?lines=999999999");
export const version = (id: string) => read(id, "/version");
export const certificate = (id: string) => read(id, "/certificate");
export const traffic = (id: string) => read(id, "/traffic");
export const changeSettings = (id: string, body: object) => change(id, "/settings", body);
export const deleteFile = (id: string, path: string) => change(id, "/delete", { path });

export const runCase = runScript;

export const plant = (fault: string, id: string, ...options: string[]) =>
  runCase("plant_fault.py", "--fault", fault, "--sensor", id, ...options);

export const sensor = async (request: APIRequestContext, id: string) =>
  (await request.get(`/sensors/${id}`)).json();

/** Waits until a report shows this status. */
export async function waitForStatus(
  request: APIRequestContext,
  id: string,
  status: string,
) {
  await settle();
  await expect
    .poll(async () => (await sensor(request, id)).status, {
      message: `${id} becomes ${status}`,
      timeout: 20_000,
    })
    .toBe(status);
  return sensor(request, id);
}

/** The result of each check, by name. */
export const checks = (state: any) =>
  Object.fromEntries(state.checks.map((check: any) => [check.name, check.result]));

export const ALL_OK = {
  disk: "ok",
  "dropped traffic": "ok",
  version: "ok",
  certificate: "ok",
  link: "ok",
};

export async function files(request: APIRequestContext, id: string): Promise<any[]> {
  return (await request.get(`/sensors/${id}/files`)).json();
}

/** The lines in which the sensor says why a report was not sent. */
export const notSent = async (id: string): Promise<string[]> =>
  (await allLogs(id))
    .map((log: any) => log.message)
    .filter((message: string) => message.startsWith("report not sent: "));

/** The last thing the sensor said about its reports. A problem that is over is not it. */
const lastAboutReports = async (id: string): Promise<string | undefined> =>
  (await allLogs(id))
    .map((log: any) => log.message)
    .filter((message: string) => /^report(s are sent again$| not sent: )/.test(message))
    .at(-1);

/**
 * Waits until the sensor has logged this reason, and then moves the clock past the 60
 * seconds. The other sensor reports again, so only this one stays offline.
 */
export async function expectOffline(
  request: APIRequestContext,
  id: string,
  reason: RegExp,
) {
  await settle();
  await expect.poll(() => lastAboutReports(id), { timeout: 20_000 }).toMatch(reason);
  runCase("case_clock.py", "move", "60");
  const other = id === "sensor-01" ? "sensor-02" : "sensor-01";
  await waitForStatus(request, other, "healthy");
  expect((await sensor(request, id)).status).toBe("offline");
}

/** Renamed into place, so a sensor never reads half a file. */
export function replaceFile(path: string, text: string) {
  writeFileSync(`${path}.new`, text);
  renameSync(`${path}.new`, path);
}

/** What only the planting code can change: files outside the sensor's own reach. */
const planted = (id: string) => [
  `/hardware/${id}`,
  `/certificates/${id}/certificate.pem`,
  `/certificates/${id}/authority.pem`,
  `/sensors/${id}/program/versions.json`,
];

export async function remember(id: string) {
  const files: { path: string }[] = await diskFiles(id);
  return {
    settings: await settings(id),
    paths: files.map((file) => file.path),
    planted: planted(id).map((path) =>
      existsSync(path) ? readFileSync(path, "utf8") : null,
    ),
  };
}

/**
 * Puts a sensor back: its settings, link, certificate and version, and no files that a
 * test added. The totals that only grow stay as they are.
 */
export async function putBack(
  request: APIRequestContext,
  id: string,
  before: Awaited<ReturnType<typeof remember>>,
) {
  if ((await version(id)).upgrade) await change(id, "/rollback", {});
  planted(id).forEach((path, n) => {
    const text = before.planted[n];
    if (text === null) rmSync(path, { force: true });
    else if (readFileSync(path, "utf8") !== text) replaceFile(path, text);
  });
  await changeSettings(id, before.settings);
  for (const { path } of await diskFiles(id)) {
    if (!before.paths.includes(path)) await deleteFile(id, path);
  }
  // Past the 5-minute window. It also makes every older report count as offline, so
  // a healthy status below can only come from a new report.
  runCase("case_clock.py", "move", "301");
  await signIn(request);
  for (const each of ["sensor-01", "sensor-02"]) {
    await waitForStatus(request, each, "healthy");
  }
  expect(await remember(id)).toEqual(before);
}

/** Every test in the file starts from a healthy sensor, and puts it back. */
export function putBackAfterEachTest(id: string) {
  test.describe.configure({ timeout: 90_000 });
  let before: Awaited<ReturnType<typeof remember>>;
  let isFirst = true;

  test.beforeEach(async ({ request }) => {
    before = await remember(id);
    await signIn(request);
    // Later tests start after putBack, which has already waited for one.
    if (isFirst) await waitForNewReport(request, id);
    isFirst = false;
    expect((await sensor(request, id)).status).toBe("healthy");
  });

  test.afterEach(async ({ request }) => {
    // Nothing the sensor holds may say that a fault was planted.
    const held = [allLogs, diskFiles, version, certificate, settings, traffic];
    const text = JSON.stringify(await Promise.all(held.map((read) => read(id))));
    expect.soft(text).not.toMatch(/fault|plant|break/i);
    await putBack(request, id, before);
  });
}
