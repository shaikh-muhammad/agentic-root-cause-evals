import type { Locator, Page } from "@playwright/test";

export class ConsolePage {
  readonly heading: Locator;

  constructor(private readonly page: Page) {
    this.heading = page.getByRole("heading", { level: 1 });
  }

  async open() {
    await this.page.goto("/");
  }
}
