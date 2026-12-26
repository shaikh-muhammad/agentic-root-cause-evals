import type { Locator, Page } from "@playwright/test";

import { rowsOf } from "./table";

export class FilesPage {
  readonly main: Locator;
  private readonly table: Locator;

  constructor(private readonly page: Page) {
    this.main = page.getByRole("main");
    this.table = page.getByRole("table", { name: "Files" });
  }

  async open(id: string) {
    await this.page.goto(`/sensors/${id}/files`);
  }

  row(name: string) {
    return this.table.getByRole("row").filter({
      has: this.page.getByRole("cell", { name, exact: true }),
    });
  }

  entropy(name: string) {
    return this.row(name).getByRole("cell").nth(5);
  }

  alert(name: string) {
    return this.row(name).getByRole("cell").nth(6);
  }

  rows() {
    return rowsOf(this.table);
  }
}
