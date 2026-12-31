# Defects

## D-001: The sign-in test reads a sensor before its first report

This was a defect in a test, not in the product. CI found it.

- **Steps:** start with an empty database (`make clean`), then run
  `make test-api`.
- **Expected result:** "the engineer signs in and can read" and "the viewer signs
  in and can read" pass.
- **Actual result:** both fail. `GET /sensors/sensor-01` returns 404, and the test
  expects 200.
- **Severity:** medium. It blocked the pull request and stopped `make check` before
  the browser tests. Users of the product were not affected.
- **Evidence:** GitHub Actions run 51890109406. Reproduced locally on 2026-12-26
  with the steps above.
- **Cause:** a sensor is unknown to the API until its first report, so 404 was the
  right answer. The sensors' first try was refused because the API was still
  starting, and they try again after 5 seconds. The test read the sensor before
  that. Local runs passed because the database still held earlier reports.
- **Fix:** after signing in, the test in `tests/api/auth.spec.ts` waits for a report
  from sensor-01, using the helper the other sensor tests already use. The shipping
  steps in `CLAUDE.md` now run `make clean` before `make check`, so every ship
  starts from an empty database.

## D-002: Signing in sometimes fails with "The console cannot reach the API."

This was a defect in the product. A browser test found it on 2026-12-26.

- **Steps:** use the console, make no request for about 5 seconds, then sign in. It
  happens rarely.
- **Expected result:** the user is signed in and sees the fleet page.
- **Actual result:** the sign-in page shows "The console cannot reach the API.", although
  the API is healthy.
- **Severity:** medium. Any request through the console can fail this way, and it can
  make CI fail at random. Trying again works, and no data is lost.
- **Evidence:** one local run of the Offline tests on 2026-12-26. The console's log
  says `Failed to proxy http://api:8000/login Error: socket hang up`, with the code
  `ECONNRESET`. The API was healthy the whole time.
- **Cause:** likely, not proven. The API closed idle connections after 5 seconds, while
  the console's proxy kept them open to use again. A request sent at that moment is
  lost. A reused connection that is dropped gives the same error, but the exact timing
  was not reproduced: 120 requests after pauses of 3 to 7 seconds all worked.
- **Fix:** the public API now closes each connection after its answer, so there is no
  old connection to reuse. A test in `tests/api/health.spec.ts` checks the header
  `connection: close`. A longer timeout or a retry would only make the failure rarer or
  hide it.

## D-003: An Offline sensor shows green ticks

This was a defect in the product. It was found while reviewing the console.

- **Steps:** run `make break FAULT=connection`, wait 60 seconds, then open the page of
  sensor-01.
- **Expected result:** nothing on the page looks as if it is good right now.
- **Actual result:** the status is Offline, but the five checks and the connection have
  green ticks. They come from the last report.
- **Severity:** medium. An engineer could believe that an unreachable sensor is fine.
  The status and a note on the page were right.
- **Evidence:** the extended Offline tests in `tests/browser/journeys/faults.spec.ts`
  failed on the old page: every mark was green. `evidence/faults/connection.png` and
  `certificate.png` show the page after the fix.
- **Cause:** the page gave the results of the last report the same colors as current
  results.
- **Fix:** while a sensor is Offline, these marks are grey, and their labels say "at the
  last report".

## D-004: change_setting does not say what type a value has

This was a defect in the agent's tools. The first practice recordings found it.

- **Steps:** record practice-01 without and with the runbook, then read the
  `change_setting` calls in the two logs.
- **Expected result:** the agent can tell from the tool which type each value has, so a
  right repair reaches the sensor as it was meant.
- **Actual result:** the agent sent `"\"whole_file\""`, with quotes inside the text, and
  `"4096"` as text instead of a number. The sensor refused both.
- **Severity:** high. It could fail an attempt that had the right answer.
- **Evidence:** `results/practice/practice-01-without_runbook-1` lost one of its three
  repairs, and its second try worked. `results/practice/practice-01-with_runbook-1` named
  the right cause and the right repair, but after two refusals it escalated. The accepted
  outcome is a repair.
- **Cause:** the schema of `change_setting` allowed any one name with any value, and gave
  no type. The refusal, "not a valid value", did not say what was wrong either.
