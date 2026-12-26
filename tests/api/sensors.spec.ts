import { expect, test } from "@playwright/test";

import { signIn, waitForNewReport } from "./session";

const SENSORS = [
  { id: "sensor-01", name: "Wing Factory" },
  { id: "sensor-02", name: "Engine Test Center" },
];
const HEALTHY = {
  status: "healthy",
  disk_used_percent: 2,
  // Other tests can add to this total, and nothing ever resets it.
  dropped_total: expect.any(Number),
  dropped_recent: 0,
};
const UTC = /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/;

test("the fleet list shows both sensors, both healthy", { tag: "@R2" }, async ({ request }) => {
  await signIn(request);
  for (const { id } of SENSORS) await waitForNewReport(request, id);

  const response = await request.get("/sensors");

  expect(response.status()).toBe(200);
  expect(await response.json()).toEqual(
    SENSORS.map((sensor) => ({
      ...sensor,
      ...HEALTHY,
      version: "1.0.0",
      last_report_at: expect.stringMatching(UTC),
    })),
  );
});

for (const { id, name } of SENSORS) {
  test(`${id} shows its checks, and its recent logs in UTC`, async ({ request }) => {
    await signIn(request);
    await waitForNewReport(request, id);

    const sensor = await (await request.get(`/sensors/${id}`)).json();

    expect(sensor).toEqual({
      id,
      name,
      ...HEALTHY,
      version: "1.0.0",
      last_report_at: expect.stringMatching(UTC),
      checks: [
        { name: "disk", result: "ok", reading: "2% used" },
        {
          name: "dropped traffic",
          result: "ok",
          reading: `0 pieces in the last 5 minutes, ${sensor.dropped_total} in total`,
        },
        { name: "version", result: "ok", reading: "1.0.0" },
        {
          name: "certificate",
          result: "ok",
          reading: expect.stringMatching(/^valid until \d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/),
        },
        { name: "link", result: "ok", reading: "up" },
      ],
      connection_verified: true,
      missed_files: expect.any(Number),
      limited_pieces: expect.any(Number),
      logs: expect.any(Array),
      latest_case_id: sensor.latest_case_id,
    });
    // Null, unless another test has already opened a case.
    expect(sensor.latest_case_id === null || sensor.latest_case_id > 0).toBe(true);
    for (const log of sensor.logs) {
      expect(log).toEqual({
        id: expect.stringMatching(/^log-\d{4,}$/),
        time: expect.stringMatching(UTC),
        level: expect.stringMatching(/^(INFO|WARNING)$/),
        message: expect.any(String),
      });
    }
    expect(sensor.logs.length).toBeGreaterThan(0);
  });
}

test("an unknown sensor gets 404", { tag: "@R8" }, async ({ request }) => {
  await signIn(request);

  for (const path of ["/sensors/sensor-99", "/sensors/sensor-99/files"]) {
    const response = await request.get(path);

    expect(response.status()).toBe(404);
    expect(await response.json()).toEqual({
      error: "not_found",
      message: "There is no such sensor.",
      details: [],
    });
  }
});

test(
  "the OpenAPI file describes the endpoints and one error format",
  { tag: ["@R7", "@R8"] },
  async ({ request }) => {
    const openapi = await (await request.get("/openapi.json")).json();

    // The sensors' intake must not appear here.
    expect(Object.keys(openapi.paths).sort()).toEqual([
      "/audit",
      "/cases",
      "/cases/{case_id}",
      "/cases/{case_id}/approve",
      "/cases/{case_id}/investigate",
      "/cases/{case_id}/report",
      "/health",
      "/login",
      "/sensors",
      "/sensors/{sensor_id}",
      "/sensors/{sensor_id}/files",
    ]);
    const errors: string[] = [];
    for (const [path, methods] of Object.entries<Record<string, any>>(openapi.paths)) {
      for (const operation of Object.values(methods)) {
        for (const [status, answer] of Object.entries<any>(operation.responses)) {
          if (status.startsWith("2")) continue;
          errors.push(`${status} ${path}`);
          expect(answer.content["application/json"].schema).toEqual({
            $ref: "#/components/schemas/Error",
          });
        }
      }
    }
    expect(errors).toEqual(
      expect.arrayContaining([
        "401 /login",
        "422 /login",
        "401 /sensors",
        "401 /sensors/{sensor_id}",
        "404 /sensors/{sensor_id}",
        "401 /sensors/{sensor_id}/files",
        "404 /sensors/{sensor_id}/files",
        "401 /audit",
        "403 /cases",
        "404 /cases/{case_id}",
        "404 /cases/{case_id}/report",
        "403 /cases/{case_id}/investigate",
        "409 /cases/{case_id}/investigate",
        "403 /cases/{case_id}/approve",
        "409 /cases/{case_id}/approve",
      ]),
    );
  },
);

test("the public address does not accept reports", async ({ request }) => {
  const response = await request.post("/reports", { data: {} });

  expect(response.status()).toBe(404);
  expect(await response.json()).toEqual({
    error: "not_found",
    message: "Not Found",
    details: [],
  });
});
