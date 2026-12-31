import { mkdirSync, writeFileSync } from "node:fs";

import { expect, test } from "@playwright/test";

import { USERS } from "../api/session";
import { FilesPage } from "../browser/pages/files.page";
import { FleetPage } from "../browser/pages/fleet.page";
import { SensorPage } from "../browser/pages/sensor.page";
import { SignInPage } from "../browser/pages/sign-in.page";

// The limits of TEST_PLAN.md. They were set before any code, and they never change.
const LIMIT_95_MS = 500;
const LIMIT_FAILED = 0;
const LIMIT_PAGE_MS = 2000;

const API = "http://api:8000";
const ID = "sensor-01";
const USERS_AT_ONCE = 10;
const REQUESTS = 1000;
const LOADS = 5;
const OUT = "/work/evidence/performance";

type Result = { operation: string; ms: number; status: number; ok: boolean };

const round = (ms: number) => Math.round(ms * 10) / 10;
/** The smallest value that at least this share of all values do not exceed. */
const share = (sorted: number[], part: number) => sorted[Math.ceil(sorted.length * part) - 1];

function print(title: string, columns: string[], rows: (string | number)[][]) {
  const all = [columns, ...rows].map((row) => row.map(String));
  const widths = columns.map((_, n) => Math.max(...all.map((row) => row[n].length)));
  const lines = all.map((row) => row.map((cell, n) => cell.padEnd(widths[n])).join("  "));
  const text = `\n${title}\n${lines.join("\n")}\n`;
  console.log(text);
  return text;
}

const verdict = (ok: boolean) => (ok ? "within the limit" : "MISSED");

/** One person: signs in, and then does what the console does, one request at a time. */
class Person {
  readonly results: Result[] = [];
  private cookie = "";
  private left: number;

  constructor(
    private readonly user: (typeof USERS)[number],
    requests: number,
  ) {
    this.left = requests;
  }

  /** Undefined when this person has made all of their requests, or this one failed. */
  private async ask(operation: string, path: string, expected: number, data?: object) {
    if (this.left === 0) return undefined;
    this.left -= 1;
    const start = performance.now();
    let status = 0;
    let body: any;
    try {
      const response = await fetch(`${API}${path}`, {
        method: operation.split(" ")[0],
        headers: { Cookie: this.cookie, ...(data && { "Content-Type": "application/json" }) },
        body: data && JSON.stringify(data),
      });
      body = await response.json(); // The time is up to the last byte.
      status = response.status;
      const cookie = response.headers.get("set-cookie");
      if (cookie) this.cookie = cookie.split(";")[0];
    } catch {
      // No answer at all. Its status stays 0.
    }
    const ok = status === expected;
    this.results.push({ operation, ms: performance.now() - start, status, ok });
    return ok ? body : undefined;
  }

  async work() {
    const { username, password, role } = this.user;
    await this.ask("POST /login", "/login", 200, { username, password });
    while (this.left > 0) {
      await this.ask("GET /sensors", "/sensors", 200);
      const sensor = await this.ask("GET /sensors/{id}", `/sensors/${ID}`, 200);
      await this.ask("GET /sensors/{id}/files", `/sensors/${ID}/files`, 200);
      const id = role === "engineer" ? await this.handleCase() : sensor?.latest_case_id;
      if (id) await this.ask("GET /cases/{id}", `/cases/${id}`, 200);
      await this.ask("GET /audit", "/audit?limit=500", 200); // As the console asks.
      await this.ask("GET /health", "/health", 200);
    }
  }

  private async handleCase() {
    const description = "Opened while time is measured";
    const opened = await this.ask("POST /cases", "/cases", 201, { sensor_id: ID, description });
    if (!opened) return undefined;
    const path = `/cases/${opened.id}`;
    const investigate = () => this.ask("POST /cases/{id}/investigate", `${path}/investigate`, 200, {});
    for (const proposal of [1, 2]) {
      await investigate();
      await this.ask("POST /cases/{id}/approve", `${path}/approve`, 200, { proposal });
    }
    await investigate();
    await this.ask("GET /cases/{id}/report", `${path}/report`, 200);
    return opened.id as number;
  }
}

async function sensorsReport() {
  const [{ username, password }] = USERS;
  await expect
    .poll(async () => {
      const body = JSON.stringify({ username, password });
      const headers = { "Content-Type": "application/json" };
      const login = await fetch(`${API}/login`, { method: "POST", body, headers });
      const cookie = login.headers.get("set-cookie")!.split(";")[0];
      return (await (await fetch(`${API}/sensors`, { headers: { Cookie: cookie } })).json()).length;
    })
    .toBe(2);
}

