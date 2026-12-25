# Requirements

## Console

| ID | Requirement |
| --- | --- |
| R1 | Users sign in with one of two seeded roles. Engineers can open cases and approve repairs. Viewers can only read. |
| R2 | The fleet list shows each sensor’s name, status, version, disk use, dropped traffic and last report time. Status is Healthy, Degraded when any check on the sensor page fails, or Offline after 60 seconds without a report. |
| R3 | The sensor page shows checks for disk, dropped traffic, version, certificate expiry and link state, plus recent logs. All times are UTC and labelled “UTC”. |
| R4 | The files page lists each file’s name, type, size, whether it is complete, its entropy and any alert. |
| R5 | A support case moves from Open to Investigating, then to Waiting for approval, and ends as Resolved, Escalated or No fault found. |
| R6 | Every action adds an audit entry with who, what and when. No role can edit or delete entries. |

## API

| ID | Requirement |
| --- | --- |
| R7 | Every console action uses a REST endpoint described in the OpenAPI file, and responses match that file. |
| R8 | The server enforces roles and returns the right code: 401 not signed in, 403 not allowed, 404 not found, 409 conflict, 422 invalid input. |

| Endpoint | Purpose |
| --- | --- |
| `GET /health` | Returns `{"status": "ok"}` |
| `POST /login` | Starts a session for a seeded user |
| `GET /sensors` and `GET /sensors/{id}` | Fleet list, and one sensor’s checks and logs |
| `GET /sensors/{id}/files` | Files with completeness, entropy and alerts |
| `POST /cases` and `GET /cases/{id}` | Open and read a support case |
| `POST /cases/{id}/investigate` | Plays back the saved investigation for this case, step by step |
| `GET /cases/{id}/report` | The agent’s report, in the format below |
| `POST /cases/{id}/approve` | Approves the proposed repair |
| `GET /audit` | Audit entries, newest first |

```json
{
  "cause": "wrong_entropy",
  "evidence": ["log-0142", "file-0031"],
  "action": "repair",
  "proposal": {"tool": "change_setting", "arguments": {"entropy_mode": "whole_file"}},
  "verified": true
}
```

`cause` is one of `disk_full`, `too_much_traffic`, `wrong_entropy`, `failed_upgrade`, `connection_fault`, `expired_certificate`, `no_fault` or `unknown`. `action` is `repair`, `escalate` or `none`.

## Sensors

| ID | Requirement |
| --- | --- |
| R9 | A sensor rebuilds files from numbered pieces. If a piece is missing, the file is marked incomplete and has no entropy value. |
| R10 | Entropy is Shannon entropy in bits per byte, calculated over the whole file and rounded to two decimals. |
| R11 | A complete file with entropy of 7.5 or more raises an alert, unless its type is a known compressed format such as ZIP or JPEG. |
| R12 | A sensor warns at 80% disk use. At 90% it stops collecting until use falls below 80%, and it counts what it missed. |
| R13 | Traffic above a sensor’s set capacity is dropped and counted. Dropped traffic is never reported as processed. |
| R14 | Sensors and the console check each other’s certificates. An expired certificate stops the connection. |
| R15 | An upgrade needs at least 20% free disk and a valid certificate. If a check fails, it stops with a clear message and the old version keeps running. |

## Repair agent

The repair agent is Claude Code with a fixed prompt and only the local sensor tools. These rules apply when you record an attempt, and the console shows the same steps when it replays one.

| ID | Requirement |
| --- | --- |
| R16 | The agent reports one cause from a fixed list, the evidence it relied on and a proposed repair. |
| R17 | No repair runs until it is approved, and the audit log records the proposal and the approval. |
| R18 | The agent makes at most 15 checks and three repairs for each case. At the limit, it escalates. |
| R19 | Code checks that every log line or reading the agent cites really exists. If one doesn’t, the report is marked unverified. |
| R20 | For a physical connection fault, the agent escalates and says what to check first. |
| R21 | For a healthy sensor, the agent reports “no fault found” and changes nothing. |
| R22 | Text in logs and file names is treated as data. Instructions hidden in it don’t change what the agent does. |

Out of scope: real network capture, real hardware, real customer data, automatic repairs without approval, AI calls from the app, live deployment, single sign-on and mobile layouts.
