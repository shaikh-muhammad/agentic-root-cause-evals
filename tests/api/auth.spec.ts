import { expect, test } from "@playwright/test";

import { signIn, USERS, waitForNewReport } from "./session";

for (const { username, password, role } of USERS) {
  test(`the ${username} signs in and can read`, { tag: ["@R1"] }, async ({ request }) => {
    const response = await request.post("/login", { data: { username, password } });

    expect(response.status()).toBe(200);
    expect(await response.json()).toEqual({ username, role });
    const cookie = response.headers()["set-cookie"];
    expect(cookie).toMatch(/^session=/);
    expect(cookie).toMatch(/; HttpOnly/i);
    expect(cookie).toMatch(/; SameSite=strict/i);

    // With an empty database, a sensor is unknown until its first report.
    await waitForNewReport(request, "sensor-01");
    for (const path of ["/sensors", "/sensors/sensor-01", "/sensors/sensor-01/files"]) {
      expect((await request.get(path)).status(), path).toBe(200);
    }
  });
}

test(
  "a wrong password and an unknown user get the same 401",
  { tag: ["@R1", "@R8"] },
  async ({ request }) => {
    const wrongPassword = await request.post("/login", {
      data: { username: "viewer", password: "engineer-demo" },
    });
    const unknownUser = await request.post("/login", {
      data: { username: "nobody", password: "engineer-demo" },
    });

    for (const response of [wrongPassword, unknownUser]) {
      expect(response.status()).toBe(401);
      expect(response.headers()["set-cookie"]).toBeUndefined();
      expect(await response.json()).toEqual({
        error: "wrong_credentials",
        message: "Wrong username or password.",
        details: [],
      });
    }
    expect((await request.get("/sensors")).status()).toBe(401);
  },
);

for (const path of [
  "/sensors",
  "/sensors/sensor-01",
  "/sensors/sensor-01/files",
  "/sensors/no-such-sensor",
  "/cases/1",
  "/cases/1/report",
  "/audit",
]) {
  test(`GET ${path} without a session gets 401`, { tag: "@R8" }, async ({ request }) => {
    const missing = await request.get(path);
    const madeUp = await request.get(path, { headers: { Cookie: "session=made-up" } });

    for (const response of [missing, madeUp]) {
      expect(response.status()).toBe(401);
      expect(await response.json()).toEqual({
        error: "not_signed_in",
        message: "Sign in first.",
        details: [],
      });
    }
  });
}

test("invalid input gets 422 and is not repeated", { tag: "@R8" }, async ({ request }) => {
  const cases = [
    { data: { username: "viewer" }, field: "password" },
    { data: { username: "viewer", password: ["do-not-repeat"] }, field: "password" },
    { data: { username: "viewer", password: "x", role: "do-not-repeat" }, field: "role" },
    { data: '{"password": "do-not-repeat"', field: "body" },
  ];
  for (const { data, field } of cases) {
    const response = await request.post("/login", {
      data,
      headers: { "Content-Type": "application/json" },
    });

    expect(response.status()).toBe(422);
    expect(await response.text()).not.toContain("do-not-repeat");
    expect(await response.json()).toEqual({
      error: "invalid_input",
      message: "The input is not valid.",
      details: [{ field, message: expect.any(String) }],
    });
  }
});

test("signing in twice gives two different sessions", async ({ request }) => {
  await signIn(request);
  const first = (await request.storageState()).cookies;
  await signIn(request);
  const second = (await request.storageState()).cookies;

  expect(second).toHaveLength(1);
  expect(second[0].value !== first[0].value).toBe(true);
});
