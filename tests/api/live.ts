import { execFileSync } from "node:child_process";

import { type APIRequestContext, expect } from "@playwright/test";

import { signIn } from "./session";

/** Calls a sensor's maintenance service, which only this container can reach. */
export async function maintenance(id: string, path: string, body?: object) {
  const response = await fetch(`http://${id}-maintenance:9000${path}`, {
    method: body ? "POST" : "GET",
    body: body && JSON.stringify(body),
  });
  return { status: response.status, body: (await response.json()) as any };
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
export const changeSettings = (id: string, body: object) => change(id, "/settings", body);
export const deleteFile = (id: string, path: string) => change(id, "/delete", { path });

/** Runs a script from cases/. */
export function runCase(script: string, ...args: string[]): string {
  return execFileSync("python", [`cases/${script}`, ...args], {
    cwd: "/work",
    encoding: "utf8",
  });
}

export const plant = (fault: string, id: string) =>
  runCase("plant_fault.py", "--fault", fault, "--sensor", id);

export const sensor = async (request: APIRequestContext, id: string) =>
  (await request.get(`/sensors/${id}`)).json();

/** Waits until a report shows this status. */
export async function waitForStatus(
  request: APIRequestContext,
  id: string,
  status: string,
) {
  await expect
    .poll(async () => (await sensor(request, id)).status, {
      message: `${id} becomes ${status}`,
      timeout: 20_000,
    })
    .toBe(status);
  return sensor(request, id);
}

export async function remember(id: string) {
  const files: { path: string }[] = await diskFiles(id);
  return { settings: await settings(id), paths: files.map((file) => file.path) };
}

/**
 * Puts a sensor back: its settings, and no files that a test added. The totals that
 * only grow stay as they are.
 */
export async function putBack(
  request: APIRequestContext,
  id: string,
  before: Awaited<ReturnType<typeof remember>>,
) {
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
