import { type APIRequestContext, expect } from "@playwright/test";

import { passTime } from "./clock";

export const USERS = [
  { username: "engineer", password: "engineer-demo", role: "engineer" },
  { username: "viewer", password: "viewer-demo", role: "viewer" },
];

/** Signs in. The request context keeps the session cookie for later calls. */
export async function signIn(request: APIRequestContext, username = "viewer") {
  const user = USERS.find((candidate) => candidate.username === username)!;
  const response = await request.post("/login", {
    data: { username: user.username, password: user.password },
  });
  expect(response.status()).toBe(200);
}

/** Reads one sensor's last report time, or null before its first report. */
async function lastReport(request: APIRequestContext, sensorId: string) {
  const response = await request.get(`/sensors/${sensorId}`);
  return response.ok() ? (await response.json()).last_report_at : null;
}

/**
 * Waits for a report that arrives after this call. Saved reports outlive a rebuilt
 * sensor, so without this a test could read the numbers of the previous build.
 */
export async function waitForNewReport(request: APIRequestContext, sensorId: string) {
  const before = await lastReport(request, sensorId);
  await passTime(1); // With a held clock, nothing arrives by itself.
  await expect
    .poll(
      async () => {
        const now = await lastReport(request, sensorId);
        return now !== null && now !== before;
      },
      { message: `${sensorId} sends a new report`, timeout: 20_000 },
    )
    .toBe(true);
}
