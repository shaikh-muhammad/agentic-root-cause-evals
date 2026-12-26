import type { Locator, Page } from "@playwright/test";

import { rowsOf } from "./table";

export class FleetPage {
  readonly heading: Locator;
  readonly user: Locator;
  readonly error: Locator;
  readonly table: Locator;

  constructor(private readonly page: Page) {
    this.heading = page.getByRole("heading", { level: 1, name: "Fleet" });
    this.user = page.getByText("Signed in as");
    this.error = page.locator("main").getByRole("alert");
    this.table = page.getByRole("table", { name: "Sensors" });
  }

  async open() {
    await this.page.goto("/sensors");
  }

  row(name: string) {
    return this.table.getByRole("row").filter({ hasText: name });
  }

  async openSensor(name: string) {
    await this.table.getByRole("link", { name }).click();
  }

  async switchUser() {
    await this.page.getByRole("link", { name: "Switch user" }).click();
  }

  rows() {
    return rowsOf(this.table);
  }
}
