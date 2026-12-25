import type { Page } from "@playwright/test";

import { OFFICER, SOFTRES_SHEET } from "./data";
import { expect, test } from "./fixtures";
import type { SoftresBossPlan } from "../src/scripts/softres";

const url = `/softres/sheet/?id=${SOFTRES_SHEET.code}`;
const RAID = {
  slug: SOFTRES_SHEET.raid,
  name: SOFTRES_SHEET.raid_name,
  size: 20,
  source: "test",
  bosses: ["Kathris", "Moorgul", "Decay", "Minderel", "Trash"].map((name, i) => ({
    name,
    loot: Array.from({ length: 8 }, (_, n) => ({
      id: 278200 + i * 10 + n,
      name: `${name} drop ${n + 1}`,
      slot: "Trinket",
      quality: "EPIC",
      boss: name,
      icon: "inv_axe_2h_raidhyjalc60_d_01",
    })),
  })),
};

async function open(page: Page) {
  // Opening the plan scrolls to it. A smooth scroll can start late on a slow machine and finish during a later step.
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.route("**/api/softres/raids", (route) => route.fulfill({ json: [RAID] }));
  await page.goto(url);
  await page.getByRole("button", { name: "Boss order & skips" }).click();
}

/** Clicks a control and checks that the page and the boss list stayed where they were, while saving and after.
 * Playwright's own click may scroll to reach a button, so press it from inside the page. */
async function clickInPlace(page: Page, name: string) {
  const moved = await page.getByRole("button", { name }).evaluate(async (node: HTMLElement) => {
    const list = document.querySelector("#run-rows")!;
    node.scrollIntoView({ block: "center", behavior: "instant" });
    node.focus({ preventScroll: true });
    const { scrollY: scroll } = window;
    const { top } = list.getBoundingClientRect();
    const shift = () => ({ page: scrollY - scroll, list: Math.round(list.getBoundingClientRect().top - top) });
    node.click();
    const saving = shift();
    await new Promise((done) => setTimeout(done, 250));
    return { saving, saved: shift() };
  });
  expect(moved, name).toEqual({ saving: { page: 0, list: 0 }, saved: { page: 0, list: 0 } });
}
const names = (page: Page) => page.locator("#run-rows .run-name");

test("a boss moves by button or by dragging without rebuilding the loot or moving the page", async ({
  page,
  site,
}, testInfo) => {
  site.signIn(OFFICER);
  await open(page);
  await expect(names(page)).toHaveText(["Kathris", "Moorgul", "Decay", "Minderel"]);
  // Marks survive only on elements that are kept.
  await page.evaluate(() => {
    for (const node of document.querySelectorAll("#run-rows li, .softres-boss-group"))
      node.setAttribute("data-kept", "");
  });
  await clickInPlace(page, "Move Kathris to bottom");
  await expect(names(page)).toHaveText(["Moorgul", "Decay", "Minderel", "Kathris"]);
  await clickInPlace(page, "Move Minderel to top");
  await clickInPlace(page, "Move Decay up");
  await expect(names(page)).toHaveText(["Minderel", "Decay", "Moorgul", "Kathris"]);
  await expect(page.locator(".softres-boss-heading h3")).toHaveText([
    "Minderel",
    "Decay",
    "Moorgul",
    "Kathris",
    "Trash",
  ]);
  await expect(page.locator("#run-rows li[data-kept]")).toHaveCount(4);
  await expect(page.locator(".softres-boss-group[data-kept]")).toHaveCount(5);

  const grip = page.locator("#run-rows li", { hasText: "Kathris" }).locator(".run-grip");
  await grip.scrollIntoViewIfNeeded();
  const from = (await grip.boundingBox())!;
  const to = (await page.locator("#run-rows li", { hasText: "Decay" }).boundingBox())!;
  const x = from.x + from.width / 2;
  await page.mouse.move(x, from.y + from.height / 2);
  await page.mouse.down();
  await page.mouse.move(x, (from.y + to.y) / 2, { steps: 6 });
  await page.mouse.move(x, to.y + 6, { steps: 6 });
  await page.locator("#boss-plan").screenshot({ path: testInfo.outputPath("dragging.png"), scale: "css" });
  await page.mouse.up();
  await expect(names(page)).toHaveText(["Minderel", "Kathris", "Decay", "Moorgul"]);
  await expect(page.locator("#plan-status")).toHaveText("Boss plan saved.");
  await page.reload();
  await expect(page.locator(".softres-boss-heading h3").nth(1)).toHaveText("Kathris");

  await page.getByRole("button", { name: "Boss order & skips" }).click();
  await clickInPlace(page, "Decay: Not this run");
  await page.getByRole("button", { name: "Mark Minderel down" }).click();
  await expect(page.locator("#run-rows .down .run-name")).toHaveText("Minderel");
  await expect(page.locator("#run-rows .down .boss-skull")).toBeVisible();
  await expect(page.locator("#run-rows .skipped .run-name")).toHaveCSS("text-decoration-line", "line-through");
  await page.locator("#boss-plan").screenshot({ path: testInfo.outputPath("plan.png"), scale: "css" });

  site.signIn(null);
  await page.reload();
  await page.getByRole("textbox", { name: "Character name" }).fill("Newcomer");
  await page.getByRole("button", { name: "See the boss plan" }).click();
  await expect(page.locator("#sr-plan-heading")).toHaveText("3 bosses planned, 1 down");
  await expect(page.locator("#sr-route s")).toHaveText("Decay");
  await expect(page.locator("#sr-route .down .boss-skull")).toBeVisible();
  await page.locator("#sr-bosses").screenshot({ path: testInfo.outputPath("route.png"), scale: "css" });
});

