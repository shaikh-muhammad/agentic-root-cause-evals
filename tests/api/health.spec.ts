import { expect, test } from "@playwright/test";

test("GET /health returns 200 and ok", async ({ request }) => {
  const response = await request.get("/health");

  expect(response.status()).toBe(200);
  expect(await response.json()).toEqual({ status: "ok" });
});

// Otherwise the console can reuse a connection that the API is just closing (D-002).
test("the API closes each connection after its answer", async ({ request }) => {
  const response = await request.get("/health");

  expect(response.headers()).toHaveProperty("connection", "close");
});
