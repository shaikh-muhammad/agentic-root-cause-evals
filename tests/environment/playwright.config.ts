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
      use: { ...devices["Desktop Chrome"], baseURL: "http://console:3000" },
    },
  ],
});
