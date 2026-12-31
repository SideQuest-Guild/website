// Every page, at every device size, signed out and signed in: nothing scrolls sideways or sits past the screen
// edge, the painting spans the screen, every picture on screen loads, and the header fits. A full-page screenshot
// of each is attached to the report for a human look.
import type { Page } from "@playwright/test";

import {
  ACHIEVEMENTS,
  CHARACTERS,
  DEVICE_AUTH_USER_CODE,
  EVENTS,
  GM,
  HEROES,
  ITEMS,
  PULL_DETAIL,
  PVP_MATCHES,
  QUESTS,
  RAID_SIGNUP,
  RAIDS_PAGE_ID,
  RECIPES,
  SOFTRES_SHEET,
} from "./data";
import { expect, test } from "./fixtures";

const PAGES = [
  { name: "home", path: "/" },
  { name: "events", path: "/events/" },
  { name: "raid", path: `/events/detail/?id=${EVENTS[0]?.id}` },
  { name: "drive", path: `/events/detail/?id=${EVENTS[3]?.id}` },
  { name: "heroes", path: "/heroes/" },
  { name: "hero", path: `/heroes/member/?id=${HEROES[0]?.member_id}` },
  { name: "addons", path: "/addons/" },
  { name: "companion", path: "/companion/" },
  { name: "raids", path: "/raids/" },
  { name: "ledger", path: "/ledger/" },
  { name: "points", path: "/ledger/points/" },
  { name: "dungeons", path: "/dungeons/" },
  { name: "dungeon guide", path: "/dungeons/dire-maul-west/" },
  { name: "dungeon guide with stops past its map", path: "/dungeons/blackmaw-hold/" },
  { name: "dungeon guide with special runs", path: "/dungeons/blackrock-depths/" },
  { name: "raid guides", path: "/raid-guides/" },
  { name: "raid guide", path: "/raid-guides/barrow-deeps/" },
  { name: "raid guide with video timestamps", path: "/raid-guides/hyjal-summit/" },
  { name: "guild", path: "/guild/" },
  { name: "guild market", path: "/guild/#market" },
  { name: "guild professions", path: "/guild/#professions" },
  { name: "guild bank", path: "/guild/#bank" },
  { name: "pvp", path: "/pvp/" },
  { name: "pvp match", path: `/pvp/match/?id=${PVP_MATCHES[0]?.id}` },
  { name: "market", path: "/market/" },
  { name: "market week", path: "/market/?view=week" },
  { name: "items", path: "/items/" },
  { name: "item", path: `/items/detail/?id=${ITEMS[0]?.item_id}` },
  { name: "characters", path: "/characters/" },
  { name: "character", path: `/characters/detail/?slug=${CHARACTERS[0]?.slug}` },
  { name: "quests", path: "/quests/" },
  { name: "quest", path: `/quests/detail/?id=${QUESTS[0]?.id}` },
  { name: "achievements", path: "/achievements/" },
  { name: "achievement", path: `/achievements/detail/?id=${ACHIEVEMENTS[0]?.id}` },
  { name: "recipes", path: "/recipes/" },
  { name: "recipe", path: `/recipes/detail/?id=${RECIPES[0]?.recipe_id}` },
  { name: "talents", path: "/talents/?class=druid" },
  { name: "beasts", path: "/beasts/" },
  { name: "softres", path: "/softres/" },
  { name: "softres sheet", path: `/softres/sheet/?id=${SOFTRES_SHEET.code}` },
  { name: "signups", path: "/signups/" },
  { name: "signup", path: `/signups/?id=${RAID_SIGNUP.id}` },
  { name: "servers", path: "/servers/" },
  { name: "server raids", path: `/servers/raids/?id=${RAIDS_PAGE_ID}` },
  { name: "pulls", path: "/pulls/" },
  { name: "pull review", path: `/pulls/pull/?id=${PULL_DETAIL.id}` },
  { name: "account", path: "/account/" },
  { name: "account stats", path: "/account/#stats" },
  { name: "account wishlist", path: "/account/#wishlist" },
  { name: "account alerts", path: "/account/#alerts" },
  { name: "officers", path: "/officers/#members" },
  { name: "officers attendance", path: "/officers/#attendance" },
  { name: "officers mcp", path: "/officers/#mcp" },
  { name: "officers groups", path: "/officers/#groups" },
  { name: "officers statistics", path: "/officers/#statistics" },
  { name: "officers recruitment", path: "/officers/#recruitment" },
  { name: "officers sync", path: "/officers/sync/" },
  { name: "companion authorize", path: `/companion/authorize/?code=${DEVICE_AUTH_USER_CODE}` },
  { name: "rules", path: "/rules/" },
  { name: "privacy", path: "/privacy/" },
  { name: "terms", path: "/terms/" },
  { name: "api reference", path: "/api-reference/" },
  { name: "not found", path: "/no-such-page/", nav: false },
];