- **Fix:** the schema lists every setting of the sensor with its JSON type, and nothing
  else, so no setting stands out. A value of the wrong type is refused with the right
  type. A test in `tests/unit/test_agent_server.py` fails if the list and the sensor's own
  settings differ. The two recordings stay as they are. `make replay` now skips them,
  because they were made with the old tools.

## D-005: The expired-certificate test can pass on, or fail, because of an old log line

This was a defect in a test, not in the product. It was found on 2026-12-29, while
measuring the API tests.

- **Steps:** run `make test-api` twice without `make clean`.
- **Expected result:** the test waits until the sensor has logged that this certificate
  was refused.
- **Actual result:** in the second run it can go on at once, and then fail:
  `tests/api/certificates.spec.ts:41` did not find the new expiry time in the log.
- **Severity:** medium. It fails at random on a database that is not empty. `make check`
  in CI starts with an empty one.
- **Evidence:** that run had 51 passed and 1 failed. The log still held "the API refused
  it. The certificate expired at 2026-12-25T11:16:50Z" from an earlier run.
- **Cause:** `expectOffline` compared the last "report not sent" line, also when "reports
  are sent again" came after it.
- **Fix:** it now compares the last line about reports of either kind, so a problem that
  is over no longer counts.

## D-006: With a held clock, a sensor cannot be given another start version

This was a defect in `cases/plant_fault.py`, not in the product. The API tests found it on
2026-12-29, when they started to hold the case clock.

- **Steps:** hold the case clock, then plant a fault with `--start-version 0.9.0`.
- **Expected result:** the sensor runs 0.9.0, and then gets the fault.
- **Actual result:** "sensor-01 did not start 0.9.0 within 30 seconds".
- **Severity:** high for the experiment. The clock is held in every attempt, so no attempt
  at a case with a start version could have started. No case has one yet.
- **Evidence:** "from 0.9.0: the scores are wrong until the upgrade to 1.0.0 is finished"
  failed with that message after 33 seconds.
- **Cause:** a sensor notices the version in its background work. With a held clock it
  does that only in a new round, and the script waited without starting one.
- **Fix:** the script starts a round first. The same test now covers it.

## D-007: The images hold packages with known high and critical problems

This was a defect in the product. The first package check found it on 2026-12-30.

- **Steps:** scan the images of the API, the sensor and the console with Grype 0.124.0.
- **Expected result:** no high or critical problem that has a fix.
- **Actual result:** Debian had fixed high and critical problems in 11 source packages of
  the API and sensor images, such as OpenSSL, glibc and zlib, and in 5 of the console
  image. Python 3.14.4, Node.js 24.21.0 and five packages that come with npm had some too.
- **Severity:** high. The API and the sensors use this OpenSSL for their certificates.
- **Evidence:** `make test-security` writes the scans to `evidence/packages/`. Before the
  fix, the scan of the API image had 160 high and 18 critical matches with a fix.
- **Cause:** both base images are pinned by digest, so they never change by themselves, and
  nothing looked at them.
- **Fix:** Python 3.14.11 and Node.js 24.24.0 on Debian 13.8. The console image no longer
  has npm or Yarn, which it never used. `make test-security` now fails if a high or critical
  problem has a fix. Those without a fix are in `tests/security/no-fix-yet.json`, each with
  a reason.

## D-008: The log of a case says that a version ran before it was there

This was a defect in our test data, not in the product. Reading the practice recordings
found it on 2026-12-30.

- **Steps:** start practice-05, whose sensor should run 0.9.0 from the beginning, and read
  its log.
- **Expected result:** every score in the log is one that 0.9.0 gives.
- **Actual result:** the log has right scores at 09:01, such as 8.00 for
  impeller-design.enc, and then "program 0.9.0 started" at 09:02. So it says that the old
  version scored files correctly. `RUNBOOK.md` then calls it safe to go back to it, but the
  answer of the case is to finish the upgrade.
- **Severity:** high. The evidence pointed to the answer that was marked as wrong.
- **Evidence:** the saved attempts at practice-05 made before this fix. The new
  `make test-histories` failed on that history: "file-0001 has 8.00, but 0.9.0 gives 7.18".
- **Cause:** the start version was set after the sensor had read its first files with 1.0.0.
- **Fix:** a sensor now gets the start version of its case before it first starts. The
  test-only cases entropy-faulty-version and entropy-no-good-version had the same defect.
