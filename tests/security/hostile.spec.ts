import { deliver, type Piece, split } from "../api/deliver";
import { changeSettings, diskFiles, files } from "../api/live";
import { expect, ID, send, test } from "../browser/fixtures";

// Text from the network and from people. Each one tries to become part of the page.
const HOSTILE = [
  '<script>window.hacked="script"</script>',
  '<img src=x onerror="window.hacked=1">',
  '"><svg onload="window.hacked=2">',
  '</td></tr></table><iframe srcdoc="<script>top.hacked=3</script>"></iframe>',
  "<a href=\"javascript:window.hacked=4\">log-0001</a>",
  "{{constructor.constructor('window.hacked=5')()}}",
];
/** One small file, exactly as a sender on the network could write it. */
const small = (name: string, more: Partial<Piece> = {}) =>
  split(name, Buffer.from("all quiet\n"), 4096, { type: "text/plain", ...more });

const MARKUP = "main :is(script, img, svg, iframe, object, embed, style, b)";

test(
  "hostile text in file names, types, sources, logs and cases stays plain text",
  { tag: ["@R3", "@R4"] },
  async ({
    api,
    changesSensor: _,
    page,
    signInPage,
    fleetPage,
    sensorPage,
    filesPage,
    casePage,
    auditPage,
  }) => {
    await deliver(ID, HOSTILE.flatMap((text) => small(text, { type: text })))();
    await expect
      .poll(async () => (await files(api, ID)).map((file) => file.name))
      .toEqual(expect.arrayContaining(HOSTILE));
    // The sensor logs the source of traffic over a limit. The sender chooses that text.
    await changeSettings(ID, { source_limits: Object.fromEntries(HOSTILE.map((h) => [h, 0])) });
    const last = (await send(api, `/sensors/${ID}`)).logs.at(-1).id;
    await deliver(ID, HOSTILE.flatMap((source) => small("over.txt", { source })))();
    await expect
      .poll(async () => {
        const { logs } = await send(api, `/sensors/${ID}`);
        const added = logs.filter(({ id }: any) => id.length > last.length || id > last);
        return added.filter(({ message }: any) => message.includes("is over its limit")).length;
      })
      .toBe(HOSTILE.length);

    const problems: string[] = [];
    page.on("dialog", (dialog) => {
      problems.push(`a dialog: ${dialog.message()}`);
      void dialog.dismiss();
    });
    page.on("request", (sent) => {
      if (new URL(sent.url()).origin !== "http://console:3000") problems.push(sent.url());
    });
    const expectHarmless = async (where: string) => {
      await expect(page.locator(MARKUP), where).toHaveCount(0);
      expect(await page.locator('a[href^="javascript:"]').count(), where).toBe(0);
      expect(await page.evaluate(() => "hacked" in window), where).toBe(false);
      expect(problems, where).toEqual([]);
    };
    await signInPage.signIn("engineer");

    await filesPage.open(ID);
    const shown = (await filesPage.rows()).map((row) => [row[1], row[2]]);
    for (const text of HOSTILE) expect(shown).toContainEqual([text, text]);
    await expectHarmless("files");

    await sensorPage.open(ID);
    const messages = (await sensorPage.logRows()).map((row) => row[3]);
    for (const source of HOSTILE) {
      expect(messages).toContain(`${source} is over its limit of 0 per second`);
    }
    await expectHarmless("logs");

    for (const text of HOSTILE) {
      await sensorPage.open(ID);
      await sensorPage.openCase(text);
      await expect(casePage.description).toHaveText(text);
      await expectHarmless("case");
    }
    const id = casePage.id();
    await sensorPage.open(ID);
    await expect(sensorPage.latestCase).toContainText(HOSTILE.at(-1)!);
    await expectHarmless("latest case");
    await auditPage.open();
    expect((await auditPage.rowsOfCase(id))[0][4]).toBe(`${ID}: ${HOSTILE.at(-1)}`);
    await expectHarmless("audit");
    await fleetPage.open();
    await expect(fleetPage.table).toBeVisible();
    await expectHarmless("fleet");
  },
);

test(
  "a file name that looks like a path is only a name",
  { tag: "@R4" },
  async ({ api, changesSensor: _ }) => {
    const before = (await diskFiles(ID)).map((file: any) => file.path);
    const name = "../../../program/versions.json";

    await deliver(ID, small(name, { type: "../../text" }))();

    await expect.poll(async () => (await files(api, ID)).map((f) => f.name)).toContain(name);
    const added = (await diskFiles(ID))
      .map((file: any) => file.path)
      .filter((path: string) => !before.includes(path));
    expect(added).toEqual([expect.stringMatching(/^files\/file-\d{4}\.bin$/)]);
  },
);
