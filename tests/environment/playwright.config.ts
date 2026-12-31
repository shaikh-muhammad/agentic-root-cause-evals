import { defineConfig, devices } from "@playwright/test";

// One output folder per run, so a later run does not erase earlier evidence.
const run = process.env.RUN_NAME ?? "playwright";
// "make test-evidence" keeps everything, also of a test that passed.
const everything = process.env.EVIDENCE === "yes";
const desktop = { viewport: { width: 1440, height: 900 }, baseURL: "http://console:3000" };
// A sensor reports every 5 seconds, and the console asks every 3 seconds.
const patient = { timeout: 120_000, expect: { timeout: 20_000 } };

export default defineConfig({
  outputDir: `../../evidence/${run}-results`,
  forbidOnly: true,
  retries: 0,
  reporter: [
    ["list"],
    ["junit", { outputFile: `../../evidence/${run}.xml` }],
    // With the tags of each test, for "make test-map".
    ["json", { outputFile: `../../evidence/${run}.json` }],
    // The parts of the one report that "make test-report" opens.
    ...(everything
      ? [["blob", { outputFile: `../../evidence/blob/${run}.zip` }] as ["blob", object]]
      : []),
  ],
  use: {
    screenshot: everything ? "on" : "only-on-failure",
    video: everything ? "on" : "retain-on-failure",
    trace: everything ? "on" : "retain-on-failure",
  },
  // Only "make look-pictures" writes an approved picture, never a test run.
  updateSnapshots: "none",
  projects: [
    {
      name: "api",
      testDir: "../api",
      // The tests share one case clock and two sensors, so they take turns.
      workers: 1,
      use: { baseURL: "http://api:8000" },
    },
    {
      name: "browser",
      testDir: "../browser",
      // The same clock and sensors, so these tests take turns too.
      workers: 1,
      ...patient,
      use: { ...devices["Desktop Chrome"], ...desktop },
    },
    {
      name: "security",
      testDir: "../security",
      workers: 1,
      ...patient,
      use: { ...devices["Desktop Chrome"], ...desktop },
    },
    // Each of the next five has an app of its own: see scripts/own-app.sh.
    {
      name: "recovery",
      testDir: "../recovery",
      workers: 1,
      ...patient,
      use: { baseURL: "http://api:8000" },
    },
    {
      name: "performance",
      testDir: "../performance",
      workers: 1,
      ...patient,
      // Nothing may be recorded while time is measured.
      use: {
        ...devices["Desktop Chrome"],
        ...desktop,
        screenshot: "off",
        video: "off",
        trace: "off",
      },
    },
    {
      name: "look",
      testDir: "../look",
      snapshotPathTemplate: "{testDir}/approved/{arg}{ext}",
      ...patient,
      use: { ...devices["Desktop Chrome"], ...desktop },
    },
    {
      name: "firefox",
      testDir: "../browser",
      grep: /@smoke/,
      ...patient,
      use: { ...devices["Desktop Firefox"], ...desktop },
    },
    {
      name: "webkit",
      testDir: "../browser",
      grep: /@smoke/,
      ...patient,
      use: { ...devices["Desktop Safari"], ...desktop },
    },
    {
      // Part of the acceptance suite. Only tests/acceptance/run.py starts it.
      name: "acceptance",
      testDir: "../acceptance",
      timeout: 60_000,
      use: {
        ...devices["Desktop Chrome"],
        viewport: { width: 1440, height: 900 },
        baseURL: "http://console:3000",
        screenshot: "off",
        video: "off",
        trace: "off",
      },
    },
  ],
});