test("fast edits all reach the server, and a failed save goes back to the last saved order", async ({ page, site }) => {
  site.signIn(OFFICER);
  const sent: SoftresBossPlan[] = [];
  let broken = false;
  await page.route(`**/api/softres/${SOFTRES_SHEET.code}`, async (route) => {
    if (route.request().method() !== "PATCH") return route.fallback();
    if (broken) return route.fulfill({ status: 500, json: { detail: "The tavern is closed." } });
    sent.push((route.request().postDataJSON() as { boss_plan: SoftresBossPlan }).boss_plan);
    await new Promise((done) => setTimeout(done, 150));
    return route.fallback();
  });
  await open(page);
  await page.getByRole("button", { name: "Move Kathris down" }).click();
  await page.getByRole("button", { name: "Move Kathris down" }).click();
  await page.getByRole("button", { name: "Moorgul: Not this run" }).click();
  await expect(page.locator("#plan-status")).toHaveText("Boss plan saved.");
  await expect
    .poll(() => sent.at(-1))
    .toMatchObject({ order: ["Moorgul", "Decay", "Kathris", "Minderel"], skipped: ["Moorgul"] });
  expect(sent.length).toBeLessThanOrEqual(3);

  broken = true;
  await page.getByRole("button", { name: "Move Minderel to top" }).click();
  await expect(page.locator("#plan-status")).toContainText("Could not save the boss plan.");
  await expect(names(page)).toHaveText(["Moorgul", "Decay", "Kathris", "Minderel"]);
  site.errors.length = 0; // The browser logs the 500 this test asked for.
});

test("the reserves panel stays in view down the loot table and saves from there", async ({ page, site }, testInfo) => {
  site.signIn(OFFICER);
  await open(page);
  await page.getByRole("button", { name: "Done planning" }).click();
  const cart = page.locator("#picks-bar");
  await expect(page.locator("#picks-label")).toHaveText("0 of 2 picked");
  await page.locator("#id-character").fill("Newcomer");
  await expect(cart).toContainText("Newcomer");
  await page.locator('.softres-item-btn[data-item-id="278200"]').click();
  await page.locator('.softres-item-btn[data-item-id="278237"]').click();
  await expect(page.locator("#picks-label")).toHaveText("2 of 2 picked");
  await page.locator('.softres-item-btn[data-item-id="278230"]').click();
  await expect(cart).toContainText("You can only reserve 2.");
  await expect(cart).toBeInViewport({ ratio: 0.9 });
  await page.screenshot({ path: testInfo.outputPath("cart.png"), scale: "css" });
  await cart.getByRole("button", { name: "Remove Kathris drop 1 from your picks" }).click();
  await expect(cart.locator("#picks-chips li")).toHaveCount(1);
  await expect(page.locator('.softres-item-row[data-item-id="278200"]')).toHaveAttribute("data-picked", "false");
  const saved = page.waitForRequest((r) => r.method() === "PUT" && r.url().endsWith("/entry"));
  await cart.getByRole("button", { name: "Save my reserves" }).click();
  expect((await saved).postDataJSON()).toMatchObject({ character: "Newcomer", items: [278237] });
  await expect(page.locator("#picks-status")).toHaveText("Saved.");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

test("on a phone the reserves bar never covers a loot control", async ({ page, site }, testInfo) => {
  site.signIn(OFFICER);
  await open(page);
  await page.getByRole("button", { name: "Done planning" }).click();
  /** Loot controls hidden under the bar when the browser scrolls just far enough to show them. */
  const covered = () =>
    page.evaluate(() => {
      const cart = document.querySelector("#picks-bar")!;
      return Array.from(document.querySelectorAll<HTMLElement>(".boss-toggle, .hard-reserve-toggle"))
        .filter((control) => {
          scrollTo({ top: 0, behavior: "instant" });
          control.scrollIntoView({ block: "nearest", behavior: "instant" });
          const { left, top, width, height } = control.getBoundingClientRect();
          return cart.contains(document.elementFromPoint(left + width / 2, top + height / 2));
        })
        .map((control) => control.getAttribute("aria-label") ?? control.dataset.itemId);
    });
  expect(await covered(), "nothing picked").toEqual([]);
  await page.locator('.softres-item-btn[data-item-id="278200"]').click();
  await page.locator('.softres-item-btn[data-item-id="278237"]').click();
  await expect(page.locator("#picks-label")).toHaveText("2 of 2 picked");
  expect(await covered(), "two picked").toEqual([]);
  await expect(page.locator("#picks-bar")).toBeInViewport({ ratio: 0.9 });
  await page.screenshot({ path: testInfo.outputPath("bar.png"), scale: "css" });
});

test("other players' picks show by name, and a pick somebody else wants stands out until it's removed", async ({
  page,
  site,
}, testInfo) => {
  site.signIn(OFFICER);
  await page.goto(url);
  // Legs Behindhead reserved Dreampiercer; nobody reserved the next one.
  const wanted = page.locator('.softres-item-row[data-item-id="278202"]');
  await expect(wanted.locator(".softres-reserver").first()).toHaveClass(/cls-/);
  await expect(wanted).toHaveAttribute("data-rivals", "false");
  await wanted.locator(".softres-item-btn").click();
  await expect(wanted).toHaveAttribute("data-rivals", "true");
  await expect(wanted.locator(".softres-rivals")).toContainText("this too");
  await expect(page.locator("#picks-chips .softres-rivals")).toBeVisible();
  await wanted.scrollIntoViewIfNeeded();
  await page.screenshot({ path: testInfo.outputPath("rivals.png"), scale: "css" });
  await wanted.locator(".softres-item-btn").click();
  await expect(wanted).toHaveAttribute("data-rivals", "false");
  await expect(wanted.locator(".softres-reserver").first()).toBeVisible();
});
