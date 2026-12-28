// The Ledger: past raids on the left, the chosen one on the right, and everything won by player.
import { MEMBER, OFFICER } from "./data";
import { expect, test } from "./fixtures";

test("a guild member walks through past raids and sees who got what", async ({ page, site }) => {
  site.signIn(MEMBER);
  await page.goto("/ledger/");
  const list = page.locator("#run-list");
  const run = page.locator("#run");
  await expect(list.locator(".log-row")).toHaveCount(20);
  await expect(list.locator('[aria-current="true"]')).toContainText(/Hyjal Summit.*Friday 2 SR.*2\/12/s);
  await expect(run.locator("#run-meta")).toContainText("Friday 2 SR · led by Wanderer · 2 of 12 bosses · 3 drops");
  await expect(run.locator(".strip-boss")).toHaveCount(4);
  await expect(run.locator(".recap-loot").first()).toContainText(/Wyr'raendor.*Legs Behindhead.*SR roll 87/s);
  await expect(run.getByRole("button", { name: "Hide" })).toBeHidden();
  await expect(run.getByRole("link", { name: "Raid report" })).toHaveAttribute(
    "href",
    "/pulls/pull/?id=recap-kill-pull&fights=kills",
  );
  await expect(run.locator('[data-boss="Bandalar"]').getByRole("link", { name: "Pull review" })).toHaveCount(1);
  await expect(run.locator('[data-boss="Elder Minderel"]').getByRole("link", { name: "Best pull" })).toHaveAttribute(
    "href",
    /recap-best-pull/,
  );
  await expect(page).toHaveURL("/ledger/");
  await page.screenshot({ path: test.info().outputPath("raid.png") });

  // One player, then one boss, then neither.
  await run.getByRole("button", { name: "Legs Behindhead" }).click();
  await expect(run.locator(".recap-loot[data-lit]")).toHaveCount(1);
  await expect(run.locator(".strip-drop[data-lit]")).toHaveCount(1);
  await expect(run.locator(".recap-loot:visible")).toHaveCount(1);
  await page.screenshot({ path: test.info().outputPath("player.png") });
  await run.getByRole("button", { name: "Bandalar, 1 drop" }).click();
  await expect(run.locator("[data-lit]:is(.recap-boss)")).toContainText("Dreampiercer");
  await expect(run.locator('.winner[aria-pressed="true"]')).toHaveCount(0);
  await run.getByRole("button", { name: "Bandalar, 1 drop" }).click();
  await expect(run.locator("#run-body")).not.toHaveAttribute("data-focus");

  await list.getByRole("button", { name: /Onyxia's Lair/ }).click();
  await expect(run.locator("h3").first()).toHaveText("Onyxia's Lair");
  await expect(run.locator(".strip-boss")).toHaveCount(1);
  await expect(run.getByRole("link", { name: "Raid report" })).toBeHidden(); // no pulls were uploaded for it
  await expect(page).toHaveURL("/ledger/?raid=run00002");
  await page.reload();
  await expect(run.locator("#run-title")).toHaveText("Onyxia's Lair");

  await page.getByRole("button", { name: "Older raids" }).click();
  await expect(list.locator(".log-row")).toHaveCount(22);
  await expect(run.locator("#run-title")).toHaveText("Onyxia's Lair");
  await page.getByLabel("Raid", { exact: true }).selectOption("onyxias-lair");
  await expect(list.locator(".log-row")).toHaveCount(1);
  await page.getByLabel("Item or player").fill("nothing like this");
  await expect(page.locator("#ledger-status")).toHaveText("No raid matches.");
  await expect(run).toBeHidden();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test("loot by player, and from a drop back to its raid", async ({ page, site }) => {
  site.signIn(MEMBER);
  await page.goto("/ledger/");
  await page.getByRole("tab", { name: "Loot" }).click();
  const drops = page.locator("#drop-list .recap-loot");
  await expect(drops).toHaveCount(4);
  await page.screenshot({ path: test.info().outputPath("loot.png") });
  await page
    .locator("#player-list")
    .getByRole("button", { name: /Nox Zul/ })
    .click();
  await expect(page.locator("#h-drops")).toHaveText("Nox Zul's loot");
  await expect(drops).toHaveCount(1);
  await expect(page).toHaveURL("/ledger/?view=loot&player=Nox+Zul");
  await page.getByLabel("Item or player").fill("seed of");
  await expect(drops).toContainText(/Seed of Unreason.*Disenchanted/s);
  await drops.getByRole("button", { name: /Open Hyjal Summit/ }).click();
  await expect(page.locator("#run-title")).toHaveText("Hyjal Summit");
  await expect(page).toHaveURL(/\/ledger\/\?raid=\w+$/);
  await expect(page.getByRole("tab", { name: "Raids" })).toHaveAttribute("aria-selected", "true");
  await expect(page.locator("#run-list .log-row")).toHaveCount(20);
});

test("an officer hides a test raid and brings it back", async ({ page, site }) => {
  site.signIn(OFFICER);
  await page.goto("/ledger/?raid=run00002");
  const run = page.locator("#run");
  const list = page.locator("#run-list");
  await expect(run.locator("#run-title")).toHaveText("Onyxia's Lair");
  await run.getByRole("button", { name: "Hide" }).click();
  await expect(page.locator("#ledger-status")).toHaveText("Raid 2 is hidden from everyone.");
  await expect(list.getByRole("button", { name: /Onyxia's Lair/ })).toHaveCount(0);
  await expect(run.locator("#run-meta")).toContainText("Raid 3");
  await page.getByRole("button", { name: "Hidden (1)" }).click();
  await expect(list.locator(".log-row")).toHaveCount(1);
  await expect(run.locator("#run-title")).toHaveText("Onyxia's Lair");
  await run.getByRole("button", { name: "Show again" }).click();
  await expect(run).toBeHidden();
  await page.getByRole("button", { name: "Back to all raids" }).click();
  await expect(list.getByRole("button", { name: /Onyxia's Lair/ })).toHaveCount(1);
});

test("visitors get a way in instead of an empty page", async ({ page, site }) => {
  site.signIn(null);
  await page.goto("/ledger/");
  await expect(page.locator("#ledger-gate")).toContainText("for guild members");
  await expect(page.getByRole("link", { name: "Sign in with Discord" })).toHaveAttribute("href", /next=\/ledger\/$/);
  await expect(page.locator("#raids-view")).toBeHidden();
  await page.screenshot({ path: test.info().outputPath("gate.png") });
});
