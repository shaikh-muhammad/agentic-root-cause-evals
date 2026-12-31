import { spawn } from "node:child_process";
import { once } from "node:events";
import { createInterface } from "node:readline";

import { type APIRequestContext, type APIResponse, test as base } from "@playwright/test";

import { attachExchanges, note, readable } from "./record";
import { runScript } from "./scripts";

const METHODS = ["get", "post", "put", "patch", "delete", "head", "fetch"];
const OPENAPI = "/openapi.json";

type Check = (method: string, response: APIResponse) => Promise<void>;

/** Every answer that a test gets from the API must be as the OpenAPI file says (R7). */
export function checked(request: APIRequestContext, check: Check): APIRequestContext {
  return new Proxy(request, {
    get(target: any, name: string) {
      const value = target[name];
      if (typeof value !== "function") return value;
      if (!METHODS.includes(name)) return value.bind(target);
      return async (url: string, options?: { method?: string; data?: unknown }) => {
        const response: APIResponse = await value.call(target, url, options);
        const method = (options?.method ?? (name === "fetch" ? "get" : name)).toUpperCase();
        const answer = readable(await response.text());
        const status = response.status();
        note({ service: "api", method, path: url, sent: options?.data, status, answer });
        await check(method, response);
        return response;
      };
    },
  });
}

type Fixtures = { exchanges: void };
type WorkerFixtures = { clock: "held" | "running"; heldClock: void; contract: Check };

export const test = base.extend<Fixtures, WorkerFixtures>({
  // For "make test-evidence".
  exchanges: [
    async ({}, use, testInfo) => {
      await use();
      await attachExchanges(testInfo);
    },
    { auto: true },
  ],

  clock: ["held", { scope: "worker", option: true }],

  // The sensors work when a test starts a round, not every few real seconds.
  heldClock: [
    async ({ clock }, use) => {
      if (clock === "held") runScript("case_clock.py", "pause");
      await use();
      if (clock === "held") runScript("case_clock.py", "resume");
    },
    { scope: "worker", auto: true },
  ],

  contract: [
    async ({}, use) => {
      const openapi = await (await fetch(`http://api:8000${OPENAPI}`)).json();
      const checker = spawn("python", ["tests/api/contract.py"], {
        cwd: "/work",
        stdio: ["pipe", "pipe", "inherit"],
      });
      const answers = createInterface({ input: checker.stdout })[Symbol.asyncIterator]();
      const send = (value: object) => checker.stdin.write(`${JSON.stringify(value)}\n`);
      send(openapi);
      let turn: Promise<unknown> = Promise.resolve();

      await use(async (method, response) => {
        const { pathname } = new URL(response.url());
        if (pathname === OPENAPI) return; // The description itself.
        const answer = {
          method,
          path: pathname,
          status: response.status(),
          type: response.headers()["content-type"] ?? "",
          body: await response.text(),
        };
        // Two answers can come at the same time. The checker takes one after the other.
        const mine = turn.then(async () => {
          send(answer);
          const { value, done } = await answers.next();
          if (done) throw new Error("tests/api/contract.py stopped");
          return JSON.parse(value) as string[];
        });
        turn = mine.catch(() => undefined);
        const problems = await mine;
        if (problems.length > 0) {
          const call = `${method} ${pathname} answered ${answer.status}`;
          throw new Error(`${call}, not as in the OpenAPI file:\n${problems.join("\n")}`);
        }
      });

      checker.stdin.end();
      if (checker.exitCode === null) await once(checker, "exit");
    },
    { scope: "worker" },
  ],

  request: async ({ request, contract }, use) => {
    await use(checked(request, contract));
  },
});

export { expect } from "@playwright/test";
