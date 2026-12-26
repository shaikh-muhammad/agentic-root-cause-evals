import { USERS } from "../../api/session";
import { expect, test } from "../fixtures";

for (const { username, password, role } of USERS) {
  test(
    `the ${username} signs in with the password on the page`,
    { tag: "@R1" },
    async ({ signInPage, fleetPage }) => {
      await signInPage.open();
      await expect(signInPage.demoUsers).toContainText(password);

      await signInPage.send(username, password);

      await expect(fleetPage.heading).toBeVisible();
      await expect(fleetPage.user).toHaveText(`Signed in as ${username}, role ${role}`);
      await fleetPage.switchUser();
      await expect(signInPage.heading).toBeVisible();
    },
  );
}

test(
  "a wrong password is refused in words, and nobody is signed in",
  { tag: "@R1" },
  async ({ signInPage, fleetPage }) => {
    await signInPage.open();
    await signInPage.send("engineer", "viewer-demo");
    await expect(signInPage.error).toHaveText("Wrong username or password.");

    await fleetPage.open();
    await expect(signInPage.heading).toBeVisible();
  },
);

test("an ended session leads to the sign-in page", async ({
  context,
  signInPage,
  fleetPage,
}) => {
  await signInPage.signIn("viewer");
  await expect(fleetPage.table).toBeVisible();

  await context.clearCookies();

  await expect(signInPage.heading).toBeVisible();
  await expect(signInPage.error).toHaveText("Your session has ended. Sign in again.");
});
