import { OFFICER, SOFTRES_SHEET } from "./data";
import { expect, test } from "./fixtures";
import type { RaidSuggestions } from "../src/scripts/softres-gear";

const url = `/softres/sheet/?id=${SOFTRES_SHEET.code}`;

test("a new player corrects a typo, reviews two picks and returns to the saved receipt", async ({
  page,
  site,
}, testInfo) => {
  site.signIn(null);
  await page.route("**/api/softres/characters?*", (route) =>
    route.fulfill({ json: [{ name: "Thal", surname: "Windrunner", class: "hunter", level: 60 }] }),
  );
  await page.route("**/api/softres/raids/*/suggestions?*", (route) =>
    route.fulfill({
      json: {
        specs: [{ key: "marksmanship", label: "Marksmanship" }],
        spec: "marksmanship",
        character: "Thal Windrunner",
        items: [{ id: 278202, score: 82, gain: 18, replaces: "Hunting Spear", becomes: null }],
        usable: [278202],
      } satisfies RaidSuggestions,
    }),
  );
  await page.goto(url);
  const guide = page.locator("#sr-guide");
  const btn = (name: string) => guide.getByRole("button", { name, exact: true });
  await expect(guide).toContainText("2 soft reserves");
  await expect(guide.locator("#sr-hr")).toContainText("Seed of Eternity");
  await expect(guide.getByRole("link", { name: "Sign in with Battle.net" })).toHaveAttribute(
    "href",
    /softres\?next=.*id%3Dk3Jd9QaZ/,
  );
  await btn("See the boss plan").click();
  const input = guide.getByRole("textbox", { name: "Character name" });
  await expect(input).toBeFocused();
  await input.fill("Thal Windrunenr");
  await btn("Thal Windrunner").click();
  await expect(guide.getByLabel("Class", { exact: true })).toHaveValue("hunter");
  await btn("See the boss plan").click();
  await expect(guide.locator("#sr-route li")).toHaveText(["Bandalar", "Ancient of Decay"]);
  await expect(guide.locator("#sr-extra")).toContainText("MS > OS");
  await btn("Choose loot").click();
  await expect(guide.locator("#sr-drops")).toContainText("Hunting Spear");
  await expect(guide.locator("#sr-advice")).toContainText("Thal Windrunner");
  await expect(guide.locator("#sr-drops")).toContainText("2 other players");
  await btn("Reserve: Dreampiercer").click();
  await btn("All loot").click();
  await expect(btn("Hard reserved: Seed of Eternity")).toBeDisabled();
  await btn("Reserve: Seed of Unreason").click();
  await expect(guide.locator("#sr-picked")).toContainText("2 of 2 picked");
  await expect(guide.locator("#sr-drops li").filter({ hasText: "Seed of Unreason" })).toContainText("1 other player");
  await expect(guide.locator("[data-add]:enabled")).toHaveCount(0);
  expect(await guide.evaluate((el) => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
  // The filter buttons once shrank to one letter per line on phones.
  expect((await btn("All loot").boundingBox())!.height).toBeLessThan(60);
  await guide.screenshot({ path: testInfo.outputPath("loot.png"), scale: "css" });
  await btn("Review").click();
  await expect(guide.locator("#sr-receipt li")).toHaveCount(2);
  const saved = page.waitForRequest((r) => r.method() === "PUT" && r.url().endsWith("/entry"));
  await btn("Save my reserves").click();
  expect((await saved).postDataJSON()).toMatchObject({
    character: "Thal Windrunner",
    items: [278202, 278271],
    wow_class: "hunter",
  });
  await expect(guide.locator("#sr-result")).toHaveText("You’re in, Thal Windrunner");
  await page.reload();
  await expect(guide.locator("#sr-result")).toHaveText("You’re in, Thal Windrunner");
  await expect(guide.locator("#sr-receipt")).toContainText("Dreampiercer");
  await expect(guide.locator("#sr-receipt")).toContainText("Seed of Unreason");
  await guide.screenshot({ path: testInfo.outputPath("receipt.png"), scale: "css" });
  await btn("View full sheet").click();
  await expect(page.locator("#everyone-list")).toContainText("Thal Windrunner");
});

test("the leader’s extra-wing policy and skipped bosses reach signed-out players, without revealing hidden picks", async ({
  page,
  site,
}) => {
  site.signIn(OFFICER);
  await page.goto(url);
  await page.getByRole("button", { name: "Boss order & skips" }).click();
  await page.getByLabel("Loot rule if we add more bosses").selectOption("one_sr");
  await expect(page.locator("#plan-status")).toHaveText("Boss plan saved.");
  await page.getByRole("button", { name: "Bandalar: Not this run" }).click();
  await expect(page.locator("#boss-progress")).toHaveText("0 of 1 bosses down");
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  await page.locator("#set-hide").check();
  await page.locator("#settings-form [type=submit]").click();
  await expect(page.locator("#sheet-lock-state")).toHaveText("Open");
  await expect(page.locator("#settings-status")).toContainText(/saved/i);
  site.signIn(null);
  await page.reload();
  await page.getByRole("textbox", { name: "Character name" }).fill("Newcomer");
  await page.getByRole("button", { name: "See the boss plan" }).click();
  await expect(page.locator("#sr-extra")).toContainText("one new soft reserve");
  await expect(page.locator("#sr-route li:not(.skipped)")).toHaveText("Ancient of Decay");
  await expect(page.locator("#sr-route .skipped s")).toHaveText("Bandalar");
  await page.getByRole("button", { name: "Choose loot" }).click();
  await expect(page.locator("#sr-drops")).not.toContainText("Bandalar");
  await expect(page.locator("#sr-drops")).toContainText("Reserves hidden");
  await expect(page.locator("#sr-drops")).not.toContainText("other player");
  await page.getByRole("button", { name: "Reserve: Seed of Unreason" }).click();
  await page.getByRole("button", { name: "Add again: Seed of Unreason" }).click();
  await expect(page.locator("#sr-picked")).toContainText("2 of 2");
  await page.getByRole("button", { name: "Remove Seed of Unreason" }).first().click();
  await page.getByRole("button", { name: "Advanced mode" }).click();
  await expect(page.locator("#picks-chips li")).toHaveCount(1);
  await expect(page.locator("#id-character")).toHaveValue("Newcomer");
});

test("a linked player can switch builds and search off-spec gear without changing character", async ({
  page,
  site,
}) => {
  site.signIn(null);
  await page.route("**/api/softres/me", (route) =>
    route.fulfill({
      json: {
        discord: null,
        battlenet: { battletag: "Player#123", guild_linked: false },
        characters: [{ name: "Thal", surname: "Windrunner", class: "hunter", level: 60, source: "battlenet" }],
      },
    }),
  );
  await page.route("**/api/softres/raids/*/suggestions?*", (route) => {
    const params = new URL(route.request().url()).searchParams;
    const spec = params.get("spec") || "marksmanship";
    return route.fulfill({
      json: {
        specs: [
          { key: "marksmanship", label: "Marksmanship" },
          { key: "survival", label: "Survival" },
        ],
        spec,
        character: params.get("character") === "thal-windrunner" ? "Thal Windrunner" : null,
        items: [{ id: spec === "survival" ? 278271 : 278202, score: 80, gain: null, replaces: null, becomes: null }],
        usable: [278202, 278271],
      } satisfies RaidSuggestions,
    });
  });
  await page.goto(url);
  await expect(page.getByRole("radio", { name: "Thal Windrunner" })).toBeChecked();
  await page.getByRole("button", { name: "See the boss plan" }).click();
  await page.getByRole("button", { name: "Choose loot" }).click();
  await expect(page.locator("#sr-advice")).toContainText("without an Armory comparison");
  await page.getByLabel("Specialization").selectOption("survival");
  await expect(page.locator("#sr-drops li")).toHaveCount(1);
  await expect(page.locator("#sr-drops")).toContainText("Seed of Unreason");
  await page.getByLabel("Find item, slot or boss").fill("dagger");
  await expect(page.locator("#sr-drops li")).toHaveCount(1);
  await expect(page.locator("#sr-drops")).toContainText("Rotcleaver");
});

test("the spec list follows the character's class, comes from Battle.net and keeps an old note", async ({
  page,
  site,
}) => {
  site.signIn(null);
  await page.route("**/api/softres/me", (route) =>
    route.fulfill({
      json: {
        discord: null,
        battlenet: { battletag: "Player#123", guild_linked: false },
        characters: [
          { name: "Thal", surname: "Windrunner", class: "hunter", level: 60, source: "battlenet" },
          { name: "Mossy", surname: "Paw", class: "druid", level: 60, source: "battlenet" },
        ],
      },
    }),
  );
  await page.route("**/api/characters/mossy-paw", (route) => route.fulfill({ status: 404, json: { detail: "none" } }));
  await page.goto(url);
  const guide = page.locator("#sr-guide");
  await guide.getByRole("button", { name: "See the boss plan", exact: true }).waitFor();
  const spec = page.locator("#id-spec");
  await expect(spec.locator("option")).toHaveText(["Not set", "Beast Mastery", "Marksmanship", "Survival"]);
  await page.locator("label.character-pick", { hasText: "Mossy Paw" }).click();
  await expect(spec.locator("option")).toHaveText(["Not set", "Balance", "Feral (cat)", "Feral (bear)", "Restoration"]);
  await expect(spec).toHaveValue("");
  await spec.selectOption("Feral (bear)");
  await page.locator("label.character-pick", { hasText: "Another character" }).click();
  await page.locator("#id-class").selectOption("mage");
  await expect(spec.locator("option")).toHaveText(["Not set", "Arcane", "Fire", "Frost"]);
  await expect(spec).toHaveValue("");
  await page.locator("#id-class").selectOption("");
  await expect(spec).toBeDisabled();
});

test("a leader sets a spec by class, and an older free-text note stays on the list", async ({ page, site }) => {
  site.signIn(OFFICER);
  const entries = SOFTRES_SHEET.entries.map((entry, i) =>
    i ? entry : { ...entry, class: "priest" as const, note: "healing, late 10 min" },
  );
  await page.route(`**/api/softres/${SOFTRES_SHEET.code}`, (route) =>
    route.fulfill({ json: { ...SOFTRES_SHEET, entries, can_manage: true, mine: entries[0] } }),
  );
  await page.route("**/entries/*", (route) => route.fulfill({ json: entries[0] }));
  await page.goto(url);
  await page.locator(`[data-edit-entry="${entries[0].id}"]`).click();
  const spec = page.locator("#edit-spec");
  await expect(spec).toHaveValue("healing, late 10 min");
  await spec.selectOption("Shadow");
  const saved = page.waitForRequest((r) => r.method() === "PUT" && r.url().includes("/entries/"));
  await page.locator("#edit-save").click();
  expect((await saved).postDataJSON()).toMatchObject({ wow_class: "priest", note: "Shadow" });
});

test("late-player and hard-reserve-by-type rules save, show to players and limit who joins after a kill", async ({
  page,
  site,
}, testInfo) => {
  site.signIn(OFFICER);
  await page.goto(url);
  await page.getByRole("button", { name: "Boss order & skips" }).click();
  await page.getByLabel("Patterns & recipes", { exact: true }).selectOption("hr");
  await expect(page.locator("#plan-status")).toHaveText("Boss plan saved.");
  await page.getByLabel("Players who join after the first kill").selectOption("half");
  await expect(page.locator("#sheet-rules-line")).toHaveText(
    "Hard reserved by type: Patterns & recipes. Join after the first kill and you get 1 soft reserve.",
  );
  await expect(page.getByLabel("Patterns & recipes", { exact: true })).toHaveValue("hr");
  await page.locator("#boss-plan").screenshot({ path: testInfo.outputPath("rules.png"), scale: "css" });

  await page.getByRole("button", { name: "Mark Bandalar down" }).click();
  await expect(page.locator("#boss-progress")).toHaveText("1 of 2 bosses down");
  await page.locator('[aria-controls="add-entry-form"]').click();
  await expect(page.locator("#ae-items input")).toHaveCount(1);
  await expect(page.locator("#ae-late")).toContainText("new players get 1 soft reserve");

  site.signIn(null);
  await page.reload();
  await expect(page.locator("#sr-allowance")).toContainText("You have 1 soft reserve");
  await expect(page.locator("#sr-hr")).toContainText("Hard reserved by type: Patterns & recipes");
});
