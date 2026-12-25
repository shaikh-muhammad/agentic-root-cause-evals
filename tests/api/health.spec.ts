import { expect, test } from "@playwright/test";

test("GET /health returns 200 and ok", async ({ request }) => {
  const response = await request.get("/health");

  expect(response.status()).toBe(200);
  expect(await response.json()).toEqual({ status: "ok" });
});
