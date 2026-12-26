import { readFileSync } from "node:fs";

import { shannonEntropy } from "../../acceptance/entropy";
import { expect, ID, NAME, test } from "../fixtures";

const FILE = "impeller-design.enc";

test(
  "a user signs in, and one file shows the right entropy",
  { tag: ["@smoke", "@R1", "@R4"] },
  async ({ signInPage, fleetPage, sensorPage, filesPage }) => {
    const original = readFileSync(`/demo/${ID}/originals/${FILE}`);

    await signInPage.signIn("viewer");
    await fleetPage.openSensor(NAME);
    await sensorPage.openFiles();

    await expect(filesPage.entropy(FILE)).toHaveText(shannonEntropy(original).toFixed(2));
  },
);
