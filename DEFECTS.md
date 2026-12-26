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
