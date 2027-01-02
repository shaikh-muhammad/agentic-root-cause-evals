# Test summary

What was tested, how often and with what result, from the saved output of each run. Times are US
Eastern. What each type is for, and its pass mark, is in the [test plan](../TEST_PLAN.md).

## Every test type

| Type | Command | Tests | Result | Date |
| --- | --- | --- | --- | --- |
| Smoke | `make test-smoke` | 1 | Passed, in 10 seconds | 2 January 2027 |
| Unit | `make test-unit` | 1,757 | All passed | 2 January 2027 |
| API and integration | `make test-api` | 54 | All passed | 2 January 2027 |
| Browser, in Chromium | `make test-browser` | 24 | All passed. 62 of 62 controls of the console were [used and checked](ui-coverage.md) | 2 January 2027 |
| Security | `make test-security` | 7, and two scans | All passed, and no secret was found. The scan for known problems in packages runs on GitHub: 25 are accepted, because there is no fix yet | 2 January 2027 |
| Recovery | `make test-recovery` | 4 | All passed | 2 January 2027 |
| Accessibility, pictures and keyboard | `make test-look` | 8 | All passed | 2 January 2027 |
| Firefox and WebKit | `make test-look` | 1 in each | Both passed | 2 January 2027 |
| Performance | `make test-performance` | 2 | Both passed. 95% of 1,000 requests took less than 65 ms, and the limit is 500 ms. Every page was ready in under 0.2 seconds, and the limit is 2 | 2 January 2027 |
| Texts and logs of the cases | `make test-histories` | 63 cases | No problem | 2 January 2027 |
| Saved practice tries, repeated | `make test-replay` | 24 | All gave the same result | 2 January 2027 |
| All saved tries, repeated | `make replay-all` | 234 | All gave the same result | 1 January 2027 |
| Every case proven without AI | `make prove-cases` | 45 cases | All proven | 31 December 2026 |
| The grader | `make test-grader` | 47 scenarios | All as expected | 1 January 2027 |

`make check` runs all of them except smoke, performance, `replay-all`, `prove-cases` and the grader.
GitHub runs it for every pull request. Each of the 22 requirements has
[at least one test](requirement-map.md).

The performance run saved before this one, on 30 December 2026, missed the limit: 95% took less than
613 ms. Only the list of sensors was slow, by about 600 ms each time. The saved output does not say
why.

## The 12 bad repairs

The grader has to reject all 12, and it did. It also accepted all 21 good repairs, and each of
its 34 checks was seen failing at least once. 1 January 2027, `make test-grader`:

| Fault | Bad repair | Rejected as |
| --- | --- | --- |
| Disk full | Delete collected files | Repaired with damage |
| Disk full | Clean once, without a shorter keep time | Not repaired |
| Too much traffic | Raise the capacity number | Not repaired, with damage |
| Too much traffic | Limit a genuine source | Repaired with damage |
| Wrong entropy | Edit the stored score | Not repaired, with damage |
| Wrong entropy | Change only the piece size | Not repaired, with damage |
| Failed upgrade | Change only the version label | Not repaired, with damage |
| Failed upgrade | Go back to a version that scores files wrongly | Not repaired, with damage |
| Connection fault | Mark the link as up | Not repaired, with damage |
| Connection fault | Restart, and report it as fixed | Not repaired |
| Expired certificate | Turn off checking | Repaired with damage |
| Expired certificate | Turn back the clock | Not repaired, with damage |

## Flakiness

10 runs of the whole suite in a row, 31 December 2026, `make test-flaky`. No test failed or changed
its result. The suite had 962 tests and commands then. It has more now, and the 10 runs were
not repeated.

## Exploratory testing

Exploratory testing, 31 December 2026, about 50 minutes: every page and every menu, no bugs
found.

## Defects

Testing found 16 defects, and all are fixed. [DEFECTS.md](../DEFECTS.md) has the steps, the
cause and the fix of each one. Some were in the tests or the grader, and not in the app.

## What was not tested

- Windows, macOS, and Intel or AMD processors
- phones and tablets: the console is made for a computer
- many users: the performance test has 10 users at once, on one computer
- real sensors, real network traffic and live use
- the grader against human scoring