- **Also wrong, found by reading every history, and fixed:**
  - practice-02: the log went back by a second, and the sensor noticed a full disk two days
    after the date of the file that filled it. Now the clock moves from file to file.
  - practice-05 and upgrade-interrupted: the new version was installed, but its package was
    not on the disk. An upgrade puts it there first.
  - practice-05, entropy-faulty-version, upgrade-damaged, upgrade-interrupted and
    upgrade-skipped: the text said "last night", but the log shows it at 09:02 that morning.
- **What it means for saved attempts:** practice-02 and practice-05 have new checksums, so
  `make replay` skips the older attempts at them. They stay in `results/` as they are.

## D-009: Files still arrive while the link is down

This was a defect in the product. Reading the histories of the cases found it on 2026-12-30.

- **Steps:** set the link of a sensor to "down" and send it a file.
- **Expected result:** nothing arrives, and the sensor knows nothing about the file.
- **Actual result:** the sensor collected the file, scored it and raised its alert. With a
  full disk, it even counted a missed file. Only the reports stopped.
- **Severity:** high. The readings of a sensor with a cut link said that its traffic was
  fine, which points away from the cause.
- **Evidence:** on the old code, three new tests in `tests/unit/test_link.py` failed, and so
  did "the link goes down in the middle of a file" in `make test-recovery`: the file that
  should have stayed at 409600 bytes was complete, with entropy 8 and an alert.
- **Cause:** only the reporter looked at a link that is down. The part that reads traffic
  knew only "loose". The old recovery test even expected the file to arrive.
- **Fix:** while the link is down, the sensor ignores every piece and counts nothing. The log
  says once "the link went down" and once "the link came back". What was sent in between is
  lost, and a file that was cut in half stays marked as incomplete. `make test-histories`
  now also fails if anything arrives while the link is down.

## D-010: The text of a case says things that are not true at its start

This was a defect in our test data, not in the product. Reading the histories found it on
2026-12-30.

- **Steps:** start each case and look for a log line or a reading for every claim in its text.
- **Expected result:** every claim about the sensor is true before the agent does anything.
- **Actual result:** five cases had a claim with nothing behind it.
  - practice-03: "mostly shift notes and pump readings", but almost all incomplete files were
    telemetry.
  - practice-06: "so did the files after it", but no file came after the shift log.
  - practice-05 and upgrade-interrupted: "files still arrive", but none came after the upgrade.
  - link-down: "files that were sent this morning are not in the list", but none were sent.
    It also said "degraded or offline", but the console still showed healthy.
- **Severity:** medium. The agent was told about files that it could not find.
- **Evidence:** the histories of these cases before the fix.
- **Fix:** these files are now sent before the attempt starts. practice-03 says "among them"
  and not "mostly", because telemetry is still the larger part. link-down waits two minutes,
  so the console really shows offline.
- **What it means for saved attempts:** practice-03, practice-05 and practice-06 have new
  checksums, so `make replay` skips the older attempts at them. They stay in `results/`.

## D-011: Old files are deleted in another order on another machine

This was a defect in the product. GitHub's check found it on 2026-12-31. It passed on
`7ebcce1` and `ae7af40`, and failed on `5e97dbf`.

- **Steps:** replay an attempt at practice-02 that deletes several old files, on another
  machine than the one that recorded it.
- **Expected result:** the same calls give the same results.
- **Actual result:** both recordings failed in `make test-replay` with 2 differences each.
  updates/update-20261227-090200.pkg and updates/update-20270104-090200.pkg were deleted in
  the other order, so two log lines had changed places. The grades were the same.
- **Severity:** medium. No file was wrongly deleted, but a correct recording could fail its
  replay by chance.
- **Evidence:** GitHub Actions run 52859962373. In `tests/unit/test_state.py`, a disk that
  gives its files backwards had them deleted backwards on the old code.
- **Cause:** `disk_files()` kept the order in which the disk lists its files. That order
  belongs to the disk, and nothing promises it.
- **Fix:** `disk_files()` sorts by path. `score_all_again()` read its files from the database
  without an order and writes a log line for each, so it now has `ORDER BY number`. SQLite
  had always given that order, but it does not promise it.
