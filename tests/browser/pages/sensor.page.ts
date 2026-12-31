import type { Locator, Page } from "@playwright/test";

import { rowsOf } from "./table";

export class SensorPage {
  readonly heading: Locator;
  readonly main: Locator;
  readonly description: Locator;
  readonly latestCase: Locator;
  private readonly checks: Locator;
  private readonly logs: Locator;

  constructor(private readonly page: Page) {
    this.heading = page.getByRole("heading", { level: 1 });
    this.main = page.getByRole("main");
    this.description = page.getByLabel("Short description");
    this.latestCase = page
      .locator("section")
      .filter({ has: page.getByRole("heading", { name: "Latest case" }) });
    this.checks = page.getByRole("table", { name: "Checks" });
    this.logs = page.getByRole("table", { name: "Recent logs" });
  }

  async open(id: string) {
    await this.page.goto(`/sensors/${id}`);
  }

  /** One of the values at the top, such as Status. */
  fact(name: string) {
    return this.page
      .locator(".facts div")
      .filter({ has: this.page.getByText(name, { exact: true }) })
      .locator("dd");
  }

  /** All values at the top, by name. */
  async facts(): Promise<Record<string, string>> {
    const pairs = await this.page
      .locator(".facts div")
      .evaluateAll((all) =>
        all.map((one) =>
          ["dt", "dd"].map((tag) => (one.querySelector(tag) as HTMLElement).innerText.trim()),
        ),
      );
    return Object.fromEntries(pairs);
  }

  check(name: string) {
    return this.checks.getByRole("row").filter({
      has: this.page.getByRole("cell", { name, exact: true }),
    });
  }

  /** Both labels of the last report's values, and the color of every mark. */
  async look() {
    const colorOf = (mark: Locator) =>
      mark.evaluate((element) => getComputedStyle(element).color);
    const connection = this.page.locator(".facts div").filter({ hasText: "Connection" });
    const marks = await this.checks.locator(".mark").all();
    return {
      heading: await this.page.getByRole("heading", { name: "Checks" }).innerText(),
      connection: await connection.locator("dt").innerText(),
      colors: {
        status: await colorOf(this.fact("Status").locator(".mark")),
        connection: await colorOf(connection.locator(".mark")),
        checks: await Promise.all(marks.map(colorOf)),
      },
    };
  }

  checkRows() {
    return rowsOf(this.checks);
  }

  logRows() {
    return rowsOf(this.logs);
  }

  async openFiles() {
    await this.page.getByRole("link", { name: "Files of this sensor" }).click();
  }

  async openCase(description: string) {
    await this.description.fill(description);
    await this.page.getByRole("button", { name: "Open case" }).click();
    await this.page.waitForURL("**/cases/*");
  }
}
