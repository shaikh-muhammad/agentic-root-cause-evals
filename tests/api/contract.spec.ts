import { type APIRequestContext } from "@playwright/test";

import { expect, test } from "./fixtures";
import { signIn, waitForNewReport } from "./session";

// Every request in these tests goes through tests/api/fixtures.ts, which compares the
// answer with the OpenAPI file. This file makes sure that no endpoint, role or status
// that the file describes is left out.

// Any text is a valid sensor ID, so an unknown one gets 404. FastAPI describes a 422 for
// every path that has a parameter.
const CANNOT_HAPPEN = ["GET /sensors/{sensor_id} 422", "GET /sensors/{sensor_id}/files 422"];

const ROLES = ["nobody", "viewer", "engineer"] as const;
type Role = (typeof ROLES)[number];
type Cases = { open: number; waiting: number; ended: number };
type Call = {
  operation: string;
  path?: (cases: Cases) => string;
  data?: object;
  /** The expected status for each role, in the order of ROLES. */
  expected: [number, number, number];
};

const NEW_CASE = { sensor_id: "sensor-01", description: "Checks the API description" };
const MISSING = 999999999;

const CALLS: Call[] = [
  { operation: "GET /health", expected: [200, 200, 200] },
  {
    operation: "POST /login",
    data: { username: "viewer", password: "wrong" },
    expected: [401, 401, 401],
  },
  { operation: "POST /login", data: { username: "viewer" }, expected: [422, 422, 422] },
  { operation: "GET /sensors", expected: [401, 200, 200] },
  ...["", "/files"].flatMap((end): Call[] => [
    {
      operation: `GET /sensors/{sensor_id}${end}`,
      path: () => `/sensors/sensor-01${end}`,
      expected: [401, 200, 200],
    },
    {
      operation: `GET /sensors/{sensor_id}${end}`,
      path: () => `/sensors/sensor-99${end}`,
      expected: [401, 404, 404],
    },
  ]),
  { operation: "GET /audit", expected: [401, 200, 200] },
  { operation: "GET /audit", path: () => "/audit?limit=0", expected: [401, 422, 422] },
  { operation: "POST /cases", data: NEW_CASE, expected: [401, 403, 201] },
  {
    operation: "POST /cases",
    data: { ...NEW_CASE, sensor_id: "sensor-99" },
    expected: [401, 403, 404],
  },
  { operation: "POST /cases", data: {}, expected: [401, 403, 422] },
  ...["", "/report"].flatMap((end): Call[] => [
    {
      operation: `GET /cases/{case_id}${end}`,
      path: ({ ended }) => `/cases/${ended}${end}`,
      expected: [401, 200, 200],
    },
    {
      operation: `GET /cases/{case_id}${end}`,
      path: () => `/cases/${MISSING}${end}`,
      expected: [401, 404, 404],
    },
    {
      operation: `GET /cases/{case_id}${end}`,
      path: () => `/cases/abc${end}`,
      expected: [401, 422, 422],
    },
  ]),
  {
    operation: "POST /cases/{case_id}/investigate",
    path: ({ waiting }) => `/cases/${waiting}/investigate`,
    expected: [401, 403, 409],
  },
  {
    operation: "POST /cases/{case_id}/investigate",
    path: () => `/cases/${MISSING}/investigate`,
    expected: [401, 403, 404],
  },
  {
    operation: "POST /cases/{case_id}/investigate",
    path: () => "/cases/abc/investigate",
    expected: [401, 403, 422],
  },
  {
    operation: "POST /cases/{case_id}/investigate",
    path: ({ open }) => `/cases/${open}/investigate`,
    expected: [401, 403, 200],
  },
  {
    operation: "POST /cases/{case_id}/approve",
    path: ({ ended }) => `/cases/${ended}/approve`,
    data: { proposal: 1 },
    expected: [401, 403, 409],
  },
  {
    operation: "POST /cases/{case_id}/approve",
    path: () => `/cases/${MISSING}/approve`,
    data: { proposal: 1 },
    expected: [401, 403, 404],
  },
  {
    operation: "POST /cases/{case_id}/approve",
    path: ({ waiting }) => `/cases/${waiting}/approve`,
    data: { proposal: 0 },
    expected: [401, 403, 422],
  },
  {
    operation: "POST /cases/{case_id}/approve",
    path: ({ waiting }) => `/cases/${waiting}/approve`,
    data: { proposal: 1 },
    expected: [401, 403, 200],
  },
];

async function newCase(request: APIRequestContext): Promise<number> {
  const response = await request.post("/cases", { data: NEW_CASE });
  expect(response.status()).toBe(201);
  return (await response.json()).id;
}

async function investigate(request: APIRequestContext, id: number, data?: object) {
  const response = await request.post(`/cases/${id}/investigate`, { data });
  expect(response.status()).toBe(200);
}

test(
  "every endpoint answers each role as the OpenAPI file says, with every status in it",
  { tag: ["@R7", "@R8"] },
  async ({ request }) => {
    await signIn(request, "engineer");
    // With an empty database, a sensor is unknown until its first report.
    await waitForNewReport(request, "sensor-01");
    const cases = {
      open: await newCase(request),
      waiting: await newCase(request),
      ended: await newCase(request),
    };
    await investigate(request, cases.waiting);
    await investigate(request, cases.ended, { attempt: "scripted-escalation" });
    const seen = new Set<string>();

    for (const [index, role] of ROLES.entries()) {
      if (role !== "nobody") {
        const user = { username: role, password: `${role}-demo` };
        const response = await request.post("/login", { data: user });
        expect(response.status()).toBe(200);
        seen.add("POST /login 200");
      }
      const headers = role === "nobody" ? { Cookie: "session=none" } : undefined;
      for (const { operation, path, data, expected } of CALLS) {
        const [method, template] = operation.split(" ");
        const url = path ? path(cases) : template;
        const response = await request.fetch(url, { method, data, headers });
        expect(response.status(), `${method} ${url} as ${role}`).toBe(expected[index]);
        seen.add(`${operation} ${response.status()}`);
      }
    }

    const { paths } = await (await request.get("/openapi.json")).json();
    const described = Object.entries<Record<string, any>>(paths).flatMap(
      ([path, operations]) =>
        Object.entries(operations).flatMap(([method, { responses }]) =>
          Object.keys(responses).map((status) => `${method.toUpperCase()} ${path} ${status}`),
        ),
    );
    expect([...seen, ...CANNOT_HAPPEN].sort()).toEqual(described.sort());
  },
);
