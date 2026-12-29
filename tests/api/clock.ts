import { existsSync, readFileSync, renameSync, writeFileSync } from "node:fs";

import { expect } from "@playwright/test";

// The API tests hold the case clock (cases/case_clock.py). The sensors then work only
// when a round starts, so a test never waits for the next real report. With a clock that
// runs, as in the browser tests, these functions do nothing: the sensors work by
// themselves.
const CLOCK = "/clock/clock.json";
const SENSORS = ["sensor-01", "sensor-02"];

type Clock = { case_time: string; real_time: number | null; round: number };

const read = (): Clock => JSON.parse(readFileSync(CLOCK, "utf8"));

/** Renamed into place, so nobody reads half a file. */
function write(clock: Clock) {
  writeFileSync(`${CLOCK}.new`, JSON.stringify(clock));
  renameSync(`${CLOCK}.new`, CLOCK);
}

/** The reporter works last, so its mark means that a sensor has finished the round. */
async function finished(round: number) {
  const behind = () =>
    SENSORS.filter((id) => {
      const mark = `/sensors/${id}/rounds/reporter`;
      return !existsSync(mark) || Number(readFileSync(mark, "utf8")) < round;
    });
  await expect
    .poll(behind, {
      message: `both sensors finish round ${round}`,
      timeout: 20_000,
      intervals: [10],
    })
    .toEqual([]);
}

/** Held time passes, and then both sensors do their work once and report. */
export async function passTime(seconds: number) {
  if (read().real_time !== null) return;
  await finished(read().round);
  const { case_time, round } = read();
  const later = new Date(Date.parse(case_time) + seconds * 1000).toISOString();
  write({ case_time: later, real_time: null, round: round + 1 });
  await finished(round + 1);
}

export const settle = () => passTime(0);
