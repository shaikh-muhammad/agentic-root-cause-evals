import { randomBytes } from "node:crypto";
import { readFileSync, rmSync } from "node:fs";

import type { APIRequestContext } from "@playwright/test";

import { shannonEntropy } from "../acceptance/entropy";
import { deliver, split } from "../api/deliver";
import { expect, test } from "../api/fixtures";
import {
  ALL_OK,
  allLogs,
  checks,
  diskFiles,
  expectOffline,
  files,
  health,
  replaceFile,
  runCase,
  sensor,
  waitForStatus,
} from "../api/live";
import { signIn } from "../api/session";
import { host } from "./host";

const ID = "sensor-01";
const PIECE = 4096;
const PIECES = 240;

// The sensors report by themselves while something fails.
test.use({ clock: "running" });

test.beforeEach(async ({ request }) => {
  // With an empty database, nobody is known to the API until the first report.
  await expect
    .poll(async () => {
      await signIn(request, "engineer");
      return (await request.get("/sensors")).ok() && (await sensor(request, ID)).status;
    })
    .toBe("healthy");
});

/** A new random file. Nobody else knows its bytes, so its score is checked separately. */
function newFile(name: string, count = PIECES) {
  const data = randomBytes(count * PIECE);
  return { name, data, pieces: split(name, data, PIECE) };
}

const onDisk = async (name: string) =>
  (await diskFiles(ID)).filter((file: any) => file.name === name);

/** The API has it, complete, with the score and the bytes of the original. */
async function expectWhole(request: APIRequestContext, file: { name: string; data: Buffer }) {
  const find = async () =>
    (await files(request, ID)).filter((one) => one.name === file.name && one.complete);
  await expect.poll(find, { timeout: 30_000 }).toHaveLength(1);
  const [found] = await find();
  expect(found).toMatchObject({
    size: file.data.length,
    entropy: shannonEntropy(file.data),
    alert: "high_entropy",
  });
  const bytes = readFileSync(`/sensors/${ID}/disk/files/${found.id}.bin`);
  expect(bytes.equals(file.data), `${file.name} has the bytes that were sent`).toBe(true);
}

const messages = async () => (await allLogs(ID)).map((log: any) => log.message);
const times = (all: string[], text: string) => all.filter((one) => one.includes(text)).length;

test(
  "a sensor is killed in the middle of a file, and goes on where it stopped",
  { tag: ["@R2", "@R9"] },
  async ({ request }) => {
    const before = await sensor(request, ID);
    const logs = await allLogs(ID);
    const file = newFile("killed-halfway.enc");
    const later = newFile("sent-while-it-was-off.enc", 8);

    await deliver(ID, file.pieces.slice(0, 80))();
    expect((await onDisk(file.name))[0]).toMatchObject({ complete: false, size: 80 * PIECE });
    // It dies somewhere between the first and the last of these. Any moment must be safe.
    const more = deliver(ID, file.pieces.slice(80, 220));
    await host("kill", ID);
    const rest = deliver(ID, file.pieces.slice(220));
    const other = deliver(ID, later.pieces);

    // Nobody may take the last readings for new ones.
    runCase("case_clock.py", "move", "60");
    await waitForStatus(request, "sensor-02", "healthy");
    expect((await sensor(request, ID)).status).toBe("offline");

    await host("start", ID);
    for (const read of [more, rest, other]) await read();

    const after = await waitForStatus(request, ID, "healthy");
    await expectWhole(request, file);
    await expectWhole(request, later);
    // Nothing was counted twice or left out, and no log line is gone.
    expect(after.dropped_total).toBe(before.dropped_total);
    expect(after.missed_files).toBe(before.missed_files);
    expect((await allLogs(ID)).slice(0, logs.length)).toEqual(logs);
    const all = await messages();
    expect(times(all, "replay finished")).toBe(1);
    expect(times(all.slice(logs.length), " started: ")).toBe(2);
    expect(times(all.slice(logs.length), " complete: ")).toBe(2);
  },
);

test(
  "the API is killed while sensors report, and cases, audit entries and files are still there",
  { tag: ["@R5", "@R6"] },
  async ({ request }) => {
    const post = async (path: string, data: object = {}) => {
      const response = await request.post(path, { data });
      expect(response.ok(), path).toBe(true);
      return response.json();
    };
    const read = async (path: string) => {
      const response = await request.get(path);
      expect(response.status(), path).toBe(200);
      return response.json();
    };
    const description = "Open while the API stops";
    const { id: ended } = await post("/cases", { sensor_id: ID, description });
    await post(`/cases/${ended}/investigate`, { attempt: "scripted-escalation" });
    const { id: waiting } = await post("/cases", { sensor_id: ID, description });
    await post(`/cases/${waiting}/investigate`);
    const held = async () => ({
      ended: await read(`/cases/${ended}`),
      report: await read(`/cases/${ended}/report`),
      waiting: await read(`/cases/${waiting}`),
      audit: await read("/audit?limit=500"),
      files: await read(`/sensors/${ID}/files`),
      others: await read("/sensors/sensor-02/files"),
    });
    const before = await held();
    const lastReport = (await sensor(request, ID)).last_report_at;
    const file = newFile("sent-while-the-api-was-off.enc", 8);

    await host("kill", "api");
    await expect(request.get("/health")).rejects.toThrow();
    // The sensor goes on collecting while nobody can see it.
    await deliver(ID, file.pieces)();
    expect((await onDisk(file.name))[0]).toMatchObject({ complete: true });
    await host("start", "api");
    await expect
      .poll(() => request.get("/health").then((answer) => answer.status(), () => 0))
      .toBe(200);

    // The same session still works, so nobody signs in again here.
    const after = await held();
    expect({ ...after, files: after.files.slice(0, before.files.length) }).toEqual(before);
    await expectWhole(request, file);
    for (const each of [ID, "sensor-02"]) await waitForStatus(request, each, "healthy");
    expect((await sensor(request, ID)).last_report_at > lastReport).toBe(true);
    // A half-finished case goes on, and its approval is one more entry.
    const approved = await post(`/cases/${waiting}/approve`, { proposal: 1 });
    expect(approved.state).toBe("investigating");
    const audit = await read("/audit?limit=500");
    expect(audit.slice(1)).toEqual(before.audit);
    expect(audit[0]).toMatchObject({ what: "repair_approved", case_id: waiting });
  },
);

