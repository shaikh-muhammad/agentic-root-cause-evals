import { expect, test } from "@playwright/test";

import { signIn, waitForNewReport } from "./session";

const SENSORS = [
  { id: "sensor-01", name: "Wing Factory" },
  { id: "sensor-02", name: "Engine Test Center" },
];
const UTC = /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/;

test("the fleet list shows both sensors", async ({ request }) => {
  await signIn(request);
  for (const { id } of SENSORS) await waitForNewReport(request, id);

  const response = await request.get("/sensors");

  expect(response.status()).toBe(200);
  expect(await response.json()).toEqual(
    SENSORS.map((sensor) => ({
      ...sensor,
      version: "1.0.0",
      last_report_at: expect.stringMatching(UTC),
    })),
  );
});

for (const { id, name } of SENSORS) {
  test(`${id} shows its recent logs in UTC`, async ({ request }) => {
    await signIn(request);
    await waitForNewReport(request, id);

    const sensor = await (await request.get(`/sensors/${id}`)).json();

    expect(sensor).toEqual({
      id,
      name,
      version: "1.0.0",
      last_report_at: expect.stringMatching(UTC),
      logs: expect.any(Array),
      latest_case_id: sensor.latest_case_id,
    });
    // Null, unless another test has already opened a case.
    expect(sensor.latest_case_id === null || sensor.latest_case_id > 0).toBe(true);
    for (const log of sensor.logs) {
      expect(log).toEqual({
        id: expect.stringMatching(/^log-\d{4}$/),
        time: expect.stringMatching(UTC),
        level: expect.stringMatching(/^(INFO|WARNING)$/),
        message: expect.any(String),
      });
    }
    expect(sensor.logs.at(-1).message).toBe("replay finished: 4 files");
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
