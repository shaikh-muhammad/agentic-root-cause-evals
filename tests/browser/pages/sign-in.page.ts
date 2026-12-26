import type { Locator, Page } from "@playwright/test";

import { USERS } from "../../api/session";

export class SignInPage {
  readonly heading: Locator;
  readonly error: Locator;
  readonly demoUsers: Locator;

  constructor(private readonly page: Page) {
    this.heading = page.getByRole("heading", { level: 1, name: "Sensor console: sign in" });
    this.error = page.locator("main").getByRole("alert");
    this.demoUsers = page.getByRole("table");
  }

  async open() {
    await this.page.goto("/");
  }

  async send(username: string, password: string) {
    await this.page.getByLabel("Username").fill(username);
    await this.page.getByLabel("Password").fill(password);
    await this.page.getByRole("button", { name: "Sign in" }).click();
  }

  /** Signs in and waits for the fleet page. */
  async signIn(username: string) {
    await this.open();
    await this.send(username, USERS.find((user) => user.username === username)!.password);
    await this.page.waitForURL("**/sensors");
  }
}
