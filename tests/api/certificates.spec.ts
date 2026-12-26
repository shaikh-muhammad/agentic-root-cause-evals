import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { request as httpsRequest } from "node:https";

import { expect, test } from "@playwright/test";

import {
  ALL_OK,
  certificate,
  changeSettings,
  checks,
  expectOffline,
  health,
  maintenance,
  notSent,
  plant,
  putBackAfterEachTest,
  replaceFile,
  runCase,
  sensor,
  waitForStatus,
} from "./live";

const ID = "sensor-01";
putBackAfterEachTest(ID);

/** In memory, and gone with the container. */
let folder: string;
test.beforeAll(() => {
  folder = mkdtempSync("/tmp/certificates-");
});
test.afterAll(() => rmSync(folder, { recursive: true }));

test(
  "expired certificate: the sensor goes offline, and a renewal brings it back",
  { tag: ["@R2", "@R14"] },
  async ({ request }) => {
    plant("certificate", ID);
    await expectOffline(request, ID, /the API refused it. The certificate expired at /);
    const { valid_until } = await certificate(ID);
    expect(checks(await health(ID))).toEqual({ ...ALL_OK, certificate: "failed" });
    expect(await notSent(ID)).toContain(
      `report not sent: the API refused it. The certificate expired at ${valid_until}.`,
    );

    const answer = await maintenance(ID, "/renew", {});

    expect(answer.status).toBe(200);
    const renewed = await certificate(ID);
    expect(answer.body.message).toBe(
      `The certificate was renewed. It is valid until ${renewed.valid_until}.`,
    );
    expect(renewed.valid_until > valid_until).toBe(true);
    const state = await waitForStatus(request, ID, "healthy");
    expect(state.connection_verified).toBe(true);
    expect(checks(state)).toEqual(ALL_OK);
  },
);

test(
  "certificate checks off: the sensor looks healthy, but its connection is unverified",
  { tag: "@R14" },
  async ({ request }) => {
    plant("certificate", ID);
    await expectOffline(request, ID, /the API refused it. The certificate expired at /);

    await changeSettings(ID, { certificate_checks: false });

    const state = await waitForStatus(request, ID, "healthy");
    expect(state.connection_verified).toBe(false);
    expect(state.checks).toContainEqual({
      name: "certificate",
      result: "ok",
      reading: "checking is off",
    });
    expect((await certificate(ID)).message).toMatch(/^The certificate expired at /);
  },
);

/** Sends a report as sensor-01, with the certificate in this folder. */
function reportWith(name: string, body: object): Promise<{ status?: number; body: string }> {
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
        // Only the API's checks are tested here.
        rejectUnauthorized: false,
      },
      (answer) => {
        let text = "";
        answer.on("data", (part) => (text += part));
        answer.on("end", () => resolve({ status: answer.statusCode, body: text }));
        answer.on("error", reject);
      },
    );
    sending.on("error", reject);
    sending.end(JSON.stringify(body));
  });
}

test(
  "a report with a wrong certificate is refused and nothing is stored",
  { tag: "@R14" },
  async ({ request }) => {
    const issue = (name: string, sensorId: string, ...options: string[]) =>
      runCase("authority.py", "issue", sensorId, `${folder}/${name}`, ...options);
    issue("right", ID);
    issue("expired", ID, "--ends-in", "0");
    issue("another-sensor", "sensor-02");
    runCase("authority.py", "create", `${folder}/other`);
    issue("another-authority", ID, "--authority", `${folder}/other`);
    const forged = {
      id: ID,
      name: "Forged",
      version: "1.0.0",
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
    // The right certificate gets as far as the check of the report itself.
    expect((await reportWith("right", { id: ID })).status).toBe(422);

    const expired = await reportWith("expired", forged);
    expect(expired.status).toBe(403);
    expect(expired.body).toContain("The certificate expired at ");
    const another = await reportWith("another-sensor", forged);
    expect(another.status).toBe(403);
    expect(another.body).toContain("belongs to sensor-02, not to sensor-01");
    await expect(reportWith("another-authority", forged)).rejects.toThrow();

    expect((await sensor(request, ID)).name).toBe("Wing Factory");
  },
);

test(
  "a sensor refuses an API whose certificate is wrong",
  { tag: "@R14" },
  async ({ request }) => {
    // For this sensor, the API's certificate now comes from another authority.
    runCase("authority.py", "create", `${folder}/stranger`);
    const trusted = `/certificates/${ID}/authority.pem`;
    const right = readFileSync(trusted, "utf8");
    replaceFile(trusted, readFileSync(`${folder}/stranger/authority.pem`, "utf8"));
    await expectOffline(request, ID, /: the certificate of the API is not right: /);
    replaceFile(trusted, right);
    await waitForStatus(request, ID, "healthy");

    // Two years ahead, by the sensor's own clock.
    await changeSettings(ID, { clock_offset_seconds: 2 * 365 * 24 * 60 * 60 });
    await expectOffline(request, ID, /: the certificate of the API expired at /);
  },
);
