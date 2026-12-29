import { readdirSync, readFileSync, writeFileSync } from "node:fs";

import { test } from "@playwright/test";

import { FilesPage } from "../browser/pages/files.page";
import { SensorPage } from "../browser/pages/sensor.page";
import { SignInPage } from "../browser/pages/sign-in.page";
import { shannonEntropy } from "./entropy";

// It only writes down what it sees. judge.py decides what is right, so nothing here can
// stop the checks that come after it.
const ID = "sensor-01";
const EVIDENCE = "/work/evidence";
const SENT = `${EVIDENCE}/sent`;
const DISK = `/sensors/${ID}/disk/files`;

/** The real score of each of these files, from its bytes. */
const scores = (folder: string, names: string[]) =>
  Object.fromEntries(
    names.map((name) => [name, shannonEntropy(readFileSync(`${folder}/${name}`))]),
  );

test("what the console shows, and the real scores", async ({ page }) => {
  const signInPage = new SignInPage(page);
  const sensorPage = new SensorPage(page);
  const filesPage = new FilesPage(page);

  await signInPage.signIn("viewer");
  await sensorPage.open(ID);
  const checks = await sensorPage.checkRows();
  const facts = await sensorPage.facts();
  await page.screenshot({ path: `${EVIDENCE}/sensor.png`, fullPage: true });
  await filesPage.open(ID);
  const files = await filesPage.rows();

  const complete = readdirSync(DISK).filter((name) => name.endsWith(".bin"));
  const onDisk = Object.entries(scores(DISK, complete)).map(([name, score]) => [
    name.replace(/\.bin$/, ""),
    score,
  ]);
  const found = {
    facts,
    checks,
    files,
    sent: scores(SENT, readdirSync(SENT)),
    real_scores: Object.fromEntries(onDisk),
  };
  writeFileSync(`${EVIDENCE}/console.json`, JSON.stringify(found));
});
