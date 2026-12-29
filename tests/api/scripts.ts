import { execFileSync } from "node:child_process";

/** Runs a script from cases/. */
export function runScript(script: string, ...args: string[]): string {
  return execFileSync("python", [`cases/${script}`, ...args], {
    cwd: "/work",
    encoding: "utf8",
  });
}
