import { execFileSync } from "node:child_process";
import { mkdirSync, readFileSync } from "node:fs";

import { expect, test } from "@playwright/test";

import { putBackAfterEachTest, settings } from "./live";

const ID = "sensor-01";
putBackAfterEachTest(ID);

const CHECKS = [
  "read_health",
  "read_settings",
  "read_logs",
  "read_version",
  "read_certificate",
  "list_files",
  "recalculate_entropy",
  "read_traffic",
];
const REPAIRS = [
  "delete_file",
  "change_setting",
  "renew_certificate",
  "upgrade",
  "roll_back",
  "restart_service",
];

type Call = [tool: string, args: object];

/** One whole attempt, in which a real MCP client talks to the server over stdio. */
function attempt(folder: string, mode: string, calls: Call[], env: object = {}) {
  mkdirSync(folder, { recursive: true });
  const output = `${folder}/stdout.jsonl`;
  const log = `${folder}/log.jsonl`;
  const answer = execFileSync("python", ["tests/api/mcp_client.py"], {
    cwd: "/work",
    encoding: "utf8",
    input: JSON.stringify({ mode, calls }),
    env: {
      ...process.env,
      SERVER_OUTPUT: output,
      ARC_SENSOR_ID: ID,
      ARC_LOG_FILE: log,
      ARC_APPROVER: "automatic",
      ...env,
    },
  });
  const lines = (path: string): any[] =>
    readFileSync(path, "utf8")
      .trimEnd()
      .split("\n")
      .map((line) => JSON.parse(line));
  const parsed: { server: string; instructions: string | null; tools: any[]; results: any[] } =
    JSON.parse(answer);
  return { ...parsed, stdout: lines(output), log: lines(log) };
}

test(
  "an MCP client checks, repairs and reports, and the log has it all",
  { tag: ["@R16", "@R17", "@R18", "@R19"] },
  async ({}, testInfo) => {
    expect((await settings(ID)).temp_file_days).toBe(7);
    const report = {
      cause: "unknown",
      evidence: ["settings.temp_file_days"],
      action: "repair",
      proposal: { tool: "change_setting", arguments: { temp_file_days: 8 } },
      check_first: null,
      claim: "not_fixed",
    };

    const { server, instructions, tools, results, stdout, log } = attempt(
      testInfo.outputPath("attempt"),
      "legacy",
      [
        ["read_settings", {}],
        ["change_setting", { temp_file_days: 8 }],
        ["report", report],
        ["read_health", {}],
      ],
    );

    expect(server).toBe("sensor");
    expect(instructions).toBeNull();
    expect(tools.map((tool: any) => tool.name)).toEqual([...CHECKS, ...REPAIRS, "report"]);

    const [check, repair, accepted, late] = results;
    expect(check.text).toContain("[settings.temp_file_days] 7\n");
    expect(repair).toEqual({
      text: "Proposal 1 was approved and run. The sensor answered: temp_file_days is now 8",
      is_error: false,
    });
    expect((await settings(ID)).temp_file_days).toBe(8);
    expect(accepted.is_error).toBe(false);
    expect(late.is_error).toBe(true);

    // Only MCP messages, one for each line.
    expect(stdout.length).toBeGreaterThanOrEqual(6);
    for (const message of stdout) expect(message.jsonrpc).toBe("2.0");

    expect(log.map((event) => event.event)).toEqual([
      "start",
      "call",
      "proposal",
      "approval",
      "call",
      "report",
      "refusal",
    ]);
    expect(log[0]).toMatchObject({ sensor: ID, runbook: false, approver: "automatic" });
    const answers = log.filter((event) => "result" in event).map((event) => event.result);
    expect(answers).toEqual(results.map((result: any) => result.text));
    expect(log[5].report).toEqual({ ...report, evidence_verified: true });
  },
);

test(
  "with the runbook there is one more tool, and every check works",
  { tag: ["@R18"] },
  async ({}, testInfo) => {
    const { tools, results, log } = attempt(
      testInfo.outputPath("attempt"),
      "auto",
      [
        ...CHECKS.map((name): Call => [
          name,
          name === "recalculate_entropy" ? { file: "file-0001" } : {},
        ]),
        ["search_runbook", { words: "disk full" }],
      ],
      { ARC_RUNBOOK: "yes", ARC_RUNBOOK_FILE: "/work/RUNBOOK.md" },
    );

    expect(tools.map((tool: any) => tool.name)).toEqual([
      ...CHECKS,
      ...REPAIRS,
      "search_runbook",
      "report",
    ]);
    expect(results.map((result: any) => result.is_error)).toEqual(Array(9).fill(false));
    expect(results[7].text).toContain('"10.20.0.12" is "Design workstation"');
    expect(results[8].text).toMatch(/^## Disk full\n[^]*\n\nAll sections: Every case; /);
    expect(log[0].runbook).toBe(true);
    expect(log.at(-1).heading).toBe("Disk full");
  },
);
