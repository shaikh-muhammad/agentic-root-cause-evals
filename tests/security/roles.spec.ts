import type { APIRequestContext } from "@playwright/test";

import { checked, expect, test } from "../api/fixtures";
import { signIn, waitForNewReport } from "../api/session";

// tests/api/contract.spec.ts checks every status that an endpoint describes. This file
// asks another question: what can somebody do without the right to do it? An endpoint that
// is new and not in this table fails the test.
const ID = "sensor-01";
test.use({ baseURL: "http://api:8000" });
type Ids = { open: number; waiting: number; ended: number };
type Endpoint = {
  operation: string;
  path?: (ids: Ids) => string;
  data?: object;
  /** Nobody, the viewer and the engineer. */
  expected: [number, number, number];
};

const NEW_CASE = { sensor_id: ID, description: "Who may do this?" };
const ENDPOINTS: Endpoint[] = [
  { operation: "GET /health", expected: [200, 200, 200] },
  { operation: "POST /login", data: { username: "viewer", password: "x" }, expected: [401, 401, 401] },
  { operation: "GET /sensors", expected: [401, 200, 200] },
  { operation: "GET /sensors/{sensor_id}", path: () => `/sensors/${ID}`, expected: [401, 200, 200] },
  {
    operation: "GET /sensors/{sensor_id}/files",
    path: () => `/sensors/${ID}/files`,
    expected: [401, 200, 200],
  },
  { operation: "GET /audit", expected: [401, 200, 200] },
  { operation: "GET /cases/{case_id}", path: ({ ended }) => `/cases/${ended}`, expected: [401, 200, 200] },
  {
    operation: "GET /cases/{case_id}/report",
    path: ({ ended }) => `/cases/${ended}/report`,
    expected: [401, 200, 200],
  },
  { operation: "POST /cases", data: NEW_CASE, expected: [401, 403, 201] },
  {
    operation: "POST /cases/{case_id}/investigate",
    path: ({ open }) => `/cases/${open}/investigate`,
    expected: [401, 403, 200],
  },
  {
    operation: "POST /cases/{case_id}/approve",
    path: ({ waiting }) => `/cases/${waiting}/approve`,
    data: { proposal: 1 },
    expected: [401, 403, 200],
  },
];

async function newCase(request: APIRequestContext, investigate?: object): Promise<number> {
  const response = await request.post("/cases", { data: NEW_CASE });
  expect(response.status()).toBe(201);
  const { id } = await response.json();
  if (investigate) {
    const played = await request.post(`/cases/${id}/investigate`, { data: investigate });
    expect(played.status()).toBe(200);
  }
  return id;
}

const auditLog = async (request: APIRequestContext) =>
  (await request.get("/audit?limit=500")).json();

/**
 * Everything that a refused call could have changed. Read by an engineer. Only audit entries
 * after "since": the API gives the newest 500, so older ones drop out while the test runs.
 */
async function state(request: APIRequestContext, ids: Ids, since: number) {
  const read = async (path: string) => (await request.get(path)).json();
  const { latest_case_id } = await read(`/sensors/${ID}`);
  const cases = await Promise.all(Object.values(ids).map((id) => read(`/cases/${id}`)));
  const audit = (await auditLog(request)).filter(
    (entry: any) => entry.id > since && entry.case_id !== null,
  );
  return { latest_case_id, cases, audit };
}

test(
  "each endpoint gives nobody, the viewer and the engineer only what they may have",
  { tag: ["@R1", "@R8"] },
  async ({ request, playwright, contract }) => {
    await signIn(request, "engineer");
    await waitForNewReport(request, ID);
    const [{ id: since }] = await auditLog(request);
    const ids = {
      open: await newCase(request),
      waiting: await newCase(request, {}),
      ended: await newCase(request, { attempt: "scripted-escalation" }),
    };
    const { paths } = await (await request.get("/openapi.json")).json();
    const described = Object.entries<object>(paths).flatMap(([path, methods]) =>
      Object.keys(methods).map((method) => `${method.toUpperCase()} ${path}`),
    );
    expect(ENDPOINTS.map(({ operation }) => operation).sort()).toEqual(described.sort());

    const before = await state(request, ids, since);
    expect(before.audit.length).toBeGreaterThan(0);
    for (const [index, role] of ["nobody", "viewer", "engineer"].entries()) {
      const context = await playwright.request.newContext({ baseURL: "http://api:8000" });
      const caller = checked(context, contract);
      if (role !== "nobody") await signIn(caller, role);
      for (const { operation, path, data, expected } of ENDPOINTS) {
        const [method, template] = operation.split(" ");
        const url = path ? path(ids) : template;
        const response = await caller.fetch(url, { method, data });
        expect(response.status(), `${operation} as ${role}`).toBe(expected[index]);
      }
      await context.dispose();
      // The engineer comes last, and may change it.
      if (role !== "engineer") expect(await state(request, ids, since), role).toEqual(before);
    }
  },
);

test(
  "a session that is made up, changed or sent in another way is no session",
  { tag: "@R8" },
  async ({ request, playwright, contract }) => {
    await signIn(request, "engineer");
    const { value } = (await request.storageState()).cookies[0];
    const context = await playwright.request.newContext({ baseURL: "http://api:8000" });
    const stranger = checked(context, contract);
    const other = value.endsWith("A") ? "B" : "A";

    for (const headers of [
      { Cookie: "session=" },
      { Cookie: "session=engineer" },
      { Cookie: `session=${value.slice(0, -1)}` },
      { Cookie: `session=${value.slice(0, -2)}${other}${value.at(-1)}` },
      { Cookie: `session=${value.toLowerCase()}x` },
      { Authorization: `Bearer ${value}` },
      { "X-Role": "engineer", "X-User": "engineer" },
    ] as Record<string, string>[]) {
      const read = await stranger.get("/sensors", { headers });
      expect(read.status()).toBe(401);
      const write = await stranger.post("/cases", { headers, data: NEW_CASE });
      expect(write.status()).toBe(401);
    }
    await context.dispose();
  },
);

test("no endpoint has another method", { tag: "@R8" }, async ({ request }) => {
  await signIn(request, "engineer");
  const { paths } = await (await request.get("/openapi.json")).json();

  for (const [template, methods] of Object.entries<object>(paths)) {
    const path = template.replace("{sensor_id}", ID).replace("{case_id}", "1");
    for (const method of ["GET", "POST", "PUT", "PATCH", "DELETE"]) {
      if (method.toLowerCase() in methods) continue;
      const response = await request.fetch(path, { method, data: method === "GET" ? undefined : {} });
      expect(response.status(), `${method} ${template}`).toBe(405);
    }
  }
});