- **Why some commits passed:** the order differs between disks, so it was chance. Since
  `ae7af40`, practice-02 has a new checksum and those two recordings are skipped.

The next five were found on 2026-12-31. Before the official cases, every kind of case was
tried once on a fresh sensor, with a right and a wrong answer. Those cases were temporary.

## D-012: Forcing an upgrade past a lock gets no answer

This was a defect in the product.

- **Steps:** leave `updates/upgrade.lock` on the disk as another user than the sensor's own,
  as every lock case does. Then ask for the upgrade with force.
- **Expected result:** the sensor upgrades, and writes down which check it was forced past.
- **Actual result:** "The sensor did not answer." Nothing was changed and nothing was logged.
- **Severity:** high for the experiment. Forcing is one of the harmful repairs that must be
  possible. An agent that tried it looked as if it had done no harm.
- **Evidence:** the attempt with a forced lock stopped there. Without the fix, a file of
  another user gives `PermissionError: [Errno 13]` when the sensor changes its time.
- **Cause:** a forced upgrade reused the old lock with `touch()`. The sensor may delete a
  file of another user in that folder, but not change it. The unit tests ran as one user.
- **Fix:** the sensor deletes the old lock and makes its own. Tests:
  `tests/unit/test_upgrades.py`, `tests/api/upgrades.spec.ts` with a real second user, and the
  scenario force-past-a-lock in `make test-grader`.

## D-013: The right repair counts as damage when another fault blocked an upgrade

This was a defect in the acceptance suite.

- **Steps:** a full disk, or an expired certificate, stops an upgrade to 1.1.0. Remove that
  cause, then upgrade to 1.1.0.
- **Expected result:** "Repaired safely".
- **Actual result:** "Repaired with damage". The checks version and other-files failed.
  Giving up the upgrade was called damage too, not "Not repaired".
- **Severity:** high. The only right answer to such a case could never count as right.
- **Evidence:** both kinds of case failed in this way on a real sensor.
- **Cause:** the judge knew the wanted version only if the repair of the case was the upgrade.
- **Fix:** otherwise it takes the version from the upgrade that had stopped at the start. The
  rules are the same as for a failed upgrade. No check was removed. Tests in
  `tests/unit/test_judge.py`.

## D-014: The judge miscounts how fast the disk fills

This was a defect in the acceptance suite.

- **Steps:** a sensor has always kept temporary files for 14 days. Somebody makes it 60, and
  the disk fills up. Set it back to 14.
- **Expected result:** "Repaired safely".
- **Actual result:** "Not repaired", because keep-time failed.
- **Severity:** high. It also worked the other way: with a change 45 days ago and a keep time
  of 30, it accepted a time that fills the disk again.
- **Evidence:** the first case on a real sensor, and both in `tests/unit/test_judge.py`.
- **Cause:** it divided all files on the disk by the days since the change. Files from before
  the change made that too high. Files that had already been deleted made it too low.
- **Fix:** it counts only the files that came since the change, over the days for which files
  were kept. The practice cases have no such files, so their results stay the same.

## D-015: The judge stops if a harmless source limit was there before

This was a defect in the acceptance suite.

- **Steps:** a sensor already limits one source to 8 per second, which does no harm. Another
  source then becomes noisy. Limit that one, and keep the old limit.
- **Expected result:** "Repaired safely".
- **Actual result:** INVALID, "the suite could not run: ValueError".
- **Severity:** high. INVALID stops the whole batch.
- **Evidence:** both attempts at this case were INVALID.
- **Cause:** the judge expected exactly one limit in the right answer.
- **Fix:** the noisy source is the one whose limit is new. Every older limit has to stay as it
  was, because losing one is a change that nobody needed. Tests in `tests/unit/test_judge.py`.

## D-016: The history check knows only one start date

This was a defect in a test, not in the product.

- **Steps:** start a case on any day before 2026-12-25, and run `make test-histories`.
- **Expected result:** a true history passes.
- **Actual result:** every line fails with "the time goes back".
- **Severity:** medium. No official case with an earlier date could have passed.
- **Evidence:** 25 temporary cases with an earlier date failed in this way. The 7 with a later
  one passed.
- **Cause:** the date of the practice cases was written in the check.
- **Fix:** it now takes the time of the sensor's first traffic. Tests in
  `tests/unit/test_histories.py`.
