import { type APIRequestContext, test as base } from "@playwright/test";

import { putBack, remember, waitForStatus } from "../api/live";
import { signIn } from "../api/session";
import { AuditPage } from "./pages/audit.page";
import { CasePage } from "./pages/case.page";
import { FilesPage } from "./pages/files.page";
import { FleetPage } from "./pages/fleet.page";
import { SensorPage } from "./pages/sensor.page";
import { SignInPage } from "./pages/sign-in.page";

/** The sensor that tests may change. */
export const ID = "sensor-01";
export const NAME = "Wing Factory";

type Fixtures = {
  /** The API itself, not through the console. Signed in as the viewer. */
  api: APIRequestContext;
  /** Puts ID back after the test, also when the test fails. */
  changesSensor: void;
  signInPage: SignInPage;
  fleetPage: FleetPage;
  sensorPage: SensorPage;
  filesPage: FilesPage;
  casePage: CasePage;
  auditPage: AuditPage;
};

export const test = base.extend<Fixtures>({
  api: async ({ playwright }, use) => {
    const api = await playwright.request.newContext({ baseURL: "http://api:8000" });
    await signIn(api);
    // With an empty database, a sensor is unknown until its first report.
    for (const id of ["sensor-01", "sensor-02"]) await waitForStatus(api, id, "healthy");
    await use(api);
    await api.dispose();
  },
  changesSensor: async ({ api }, use) => {
    const before = await remember(ID);
    await use();
    await putBack(api, ID, before);
  },
  signInPage: async ({ page }, use) => use(new SignInPage(page)),
  fleetPage: async ({ page }, use) => use(new FleetPage(page)),
  sensorPage: async ({ page }, use) => use(new SensorPage(page)),
  filesPage: async ({ page }, use) => use(new FilesPage(page)),
  casePage: async ({ page }, use) => use(new CasePage(page)),
  auditPage: async ({ page }, use) => use(new AuditPage(page)),
});

export { expect } from "@playwright/test";

/** How the console writes each time. */
export const utc = (text: string) => text.replace(/T([\d:]{8})Z/g, " $1 UTC");
export const UTC = /^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d UTC$/;

export const SCRIPTED = "Scripted example, not an AI result";

/** Sends a request that must succeed, and returns its answer. */
export async function send(api: APIRequestContext, path: string, data?: object) {
  const response = await (data ? api.post(path, { data }) : api.get(path));
  if (!response.ok()) throw new Error(`${path} answered ${response.status()}`);
  return response.json();
}
