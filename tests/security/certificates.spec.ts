import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { request as httpsRequest } from "node:https";

import { expect, test } from "../api/fixtures";
import {
  changeSettings,
  expectOffline,
  files,
  putBackAfterEachTest,
  replaceFile,
  runCase,
  sensor,
  waitForStatus,
} from "../api/live";
import { note, readable } from "../api/record";

// Both sides of the connection between a sensor and the API, with certificates that are
// real but wrong. They are made here, by the project's own authority script.
const ID = "sensor-01";
test.use({ baseURL: "http://api:8000" });
putBackAfterEachTest(ID);

let folder: string;
test.beforeAll(() => {
  folder = mkdtempSync("/tmp/security-");
  runCase("authority.py", "create", `${folder}/foreign`);
});
test.afterAll(() => rmSync(folder, { recursive: true }));

const issue = (name: string, sensorId: string, ...options: string[]) =>
  runCase("authority.py", "issue", sensorId, `${folder}/${name}`, ...options);

/** Sends a report as the sensor ID, with the certificate in this folder. */
function report(name: string, body: object): Promise<{ status?: number; body: string }> {
  return new Promise((resolve, reject) => {
    const sending = httpsRequest(
      {
        host: "api",
        port: 8001,
        path: "/reports",
        method: "POST",
        key: readFileSync(`${folder}/${name}/key.pem`),
        cert: readFileSync(`${folder}/${name}/certificate.pem`),
        headers: { "Content-Type": "application/json" },
        rejectUnauthorized: false, // Only the API's checks are tested with this.
      },
      (answer) => {
        let text = "";
        answer.on("data", (part) => (text += part));
        answer.on("end", () => {
          const status = answer.statusCode;
          const path = `/reports with the certificate "${name}"`;
          note({ service: "intake", method: "POST", path, sent: body, status, answer: readable(text) });
          resolve({ status, body: text });
        });
        answer.on("error", reject);
      },
    );
    sending.on("error", reject);
    sending.end(JSON.stringify(body));
  });
}

const FORGED = {
  id: ID,
  name: "Forged",
  version: "9.9.9",
  health: {
    disk_used: 0,
    disk_size: 1,
    dropped_total: 0,
    dropped_recent: 0,
    missed_files: 0,
    limited_pieces: 0,
    checks: [],
  },
  files: [],
  logs: [],
};

test(
  "the API refuses an expired, a foreign and another sensor's certificate, and stores nothing",
  { tag: "@R14" },
  async ({ request }) => {
    const before = [await sensor(request, ID), await files(request, ID)];
    issue("right", ID);
    issue("expired", ID, "--ends-in", "0");
    issue("another sensor", "sensor-02");
    issue("foreign", ID, "--authority", `${folder}/foreign`);
    // The right one gets past the check of the certificate, to the check of the report.
    expect((await report("right", { id: ID })).status).toBe(422);

    const expired = await report("expired", FORGED);
    expect(expired.status).toBe(403);
    expect(expired.body).toContain("The certificate expired at ");
    const another = await report("another sensor", FORGED);
    expect(another.status).toBe(403);
    expect(another.body).toContain("belongs to sensor-02, not to sensor-01");
    // The connection itself is refused, so there is no answer at all.
    await expect(report("foreign", FORGED)).rejects.toThrow(/alert|reset|closed|hang up/i);

    expect([await sensor(request, ID), await files(request, ID)]).toEqual(before);
  },
);

test(
  "a sensor sends nothing to an API with a foreign or an expired certificate",
  { tag: "@R14" },
  async ({ request }) => {
    const trusted = `/certificates/${ID}/authority.pem`;
    const right = readFileSync(trusted, "utf8");
    const last = (await sensor(request, ID)).last_report_at;

    // For this sensor, the API's certificate now comes from an authority it doesn't know.
    replaceFile(trusted, readFileSync(`${folder}/foreign/authority.pem`, "utf8"));
    await expectOffline(request, ID, /: the certificate of the API is not right: /);
    expect((await sensor(request, ID)).last_report_at).toBe(last);
    replaceFile(trusted, right);
    await waitForStatus(request, ID, "healthy");

    // Two years ahead, by the sensor's own clock, so the API's certificate has expired.
    await changeSettings(ID, { clock_offset_seconds: 2 * 365 * 24 * 60 * 60 });
    await expectOffline(request, ID, /: the certificate of the API expired at /);
  },
);
