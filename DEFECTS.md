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
