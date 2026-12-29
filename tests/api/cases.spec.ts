import { readFileSync } from "node:fs";
import { join } from "node:path";

import { type APIRequestContext } from "@playwright/test";

import { expect, test } from "./fixtures";

import { signIn, waitForNewReport } from "./session";

// Only this file opens cases, and every test opens its own. Tests in one file run
// one after another, so no other test can change the latest case in between.

const UTC = /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/;
const REPAIR = "scripted-second-repair-works";
const ESCALATION = "scripted-escalation";
const NO_FAULT = "scripted-no-fault";

function saved(id: string) {
  const file = join(__dirname, "../fixtures/attempts", `${id}.json`);
  return JSON.parse(readFileSync(file, "utf8"));
}

async function openCase(request: APIRequestContext, sensorId = "sensor-01") {
  // With an empty database, a sensor is unknown until its first report.
  if (!(await request.get(`/sensors/${sensorId}`)).ok()) {
    await waitForNewReport(request, sensorId);
  }
  const response = await request.post("/cases", {
    data: { sensor_id: sensorId, description: "Entropy looks too low" },
  });
  expect(response.status()).toBe(201);
  return response.json();
}

async function investigate(request: APIRequestContext, id: number, data?: object) {
  const response = await request.post(`/cases/${id}/investigate`, { data });
  expect(response.status()).toBe(200);
  return response.json();
}

async function approve(request: APIRequestContext, id: number, proposal: number) {
  const response = await request.post(`/cases/${id}/approve`, { data: { proposal } });
  expect(response.status()).toBe(200);
  return response.json();
}

/** This case's audit entries, oldest first. Other tests sign in at the same time. */
async function auditOf(request: APIRequestContext, id: number) {
  const response = await request.get("/audit?limit=500");
  expect(response.status()).toBe(200);
  const entries: any[] = await response.json();
  return entries.filter((entry) => entry.case_id === id).reverse();
}

/** Everything a refused call could have changed. */
async function snapshot(request: APIRequestContext, id: number) {
  const { sensor_id } = await (await request.get(`/cases/${id}`)).json();
  return {
    case: await (await request.get(`/cases/${id}`)).json(),
    audit: await auditOf(request, id),
    latest: (await (await request.get(`/sensors/${sensor_id}`)).json()).latest_case_id,
  };
}

const whoAndWhat = (entries: any[]) => entries.map(({ who, what }) => `${who} ${what}`);
const error = (code: string) => ({
  error: code,
  message: expect.any(String),
  details: [],
});

// R17 also needs proof that no repair runs on a sensor before approval. Tag it then.
test(
  "a first repair fails, a second works, and each waits for approval",
  { tag: ["@R5", "@R6"] },
  async ({ request }) => {
    const { steps, proposals, report } = saved(REPAIR);
    const [first, second] = proposals;
    await signIn(request, "engineer");

    const opened = await openCase(request);
    expect(opened).toEqual({
      id: expect.any(Number),
      sensor_id: "sensor-01",
      description: "Entropy looks too low",
      state: "open",
      attempt: null,
      steps: [],
      proposals: [],
      attempts: [
        { id: ESCALATION, source: "scripted", round: 1, condition: "with_runbook" },
        { id: REPAIR, source: "scripted", round: 1, condition: "without_runbook" },
      ],
    });
    const { id } = opened;
    const sensor = await (await request.get("/sensors/sensor-01")).json();
    expect(sensor.latest_case_id).toBe(id);

    const attempt = opened.attempts[1];
    const played = [
      await investigate(request, id),
      await approve(request, id, 1),
      await investigate(request, id),
      await approve(request, id, 2),
    ];
    const expected = [
      ["waiting_for_approval", first.after_step, [{ ...first, approved: false }]],
      ["investigating", first.after_step, [{ ...first, approved: true }]],
      [
        "waiting_for_approval",
        second.after_step,
        [{ ...first, approved: true }, { ...second, approved: false }],
      ],
      [
        "investigating",
        second.after_step,
        [{ ...first, approved: true }, { ...second, approved: true }],
      ],
    ];
    expect(played).toEqual(
      expected.map(([state, count, shown]) => ({
        ...opened,
        attempt,
        state,
        steps: steps.slice(0, count),
        proposals: shown,
      })),
    );
    expect((await request.get(`/cases/${id}/report`)).status()).toBe(404);

    const ended = await investigate(request, id);
    expect(ended).toEqual({ ...played[3], state: "resolved", steps });
    expect(await (await request.get(`/cases/${id}`)).json()).toEqual(ended);
    const answer = await request.get(`/cases/${id}/report`);
    expect(answer.status()).toBe(200);
    expect(await answer.json()).toEqual(report);

    const entries = await auditOf(request, id);
    expect(whoAndWhat(entries)).toEqual([
      "engineer case_opened",
      "engineer playback_started",
      "agent repair_proposed",
      "engineer repair_approved",
      "engineer playback_continued",
      "agent repair_proposed",
      "engineer repair_approved",
      "engineer playback_continued",
      "engineer case_resolved",
    ]);
    for (const entry of entries) expect(entry.time).toMatch(UTC);
    for (const [index, start] of [
      [2, "Proposal 1: restart_service"],
      [3, "Proposal 1: restart_service"],
      [5, "Proposal 2: change_setting"],
      [6, "Proposal 2: change_setting"],
    ] as const) {
      expect(entries[index].detail).toContain(start);
    }
    // The log must not pass a scripted proposal off as an AI result.
    expect(entries[2].detail).toContain("(scripted)");
  },
);

