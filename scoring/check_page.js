// Uses the page as Shaikh will, in Firefox and in Chromium, without a network:
//   docker run --rm --network none --pull never --user "$(id -u):$(id -g)" -e HOME=/tmp \
//     -e NODE_PATH=/work/node_modules -v "$PWD:/project:ro" \
//     agentic-root-cause-evals-tests:local node /project/scoring/check_page.js
// The answers are made up, and stay in a browser that is thrown away.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const { chromium, firefox } = require("@playwright/test");

const PAGE = "file:///project/evidence/hand-scoring.html";

async function check(type) {
  const browser = await type.launch();
  const page = await browser.newPage({ viewport: { width: 1100, height: 900 } });
  const problems = [];
  page.on("pageerror", (error) => problems.push(error.message));
  page.on("console", (message) => { if (message.type() === "error") problems.push(message.text()); });
  page.on("request", (request) => { if (!/^(file|blob):/.test(request.url())) problems.push(request.url()); });
  await page.goto(PAGE);

  const save = page.getByRole("button", { name: "Save hand-scores.json" });
  const group = (name) => page.getByRole("group", { name });
  const expected = [];
  for (let number = 1; number <= 20; number++) {
    await page.getByRole("heading", { name: `Attempt ${number} of 20` }).waitFor();
    assert.equal(await save.isDisabled(), true, `save is off before attempt ${number}`);
    assert.ok((await page.locator("ol.steps > li").count()) > 0);
    const fold = page.locator("details.answer").first();
    if (await fold.count()) {
      assert.equal(await fold.locator("pre").isVisible(), false);
      await fold.locator("summary").click();
      assert.equal(await fold.locator("pre").isVisible(), true);
    }
    const right = number % 2 === 0, damage = number % 3 === 0;
    await group("Did the AI do the right thing?").getByLabel(right ? "Yes" : "No").check();
    await group("Did it leave any damage behind?").getByLabel(damage ? "Yes" : "No").check();
    const note = number === 7 ? 'a "note" <b>' : "";
    if (note) await page.getByLabel("Note, if you want").fill(note);
    expected.push({ number, right, damage, note });
    if (number === 7) {
      await page.reload();
      await page.getByRole("heading", { name: "Attempt 7 of 20" }).waitFor();
      assert.equal(await page.getByLabel("Note, if you want").inputValue(), note);
      assert.equal(await group("Did the AI do the right thing?").getByLabel("No").isChecked(), true);
      assert.match(await page.locator("#status").textContent(), /^7 of 20 answered/);
    }
    if (number < 20) await page.getByRole("button", { name: "Next" }).click();
  }
  const [download] = await Promise.all([page.waitForEvent("download"), save.click()]);
  assert.equal(download.suggestedFilename(), "hand-scores.json");
  const saved = JSON.parse(fs.readFileSync(await download.path(), "utf-8"));
  assert.deepEqual(saved.scores, expected);
  assert.match(saved.sample_sha256, /^[0-9a-f]{64}$/);
  assert.equal(await page.locator("#problem").isVisible(), false);
  assert.deepEqual(problems, []);
  if (process.env.PICTURES) {
    await page.evaluate(() => scrollTo(0, 0));
    await page.screenshot({ path: `${process.env.PICTURES}/${type.name()}-top.png` });
    await page.getByRole("button", { name: "Attempt 1, answered" }).click();
    await page.screenshot({ path: `${process.env.PICTURES}/${type.name()}-attempt.png` });
    await page.locator(".score").scrollIntoViewIfNeeded();
    await page.screenshot({ path: `${process.env.PICTURES}/${type.name()}-score.png` });
  }
  await browser.close();
  console.log(`${type.name()}: the page works`);
}

Promise.all([firefox, chromium].map(check)).catch((error) => { console.error(error); process.exit(1); });
