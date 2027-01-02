# Every control of the console

Written by `make report` from the last `make test-browser`. Do not edit it.

**62 of 62** controls passed (engineer 35 of 35, viewer 27 of 27).
A control counts once for each page and each user that sees it.

The run: 2027-01-02 04:22 UTC, in Chromium.

Other problems: none.

| Page | Element | User | What was checked | Result |
| --- | --- | --- | --- | --- |
| Sign in | field Username | engineer | Takes text. Empty is refused, and nothing is sent. An unknown user is refused | pass |
| Sign in | field Password | engineer | Takes text and hides it. Empty is refused, and nothing is sent. A wrong one is refused | pass |
| Sign in | button Sign in | engineer | Signs in, and the fleet page shows the user and the role | pass |
| Fleet | link Fleet | engineer | Stays on the fleet page, with its table | pass |
| Fleet | link Audit | engineer | Opens the audit log | pass |
| Fleet | link Switch user | engineer | Opens the sign-in page | pass |
| Fleet | link Wing Factory | engineer | Opens the page of this sensor | pass |
| Fleet | link Engine Test Center | engineer | Opens the page of this sensor | pass |
| Sensor | link Fleet | engineer | Opens the fleet page | pass |
| Sensor | link Audit | engineer | Opens the audit log | pass |
| Sensor | link Switch user | engineer | Opens the sign-in page | pass |
| Sensor | link Files of this sensor | engineer | Opens the files of this sensor | pass |
| Sensor | link Case N | engineer | The latest case: opens that case, with its description | pass |
| Sensor | field Short description | engineer | Takes text, at most 500 letters. Empty is refused, and nothing is sent. Only spaces are refused | pass |
| Sensor | button Open case | engineer | Opens a new case with the typed description, and shows it | pass |
| Files | link Fleet | engineer | Opens the fleet page | pass |
| Files | link Audit | engineer | Opens the audit log | pass |
| Files | link Switch user | engineer | Opens the sign-in page | pass |
| Files | link Back to the sensor | engineer | Opens the page of this sensor | pass |
| Case | link Fleet | engineer | Opens the fleet page | pass |
| Case | link Audit | engineer | Opens the audit log | pass |
| Case | link Switch user | engineer | Opens the sign-in page | pass |
| Case | status State | engineer | Shows the new state, and gets the focus after a button was pressed | pass |
| Case | link sensor-01 | engineer | Opens the page of this sensor | pass |
| Case | radio Round 1, with the runbook | engineer | Can be chosen, and then Play plays this attempt | pass |
| Case | radio Round 1, without the runbook | engineer | Is chosen at first, can be chosen again, and then Play plays this attempt | pass |
| Case | button Play | engineer | Plays up to the first proposal, which waits for approval | pass |
| Case | button Approve proposal 1 | engineer | Approves this proposal and nothing else, and the case goes on | pass |
| Case | button Play on | engineer | Plays on up to the second proposal, which waits for approval | pass |
| Case | button Approve proposal 2 | engineer | Approves this proposal and nothing else, and the case goes on | pass |
| Audit | link Fleet | engineer | Opens the fleet page | pass |
| Audit | link Audit | engineer | Stays on the audit log, with its table | pass |
| Audit | link Switch user | engineer | Opens the sign-in page | pass |
| Audit | link Case N | engineer | Every one leads to the case in its text. The first and the last on the page were opened | pass |
| Error | button Try again | engineer | Reads the data again. It stays while the problem lasts, and then the page is back | pass |
| Sign in | field Username | viewer | Takes text. Empty is refused, and nothing is sent. An unknown user is refused | pass |
| Sign in | field Password | viewer | Takes text and hides it. Empty is refused, and nothing is sent. A wrong one is refused | pass |
| Sign in | button Sign in | viewer | Signs in, and the fleet page shows the user and the role | pass |
| Fleet | link Fleet | viewer | Stays on the fleet page, with its table | pass |
| Fleet | link Audit | viewer | Opens the audit log | pass |
| Fleet | link Switch user | viewer | Opens the sign-in page | pass |
| Fleet | link Wing Factory | viewer | Opens the page of this sensor | pass |
| Fleet | link Engine Test Center | viewer | Opens the page of this sensor | pass |
| Sensor | link Fleet | viewer | Opens the fleet page | pass |
| Sensor | link Audit | viewer | Opens the audit log | pass |
| Sensor | link Switch user | viewer | Opens the sign-in page | pass |
| Sensor | link Files of this sensor | viewer | Opens the files of this sensor | pass |
| Sensor | link Case N | viewer | The latest case: opens that case, with its description | pass |
| Files | link Fleet | viewer | Opens the fleet page | pass |
| Files | link Audit | viewer | Opens the audit log | pass |
| Files | link Switch user | viewer | Opens the sign-in page | pass |
| Files | link Back to the sensor | viewer | Opens the page of this sensor | pass |
| Case | link Fleet | viewer | Opens the fleet page | pass |
| Case | link Audit | viewer | Opens the audit log | pass |
| Case | link Switch user | viewer | Opens the sign-in page | pass |
| Case | status State | viewer | Shows the state. The Tab key does not stop on it | pass |
| Case | link sensor-01 | viewer | Opens the page of this sensor | pass |
| Audit | link Fleet | viewer | Opens the fleet page | pass |
| Audit | link Audit | viewer | Stays on the audit log, with its table | pass |
| Audit | link Switch user | viewer | Opens the sign-in page | pass |
| Audit | link Case N | viewer | Every one leads to the case in its text. The first and the last on the page were opened | pass |
| Error | button Try again | viewer | Reads the data again. It stays while the problem lasts, and then the page is back | pass |