test(
  "the link goes down in the middle of a file: nothing arrives, and the gap is marked and logged",
  { tag: ["@R2", "@R9"] },
  async ({ request }) => {
    const link = `/hardware/${ID}`;
    const cut = newFile("link-down-halfway.enc");
    const never = newFile("link-down-meanwhile.enc");
    const missed = async () => (await health(ID)).missed_files;
    const seen = async (name: string) =>
      (await files(request, ID)).filter((one) => one.name === name);
    const HALF = { size: 100 * PIECE, complete: false, entropy: null, alert: null };

    await deliver(ID, cut.pieces.slice(0, 100))();
    await expect.poll(() => seen(cut.name), { timeout: 20_000 }).toMatchObject([HALF]);
    const missedBefore = await missed();
    replaceFile(link, "down");
    await deliver(ID, [...cut.pieces.slice(100), ...never.pieces])();
    await expectOffline(request, ID, /: the link is down$/);

    // The sensor cannot know what it never got. It keeps what it had.
    expect(await onDisk(cut.name)).toMatchObject([HALF]);
    expect(await onDisk(never.name)).toEqual([]);
    expect(await missed()).toBe(missedBefore);
    rmSync(link);

    // Nothing of it comes later either, and the half file is still marked.
    const state = await waitForStatus(request, ID, "healthy");
    expect(checks(state)).toEqual(ALL_OK);
    expect(await seen(cut.name)).toMatchObject([HALF]);
    expect(await seen(never.name)).toEqual([]);
    // Another service writes this, so it can come just after the first new report.
    await expect.poll(async () => times(await messages(), "the link came back")).toBe(1);

    // New files arrive as before, also when the senders try again.
    for (const { name, data } of [cut, never]) {
      const again = { name, data, pieces: split(name, data, PIECE) };
      await deliver(ID, again.pieces)();
      await expectWhole(request, again);
    }
    expect((await seen(cut.name))[0]).toMatchObject(HALF);
    const all = await messages();
    expect(times(all, "the link went down")).toBe(1);
    expect(times(all, "the link came back")).toBe(1);
  },
);

test(
  "the link gets loose in the middle of a file: the file is marked, every lost piece counted",
  { tag: ["@R2", "@R9"] },
  async ({ request }) => {
    const link = `/hardware/${ID}`;
    /** The sensor says how many pieces it lost while its link is loose. */
    const lost = async () => {
      const { reading } = (await health(ID)).checks.find((check: any) => check.name === "link");
      return Number(reading.match(/^loose, (\d+) pieces lost in total$/)[1]);
    };
    const file = newFile("link-loose-halfway.enc");
    const find = async () => (await files(request, ID)).filter((one) => one.name === file.name);

    await deliver(ID, file.pieces.slice(0, 100))();
    replaceFile(link, "loose");
    const before = await lost();
    await deliver(ID, file.pieces.slice(100))();
    const missing = (await lost()) - before;

    expect(missing).toBeGreaterThan(0);
    // The console says so while it happens.
    const state = await waitForStatus(request, ID, "degraded");
    expect(checks(state)).toEqual({ ...ALL_OK, link: "failed" });
    // Every piece either arrived or was counted. None is missing without a trace.
    const arrived = PIECES - missing;
    await expect.poll(async () => (await find())[0]?.size).toBe(arrived * PIECE);
    const [cut] = await find();
    expect(cut).toMatchObject({ complete: false, entropy: null, alert: null });
    const all = await messages();
    expect(all).toContain(`${cut.id} incomplete: 100 of ${PIECES} pieces received`);
    expect(times(all, "receive errors on the link, first from 10.20.0.11")).toBeGreaterThan(0);
    rmSync(link);
    await waitForStatus(request, ID, "healthy");

    // The sender tries again. The cut copy stays, and is still marked.
    const again = { ...file, pieces: split(file.name, file.data, PIECE) };
    await deliver(ID, again.pieces)();
    await expectWhole(request, again);
    expect((await find())[0]).toEqual(cut);
  },
);
