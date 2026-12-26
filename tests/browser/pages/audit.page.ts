import type { Locator, Page } from "@playwright/test";

import { rowsOf } from "./table";

export class AuditPage {
  readonly heading: Locator;
  private readonly table: Locator;

  constructor(private readonly page: Page) {
    this.heading = page.getByRole("heading", { level: 1, name: "Audit log" });
    this.table = page.getByRole("table", { name: "Audit entries" });
  }

  async open() {
    await this.page.getByRole("link", { name: "Audit" }).click();
    await this.heading.waitFor();
  }

  /** The rows of one case, in the order of the page. */
  async rowsOfCase(id: number) {
    return (await rowsOf(this.table)).filter((row) => row[3] === `Case ${id}`);
  }
}