for (const { id: attemptId, sensorId, named, state } of [
  { id: ESCALATION, sensorId: "sensor-01", named: true, state: "escalated" },
  { id: NO_FAULT, sensorId: "sensor-02", named: false, state: "no_fault_found" },
]) {
  test(`${attemptId} ends as ${state}`, { tag: ["@R5", "@R6"] }, async ({ request }) => {
    const { steps, report } = saved(attemptId);
    await signIn(request, "engineer");
    const { id } = await openCase(request, sensorId);

    const ended = await investigate(
      request,
      id,
      named ? { attempt: attemptId } : undefined,
    );

    expect(ended).toMatchObject({ state, steps, proposals: [] });
    expect(ended.attempt).toMatchObject({ id: attemptId, source: "scripted" });
    const answer = await request.get(`/cases/${id}/report`);
    expect(await answer.json()).toEqual(report);
    expect(whoAndWhat(await auditOf(request, id))).toEqual([
      "engineer case_opened",
      "engineer playback_started",
      `engineer case_${state}`,
    ]);
  });
}

test(
  "every call in the wrong state gets 409 and changes nothing",
  { tag: ["@R5", "@R8"] },
  async ({ request }) => {
    await signIn(request, "engineer");

    async function refused(id: number, action: string, data?: object) {
      const before = await snapshot(request, id);
      const response = await request.post(`/cases/${id}/${action}`, { data });
      const call = `${action} while ${before.case.state}`;
      expect(response.status(), call).toBe(409);
      expect(await response.json(), call).toEqual(error("conflict"));
      expect(await snapshot(request, id), call).toEqual(before);
    }

    const { id } = await openCase(request);
    await refused(id, "approve", { proposal: 1 });
    await investigate(request, id);
    await refused(id, "investigate");
    await approve(request, id, 1);
    // The same proposal twice, before and after the next one appears.
    await refused(id, "approve", { proposal: 1 });
    await refused(id, "investigate", { attempt: ESCALATION });
    await investigate(request, id);
    await refused(id, "approve", { proposal: 1 });
    await refused(id, "investigate");
    await approve(request, id, 2);
    await investigate(request, id);

    const escalated = await openCase(request);
    await investigate(request, escalated.id, { attempt: ESCALATION });
    const healthy = await openCase(request, "sensor-02");
    await investigate(request, healthy.id);
    for (const ended of [id, escalated.id, healthy.id]) {
      await refused(ended, "investigate");
      await refused(ended, "approve", { proposal: 1 });
    }
  },
);

test(
  "of two approvals at the same moment, exactly one succeeds",
  { tag: ["@R5", "@R8"] },
  async ({ request }) => {
    await signIn(request, "engineer");

    for (let round = 0; round < 10; round++) {
      const { id } = await openCase(request);
      await investigate(request, id);

      const answers = await Promise.all(
        [1, 2].map(() => request.post(`/cases/${id}/approve`, { data: { proposal: 1 } })),
      );

      expect(answers.map((answer) => answer.status()).sort()).toEqual([200, 409]);
      const entries = whoAndWhat(await auditOf(request, id));
      expect(entries.filter((entry) => entry.endsWith("repair_approved"))).toHaveLength(1);
    }
  },
);

