// A sheet's reserve limits: what the leader sets, and what a player sees before picking.
import { setTimeout as delay } from "node:timers/promises";

import { OFFICER, SOFTRES_SHEET } from "./data";
import { expect, test } from "./fixtures";

const SHEET = `/softres/sheet/?id=${SOFTRES_SHEET.code}`;

test("the everyone list starts with what's hard reserved and who it's for", async ({ page, site }) => {
  site.signIn(OFFICER);
  const sheet = {
    ...SOFTRES_SHEET,
    can_manage: true,
    hard_reserves: [278208, 278271],
    limits: {
      items: [
        { id: 278208, note: "Legs" },
        { id: 278271, de: true },
      ],
    },
  };
  await page.route(`**/api/softres/${SOFTRES_SHEET.code}`, (route) => route.fulfill({ json: sheet }));
  await page.goto(SHEET);
  const rows = page.locator("#everyone-list > li");
  await expect(rows).toHaveText([
    /Hard reserved\s*Seed of Eternity \(Legs\)/,
    /For disenchant\s*Seed of Unreason/,
    /Legs Behindhead/,
    /Zoe Dawnfeather/,
    /Nox Zul/,
  ]);
  await page.locator("#everyone-chamber").screenshot({ path: test.info().outputPath("everyone.png") });
  await page.getByLabel("Find a player or item").fill("seed of eternity");
  await expect(rows.filter({ visible: true })).toHaveText([/Hard reserved/]);
});

