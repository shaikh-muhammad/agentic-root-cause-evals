import { defineConfig, devices } from "@playwright/test";

// One output folder per run, so a later run does not erase earlier evidence.
const run = process.env.RUN_NAME ?? "playwright";

export default defineConfig({
  outputDir: `../../evidence/${run}-results`,
  forbidOnly: true,
  retries: 0,
  reporter: [
    ["list"],
    ["junit", { outputFile: `../../evidence/${run}.xml` }],
    // With the tags of each test, for "make test-map".
    ["json", { outputFile: `../../evidence/${run}.json` }],
  ],
  use: {
    screenshot: "only-on-failure",
    video: "retain-on-failure",
    trace: "retain-on-failure",
  },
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
      // A sensor reports every 5 seconds, and the console asks every 3 seconds.
      timeout: 120_000,
      expect: { timeout: 20_000 },
      use: {
        ...devices["Desktop Chrome"],
        viewport: { width: 1440, height: 900 },
        baseURL: "http://console:3000",
      },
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
