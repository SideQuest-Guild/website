// The notice for loot added to a sheet that's already open.
import type { Page } from "@playwright/test";

import { SOFTRES_ENTRIES, SOFTRES_RAIDS, SOFTRES_SHEET } from "./data";
import { expect, test } from "./fixtures";
import type { SoftresItem, SoftresSheet } from "../src/scripts/softres";

const SHEET = `/softres/sheet/?id=${SOFTRES_SHEET.code}`;
const BELT: SoftresItem = {
  id: 272403,
  name: "Valiant's Waistguard",
  slot: "Waist, Plate",
  quality: "EPIC",
  boss: "Ancient of Decay",
  icon: "inv_belt_33",
  added: new Date().toISOString(),
};

async function addBelt(page: Page) {
  const raids = structuredClone(SOFTRES_RAIDS);
  for (const boss of raids.flatMap((raid) => raid.bosses)) if (boss.name === BELT.boss) boss.loot.push(BELT);
  await page.route("**/api/softres/raids", (route) => route.fulfill({ json: raids }));
}

async function serve(page: Page, change: Partial<SoftresSheet>) {
  await page.route(`**/api/softres/${SOFTRES_SHEET.code}`, (route) =>
    route.fulfill({ json: { ...SOFTRES_SHEET, ...change } }),
  );
}

const notice = (page: Page) => page.getByRole("region", { name: /added since you last visited/ });

test("a returning visitor is told what was added until they close it", async ({ page, site: _site }) => {
  await page.goto(SHEET);
  await expect(page.locator("#sheet-content")).toBeVisible();
  await expect(notice(page)).toBeHidden();

  await addBelt(page);
  await page.reload();
  await expect(notice(page).getByRole("listitem")).toHaveText([/Valiant's Waistguard\s*Ancient of Decay/]);
  await page.screenshot({ path: test.info().outputPath("new-items.png") });
  await page.reload();
  await expect(notice(page)).toBeVisible();

  await notice(page).getByRole("button", { name: "Got it" }).click();
  await expect(notice(page)).toBeHidden();
  await page.reload();
  await expect(page.locator("#sheet-content")).toBeVisible();
  await expect(notice(page)).toBeHidden();
});

test("a player who reserved before the item was added is told, even on a new device", async ({ page, site: _site }) => {
  await addBelt(page);
  await serve(page, { mine: SOFTRES_ENTRIES[0]! });
  await page.goto(SHEET);
  await expect(notice(page)).toContainText("Valiant's Waistguard");
});

test("nobody is told once the sheet is locked", async ({ page, site: _site }) => {
  await addBelt(page);
  await serve(page, { mine: SOFTRES_ENTRIES[0]!, locked: true, locked_at: new Date().toISOString() });
  await page.goto(SHEET);
  await expect(page.locator("#sheet-content")).toBeVisible();
  await expect(notice(page)).toBeHidden();
});