test("a leader sets an item's rules, extra reserves, whole types and sheet limits", async ({ page, site }) => {
  site.signIn(OFFICER);
  await page.goto(SHEET);
  const row = page.locator('.softres-item-row[data-item-id="278271"]');
  await row.getByRole("button", { name: /^Rules for/ }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Note").fill("healers first");
  await dialog.getByLabel("Players who may reserve it").fill("2");
  await dialog.getByLabel("Priest").check();
  await dialog.getByLabel("Paladin").check();
  await page.screenshot({ path: test.info().outputPath("item-rules.png") });
  let sent = page.waitForRequest((request) => request.method() === "PATCH");
  await dialog.getByRole("button", { name: "Save" }).click();
  expect((await sent).postDataJSON().limits.items).toEqual([
    { id: 278271, cap: 2, note: "healers first", classes: ["PALADIN", "PRIEST"] },
  ]);
  await expect(dialog).toBeHidden();
  await expect(row.locator(".softres-item-rules")).toHaveText(
    /^Paladins and Priests only · \d of 2 players · healers first/,
  );

  await row.getByRole("button", { name: /^Rules for/ }).click();
  await dialog.getByLabel("Who can have it").selectOption("de");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(row.locator(".softres-hard-reserve-tag")).toHaveText("For disenchant: healers first");

  await row.getByRole("button", { name: /^Rules for/ }).click();
  await dialog.getByLabel("Who can have it").selectOption("No reserves, everyone rolls");
  sent = page.waitForRequest((request) => request.method() === "PATCH");
  await dialog.getByRole("button", { name: "Save" }).click();
  const open = (await sent).postDataJSON();
  expect(open.limits.items).toEqual([
    { id: 278271, cap: 2, note: "healers first", classes: ["PALADIN", "PRIEST"], open: true },
  ]);
  expect(open.hard_reserves).not.toContain(278271);
  await expect(row.locator(".softres-hard-reserve-tag")).toHaveCount(0);
  await expect(row.locator(".softres-item-rules")).toHaveText("No reserves, everyone rolls · healers first");
  await row.screenshot({ path: test.info().outputPath("open-roll.png") });

  const tools = page.locator("#leader-chamber");
  await tools.getByRole("button", { name: "Extra reserves" }).click();
  await tools.locator("#bonus-who").selectOption({ label: "Healers" });
  await expect(tools.locator("#bonus-player")).toBeHidden();
  await tools.getByRole("button", { name: "Add", exact: true }).click();
  await tools.locator("#bonus-who").selectOption({ label: "One player" });
  await tools.locator("#bonus-player").fill("Legs  Behindhead");
  await tools.locator("#bonus-count").fill("2");
  await tools.getByRole("button", { name: "Add", exact: true }).click();
  await expect(tools.locator("#bonus-list li")).toHaveText([/Healers \+1/, /Legs Behindhead \+2/]);
  await page.locator("#bonus-panel").screenshot({ path: test.info().outputPath("bonus.png") });
  await tools.getByRole("button", { name: "Remove the extra reserves for Legs Behindhead" }).click();
  await expect(tools.locator("#bonus-list li")).toHaveCount(1);

  await tools.getByRole("button", { name: "Settings", exact: true }).click();
  await tools.getByLabel("Players per item").fill("3");
  await tools.getByLabel("Only items their class can use").check();
  await tools.getByLabel("Sign in to reserve, one character each").check();
  await page.locator("#settings-form").screenshot({ path: test.info().outputPath("settings.png") });
  sent = page.waitForRequest((request) => request.method() === "PATCH");
  await tools.getByRole("button", { name: "Save settings" }).click();
  const body = (await sent).postDataJSON();
  expect(body.require_sign_in).toBe(true);
  expect(body.limits).toMatchObject({ cap: 3, usable: true, bonus: [{ who: "role", name: "healer", n: 1 }] });
  expect(body.limits.items).toHaveLength(1);

  await page.getByRole("button", { name: "Plan run & rules" }).click();
  const cheapReason = page.getByLabel("Why: Greens & blues");
  await expect(cheapReason, "nothing to explain while players can reserve them").toBeHidden();
  await page.getByLabel("Greens & blues", { exact: true }).selectOption("de");
  await expect(page.locator("#sheet-rules-line")).toContainText("For disenchant by type: Greens & blues.");
  await page.getByLabel("Why disenchant").fill("shards for the bot");
  await page.getByLabel("Why disenchant").press("Tab");
  await expect(page.locator("#sheet-rules-line")).toContainText("Greens & blues (shards for the bot).");
  await expect(page.locator("#sheet-rules-line")).toContainText("Extra reserves: Healers +1.");

  // A type's own reason replaces the general one, which stays with the other types.
  await page.getByLabel("Mounts & pets", { exact: true }).selectOption("de");
  await cheapReason.fill("repair gold");
  sent = page.waitForRequest((request) => request.method() === "PATCH");
  await cheapReason.press("Tab");
  expect((await sent).postDataJSON().limits.why).toEqual({
    hr: null,
    de: "shards for the bot",
    kinds: { cheap: "repair gold" },
  });
  await expect(page.locator("#sheet-rules-line")).toContainText(
    "For disenchant by type: Mounts & pets (shards for the bot), Greens & blues (repair gold).",
  );
  await page.locator("#boss-plan").screenshot({ path: test.info().outputPath("types.png") });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test("a leader hard reserves single items, and quick clicks keep every mark", async ({ page, site }) => {
  site.signIn(OFFICER);
  site.limits({ v: 1, items: [{ id: 278271, de: true, note: "healers first" }] });
  const saves: { hard_reserves: number[] }[] = [];
  await page.route(`**/api/softres/${SOFTRES_SHEET.code}`, async (route) => {
    if (route.request().method() === "PATCH") {
      saves.push(route.request().postDataJSON());
      await delay(200);
    }
    await route.fallback();
  });
  await page.goto(SHEET);
  const row = (id: number) => page.locator(`.softres-item-row[data-item-id="${id}"]`);
  await row(278271)
    .getByRole("button", { name: /^Hard reserve/ })
    .click();
  await row(278202)
    .getByRole("button", { name: /^Hard reserve/ })
    .click();
  await expect(row(278202).locator(".softres-hard-reserve-tag")).toHaveText("Hard reserved");
  await expect(row(278271).locator(".softres-hard-reserve-tag")).toHaveText("Hard reserved: healers first");
  expect(saves.map((save) => save.hard_reserves)).toEqual([
    [278208, 278271],
    [278208, 278271, 278202],
  ]);
  await expect(row(278202).locator(".softres-item-btn")).toBeDisabled();
  await page.locator("#loot-chamber").screenshot({ path: test.info().outputPath("hard-reserves.png") });
  await row(278208)
    .getByRole("button", { name: /^Allow reserves/ })
    .click();
  await expect(row(278208).locator(".softres-hard-reserve-tag")).toHaveCount(0);
  await expect(row(278208).locator(".softres-item-btn")).toBeEnabled();
});

test("a player sees why an item can't be picked, and their extra reserves", async ({ page, site }) => {
  site.signIn(null);
  site.limits({
    v: 1,
    cap: 1,
    items: [{ id: 278217, cap: 5, classes: ["PALADIN"] }],
    bonus: [{ who: "class", name: "MAGE", n: 1 }],
  });
  await page.goto(SHEET);
  await page.getByRole("button", { name: "Advanced mode" }).click();
  await page.getByRole("textbox", { name: "Character name" }).fill("Zed Zeta");
  await page.locator("#id-class").selectOption("mage");
  await expect(page.locator("#picks-label")).toContainText(`of ${SOFTRES_SHEET.reserves_per_player + 1} picked`);
  const paladins = page.locator('.softres-item-row[data-item-id="278217"]');
  await expect(paladins.locator(".softres-item-rules")).toContainText("Paladins only");
  await expect(paladins.locator(".softres-item-rules")).toContainText("Not for your class");
  await expect(paladins.locator(".softres-item-btn")).toBeDisabled();
  await page.locator("#id-class").selectOption("paladin");
  await expect(paladins.locator(".softres-item-btn")).toBeEnabled();
  const taken = page.locator('.softres-item-row[data-wanted="true"]:not([data-picked="true"])', { hasText: "Full" });
  await expect(taken.first().locator(".softres-item-btn")).toBeDisabled();
});