/** WebKit can't take a screenshot taller than this many pixels. */
const MAX_SHOT = 32767;

// Text and controls a visitor reads or taps; decorative layers may bleed past the edge on purpose. A page's tab row
// (`.tabs-scroll`) must fit, but the tabs inside it scroll sideways on phones by design. A dungeon guide's map crop
// (`.floor-crop`) must fit too, but the map inside it is larger than the crop and clipped by it on purpose.
const CONTENT = "h1, h2, h3, p, li, a, button, input, select, textarea, label, img, .chamber, .tabs-scroll";

type Offender = { what: string; left: number; right: number };

async function offScreen(page: Page): Promise<{ width: number; scrollWidth: number; offenders: Offender[] }> {
  return page.evaluate((selector) => {
    const width = document.documentElement.clientWidth;
    const offenders: Offender[] = [];
    for (const el of document.querySelectorAll<HTMLElement>(selector)) {
      const rect = el.getBoundingClientRect();
      const style = getComputedStyle(el);
      if (
        rect.width === 0 ||
        rect.height === 0 ||
        style.visibility === "hidden" ||
        el.closest("[hidden], .sr-only") ||
        el.parentElement?.closest(".tabs-scroll, .floor-crop")
      ) {
        continue;
      }
      if (rect.left < -1 || rect.right > width + 1) {
        const label = `${el.tagName.toLowerCase()}${el.className ? `.${String(el.className).trim().replace(/\s+/g, ".")}` : ""}`;
        offenders.push({ what: label, left: Math.round(rect.left), right: Math.round(rect.right) });
      }
    }
    return { width, scrollWidth: document.documentElement.scrollWidth, offenders };
  }, CONTENT);
}

for (const state of ["signed out", "signed in"] as const) {
  test.describe(state, () => {
    test.use({ reducedMotion: "reduce" });

    for (const { name, path } of PAGES) {
      test(`${name} fits the screen`, async ({ page, site }, testInfo) => {
        site.signIn(state === "signed in" ? GM : null);
        await page.goto(path);
        await page.waitForLoadState("networkidle");

        const layout = await offScreen(page);
        expect(layout.scrollWidth, "page scrolls sideways").toBeLessThanOrEqual(layout.width);
        expect(layout.offenders, "content past the screen edge").toEqual([]);

        // The hero or room painting is the page's backdrop: it must reach both edges.
        const painting = page.locator("img.hero-art, img.room-art").first();
        if ((await painting.count()) > 0) {
          const box = await painting.boundingBox();
          expect(box?.x ?? 99, "painting starts at the left edge").toBeLessThanOrEqual(0.5);
          expect((box?.x ?? 0) + (box?.width ?? 0), "painting reaches the right edge").toBeGreaterThanOrEqual(
            layout.width - 0.5,
          );
        }

        const broken = await page.evaluate(() =>
          [...document.images]
            .filter((img) => {
              const rect = img.getBoundingClientRect();
              const onScreen = rect.width > 0 && rect.bottom > 0 && rect.top < innerHeight;
              return onScreen && (!img.complete || img.naturalWidth === 0);
            })
            .map((img) => img.currentSrc || img.src),
        );
        expect(broken, "pictures on screen that didn't load").toEqual([]);

        // The 404 has no header, only its way back.
        if (PAGES.find((p) => p.path === path)?.nav === false) {
          await expect(page.getByRole("link", { name: "Back to SideQuest" })).toBeVisible();
        } else {
          const header = page.locator("header").first();
          const narrow = layout.width <= 900;
          await expect(header.locator(narrow ? "[data-nav-toggle]" : 'nav a[href="/events/"]').first()).toBeVisible();
        }

        // First screen as a visitor sees it, and the whole page (lazy pictures below the fold stay unloaded).
        const pageHeight = await page.evaluate(() => document.documentElement.scrollHeight);
        for (const [file, fullPage] of [
          ["screen.png", false],
          ["page.png", true],
        ] as const) {
          const shot = testInfo.outputPath(file);
          // CSS-pixel scale: a long page on a 3x phone would otherwise pass WebKit's 32767px screenshot limit. A page
          // taller than that even in CSS pixels (Blackrock Depths' guide on a phone) is shot down to the limit.
          const clip =
            fullPage && pageHeight > MAX_SHOT ? { x: 0, y: 0, width: layout.width, height: MAX_SHOT } : undefined;
          await page.screenshot({ path: shot, fullPage, scale: "css", clip });
          await testInfo.attach(`${name} (${state}) ${fullPage ? "page" : "screen"}`, {
            path: shot,
            contentType: "image/png",
          });
        }
      });
    }
  });
}

