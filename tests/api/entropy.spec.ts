import { readdirSync, readFileSync } from "node:fs";

import { expect, test } from "@playwright/test";

import { shannonEntropy } from "../acceptance/entropy";
import { signIn, waitForNewReport } from "./session";

// "make test-api" mounts the demo files here. No other container gets the originals.
const DEMO = "/demo";
const INCOMPLETE = "pump-readings.csv";

type File = { name: string; size: number; complete: boolean; entropy: number | null };

test("the independent calculation is right on known data", { tag: "@R10" }, () => {
  const allValues = Uint8Array.from({ length: 65_536 }, (_, i) => i >> 8);

  expect(shannonEntropy(new Uint8Array(4096).fill(97))).toBe(0);
  expect(shannonEntropy(allValues)).toBe(8);
  expect(shannonEntropy(Buffer.from("abb"))).toBe(0.92);
  expect(shannonEntropy(new Uint8Array())).toBe(0);
});

for (const id of ["sensor-01", "sensor-02"]) {
  test(
    `${id} reports the entropy of the original files`,
    { tag: ["@R9", "@R10"] },
    async ({ request }) => {
      await signIn(request);
      await waitForNewReport(request, id);

      const files: File[] = await (await request.get(`/sensors/${id}/files`)).json();

      const originals = `${DEMO}/${id}/originals`;
      const names = readdirSync(originals).sort();
      expect(names).toContain(INCOMPLETE);
      expect(names.length).toBeGreaterThan(1);
      expect(files.map((file) => file.name).sort()).toEqual(names);

      for (const file of files) {
        const original = readFileSync(`${originals}/${file.name}`);
        if (file.name === INCOMPLETE) {
          expect.soft(file.complete, file.name).toBe(false);
          expect.soft(file.entropy, file.name).toBeNull();
        } else {
          expect.soft(file.complete, file.name).toBe(true);
          expect.soft(file.size, file.name).toBe(original.length);
          expect.soft(file.entropy, file.name).toBe(shannonEntropy(original));
        }
      }
    },
  );
}
