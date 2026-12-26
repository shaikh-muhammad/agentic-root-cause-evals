/** The REST API, as this console uses it, and who is signed in. */

import { useRouter } from "next/navigation";
import { useEffect, useReducer, useState } from "react";

export type User = { username: string; role: "engineer" | "viewer" };

export type Sensor = {
  id: string;
  name: string;
  status: "healthy" | "degraded" | "offline";
  version: string;
  disk_used_percent: number;
  dropped_total: number;
  last_report_at: string;
};

export type SensorDetail = Sensor & {
  connection_verified: boolean;
  checks: { name: string; result: "ok" | "failed"; reading: string }[];
  logs: { id: string; time: string; level: string; message: string }[];
  latest_case_id: number | null;
};

export type SensorFile = {
  id: string;
  name: string;
  type: string;
  size: number;
  complete: boolean;
  entropy: number | null;
  alert: "high_entropy" | null;
};

export type ToolCall = { tool: string; arguments: Record<string, unknown> };

export type Attempt = {
  id: string;
  source: "scripted" | "recording";
  round: number;
  condition: "without_runbook" | "with_runbook";
};

export type Case = {
  id: number;
  sensor_id: string;
  description: string;
  state:
    | "open"
    | "investigating"
    | "waiting_for_approval"
    | "resolved"
    | "escalated"
    | "no_fault_found";
  attempt: Attempt | null;
  steps: (ToolCall & { result: string })[];
  proposals: (ToolCall & { number: number; after_step: number; approved: boolean })[];
  attempts: Attempt[];
};

export type Report = {
  cause: string;
  evidence: string[];
  action: string;
  proposal: ToolCall | null;
  evidence_verified: boolean;
  check_first: string | null;
  claim: string;
};

export type AuditEntry = {
  id: number;
  time: string;
  who: string;
  what: string;
  case_id: number | null;
  detail: string;
};

const USER = "user";
const REFRESH_EVERY = 3_000;
const GIVE_UP_AFTER = 10_000;

export function saveUser(user: User) {
  sessionStorage.setItem(USER, JSON.stringify(user));
}

/** Null until the browser has read it. Without a user, it leads to the sign-in page. */
export function useUser(): User | null {
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  useEffect(() => {
    const saved = sessionStorage.getItem(USER);
    if (saved) setUser(JSON.parse(saved));
    else router.replace("/");
  }, [router]);
  return user;
}

/** Fails with an Error whose message can be shown to a person. */
export async function call<T>(path: string, body?: object): Promise<T> {
  let response: Response;
  let answer: any;
  try {
    response = await fetch(`/api${path}`, {
      method: body ? "POST" : "GET",
      headers: body && { "Content-Type": "application/json" },
      body: body && JSON.stringify(body),
      cache: "no-store",
      signal: AbortSignal.timeout(GIVE_UP_AFTER),
    });
    answer = await response.json();
  } catch {
    throw new Error("The console cannot reach the API.");
  }
  if (response.ok) return answer;
  // At sign-in, 401 means a wrong password.
  if (response.status === 401 && path !== "/login") {
    sessionStorage.removeItem(USER);
    window.location.replace("/?ended");
  }
  const details = (answer.details ?? []).map(
    ({ field, message }: { field: string; message: string }) => ` ${field}: ${message}.`,
  );
  throw new Error((answer.message ?? "The API had a problem.") + details.join(""));
}

/**
 * Reads this path, and with refresh, again every few seconds. After an error, the last
 * data stays. Without a path, it waits.
 */
export function useApi<T>(path: string | null | undefined, refresh = false) {
  const [state, setState] = useState<{ path?: string; data?: T; error?: string }>({});
  const [reloads, reload] = useReducer((count: number) => count + 1, 0);

  useEffect(() => {
    if (!path) return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    async function load(path: string) {
      try {
        const data = await call<T>(path);
        if (!stopped) setState({ path, data });
      } catch (error) {
        const { message } = error as Error;
        if (!stopped) {
          setState((last) => ({
            path,
            data: last.path === path ? last.data : undefined,
            error: message,
          }));
        }
      }
      if (refresh && !stopped) timer = setTimeout(load, REFRESH_EVERY, path);
    }
    load(path);
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [path, refresh, reloads]);

  const isCurrent = state.path === path;
  return {
    data: isCurrent ? state.data : undefined,
    error: isCurrent ? state.error : undefined,
    setData: (data: T) => path && setState({ path, data }),
    reload,
  };
}
