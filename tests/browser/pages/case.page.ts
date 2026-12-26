import type { Locator, Page } from "@playwright/test";

import { rowsOf } from "./table";

export class CasePage {
  readonly state: Locator;
  readonly error: Locator;
  readonly description: Locator;
  readonly attempt: Locator;
  readonly attempts: Locator;
  readonly play: Locator;
  readonly playOn: Locator;
  readonly report: Locator;
  private readonly steps: Locator;

  constructor(private readonly page: Page) {
    this.state = page.getByRole("status", { name: "State" });
    this.error = page.locator("main").getByRole("alert");
    this.description = this.fact("Description");
    this.attempt = this.fact("Attempt");
    this.attempts = page.getByRole("group", { name: "Saved attempts" });
    this.play = page.getByRole("button", { name: "Play", exact: true });
    this.playOn = page.getByRole("button", { name: "Play on" });
    this.report = page.getByRole("region", { name: "Report" });
    this.steps = page.getByRole("table", { name: "Steps" });
  }

  private fact(name: string) {
    return this.page
      .locator(".facts div")
      .filter({ has: this.page.getByText(name, { exact: true }) })
      .locator("dd");
  }

  async open(id: number) {
    await this.page.goto(`/cases/${id}`);
  }

  id() {
    return Number(new URL(this.page.url()).pathname.split("/").at(-1));
  }

  choice(name: string) {
    return this.attempts.getByRole("radio", { name });
  }

  approve(proposal: number) {
    return this.page.getByRole("button", { name: `Approve proposal ${proposal}` });
  }

  /** The first column: step numbers, and proposals where the agent made them. */
  async order() {
    return (await rowsOf(this.steps)).map(([first]) => first);
  }

  proposal(number: number) {
    return this.steps.getByRole("row").filter({
      has: this.page.getByRole("cell", { name: `Proposal ${number}`, exact: true }),
    });
  }

  async stepResults() {
    const rows = await rowsOf(this.steps);
    return rows.filter(([first]) => /^\d+$/.test(first)).map((row) => row[2]);
  }
}