// The officers console at the comp's own width, where the Addon Crate once ran off the right edge with nothing in it.
test.describe("wide desktop officers console", () => {
  test.use({ viewport: { width: 1568, height: 980 }, reducedMotion: "reduce" });

  const tabs = [
    { tab: "events", empty: false },
    { tab: "addons", empty: false },
    { tab: "addons", empty: true },
    { tab: "recruiting", empty: false },
    { tab: "recruitment", empty: false },
    { tab: "attendance", empty: false },
    { tab: "mcp", empty: false },
    { tab: "groups", empty: false },
    { tab: "statistics", empty: false },
    { tab: "members", empty: false },
    { tab: "log", empty: false },
    { tab: "moderation", empty: false },
    { tab: "incidents", empty: false },
  ];
  for (const { tab, empty } of tabs) {
    test(`${tab}${empty ? " (empty crate)" : ""} fits`, async ({ page, site }, testInfo) => {
      test.skip(testInfo.project.name !== "desktop", "a desktop width");
      site.signIn(GM);
      if (empty) {
        site.addons([]);
      }
      await page.goto(`/officers/#${tab}`);
      await expect(page.locator(`#tab-${tab}`)).toHaveAttribute("aria-selected", "true");
      await page.waitForLoadState("networkidle");

      const layout = await offScreen(page);
      expect(layout.scrollWidth, "page scrolls sideways").toBeLessThanOrEqual(layout.width);
      expect(layout.offenders, "content past the screen edge").toEqual([]);

      // Chambers side by side start level; a chamber alone in its tab spans the tab instead of half of it.
      const panel = page.locator(`#panel-${tab}`);
      const geometry = await panel.evaluate((root) => ({
        width: root.getBoundingClientRect().width,
        pairs: [...root.querySelectorAll(".chamber-pair")].map((pair) =>
          [...pair.children].map((child) => Math.round(child.getBoundingClientRect().top)),
        ),
        singles: [...root.querySelectorAll(":scope > .chamber")].map((c) => c.getBoundingClientRect().width),
      }));
      for (const tops of geometry.pairs) {
        expect(new Set(tops).size, `paired chambers start at different heights: ${tops.join(", ")}`).toBe(1);
      }
      for (const width of geometry.singles) {
        expect(width, "a lone chamber spans its tab").toBeGreaterThan(geometry.width * 0.95);
      }

      const shot = testInfo.outputPath("page.png");
      await page.screenshot({ path: shot, fullPage: true, scale: "css" });
      await testInfo.attach(`officers #${tab}${empty ? " empty" : ""}`, { path: shot, contentType: "image/png" });
    });
  }
});

// The nav's own moments, each pinned to the width the brief asked for: the Raids panel open at desktop width,
// and the phone Menu sheet open at the smallest phone width.
test.describe("nav panel and sheet", () => {
  // Like the page checks above: the homepage painting's slow zoom would otherwise read as content past the edge.
  test.use({ reducedMotion: "reduce" });
  test("the Raids panel fits the screen at 1440", async ({ page, site }, testInfo) => {
    test.skip(testInfo.project.name !== "desktop", "a desktop width");
    await page.setViewportSize({ width: 1440, height: 900 });
    site.signIn(GM);
    await page.goto("/");
    await page.waitForLoadState("networkidle");

    await page.getByRole("button", { name: "Dungeons & raids", exact: true }).click();
    await expect(page.locator("[data-nav-panel]")).toBeVisible();

    const layout = await offScreen(page);
    expect(layout.scrollWidth, "page scrolls sideways").toBeLessThanOrEqual(layout.width);
    expect(layout.offenders, "content past the screen edge").toEqual([]);

    const shot = testInfo.outputPath("page.png");
    await page.screenshot({ path: shot, scale: "css" });
    await testInfo.attach("nav panel open (1440)", { path: shot, contentType: "image/png" });
  });

  test("the Menu sheet fits the screen at 320", async ({ page, site }, testInfo) => {
    test.skip(testInfo.project.name !== "small-phone", "the smallest phone width");
    site.signIn(GM);
    await page.goto("/");
    await page.waitForLoadState("networkidle");

    await page.locator("[data-nav-toggle]").first().click();
    const sheet = page.locator("[data-nav-sheet]");
    await expect(sheet).toBeVisible();

    const layout = await offScreen(page);
    expect(layout.scrollWidth, "page scrolls sideways").toBeLessThanOrEqual(layout.width);
    expect(layout.offenders, "content past the screen edge").toEqual([]);

    const shot = testInfo.outputPath("page.png");
    await page.screenshot({ path: shot, scale: "css" });
    await testInfo.attach("nav sheet open (320)", { path: shot, contentType: "image/png" });
  });
});