test(
  "a viewer calls each engineer-only endpoint, gets 403 and changes nothing",
  { tag: ["@R1", "@R8"] },
  async ({ request }) => {
    await signIn(request, "engineer");
    const waiting = await openCase(request);
    await investigate(request, waiting.id);
    const open = await openCase(request);

    await signIn(request, "viewer");
    // The engineer could make every one of these calls now.
    for (const { path, data, id } of [
      {
        path: "/cases",
        data: { sensor_id: "sensor-01", description: "Opened by a viewer" },
        id: open.id,
      },
      { path: `/cases/${open.id}/investigate`, data: undefined, id: open.id },
      { path: `/cases/${waiting.id}/approve`, data: { proposal: 1 }, id: waiting.id },
    ]) {
      const before = await snapshot(request, id);
      const response = await request.post(path, { data });
      expect(response.status(), path).toBe(403);
      expect(await response.json(), path).toEqual({
        error: "not_allowed",
        message: "Only engineers can do this.",
        details: [],
      });
      expect(await snapshot(request, id), path).toEqual(before);
    }

    await signIn(request, "engineer");
    await investigate(request, open.id);
    await approve(request, waiting.id, 1);
  },
);

test("without a session, nothing can be changed", { tag: "@R8" }, async ({ request }) => {
  for (const path of ["/cases", "/cases/1/investigate", "/cases/1/approve"]) {
    const response = await request.post(path, { data: {} });
    expect(response.status(), path).toBe(401);
    expect(await response.json(), path).toEqual(error("not_signed_in"));
  }
});

test("what does not exist gets 404", { tag: "@R8" }, async ({ request }) => {
  await signIn(request, "engineer");
  const open = await openCase(request);
  const waiting = await openCase(request);
  await investigate(request, waiting.id);
  const missing = "/cases/999999999";

  for (const response of [
    await request.get(missing),
    await request.get(`${missing}/report`),
    await request.post(`${missing}/investigate`),
    await request.post(`${missing}/approve`, { data: { proposal: 1 } }),
    await request.post("/cases", { data: { sensor_id: "sensor-99", description: "x" } }),
    await request.get(`/cases/${open.id}/report`),
    // An attempt that exists, but for the other sensor.
    await request.post(`/cases/${open.id}/investigate`, { data: { attempt: NO_FAULT } }),
    await request.post(`/cases/${waiting.id}/approve`, { data: { proposal: 2 } }),
  ]) {
    expect(response.status(), response.url()).toBe(404);
    expect(await response.json(), response.url()).toEqual(error("not_found"));
  }
});

test("invalid case input gets 422", { tag: "@R8" }, async ({ request }) => {
  await signIn(request, "engineer");
  const { id } = await openCase(request);
  const sensor_id = "sensor-01";

  for (const response of [
    await request.post("/cases", { data: { sensor_id } }),
    await request.post("/cases", { data: { sensor_id, description: "   " } }),
    await request.post("/cases", { data: { sensor_id, description: "x".repeat(501) } }),
    await request.post(`/cases/${id}/investigate`, { data: { attempts: "x" } }),
    await request.post(`/cases/${id}/approve`, { data: { proposal: 0 } }),
    await request.post(`/cases/${id}/approve`, { data: { proposal: true } }),
    await request.get("/cases/abc"),
    await request.get("/cases/9223372036854775808"),
    await request.get("/audit?limit=0"),
    await request.get("/audit?limit=501"),
  ]) {
    expect(response.status(), response.url()).toBe(422);
    expect((await response.json()).error, response.url()).toBe("invalid_input");
  }
});

test(
  "both roles read the audit log, newest first, and neither can change it",
  { tag: "@R6" },
  async ({ request }) => {
    for (const username of ["engineer", "viewer"]) {
      await signIn(request, username);
      const response = await request.get("/audit");
      expect(response.status()).toBe(200);
      const entries: any[] = await response.json();
      const ids: number[] = entries.map((entry) => entry.id);
      expect(ids).toEqual([...ids].sort((a, b) => b - a));
      expect(entries).toContainEqual({
        id: expect.any(Number),
        time: expect.stringMatching(UTC),
        who: username,
        what: "signed_in",
        case_id: null,
        detail: "",
      });

      for (const method of ["POST", "PUT", "PATCH", "DELETE"]) {
        const refused = await request.fetch("/audit", { method });
        expect(refused.status(), method).toBe(405);
        const one = await request.fetch(`/audit/${ids[0]}`, { method });
        expect(one.status(), method).toBe(404);
      }
    }
  },
);