test.beforeAll(async () => {
  mkdirSync(OUT, { recursive: true });
  await sensorsReport();
});

test("1,000 requests from 10 users at once", async () => {
  const people = Array.from(
    { length: USERS_AT_ONCE },
    (_, n) => new Person(USERS[n % 2], REQUESTS / USERS_AT_ONCE),
  );

  const start = performance.now();
  await Promise.all(people.map((person) => person.work()));
  const seconds = (performance.now() - start) / 1000;

  const results = people.flatMap((person) => person.results);
  const operations = [...new Set(results.map((result) => result.operation))].sort();
  const row = (name: string, some: Result[]) => {
    const sorted = some.map(({ ms }) => ms).sort((a, b) => a - b);
    const failed = some.filter(({ ok }) => !ok).length;
    return [
      name,
      some.length,
      round(share(sorted, 0.5)),
      round(share(sorted, 0.95)),
      round(sorted.at(-1)!),
      failed,
    ];
  };
  const all = row("all requests", results);
  const [, count, , p95, slowest, failed] = all as [string, ...number[]];
  const text =
    print(
      `${count} requests from ${USERS_AT_ONCE} users at once, in ${round(seconds)} seconds`,
      ["Request", "Count", "Median ms", "95% ms", "Slowest ms", "Failed"],
      [
        ...operations.map((name) =>
          row(name, results.filter((result) => result.operation === name)),
        ),
        all,
      ],
    ) +
    print(
      "Against the limits",
      ["What", "Measured", "Limit", "Result"],
      [
        ["95% of responses", `${p95} ms`, `under ${LIMIT_95_MS} ms`, verdict(p95 < LIMIT_95_MS)],
        ["slowest response", `${slowest} ms`, "none", ""],
        ["failed requests", failed, LIMIT_FAILED, verdict(failed === LIMIT_FAILED)],
      ],
    );
  writeFileSync(`${OUT}/api.txt`, text);
  writeFileSync(`${OUT}/api.json`, JSON.stringify(results));

  expect(count).toBe(REQUESTS);
  const statuses = results.filter(({ ok }) => !ok).map((r) => `${r.operation} ${r.status}`);
  expect.soft(statuses, "failed requests").toEqual([]);
  expect.soft(p95, "95% of responses, in ms").toBeLessThan(LIMIT_95_MS);
});

test("each main page is ready in under 2 seconds", async ({ page }) => {
  const signInPage = new SignInPage(page);
  const fleetPage = new FleetPage(page);
  const sensorPage = new SensorPage(page);
  const filesPage = new FilesPage(page);
  await signInPage.signIn("engineer");
  await sensorPage.open(ID);
  await sensorPage.openCase("Opened to measure its page");
  const casePath = new URL(page.url()).pathname;
  // Ready means that a person can see the data, not only the frame around it.
  const pages = [
    ["Sign in", "/", page.getByRole("button", { name: "Sign in", disabled: false })],
    ["Fleet", "/sensors", fleetPage.row("Wing Factory")],
    ["Sensor", `/sensors/${ID}`, sensorPage.check("Disk")],
    ["Files", `/sensors/${ID}/files`, filesPage.row("impeller-design.enc")],
    ["Case", casePath, page.getByRole("button", { name: "Play", exact: true })],
    ["Audit", "/audit", page.getByRole("table", { name: "Audit entries" })],
  ] as const;

  const rows: { name: string; slowest: number; cells: (string | number)[] }[] = [];
  for (const [name, path, ready] of pages) {
    const times: number[] = [];
    for (let load = 0; load < LOADS; load++) {
      await page.goto("about:blank");
      const start = performance.now();
      await page.goto(path, { waitUntil: "commit" });
      await ready.waitFor();
      times.push(performance.now() - start);
    }
    times.sort((a, b) => a - b);
    const slowest = times.at(-1)!;
    const limit = `under ${LIMIT_PAGE_MS} ms`;
    const cells = [name, round(share(times, 0.5)), round(slowest), limit, verdict(slowest < LIMIT_PAGE_MS)];
    rows.push({ name, slowest, cells });
  }
  const text = print(
    `Load time of each main page, ${LOADS} loads each`,
    ["Page", "Median ms", "Slowest ms", "Limit", "Result"],
    rows.map(({ cells }) => cells),
  );
  writeFileSync(`${OUT}/pages.txt`, text);
  for (const { name, slowest } of rows) {
    expect.soft(slowest, `${name}, slowest load in ms`).toBeLessThan(LIMIT_PAGE_MS);
  }
});
