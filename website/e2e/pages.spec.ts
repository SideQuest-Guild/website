// What each page shows to whom: signed-out visitors get event headlines only, members see rosters and can sign
// up, officers get the Round Table, and only GMs get the member console.
import {
  ACHIEVEMENT_CATEGORIES,
  ACHIEVEMENT_CATEGORY_DETAIL,
  ACHIEVEMENTS,
  ADDONS,
  ATTENDANCE_EVENTS,
  AUCTION_WATCHES,
  CHARACTER_MILESTONES,
  CHARACTER_MODEL,
  CHARACTER_PAGES,
  CHARACTERS,
  DEVICE_AUTH_USER_CODE,
  EPGP_CHARACTERS,
  EPGP_RECRUITS,
  EVENTS,
  GM,
  GUILD_ANNOUNCEMENTS,
  GUILD_MARKET,
  GUILD_OFFICERS,
  GUILD_ROSTER,
  HEROES,
  ITEMS,
  LONG_TITLE,
  MCP_TOKENS,
  MEMBER,
  OFFICER,
  ONLINE,
  PROFESSIONS,
  PVP_BOARDS,
  PVP_MATCHES,
  QUEST_AREAS,
  QUESTS,
  RECIPES,
  eventDetail,
  marketReport,
} from "./data";
import { expect, test } from "./fixtures";
import type { Page } from "@playwright/test";
import { DISCORD_INVITE } from "../src/config";

const raid = EVENTS[0];

test.describe("homepage", () => {
  test("shows who's in the Discord and the next raid", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/");
    await expect(page.locator("[data-discord-online]")).toHaveText("6 online");
    await expect(page.locator(".hearth")).toHaveCount(2);
    await expect(page.locator("#raids")).toBeVisible();
    await expect(page.locator("#raid-next-date a")).toHaveAttribute("href", `/events/detail/?id=${raid?.id}`);
  });

  test("the addons band links to CurseForge and the addon's source", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/");
    const band = page.locator("#addons");
    await expect(band.locator('a[href="https://www.curseforge.com/wow/addons/sidequest"]')).toBeVisible();
    await expect(band.locator('a[href="https://github.com/SideQuest-Guild/addon"]')).toBeVisible();
    await expect(band.getByRole("link", { name: "SideQuest Express" })).toHaveAttribute(
      "href",
      "/addons/#sidequest-express",
    );
  });

  test("recruiting lays roles and classes out in even rows", async ({ page, site }) => {
    site.signIn(null);
    site.recruiting({
      roles: [
        { role: "tank", priority: "normal", note: null },
        { role: "healer", priority: "high", note: "Raid healers" },
        { role: "dps", priority: "normal", note: null },
      ],
      classes: (["warrior", "paladin", "hunter", "rogue", "priest", "shaman", "mage", "warlock", "druid"] as const).map(
        (cls) => ({ class: cls, priority: "normal" as const, note: null }),
      ),
      updated_at: new Date().toISOString(),
    });
    await page.goto("/");
    const band = page.locator("#recruiting");
    await expect(band).toBeVisible();
    const roles = band.locator(".recruit-grid").first().locator(".recruit-card");
    await expect(roles).toHaveCount(3);
    await expect(band.locator(".recruit-card.is-high")).toContainText("High priority");
    const roleTops = await roles.evaluateAll((cards) => cards.map((card) => card.getBoundingClientRect().top));
    expect(new Set(roleTops).size).toBe(1);

    const classes = band.locator(".recruit-grid-classes .recruit-card");
    await expect(classes).toHaveCount(9);
    const perRow = await classes.evaluateAll((cards) => {
      const firstTop = cards[0]!.getBoundingClientRect().top;
      return cards.filter((card) => card.getBoundingClientRect().top === firstTop).length;
    });
    expect(perRow).toBe(page.viewportSize()!.width > 400 ? 3 : 2);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);

    // Every card is a link to the Discord invite, the one way to sign up.
    const hrefs = await band
      .locator("a.recruit-card")
      .evaluateAll((cards) => cards.map((card) => card.getAttribute("href")));
    expect(hrefs).toEqual(Array(12).fill(DISCORD_INVITE));
  });

  test("signed out, the online-now roster never shows names", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/");
    await page.waitForLoadState("networkidle");
    await expect(page.locator("[data-online-now]")).toBeHidden();
    await expect(page.locator(".online-now-member")).toHaveCount(0);
  });

  test("members see the online-now roster and an Open Discord link", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.goto("/");
    await expect(page.locator("[data-online-now]")).toBeVisible();
    await expect(page.locator(".online-now-member")).toHaveCount(ONLINE.members.length);
    await expect(page.locator(".online-now-member").first()).toContainText(ONLINE.members[0]?.name ?? "");
    await expect(page.locator("[data-online-now-link]")).toHaveAttribute(
      "href",
      "https://discord.com/channels/1564671275316543508",
    );
  });

  test("online-now names stay inside their own item", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.goto("/");
    await expect(page.locator(".online-now-member")).toHaveCount(ONLINE.members.length);
    const spills = await page.locator(".online-now-member").evaluateAll((items) =>
      items.flatMap((item) => {
        const name = item.querySelector(".online-now-name");
        const box = item.getBoundingClientRect();
        const text = name?.getBoundingClientRect();
        const fits =
          name && text && name.scrollWidth <= name.clientWidth && text.left >= box.left && text.right <= box.right;
        return fits ? [] : [item.getAttribute("title")];
      }),
    );
    expect(spills).toEqual([]);
  });

  test("signed out, the join section lists current officers to whisper", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/");
    await expect(page.locator("[data-officers-invite]")).toBeVisible();
    const items = page.locator(".officers-invite-item");
    await expect(items).toHaveCount(GUILD_OFFICERS.length);
    await expect(items.first()).toContainText(GUILD_OFFICERS[0]?.character ?? "");
    await expect(items.first()).toContainText(GUILD_OFFICERS[0]?.rank ?? "");
  });

  test("the join section hides the officers list when there are none", async ({ page, site }) => {
    site.signIn(null);
    site.officers([]);
    await page.goto("/");
    await page.waitForLoadState("networkidle");
    await expect(page.locator("[data-officers-invite]")).toBeHidden();
  });
});

test.describe("events", () => {
  test("signed out, rows carry no sign-up counts", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/events/");
    await expect(page.locator("#events-upcoming a.quest")).toHaveCount(3);
    await expect(page.locator("#events-past a.quest")).toHaveCount(1);
    await expect(page.locator("#events-upcoming")).not.toContainText("2T");
    await expect(page.locator("#signup-hint")).toBeVisible();
  });

  test("members see counts, and the kind filter narrows the list", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.goto("/events/");
    await expect(page.locator("#events-upcoming .quest-meta").filter({ hasText: "Molten Core" })).toContainText(
      "2T · 3H · 9D · 1 tentative · 4 interested on Discord",
    );
    await expect(page.locator("#signup-hint")).toBeHidden();
    await page.locator("#kind-filter-list").getByRole("link", { name: "Raids", exact: true }).click();
    await expect(page.locator("#events-upcoming a.quest")).toHaveCount(1);
    await expect(page.locator("#kind-filter-list").getByRole("link", { name: "Raids", exact: true })).toHaveAttribute(
      "aria-current",
      "page",
    );
  });
});

test.describe("event page", () => {
  test("signed out, the plan and roster stay hidden behind sign-in", async ({ page, site }) => {
    site.signIn(null);
    await page.goto(`/events/detail/?id=${raid?.id}`);
    await expect(page.getByRole("heading", { level: 1, name: LONG_TITLE })).toBeVisible();
    await expect(page.locator("#signed-out-section")).toBeVisible();
    await expect(page.locator("#signed-out-message a")).toHaveAttribute("href", /\/auth\/discord\/login\?next=/);
    await expect(page.locator("#roster-chamber")).toBeHidden();
    await expect(page.locator("#signup-section")).toBeHidden();
    await expect(page.locator("#away-section")).toBeHidden();
  });

  test("members see the roster and raid chart, and can sign up", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.goto(`/events/detail/?id=${raid?.id}`);
    await expect(page.locator("#roster-chamber")).toContainText("Brannoc");
    await expect(page.locator("#chart-section")).toBeVisible();
    await expect(page.locator("#away-section")).toBeVisible();
    await expect(page.locator("#away-chips")).toContainText("Kaelthasmaybe");
    await page.locator("#su-character").fill("Wanderer");
    await page.locator("#su-class").selectOption("paladin");
    await page.locator("#su-role").selectOption("healer");
    await page.getByRole("button", { name: "Save signup" }).click();
    await expect(page.locator("#signup-status")).toHaveText("Saved.");
  });

  test("Movie Night can switch from a character to Discord without sending a stale character", async ({
    page,
    site,
  }) => {
    site.signIn(MEMBER);
    const movie = { ...eventDetail(EVENTS[2]!), kind: "other", status: "scheduled" };
    await page.route(`**/api/events/${movie.id}`, (route) => route.fulfill({ json: movie }));
    await page.route("**/api/me/characters", (route) => route.fulfill({ json: { characters: [EPGP_CHARACTERS[0]] } }));
    await page.goto(`/events/detail/?id=${movie.id}`);
    const identity = page.getByLabel("Sign up as");
    await expect(identity.locator("option:checked")).toHaveText(`${MEMBER.display_name} (Discord)`);
    await identity.selectOption(EPGP_CHARACTERS[0]!.id);
    const submit = async () => {
      const sent = page.waitForRequest((req) => req.url().endsWith("/signup") && req.method() === "PUT");
      await page.getByRole("button", { name: "Save signup" }).click();
      return (await sent).postDataJSON();
    };
    expect(await submit()).toEqual({ status: "signed", character: "Wanderer-Goldleaf" });
    await expect(page.locator("#signup-status")).toHaveText("Saved.");
    await expect(identity).toHaveValue("discord");
    await identity.selectOption("manual");
    await page.locator("#su-character").fill("Alt");
    await identity.selectOption("discord");
    expect(await submit()).toEqual({ status: "signed" });
  });

  test("a raid uses the linked main's class and switches class with an alt", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.route("**/api/me/characters", (route) => route.fulfill({ json: { characters: EPGP_CHARACTERS } }));
    await page.goto(`/events/detail/?id=${raid?.id}`);
    const identity = page.getByLabel("Sign up as");
    await expect(identity.locator("option:checked")).toContainText("Wanderer Goldleaf");
    await expect(identity.locator("option", { hasText: "Discord" })).toHaveCount(0);
    await expect(page.locator("#su-class")).toHaveValue("hunter");
    await identity.selectOption(EPGP_CHARACTERS[1]!.id);
    await expect(page.locator("#su-class")).toHaveValue("mage");
    await identity.selectOption("manual");
    await expect(page.locator("#su-character")).toBeVisible();
  });

  test("an unknown event says so", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.goto("/events/detail/?id=00000000-0000-4000-8000-000000000000");
    await expect(page.locator("#event-status")).not.toBeEmpty();
    await expect(page.locator("#event-content")).toBeHidden();
  });
});

test.describe("raid chart", () => {
  test("officer applies a suggestion and the PATCH calls go out", async ({ page, site }) => {
    site.signIn(OFFICER);
    const patched: string[] = [];
    page.on("request", (req) => {
      if (req.method() === "PATCH" && /\/signups\//.test(req.url())) {
        patched.push(req.url());
      }
    });
    await page.goto(`/events/detail/?id=${raid?.id}`);
    await page.getByRole("button", { name: "Suggest groups" }).click();
    await expect(page.locator("#suggest-preview-actions")).toBeVisible();
    await page.getByRole("button", { name: "Apply" }).click();
    await expect(page.locator("#chart-status")).toHaveText("Chart updated.");
    expect(patched.length).toBeGreaterThan(0);
  });

  test("drag moves a player between groups", async ({ page, site }, testInfo) => {
    test.skip(testInfo.project.name !== "desktop", "drag uses mouse pointer events");
    site.signIn(OFFICER);
    await page.goto(`/events/detail/?id=${raid?.id}`);
    const bar = page.locator('.raid-bar[data-signup-id="s3"]');
    const targetFrame = page.locator('.raid-frame[data-chart-target="5"]');
    await targetFrame.scrollIntoViewIfNeeded();
    const barBox = await bar.boundingBox();
    const targetBox = await targetFrame.boundingBox();
    if (!barBox || !targetBox) {
      throw new Error("expected both the dragged bar and the target frame on screen");
    }
    await page.mouse.move(barBox.x + barBox.width / 2, barBox.y + barBox.height / 2);
    await page.mouse.down();
    await page.mouse.move(targetBox.x + targetBox.width / 2, targetBox.y + targetBox.height / 2, { steps: 10 });
    await page.mouse.up();
    await expect(page.locator('.raid-frame[data-chart-target="5"]')).toContainText("Thistlewhit");
  });
});

test.describe("raid readiness", () => {
  test("shows level, item level and spec, marking under-geared sign-ups", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.goto(`/events/detail/?id=${raid?.id}`);
    const brannoc = page.locator('.raid-bar[data-signup-id="s1"]');
    await expect(brannoc.locator(".readiness-low")).toHaveText("ilvl 54");
    await expect(brannoc.locator(".readiness-low")).toHaveAttribute("title", "Below the raid minimum of 58");
    await expect(brannoc.locator("a.raid-bar-name")).toHaveAttribute(
      "href",
      "/characters/detail/?slug=brannoc-anvilheart",
    );
    const elowen = page.locator('.raid-bar[data-signup-id="s2"]');
    await expect(elowen.locator(".readiness")).toContainText("ilvl 60");
    await expect(elowen.locator(".readiness-low")).toHaveCount(0);
    const thistlewhit = page.locator('.raid-bar[data-signup-id="s3"]');
    await expect(thistlewhit.locator(".readiness")).toContainText("Lvl 58");
    await expect(thistlewhit.locator(".readiness")).not.toContainText("ilvl");
  });

  test("officer sets a minimum item level and the marks follow it", async ({ page, site }) => {
    site.signIn(OFFICER);
    let putBody: unknown = null;
    page.on("request", (req) => {
      if (req.method() === "PUT" && req.url().endsWith("/api/raid-readiness")) {
        putBody = req.postDataJSON();
      }
    });
    await page.goto(`/events/detail/?id=${raid?.id}`);
    await expect(page.locator("#chart-min-ilvl")).toHaveValue("58");
    await page.locator("#chart-min-ilvl").fill("70");
    await page.locator("#chart-min-ilvl-save").click();
    await expect(page.locator("#chart-minlevel-status")).toHaveText("Saved.");
    expect(putBody).toEqual({ min_item_level: 70 });
    // Elowen's ilvl 60 sign-up is fine under 58 but under-geared once the minimum rises to 70.
    await expect(page.locator('.raid-bar[data-signup-id="s2"] .readiness-low')).toHaveText("ilvl 60");
  });
});

test.describe("addons", () => {
  test("visitors can download Express even when the addon directory is empty", async ({ page, site }) => {
    site.signIn(null);
    site.addons([]);
    await page.goto("/addons/#sidequest-express");
    await expect(page.locator("#addons-list .armory-empty")).toBeVisible();
    const guide = page.locator("#sidequest-express");
    await expect(guide.getByRole("link", { name: "Get Polestar" })).toHaveAttribute(
      "href",
      "https://www.curseforge.com/wow/addons/polestar",
    );
    const [download] = await Promise.all([
      page.waitForEvent("download"),
      guide.getByRole("link", { name: "Download ZIP" }).click(),
    ]);
    expect(download.suggestedFilename()).toMatch(/^SideQuest-Express-[\d.]+\.zip$/);
    expect(await download.failure()).toBeNull();
  });

  test("guild-made addons come first, labelled", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/addons/");
    const cards = page.locator("#addons-list .tooltip-card");
    await expect(cards).toHaveCount(ADDONS.length);
    await expect(cards.first()).toContainText("SideQuest Raid Helper");
    await expect(cards.first()).toContainText("Made by SideQuest");
    await expect(cards.nth(1)).toContainText("Community pick");
  });

  test("addons are grouped by category, in contract order, each with a heading", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/addons/");
    const groups = page.locator("#addons-list .addon-group");
    await expect(groups).toHaveCount(2);
    await expect(groups.nth(0).locator(".sub-title")).toHaveText("Required for raids");
    await expect(groups.nth(0).locator(".tooltip-card")).toHaveCount(1);
    await expect(groups.nth(0).locator(".tooltip-card")).toContainText("SideQuest Raid Helper");
    await expect(groups.nth(1).locator(".sub-title")).toHaveText("Suggested for leveling");
    await expect(groups.nth(1).locator(".tooltip-card")).toHaveCount(1);
    await expect(groups.nth(1).locator(".tooltip-card")).toContainText("Questie");
  });
});

test.describe("raids", () => {
  test("the upcoming list shows the mocked raid, and the contents rail links work", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/raids/");
    await expect(page.getByRole("heading", { level: 1, name: "Raiding" })).toBeVisible();
    await expect(page.locator("#raids-upcoming a.quest")).toHaveCount(1);
    await expect(page.locator("#raids-upcoming")).toContainText(LONG_TITLE);
    await expect(page.locator("#raids-upcoming a.quest")).toHaveAttribute("href", `/events/detail/?id=${raid?.id}`);
    await expect(page.locator("#raids-signup-hint")).toBeVisible();

    await page.locator('[data-toc="loot"]').click();
    await expect(page).toHaveURL("/raids/#loot");
    await expect(page.locator("#loot")).toBeInViewport();

    await page.locator('[data-toc="faq"]').click();
    await expect(page).toHaveURL("/raids/#faq");
    await expect(page.locator("#faq")).toBeInViewport();
  });
});

test.describe("account", () => {
  test("signed out, it offers Discord sign-in", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/account/");
    await expect(page.locator("#account-signed-out")).toBeVisible();
    await expect(page.locator("#account-signed-in")).toBeHidden();
  });

  test("signed in, it shows the character sheet", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.goto("/account/");
    await expect(page.locator("#account-name")).toHaveText(MEMBER.display_name);
    await expect(page.locator("#bnet-tag")).toHaveText(MEMBER.battletag ?? "");
    await expect(page.locator("#account-signed-out")).toBeHidden();
  });

  test("shows the calendar link and Google/Apple subscribe links, and rotation replaces it", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.goto("/account/#schedule");
    const urlInput = page.locator("#calendar-url");
    await expect(urlInput).toHaveValue(/\/api\/calendar\/mock-calendar-token\.ics$/);
    await expect(page.locator("#calendar-google")).toHaveAttribute(
      "href",
      /^https:\/\/calendar\.google\.com\/calendar\/r\?cid=webcal%3A%2F%2F.*mock-calendar-token\.ics$/,
    );
    await expect(page.locator("#calendar-apple")).toHaveAttribute("href", /^webcal:\/\/.*mock-calendar-token\.ics$/);

    page.once("dialog", (dialog) => dialog.accept());
    await page.locator("#calendar-rotate-btn").click();
    await expect(urlInput).not.toHaveValue(/\/api\/calendar\/mock-calendar-token\.ics$/);
    await expect(urlInput).toHaveValue(/\/api\/calendar\/mock-calendar-token-\d+\.ics$/);
  });

  test("deleting the account asks first, and keeping it sends nothing", async ({ page, site }) => {
    site.signIn(MEMBER);
    const deletes: string[] = [];
    page.on("request", (request) => {
      if (request.method() === "DELETE" && new URL(request.url()).pathname === "/api/me") {
        deletes.push(request.url());
      }
    });
    await page.goto("/account/#danger");
    const confirm = page.locator("#delete-confirm");
    await expect(page.locator(".danger-zone")).toContainText("removes you from the guild on Discord");

    await page.locator("#delete-account-btn").click();
    await expect(confirm).toBeVisible();
    await expect(page.locator("#delete-account-cancel")).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(confirm).toBeHidden();
    await expect(page.locator("#delete-account-btn")).toBeFocused();
    expect(deletes).toHaveLength(0);

    await page.locator("#delete-account-btn").click();
    await page.locator("#delete-account-confirm").click();
    await expect(page.locator("#account-signed-out")).toBeVisible();
    expect(deletes).toHaveLength(1);
  });

  test("adding and removing an away range calls the API and updates the list", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.goto("/account/#schedule");
    await expect(page.locator("#away-list")).toContainText("No away dates marked.");

    await page.locator("#away-start").fill("2026-11-10");
    await page.locator("#away-end").fill("2026-11-14");
    await page.locator("#away-note").fill("Family trip");
    await page.locator("#away-form button[type=submit]").click();

    const item = page.locator(".away-item");
    await expect(item).toHaveCount(1);
    await expect(item).toContainText("Nov 10");
    await expect(item).toContainText("Nov 14");
    await expect(item).toContainText("Family trip");

    await item.locator(".away-delete-btn").click();
    await expect(page.locator(".away-item")).toHaveCount(0);
    await expect(page.locator("#away-list")).toContainText("No away dates marked.");
  });

  test("Battle.net refresh returns to Characters and a private alt can be linked without typing", async ({
    page,
    site,
  }) => {
    site.signIn(MEMBER);
    const alt = { name: "Nox", surname: "Shadow", class: "rogue" };
    let linked = false;
    await page.route("**/api/me/characters", async (route) => {
      if (route.request().method() === "POST") {
        expect(route.request().postDataJSON()).toEqual(alt);
        linked = true;
        return route.fulfill({ status: 201, json: alt });
      }
      return route.fulfill({
        json: {
          characters: linked ? [{ ...EPGP_CHARACTERS[0], ...alt }] : [],
          available: linked ? [] : [alt],
        },
      });
    });
    await page.goto("/account/#characters");
    await expect(page.getByRole("link", { name: "Refresh from Battle.net" })).toHaveAttribute(
      "href",
      "/auth/battlenet/link?next=%2Faccount%2F%23characters",
    );
    await page.getByRole("button", { name: "Link Nox Shadow" }).click();
    await expect(page.locator("#char-list")).toContainText("Nox Shadow");
    await expect(page.locator("#char-suggestions")).toBeHidden();
  });

  test("a failed profile fetch offers a retry and keeps manual characters", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.route("**/api/me/characters", (route) =>
      route.fulfill({ json: { characters: [EPGP_CHARACTERS[0]], profile_unavailable: true } }),
    );
    await page.goto("/account/#characters");
    await expect(page.locator("#char-sync-status")).toContainText("couldn’t load your characters");
    await expect(page.locator("#char-list")).toContainText(EPGP_CHARACTERS[0]!.name);
    await expect(page.getByRole("link", { name: "Refresh from Battle.net" })).toBeVisible();
  });

  test("adding and removing a character calls the API and updates the list", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.goto("/account/#characters");
    await expect(page.locator("#char-list")).toContainText("No characters linked yet.");

    const form = page.locator("#char-form");
    await form.getByLabel("First name").fill("Legs");
    await form.getByRole("button", { name: "Add" }).click();
    await expect(form.getByLabel("Last name")).toBeFocused();
    await form.getByLabel("Last name").fill("Behindhead");
    await page.locator("#char-class").selectOption("paladin");
    await page.locator("#char-form button[type=submit]").click();

    const item = page.locator(".char-item");
    await expect(item).toHaveCount(1);
    await expect(item.locator(".char-name")).toHaveText("Legs Behindhead");

    await item.locator(".char-delete-btn").click();
    await expect(page.locator(".char-item")).toHaveCount(0);
    await expect(page.locator("#char-list")).toContainText("No characters linked yet.");
  });

  test("adding an item to the wishlist with a note shows it on the account Wishlist tab, and removing it there works", async ({
    page,
    site,
  }) => {
    site.signIn({ ...MEMBER, terminal_name: "Exchange" });
    await page.goto(`/items/detail/?id=${ITEMS[0]!.item_id}`);
    await expect(page.locator("#wishlist-member")).toBeVisible();
    await expect(page.locator("#item-chart")).toHaveAttribute("href", `/terminal/?item=${ITEMS[0]!.item_id}`);
    await page.locator("#wishlist-note").fill("For my hunter off-spec");
    await page.locator("#wishlist-save-btn").click();
    await expect(page.locator("#wishlist-status")).toContainText("Added to your wishlist.");
    await expect(page.locator("#wishlist-remove-btn")).toBeVisible();

    await page.goto("/account/#wishlist");
    const item = page.locator(".wish-item");
    await expect(item).toHaveCount(1);
    await expect(item).toContainText("Glory of the Defender");
    await expect(item).toContainText("For my hunter off-spec");
    await expect(item.locator(".wish-ah")).toContainText("AH 1g 50s");
    await expect(item.locator(".terminal-chart")).toHaveAttribute("href", `/terminal/?item=${ITEMS[0]!.item_id}`);

    await item.locator(".wish-delete-btn").click();
    await expect(page.locator(".wish-item")).toHaveCount(0);
    await expect(page.locator("#wish-list")).toContainText("No wishes yet.");
  });

  test("lists price alerts with the current AH price, and editing or removing one calls the API", async ({
    page,
    site,
  }) => {
    site.signIn({ ...MEMBER, terminal_name: "Exchange" });
    await page.goto("/account/#alerts");
    const item = page.locator(".alert-item");
    await expect(item).toHaveCount(1);
    await expect(item).toContainText(AUCTION_WATCHES[0]!.item_name!);
    await expect(item).toContainText("Current: 1g 50s");
    await expect(item.locator(".terminal-chart")).toHaveAttribute("href", `/terminal/?item=${ITEMS[0]!.item_id}`);
    await expect(item.locator(".alert-price-input")).toHaveValue("2g 0s 0c");

    await item.locator(".alert-price-input").fill("1g");
    await item.locator('.alert-edit-form button[type="submit"]').click();
    await expect(page.locator("#account-status")).toContainText("Alert updated.");

    await item.locator(".alert-delete-btn").click();
    await expect(page.locator(".alert-item")).toHaveCount(0);
    await expect(page.locator("#alert-list")).toContainText("No price alerts yet.");
  });

  test("Apps offers the addon ZIP alongside the preferred desktop installer", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.route("**/api/private-apps", (route) =>
      route.fulfill({ json: [{ slug: "example", name: "Example", summary: "Desktop app and addon" }] }),
    );
    await page.route("**/api/private-apps/example/release", (route) =>
      route.fulfill({
        json: {
          version: "1.2.0",
          assets: [
            { name: "example-addon-1.1.0.zip" },
            { name: "example-app-1.2.0-windows-x86_64.zip" },
            { name: "example-app-1.2.0-windows-x86_64-setup.exe" },
            { name: "example-app-1.2.0-linux-x86_64.tar.gz" },
            { name: "example-app-1.2.0-macos-universal.zip" },
          ],
        },
      }),
    );
    await page.goto("/account/#apps");
    const apps = page.locator("#private-app-list");
    await expect(apps.getByRole("link")).toHaveCount(4);
    const addon = apps.getByRole("link", { name: "Addon ZIP" });
    await addon.scrollIntoViewIfNeeded();
    await expect(addon).toBeInViewport({ ratio: 1 });
    await expect(addon).toHaveAttribute("href", "/api/private-apps/example/release/assets/example-addon-1.1.0.zip");
    await expect(apps.getByRole("link", { name: "Windows" })).toHaveAttribute("href", /-setup\.exe$/);
  });

  test("lists Companion sign-ins and revoking one calls the API and updates the list", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.goto("/account/#companion");
    const item = page.locator("#companion-token-list .companion-row");
    await expect(item).toHaveCount(1);
    await expect(item).toContainText("Guide's laptop");

    page.once("dialog", (dialog) => dialog.accept());
    await item.locator("[data-revoke-companion-token]").click();
    await expect(page.locator("#companion-token-list")).toContainText("No Companion sign-ins yet.");
  });

  test("the Stats tab shows the member's own level and voice hours, and #companion lands on Companion", async ({
    page,
    site,
  }) => {
    site.signIn(MEMBER);
    const memberHero = HEROES.find((h) => h.member_id === MEMBER.id)!;

    await page.goto("/account/#stats");
    await expect(page.locator("#tab-stats")).toHaveAttribute("aria-selected", "true");
    await expect(page.locator("[data-log-level]")).toHaveText(`Lv. ${memberHero.chat_level}`);
    await expect(page.locator("[data-log-tiles]")).toContainText("35.0h");

    await page.goto("/account/#companion");
    await expect(page.locator("#tab-companion")).toHaveAttribute("aria-selected", "true");
    await expect(page.locator("#panel-companion")).toBeVisible();
  });
});

test.describe("officers", () => {
  test("members are turned away at the gate", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.goto("/officers/");
    await expect(page.locator("#officers-gate")).toBeVisible();
    await expect(page.locator("#officers-body")).toBeHidden();
  });

  test("officers get events and addons, not the GM console", async ({ page, site }) => {
    site.signIn(OFFICER);
    await page.goto("/officers/#members");
    await expect(page.locator("#officers-body")).toBeVisible();
    await expect(page.locator("#tab-events")).toHaveAttribute("aria-selected", "true");
    for (const tab of ["#tab-members", "#tab-log", "#tab-moderation"]) {
      await expect(page.locator(tab)).toBeHidden();
    }
  });

  test("GMs can open a member's sheet from a deep link", async ({ page, site }) => {
    site.signIn(GM);
    await page.goto(`/officers/#members?member=${MEMBER.id}`);
    await expect(page.locator("#tab-members")).toHaveAttribute("aria-selected", "true");
    await expect(page.locator("#officer-member-list [data-select-member]")).toHaveCount(3);
    await expect(page.locator("#member-detail-body")).toContainText(MEMBER.display_name);
  });

  test("creating an MCP token shows the plaintext once and the connect command", async ({ page, site }) => {
    site.signIn(OFFICER);
    await page.goto("/officers/#mcp");
    await expect(page.locator("#tab-mcp")).toHaveAttribute("aria-selected", "true");
    await expect(page.locator("#mcp-token-list")).toContainText(MCP_TOKENS[0]!.name);

    await page.locator("#mcp-token-name").fill("My new laptop");
    await page.locator("#mcp-token-create").click();

    const reveal = page.locator("#mcp-token-reveal");
    await expect(reveal).toBeVisible();
    await expect(reveal.locator('input[aria-label="New MCP token"]')).toHaveValue(/^sqm_/);
    await expect(reveal).toContainText("claude mcp add --transport http sidequest https://sidequest-guild.com/api/mcp");
    await expect(reveal).toContainText("Authorization: Bearer sqm_");
    await expect(page.locator("#mcp-token-list")).toContainText("My new laptop");
  });

  test("revoking an MCP token removes it from the list", async ({ page, site }) => {
    site.signIn(OFFICER);
    await page.goto("/officers/#mcp");
    const row = page.locator(`[data-mcp-token-id="${MCP_TOKENS[0]!.id}"]`);
    await expect(row).toBeVisible();

    page.once("dialog", (dialog) => dialog.accept());
    await row.locator("[data-revoke-mcp-token]").click();
    await expect(row).toHaveCount(0);
    await expect(page.locator("#mcp-token-list")).not.toContainText(MCP_TOKENS[0]!.name);
  });

  test("members don't see the Statistics tab", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.goto("/officers/#statistics");
    await expect(page.locator("#officers-gate")).toBeVisible();
    await expect(page.locator("#tab-statistics")).toBeHidden();
  });

  test("officers see the Statistics tab with leaderboards", async ({ page, site }) => {
    site.signIn(OFFICER);
    await page.goto("/officers/#statistics");
    await expect(page.locator("#tab-statistics")).toHaveAttribute("aria-selected", "true");
    await expect(page.locator("#stats-kpi-grid")).toContainText("Messages");
    await expect(page.locator("#stats-top-chatters")).toContainText(GM.display_name);
  });
});

function caseRow(page: Page, caseNumber: number) {
  return page
    .locator("#officer-case-list .case-row")
    .filter({ has: page.locator(".case-number", { hasText: `#${caseNumber}` }) });
}

test.describe("moderation", () => {
  test("the case book shows status badges, a response thread's own detail line, linkified reasons and closing notes", async ({
    page,
    site,
  }) => {
    site.signIn(GM);
    await page.goto("/officers/#moderation");
    await expect(page.locator("#tab-moderation")).toHaveAttribute("aria-selected", "true");
    await expect(page.locator("#officer-case-list .case-row")).toHaveCount(4);

    const openReport = caseRow(page, 3);
    await expect(openReport.locator(".case-report-status")).toHaveText("Open");
    await expect(openReport.locator(".case-reason a")).toHaveAttribute(
      "href",
      "https://example.com/evidence?ref=1&name=screenshot",
    );
    await expect(openReport.locator(".case-reason br")).toHaveCount(1);

    const response = caseRow(page, 4);
    await expect(response.locator(".case-report-status")).toHaveText("Open");
    await expect(response).toContainText(`Their side: ${MEMBER.display_name}`);
    await expect(response).toContainText(`asked by ${GM.display_name}`);
    await expect(response).toContainText("from report #3");

    const closedReport = caseRow(page, 1);
    await expect(closedReport.locator(".case-report-status")).toHaveText("Closed");
    await expect(closedReport).toContainText("Closing note: We spoke to Norris");
  });

  test("expanding a saved transcript shows a deleted message, an edited message's earlier versions, and every attachment state", async ({
    page,
    site,
  }) => {
    site.signIn(GM);
    await page.goto("/officers/#moderation");
    const closedReport = caseRow(page, 1);
    await closedReport.locator("[data-toggle-transcript]").click();
    const messages = closedReport.locator(".transcript-message");
    await expect(messages).toHaveCount(3);

    const plain = messages.nth(0);
    await expect(plain.locator(".transcript-attachment-image img")).toBeVisible();
    await expect(plain.locator(".transcript-attachment-image img")).toHaveAttribute("loading", "lazy");
    await expect(plain.locator("a.transcript-attachment")).toContainText("combat-log.txt (50.0 KB)");
    await expect(plain.locator(".transcript-attachment.is-expired")).toContainText(
      "old-screenshot.png · Discord link, may have expired",
    );

    const edited = messages.nth(1);
    await expect(edited).toContainText("(edited");
    const details = edited.locator(".transcript-edits");
    await expect(details.locator("summary")).toContainText("Earlier versions (1)");
    await expect(details.locator("li")).toBeHidden();
    await details.locator("summary").click();
    await expect(details.locator("li")).toContainText("Thanks for the report, we'll follow up.");

    const deleted = messages.nth(2);
    await expect(deleted).toHaveClass(/is-deleted/);
    await expect(deleted.locator(".transcript-deleted")).toContainText("Deleted");
  });

  test("a member's case list has the same saved-transcript toggle as the case book", async ({ page, site }) => {
    site.signIn(GM);
    await page.goto(`/officers/#members?member=${MEMBER.id}`);
    const response = page
      .locator("#member-detail-body .case-row")
      .filter({ has: page.locator(".case-number", { hasText: "#4" }) });
    await expect(response).toContainText("Their side:");
    await response.locator("[data-toggle-transcript]").click();
    await expect(response.locator(".transcript-message")).toHaveCount(3);
  });
});

test.describe("points", () => {
  test("signed out, standings, rules, loot and progression all show", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/ledger/points/");
    await expect(page.locator("#standings-rows tr:not(.detail-row)")).toHaveCount(5);
    await expect(page.locator("#rules-body")).toContainText("Boss kill");
    await expect(page.locator("#loot-table-rows")).toContainText("Glory of the Defender");
    await expect(page.locator("#loot-count")).toContainText("3 matching");
    await expect(page.locator("#progression-body")).toContainText("Hyjal Summit");
    await expect(page.locator(".ledger-table tr.is-you")).toHaveCount(0);
  });

  test("signed in, the member's own standings row is highlighted", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.goto("/ledger/points/");
    await expect(page.locator(".ledger-table tr.is-you")).toContainText("Wanderer");
  });

  test("a rostered member with no raids yet still shows, at 0 EP and the GP floor", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/ledger/points/");
    const row = page.locator("#standings-rows tr", { hasText: "Rookie Brightwater" });
    await expect(row.locator("td").nth(2)).toHaveText("0.0");
    await expect(row.locator("td").nth(3)).toHaveText("100.0");
  });

  test("clicking a name's Breakdown opens their EP/GP history", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/ledger/points/");
    const row = page.locator("#standings-rows tr", { hasText: "Guideline Brightwater" });
    await row.getByRole("button", { name: "Breakdown" }).click();
    const detail = page.locator("#detail-0");
    await expect(detail).toBeVisible();
    await expect(detail).toContainText("Current: 185.2 EP");
    await expect(detail).toContainText("Glory of the Defender");
    await expect(detail).toContainText("Main spec");
  });

  test("the calculator projects a next raid's EP/GP/PR and rank", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/ledger/points/");
    await page.locator("#calc-a-who").selectOption({ label: "Guideline Brightwater" });
    await page.locator("#calc-on-time").check();
    await page.locator("#calc-full-night").check();
    const result = page.locator("#calc-result");
    await expect(result).toContainText("167.4");
    await expect(result).toContainText("287.4");
    await expect(result).toContainText("0.582");
    await expect(result).toContainText("#2 of 5");
  });

  test("the calculator's compare mode picks a winner for a contested drop", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/ledger/points/");
    await page.locator("#calc-a-who").selectOption({ label: "Guideline Brightwater" });
    await page.getByRole("button", { name: "Compare with someone else" }).click();
    await page.locator("#calc-b-who").selectOption({ label: "Wanderer Brightwater" });
    await expect(page.locator("#calc-result")).toContainText("Wanderer Brightwater wins a contested main-spec drop");
  });

  test("the calculator accepts custom EP and GP", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/ledger/points/");
    await page.locator("#calc-a-who").selectOption("custom");
    await page.locator("#calc-a-ep").fill("200");
    await page.locator("#calc-a-gp").fill("100");
    await expect(page.locator("#calc-result")).toContainText("170.0"); // 200 * 0.85, no raid ticked
  });

  test("loot history can be searched, filtered by winner and response, and reset", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/ledger/points/");
    await expect(page.locator("#loot-table-rows tr")).toHaveCount(3);

    await page.locator("#loot-filter-q").fill("signet");
    await expect(page.locator("#loot-count")).toContainText("No matching awards");
    await expect(page.locator("#loot-table-rows")).toContainText("No loot matches these filters");

    await page.locator("#loot-filter-voided").check();
    await expect(page.locator("#loot-table-rows")).toContainText("Signet of Unshakable Faith");
    await expect(page.locator("#loot-count")).toContainText("1 matching");

    await page.locator("#loot-filter-voided").uncheck();
    await page.locator("#loot-filter-q").fill("thunderfury");
    await expect(page.locator("#loot-table-rows")).toContainText("Thunderfury");
    await expect(page.locator("#loot-table-rows")).toContainText("Only one in the raid with the quest chain started.");
    await expect(page.locator("#loot-count")).toContainText("1 matching");

    await page.locator("#loot-filter-q").fill("");
    await page.locator("#loot-filter-response").selectOption("os");
    await expect(page.locator("#loot-table-rows tr")).toHaveCount(1);
    await expect(page.locator("#loot-table-rows")).toContainText("Cloak of Autumn's Child");

    await page.locator("#loot-filter-reset").click();
    await expect(page.locator("#loot-table-rows tr")).toHaveCount(3);
  });

  test("loot history's raider view aggregates a winner's items and drills back into the table", async ({
    page,
    site,
  }) => {
    site.signIn(null);
    await page.goto("/ledger/points/");
    await page.locator("#loot-view-raiders-tab").click();
    await expect(page.locator("#loot-raiders-list")).toContainText("Quest Guide");
    const questGuideRow = page.locator("#loot-raiders-list .loot-raider-row", { hasText: "Quest Guide" });
    await expect(questGuideRow).toContainText("2 items");
    await expect(questGuideRow).toContainText("400 GP");

    await questGuideRow.getByRole("button", { name: "Quest Guide" }).click();
    await expect(page.locator("#loot-table-view")).toBeVisible();
    await expect(page.locator("#loot-table-rows tr")).toHaveCount(2);
    await expect(page.locator("#loot-table-rows")).toContainText("Glory of the Defender");
    await expect(page.locator("#loot-table-rows")).toContainText("Thunderfury");
  });

  test("my awards selects the signed-in raider across views and reset restores all winners", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.goto("/ledger/points/");
    await page.getByRole("button", { name: "My awards" }).click();
    await expect(page.locator("#loot-table-rows tr")).toHaveCount(1);
    await expect(page.locator("#loot-table-rows")).toContainText("Cloak of Autumn's Child");
    await page.locator("#loot-view-raiders-tab").click();
    await expect(page.locator("#loot-raiders-list .loot-raider-row")).toHaveCount(1);
    await page.locator("#loot-filter-reset").click();
    await expect(page.locator("#loot-raiders-list .loot-raider-row")).toHaveCount(2);
  });

  test("loot history's CSV export downloads the currently filtered awards", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/ledger/points/");
    await page.locator("#loot-filter-response").selectOption("os");
    const downloadPromise = page.waitForEvent("download");
    await page.locator("#loot-export-csv").click();
    const download = await downloadPromise;
    expect(download.suggestedFilename()).toMatch(/^sidequest-loot-\d{4}-\d{2}-\d{2}\.csv$/);
    expect(await download.failure()).toBeNull();
    await expect(page.locator("#loot-status")).toContainText("Exported 1 award");
  });
});

test.describe("items", () => {
  test("searching lists matching items that link to their detail page", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/items/");
    await page.locator("#item-query").fill("Glory of the Defender");
    await page.locator("#item-search-form button[type=submit]").click();
    const result = page.locator("#item-results .item-row a.item-link");
    await expect(result).toHaveText("Glory of the Defender");
    await expect(page.locator("#item-results .terminal-chart")).toBeHidden();
    await expect(result).toHaveAttribute("href", `/items/detail/?id=${ITEMS[0]!.item_id}`);
    await result.click();
    await expect(page).toHaveURL(`/items/detail/?id=${ITEMS[0]!.item_id}`);
    await expect(page.locator(".item-detail-name")).toHaveText("Glory of the Defender");
  });

  test("Wowhead's tooltip styles survive moving to another page", async ({ page, site }) => {
    site.signIn(null);
    // Stands in for Wowhead's script, which runs once per visit and adds its stylesheet to <head>.
    const css = "https://wow.zamimg.com/css/universal.css?19";
    await page.route("https://wow.zamimg.com/js/tooltips.js", (route) =>
      route.fulfill({
        contentType: "text/javascript",
        body: `document.head.insertAdjacentHTML("beforeend", '<link rel="stylesheet" href="${css}">');`,
      }),
    );
    const stylesheet = page.locator(`head link[rel=stylesheet][href="${css}"]`);
    await page.goto("/items/");
    await page.locator("#item-query").fill("Glory of the Defender");
    await page.locator("#item-search-form button[type=submit]").click();
    await expect(stylesheet).toHaveCount(1);

    await page.locator("#item-results .item-row a.item-link").click();
    await expect(page.locator(".item-detail-name")).toHaveText("Glory of the Defender");
    await expect(stylesheet).toHaveCount(1);
  });

  test("too short a query asks for more letters instead of searching", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/items/");
    await page.locator("#item-query").fill("gl");
    await page.locator("#item-search-form button[type=submit]").click();
    await expect(page.locator("#item-status")).toContainText("at least 3 letters");
    await expect(page.locator("#item-results")).toBeEmpty();
  });

  test("an item page shows who in the guild has looted it", async ({ page, site }) => {
    site.signIn(null);
    await page.goto(`/items/detail/?id=${ITEMS[0]!.item_id}`);
    await expect(page.locator(".item-detail-name")).toHaveText("Glory of the Defender");
    await expect(page.locator("#item-loot-list")).toContainText("Quest Guide");
    await expect(page.locator(".item-loot-price")).toContainText("125 GP main spec");
  });

  test("a raid drop has a source even before Battle.net lists it", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/items/detail/?id=278202");
    await expect(page.locator(".item-detail-name")).toHaveText("Dreampiercer");
    await expect(page.locator(".item-detail-meta")).toContainText("Two-Hand, Polearm · Hyjal Summit · Bandalar");
    await expect(page.locator("#item-detail-content")).toBeHidden();
  });

  test("an unknown item says so plainly", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/items/detail/?id=999999999");
    await expect(page.locator("#item-detail-status")).toContainText("Battle.net has no details");
    await expect(page.locator("#item-detail-content")).toBeHidden();
  });

  test("an officer sees who wants the item, highest priority first", async ({ page, site }) => {
    site.signIn(OFFICER);
    await page.goto(`/items/detail/?id=${ITEMS[0]!.item_id}`);
    const rows = page.locator("#item-wishers-list .item-wisher-row");
    await expect(rows).toHaveCount(2);
    if (await page.getByRole("tab", { name: "Guild" }).isVisible()) {
      await page.getByRole("tab", { name: "Guild" }).click();
    }
    await expect(rows.first()).toBeVisible();
    await expect(rows.first()).toContainText("Wanderer");
    await expect(rows.first()).toContainText("120.0 EP");
    await expect(rows.first()).toContainText("0.800 PR");
    await expect(rows.nth(1)).toContainText("Freshface");
    await expect(rows.nth(1)).toContainText("Trial");
  });

  test("a signed-out visitor sees the sign-in line and no wishers request is made", async ({ page, site }) => {
    site.signIn(null);
    const requests: string[] = [];
    page.on("request", (request) => {
      if (request.url().includes("/wishers")) {
        requests.push(request.url());
      }
    });
    await page.goto(`/items/detail/?id=${ITEMS[0]!.item_id}`);
    await expect(page.locator(".item-detail-name")).toHaveText("Glory of the Defender");
    await expect(page.locator("#wishlist-signed-out")).toContainText("Sign in with Discord");
    await expect(page.locator("#wishlist-member")).toBeHidden();
    await expect(page.locator("#wishers-section")).toBeHidden();
    expect(requests).toHaveLength(0);
  });

  test("shows the lowest auction price, per-house table and trend, and a member can set and remove a price alert", async ({
    page,
    site,
  }) => {
    site.signIn(MEMBER);
    await page.goto(`/items/detail/?id=${ITEMS[0]!.item_id}`);
    await expect(page.locator("#auction-summary")).toContainText("1g 50s");
    await expect(page.locator("#auction-summary")).toContainText("12 listed");
    const rows = page.locator("#auction-house-rows tr");
    await expect(rows).toHaveCount(2);
    await expect(rows.first()).toContainText("Alliance Auction House");
    await expect(rows.first()).toContainText("1g 50s");

    // AUCTION_WATCHES already has a watch on this item, so the form starts pre-filled with it.
    if (await page.getByRole("tab", { name: "Market" }).isVisible()) {
      await page.getByRole("tab", { name: "Market" }).click();
      await expect(page.locator("#auction-house-table")).toBeVisible();
      await expect(page.locator("#item-tooltip-card")).toBeHidden();
    }
    await expect(page.locator("#auction-watch-price")).toHaveValue("2g 0s 0c");
    await expect(page.locator("#auction-watch-remove-btn")).toBeVisible();

    await page.locator("#auction-watch-price").fill("1g");
    await page.locator("#auction-watch-save-btn").click();
    await expect(page.locator("#auction-watch-status")).toContainText("tell you when it drops");

    await page.locator("#auction-watch-remove-btn").click();
    await expect(page.locator("#auction-watch-status")).toContainText("Alert removed.");
    await expect(page.locator("#auction-watch-remove-btn")).toBeHidden();
  });

  test("an unlisted item still links to its price history", async ({ page, site }) => {
    site.signIn({ ...MEMBER, terminal_name: "Exchange" });
    await page.goto(`/items/detail/?id=${ITEMS[1]!.item_id}`);
    await expect(page.locator("#auction-empty")).toContainText("Not listed right now.");
    await expect(page.locator("#item-chart")).toBeVisible();
    await expect(page.locator("#item-chart")).toHaveAttribute("href", `/terminal/?item=${ITEMS[1]!.item_id}`);
    await expect(page.locator("#auction-listed")).toBeHidden();
  });
});

test.describe("quests", () => {
  test("filtering zones then picking one shows its quests, which link to their detail page", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/quests/");
    await page.locator("#quest-area-filter").fill(QUEST_AREAS[0]!.name);
    const row = page.locator("#quest-area-list .quest-area-row", { hasText: QUEST_AREAS[0]!.name });
    await expect(row).toHaveCount(1);
    await row.click();
    const questRow = page.locator("#quest-list a.ref-link", { hasText: QUESTS[0]!.title });
    await expect(questRow).toBeVisible();
    await questRow.click();
    await expect(page).toHaveURL(`/quests/detail/?id=${QUESTS[0]!.id}`);
    await expect(page.locator(".quest-detail-name")).toHaveText(QUESTS[0]!.title);
  });

  test("search replaces the zone list and returning from a quest restores the same results", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/quests/");
    await expect(page.locator("#quest-list")).toContainText("The Missing Diplomat");
    await page.getByLabel("Quest name").fill("Brackenwall");
    await page.getByLabel("Quest name").press("Enter");
    const rows = page.locator("#quest-list li");
    await expect(rows).toHaveCount(1);
    await expect(rows).toContainText("Dustwallow Marsh");
    await rows.getByRole("link").click();
    await expect(page.locator(".quest-requirements-list")).toContainText("The Missing Diplomat");
    await page.goBack();
    await expect(rows).toHaveCount(1);
    await expect(rows).toContainText("Brackenwall Village");
    await page.getByRole("button", { name: "Dun Morogh" }).click();
    await expect(rows).toContainText("Rage Scar Hold");
  });

  test("a quest page shows its rewards", async ({ page, site }) => {
    site.signIn(null);
    await page.goto(`/quests/detail/?id=${QUESTS[0]!.id}`);
    await expect(page.locator(".quest-detail-name")).toHaveText(QUESTS[0]!.title);
    await expect(page.locator(".quest-rewards-list")).toContainText("Refreshing Spring Water");
    await expect(page.locator(".quest-rewards-list")).toContainText("Argent Dawn");
  });

  test("an unknown quest says so plainly", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/quests/detail/?id=999999999");
    await expect(page.locator("#quest-detail-status")).toContainText("no such quest");
    await expect(page.locator("#quest-detail-content")).toBeHidden();
  });
});

test.describe("achievements", () => {
  test("picking a category lists its achievements with points, linking to their detail page", async ({
    page,
    site,
  }) => {
    site.signIn(null);
    await page.goto("/achievements/");
    await expect(page.locator("#achievement-list")).toContainText(ACHIEVEMENT_CATEGORY_DETAIL.achievements[0]!.name);
    await page.getByLabel("Find an achievement").fill("missing");
    await expect(page.locator("#achievement-list")).toContainText("No achievements match");
    await page.getByLabel("Find a category").fill(ACHIEVEMENT_CATEGORIES[0]!.name);
    const childRow = page.locator("#achievement-category-list .achievement-category-row", {
      hasText: ACHIEVEMENT_CATEGORIES[0]!.children[0]!.name,
    });
    await childRow.click();
    const achievementRow = page.locator("#achievement-list .achievement-row", {
      hasText: ACHIEVEMENT_CATEGORY_DETAIL.achievements[0]!.name,
    });
    await expect(achievementRow).toContainText(`${ACHIEVEMENT_CATEGORY_DETAIL.achievements[0]!.points} pts`);
    await achievementRow.locator("a.ref-link").click();
    await expect(page).toHaveURL(`/achievements/detail/?id=${ACHIEVEMENTS[0]!.id}`);
  });

  test("an achievement page shows its criteria", async ({ page, site }) => {
    site.signIn(null);
    await page.goto(`/achievements/detail/?id=${ACHIEVEMENTS[0]!.id}`);
    await expect(page.locator(".achievement-detail-name")).toHaveText(ACHIEVEMENTS[0]!.name);
    await expect(page.locator(".achievement-criteria-list").last()).toContainText(
      ACHIEVEMENTS[0]!.criteria.children[0]!.description!,
    );
  });

  test("an unknown achievement says so plainly", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/achievements/detail/?id=999999999");
    await expect(page.locator("#achievement-detail-status")).toContainText("no such achievement");
    await expect(page.locator("#achievement-detail-content")).toBeHidden();
  });
});

test.describe("recipes", () => {
  test("picking a profession lists its categories/recipes, and the name filter narrows them", async ({
    page,
    site,
  }) => {
    site.signIn(null);
    await page.goto("/recipes/");
    await page.locator(`[data-profession-id="${PROFESSIONS[0]!.id}"]`).click();
    await expect(page.locator("#recipes-profession-name")).toHaveText(PROFESSIONS[0]!.name);
    await expect(page.locator(".recipe-row")).toHaveCount(3);
    await expect(page.locator(".recipe-row", { hasText: "Copper Chain Pants" })).toBeVisible();

    await page.locator("#recipe-filter").fill("copper");
    await expect(page.locator(".recipe-row:visible")).toHaveCount(1);
    await expect(page.locator(".recipe-row:visible")).toContainText("Copper Chain Pants");
  });
});

test.describe("recipe page", () => {
  test("shows the recipe's reagents and the guild crafters who know it", async ({ page, site }) => {
    site.signIn(null);
    await page.goto(`/recipes/detail/?id=${RECIPES[0]!.recipe_id}`);
    await expect(page.locator("#recipe-name")).toHaveText(RECIPES[0]!.name);
    await expect(page.locator("#recipe-reagent-list")).toContainText("Copper Bar");
    await expect(page.locator("#recipe-reagent-list")).toContainText("Tin Bar");
    await expect(page.locator("#recipe-crafter-list")).toContainText("Quest Guide");
  });

  test("an unknown recipe says so plainly", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/recipes/detail/?id=999999999");
    await expect(page.locator("#recipe-detail-status")).toContainText("no such recipe");
    await expect(page.locator("#recipe-detail-content")).toBeHidden();
  });

  test("shows crafting cost and a profit line when every reagent and the crafted item are priced", async ({
    page,
    site,
  }) => {
    site.signIn({ ...MEMBER, terminal_name: "Exchange" });
    await page.goto(`/recipes/detail/?id=${RECIPES[0]!.recipe_id}`);
    await expect(page.locator("#recipe-meta .terminal-chart")).toHaveAttribute("href", "/terminal/?item=2852");
    await expect(page.getByRole("link", { name: "Chart for Copper Bar" })).toHaveAttribute(
      "href",
      "/terminal/?item=2840",
    );
    const body = page.locator("#crafting-cost-body");
    await expect(body).toContainText("Reagent cost: 0g 9s");
    await expect(body).toContainText("Crafted value (\u00d71): 0g 20s");
    await expect(body).toContainText("Profit: 0g 11s");
  });

  test("says which reagents have no AH price instead of guessing a cost", async ({ page, site }) => {
    site.signIn(null);
    await page.goto(`/recipes/detail/?id=${RECIPES[1]!.recipe_id}`);
    const body = page.locator("#crafting-cost-body");
    await expect(body).toContainText("No AH price for: Heavy Stone");
    await expect(body).not.toContainText("Profit");
  });
});

test.describe("officers sync", () => {
  test("members are turned away at the gate", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.goto("/officers/sync/");
    await expect(page.locator("#sync-gate")).toBeVisible();
    await expect(page.locator("#sync-body")).toBeHidden();
  });

  test("officers can import a raid night and link a character", async ({ page, site }) => {
    site.signIn(OFFICER);
    await page.goto("/officers/sync/");
    await expect(page.locator("#sync-body")).toBeVisible();

    await page.locator("#import-payload").fill("SQX1:bW9jaw==");
    await page.locator("#import-submit").click();
    await expect(page.locator("#import-result")).toContainText("Sessions: 1 new");

    const strayRow = page.locator("[data-character-id='char-2']");
    await expect(strayRow.locator(".item-title")).toHaveText("Strayalt Oakheart");
    await strayRow.locator("select[data-char-member]").selectOption("7");
    await expect(page.locator("#sync-status")).toContainText("Character updated.");
  });

  test("an officer votes on a recruit and the vote shows up", async ({ page, site }) => {
    site.signIn(OFFICER);
    await page.goto("/officers/sync/");
    const recruit = EPGP_RECRUITS[0]!;
    const row = page.locator(`[data-recruit-id="${recruit.id}"]`);
    await expect(row).toContainText(recruit.character);
    await row.locator('[data-recruit-vote="no"]').click();
    await expect(row).toContainText("Quest Guide: no");
    await expect(page.locator("#sync-status")).toHaveText("Vote recorded.");
  });

  test("an officer sets a recruit's Battle.net character and sees their guild", async ({ page, site }) => {
    site.signIn(OFFICER);
    await page.goto("/officers/sync/");

    const linked = EPGP_RECRUITS[0]!;
    const linkedRow = page.locator(`[data-recruit-id="${linked.id}"]`);
    await expect(linkedRow).toContainText(`In guild ${linked.battlenet!.guild_name}`);

    const unlinked = EPGP_RECRUITS[1]!;
    const row = page.locator(`[data-recruit-id="${unlinked.id}"]`);
    await expect(row).toContainText("No Battle.net character linked yet.");
    const target = CHARACTERS[0]!;
    await row.locator("[data-battlenet-input]").fill(`${target.name} ${target.surname}`);
    await row.locator('button[type="submit"]').click();
    await expect(row).toContainText(`${target.name} ${target.surname}`);
    await expect(row).toContainText(target.guild_name ?? "");
  });

  test("checking an unknown Battle.net character shows the API's detail", async ({ page, site }) => {
    site.signIn(OFFICER);
    await page.goto("/officers/sync/");
    const recruit = EPGP_RECRUITS[1]!;
    const row = page.locator(`[data-recruit-id="${recruit.id}"]`);
    await row.locator("[data-battlenet-input]").fill("Nobody Nowhere");
    await row.locator('button[type="submit"]').click();
    await expect(row.locator("[data-battlenet-status]")).toContainText("Battle.net has no character nobody-nowhere.");
  });

  test("an officer composes an announcement and it appears in the recent list", async ({ page, site }) => {
    site.signIn(OFFICER);
    await page.goto("/officers/sync/");
    await expect(page.locator("#announcements-list")).toContainText(GUILD_ANNOUNCEMENTS[0]!.text);

    await page.locator("#announcement-text").fill("Raid moved to 8pm tonight");
    await page.locator("#announcement-discord").check();
    await page.locator("#announcement-submit").click();
    await expect(page.locator("#announcement-status")).toHaveText("Posted.");
    await expect(page.locator("#announcements-list")).toContainText("Raid moved to 8pm tonight");
  });
});

test.describe("companion authorize", () => {
  test("signed out, it offers Discord sign-in", async ({ page, site }) => {
    site.signIn(null);
    await page.goto(`/companion/authorize/?code=${DEVICE_AUTH_USER_CODE}`);
    await expect(page.locator("#authorize-gate")).toBeVisible();
    await expect(page.locator("#authorize-body")).toBeHidden();
    await expect(page.locator("#authorize-gate-message a")).toHaveAttribute("href", /\/auth\/discord\/login\?next=/);
  });

  test("a member (not just an officer) can authorize the companion", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.goto(`/companion/authorize/?code=${DEVICE_AUTH_USER_CODE}`);
    await expect(page.locator("#authorize-gate")).toBeHidden();
    await expect(page.locator("#authorize-confirm")).toBeVisible();
    await expect(page.locator("#authorize-code-display")).toHaveText(DEVICE_AUTH_USER_CODE);
    await expect(page.locator("#authorize-capabilities")).not.toContainText("upload raid nights");

    await page.locator("#authorize-approve-btn").click();
    await expect(page.locator("#authorize-result-title")).toHaveText("All set");
  });

  test("an officer sees sync mentioned in what Companion can do", async ({ page, site }) => {
    site.signIn(OFFICER);
    await page.goto(`/companion/authorize/?code=${DEVICE_AUTH_USER_CODE}`);
    await expect(page.locator("#authorize-capabilities")).toContainText("upload raid nights");
  });

  test("the old officers/sync/authorize/ URL still works", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.goto(`/officers/sync/authorize/?code=${DEVICE_AUTH_USER_CODE}`);
    await expect(page).toHaveURL(new RegExp(`/companion/authorize/\\?code=${DEVICE_AUTH_USER_CODE}`));
    await expect(page.locator("#authorize-confirm")).toBeVisible();
  });
});

test.describe("guild hall", () => {
  test("signed out, the guild hall stays behind a gate", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/guild/");
    await expect(page.locator("#guild-gate")).toBeVisible();
    await expect(page.locator("#guild-gate-message a")).toHaveAttribute("href", /\/auth\/discord\/login\?next=/);
    await expect(page.locator("#guild-body")).toBeHidden();
  });

  test("members see the roster, and can switch to the other tabs", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.goto("/guild/");
    await expect(page.locator("#guild-body")).toBeVisible();
    await expect(page.locator("#tab-roster")).toHaveAttribute("aria-selected", "true");
    await expect(page.locator("#roster-list")).toContainText(GUILD_ROSTER.members[0]!.name);
    await expect(page.locator("#roster-list")).toContainText(GUILD_ROSTER.unlinked[0]!.name);

    await page.locator("#tab-crafters").click();
    await expect(page).toHaveURL("/guild/#crafters");
    await expect(page.locator("#panel-crafters")).toBeVisible();

    await page.locator("#tab-bank").click();
    await expect(page).toHaveURL("/guild/#bank");
    await expect(page.locator("#bank-totals")).toContainText("4");

    await page.locator("#tab-news").click();
    await expect(page).toHaveURL("/guild/#news");
    await expect(page.locator("#news-list")).toContainText("Rage Winterchill");
  });

  test("a direct link to a tab opens it", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.goto("/guild/#crafters");
    await expect(page.locator("#tab-crafters")).toHaveAttribute("aria-selected", "true");
    await expect(page.locator("#panel-crafters")).toBeVisible();
  });

  test("searching for a recipe lists its crafters and copies a whisper line", async ({ page, site }) => {
    // Browser clipboard permissions differ across engines; stub the API in-page instead of granting permission.
    await page.addInitScript(() => {
      const win = window as typeof window & { copiedWhispers: string[] };
      win.copiedWhispers = [];
      Object.defineProperty(navigator, "clipboard", {
        value: {
          writeText: (text: string) => {
            win.copiedWhispers.push(text);
            return Promise.resolve();
          },
        },
      });
    });
    site.signIn(MEMBER);
    await page.goto("/guild/#crafters");
    await page.locator("#crafter-query").fill("Flask of the Titans");
    await expect(page.locator("#crafter-results")).toContainText("Flask of the Titans");
    await expect(page.locator("#crafter-results")).toContainText("Wanderer");
    await page.locator("[data-copy-whisper]").first().click();
    await expect(page.locator("[data-copy-whisper]").first()).toHaveText("Copied");
    const copied = await page.evaluate(() => {
      const win = window as typeof window & { copiedWhispers: string[] };
      return win.copiedWhispers;
    });
    expect(copied[0]?.startsWith("/w ")).toBe(true);
  });

  test("a crafter row with a matched recipe links to its recipe page", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.goto("/guild/#crafters");
    await page.locator("#crafter-query").fill("Copper Chain Pants");
    const row = page.locator(".guild-crafter-recipe", { hasText: "Copper Chain Pants" });
    await expect(row.getByRole("link", { name: "Recipe" })).toHaveAttribute(
      "href",
      `/recipes/detail/?id=${RECIPES[0]!.recipe_id}`,
    );
  });

  test("professions are grouped into one board per profession, ranked by skill", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.goto("/guild/#professions");
    await expect(page.locator("#tab-professions")).toHaveAttribute("aria-selected", "true");
    await expect(page.locator("#professions-count")).toContainText("11 professions");
    await expect(page.locator("#professions-count")).toContainText("9 characters");
    await expect(page.getByRole("heading", { level: 3, name: "Primary professions" })).toBeVisible();
    await expect(page.getByRole("heading", { level: 3, name: "Secondary professions" })).toBeVisible();

    const mining = page.locator(".guild-profession-board", { has: page.getByRole("heading", { name: "Mining" }) });
    await expect(mining.locator(".guild-profession-meta")).toContainText("7 guildmates");
    await expect(mining.locator(".guild-profession-meta")).toContainText("highest 300/300");
    await expect(mining.locator(".guild-profession-more summary")).toHaveText("Show all 7");
    // Collapsed by default: only the first 6 (of 7) Mining rows render outside the <details>.
    await expect(mining.locator("> .guild-profession-members > li")).toHaveCount(6);
  });

  test("picking a profession from the filter shows only that board, fully expanded", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.goto("/guild/#professions");
    await page.locator("#professions-filter").selectOption("Mining");
    await expect(page.locator(".guild-profession-board")).toHaveCount(1);
    const mining = page.locator(".guild-profession-board");
    await expect(mining.getByRole("heading", { name: "Mining" })).toBeVisible();
    await expect(mining.locator(".guild-profession-more")).toHaveCount(0);
    await expect(mining.locator(".guild-profession-members > li")).toHaveCount(7);
    await expect(page.locator(".guild-profession-board", { hasText: "Blacksmithing" })).toHaveCount(0);
  });

  test("the name filter narrows boards to a character's own professions", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.goto("/guild/#professions");
    await page.locator("#professions-name-filter").fill("Rootmaster");
    await expect(page.locator(".guild-profession-board", { hasText: "Mining" })).toBeVisible();
    await expect(page.locator(".guild-profession-board", { hasText: "Herbalism" })).toBeVisible();
    await expect(page.locator(".guild-profession-board", { hasText: "Fishing" })).toBeVisible();
    await expect(page.locator(".guild-profession-board", { hasText: "Blacksmithing" })).toHaveCount(0);
    await expect(page.locator(".guild-profession-board", { hasText: "Tailoring" })).toHaveCount(0);

    await page.locator("#professions-name-filter").fill("Zzzznomatch");
    await expect(page.locator("#professions-list")).toContainText("No one matches that filter.");
  });

  test("a character row with a linked member links to their Hall of Heroes profile", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.goto("/guild/#professions");
    await page.locator("#professions-filter").selectOption("Alchemy");
    await expect(page.getByRole("link", { name: /Wanderer/ }).first()).toHaveAttribute("href", "/heroes/member/?id=7");
    // Strayalt-Whitemane has no member_id in the fixture: plain text, no link.
    await page.locator("#professions-filter").selectOption("Tailoring");
    await expect(page.locator(".guild-profession-member-name")).toHaveText(/Strayalt-Whitemane/);
    await expect(page.locator(".guild-profession-member-link")).toHaveCount(0);
  });

  test("an empty directory explains how the addon shares professions", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.route("**/api/guild/directory", (route) => route.fulfill({ json: { characters: [] } }));
    await page.goto("/guild/#professions");
    await expect(page.locator("#professions-list")).toContainText("No one has shared professions yet.");
    await expect(page.locator("#professions-list a", { hasText: "SideQuest addon" })).toHaveAttribute(
      "href",
      "https://docs.sidequest-guild.com/members/addon.html",
    );
  });

  test("market rows show the auction house price next to the member's own price", async ({ page, site }) => {
    site.signIn({ ...MEMBER, terminal_name: "Exchange" });
    await page.goto("/guild/#market");
    const sellRow = page.locator(".guild-market-row", { hasText: GUILD_MARKET.sell[0]!.item_name! });
    await expect(sellRow.locator(".guild-market-ah")).toContainText("AH 5g");
    await expect(sellRow.locator(".terminal-chart")).toHaveAttribute("href", "/terminal/?item=13510");
    const buyRow = page.locator(".guild-market-row", { hasText: GUILD_MARKET.buy[0]!.item_name! });
    await expect(buyRow.locator(".guild-market-ah")).toContainText("AH 0g 20s");
  });
});

test.describe("hall of heroes", () => {
  test("signed out, the leaderboard stays behind a gate", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/heroes/");
    await expect(page.locator("#heroes-gate")).toBeVisible();
    await expect(page.locator("#heroes-gate-message a")).toHaveAttribute("href", /\/auth\/discord\/login\?next=/);
    await expect(page.locator("#heroes-body")).toBeHidden();
  });

  test("the hero boards show the roster's top characters, and an empty board where no one qualifies", async ({
    page,
    site,
  }) => {
    site.signIn(null);
    await page.goto("/heroes/");
    const boards = page.locator("#hero-boards-grid .hero-board");
    await expect(boards).toHaveCount(7);
    const itemLevelBoard = page.locator("#hero-boards-grid .hero-board", { hasText: "Item level" });
    const topRow = itemLevelBoard.locator(".groups-board-row").first();
    await expect(topRow).toContainText(`${CHARACTERS[0]!.name} ${CHARACTERS[0]!.surname}`);
    await expect(topRow.locator("a")).toHaveAttribute("href", `/characters/detail/?slug=${CHARACTERS[0]!.slug}`);
    const killsBoard = page.locator("#hero-boards-grid .hero-board", { hasText: "Honorable kills" });
    await expect(killsBoard.locator(".hero-board-empty")).toContainText("No one yet");
    const mountsBoard = page.locator("#hero-boards-grid .hero-board", { hasText: "Mounts" });
    await expect(mountsBoard.locator(".hero-board-empty")).toContainText("No one yet");
  });
  test("members see the leaderboard ranked by Renown, and can switch season and sort", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.goto("/heroes/");
    await expect(page.locator("#heroes-body")).toBeVisible();
    const rows = page.locator(".hero-row");
    await expect(rows).toHaveCount(HEROES.length);
    await expect(rows.first()).toContainText(GM.display_name);

    await page.locator('#season-tabs button[data-season="all"]').click();
    await expect(page.locator('#season-tabs button[data-season="all"]')).toHaveAttribute("aria-selected", "true");

    await page.locator('#sort-tabs button[data-sort="raids_attended"]').click();
    await expect(page.locator('#sort-tabs button[data-sort="raids_attended"]')).toHaveAttribute("aria-pressed", "true");
    await expect(rows.first()).toContainText(GM.display_name);
  });

  test("before anyone earns Renown, the roster is listed unranked", async ({ page, site }) => {
    site.signIn(MEMBER);
    const fresh = HEROES.map((row) => ({ ...row, rank: null, ep: 0, raids_attended: 0, events_attended: 0 }));
    await page.route("**/api/heroes?*", (route) =>
      route.fulfill({ json: { season_id: "all", season_name: "All Time", rows: fresh } }),
    );
    await page.goto("/heroes/");
    const rows = page.locator(".hero-row");
    await expect(rows).toHaveCount(HEROES.length);
    await expect(page.locator(".hero-empty")).toContainText("No one has earned Renown");
    await expect(rows.locator(".hero-rank-none")).toHaveCount(HEROES.length);

    await page.locator('#sort-tabs button[data-sort="chat_level"]').click();
    await expect(page.locator(".hero-empty")).toHaveCount(0);
    await expect(rows.first().locator(".hero-rank")).toHaveText("1");
  });

  test("a hero's profile shows badges and recent events", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.goto(`/heroes/member/?id=${GM.id}`);
    await expect(page.getByRole("heading", { level: 1, name: GM.display_name })).toBeVisible();
    await expect(page.locator("#hero-badge-case")).toContainText("First Steps");
    await expect(page.locator("#hero-recent-events")).toContainText(LONG_TITLE);
  });

  test("a hero's profile shows level, messages and voice hours from the Adventurer's Log", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.goto(`/heroes/member/?id=${GM.id}`);
    await page.locator("#hero-log summary").click();
    await expect(page.locator("[data-log-level]")).toBeVisible();
    await expect(page.locator("[data-log-level]")).toContainText("Lv.");
    await expect(page.locator("[data-log-tiles]")).toContainText("Messages");
    await expect(page.locator("[data-log-tiles]")).toContainText("Voice hours");
  });

  test("an unknown member says so", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.goto("/heroes/member/?id=999999");
    await expect(page.locator("#hero-status")).not.toBeEmpty();
    await expect(page.locator("#hero-content")).toBeHidden();
  });
});

test.describe("pvp", () => {
  test("signed out, pvp stays behind a gate", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/pvp/");
    await expect(page.locator("#pvp-gate")).toBeVisible();
    await expect(page.locator("#pvp-gate-message a")).toHaveAttribute("href", /\/auth\/discord\/login\?next=/);
    await expect(page.locator("#pvp-body")).toBeHidden();
  });

  test("members see the PvP boards and match history, and can open a match's full scoreboard", async ({
    page,
    site,
  }) => {
    site.signIn(MEMBER);
    await page.goto("/pvp/");
    await expect(page.locator("#pvp-body")).toBeVisible();

    await expect(page.locator("#pvp-record")).toContainText("1W / 1L · 50% win rate");
    const narrow = page.viewportSize()!.width <= 760;
    if (narrow) await page.getByRole("tab", { name: "Rankings" }).click();
    const metric = page.getByLabel("Rank by");
    const first = page.locator("#pvp-leaders li").first();
    await expect(first.getByRole("link")).toHaveAttribute("href", `/characters/detail/?slug=${CHARACTERS[0]!.slug}`);
    await metric.selectOption("honorable_kills");
    await expect(first).toContainText(String(PVP_BOARDS.honorable_kills[0]!.value));
    await metric.selectOption("healing_done");
    await expect(page.locator("#pvp-board-status")).toContainText("No healing done");
    await expect(first).toHaveCount(0);
    await metric.selectOption("damage_done");
    await expect(first).toContainText("62,000");
    if (narrow) await page.getByRole("tab", { name: "History" }).click();

    const rows = page.locator("#pvp-matches > li");
    await expect(rows).toHaveCount(PVP_MATCHES.length);
    await expect(rows.first()).toContainText(PVP_MATCHES[0]!.map);
    await expect(rows.first()).toContainText("Won");
    await expect(rows.last()).toContainText("Lost");
    await expect(rows.last()).toContainText(`Recorded by ${PVP_MATCHES[1]!.recorded_by}`);

    await rows.first().locator("a").click();
    await expect(page).toHaveURL(`/pvp/match/?id=${PVP_MATCHES[0]!.id}`);
    await expect(page.locator("#pvp-match-map")).toHaveText(PVP_MATCHES[0]!.map);
    await expect(page.locator("#pvp-alliance")).toContainText("Winner");
    await expect(page.locator("#pvp-totals tr").filter({ hasText: "Damage" }).locator("td")).toHaveText([
      "62,000",
      "38,000",
    ]);
    await expect(page.locator("#pvp-match-standouts li").filter({ hasText: "Damage" })).toContainText(
      CHARACTERS[0]!.name,
    );
    await expect(page.locator("#pvp-match-guild a")).toHaveAttribute(
      "href",
      `/characters/detail/?slug=${CHARACTERS[0]!.slug}`,
    );
    if (narrow) await page.getByRole("tab", { name: "Scoreboard" }).click();
    const scoreRows = page.locator("#pvp-scoreboard-body tr");
    await expect(scoreRows).toHaveCount(PVP_MATCHES[0]!.players.length);
    await expect(scoreRows.filter({ hasText: CHARACTERS[0]!.name })).toHaveClass(/is-guild/);
    if (narrow) await page.locator("#pvp-sort").selectOption("deaths:desc");
    else await page.getByRole("button", { name: "Deaths" }).press("Enter");
    await expect(scoreRows.first()).toContainText("Grimtusk");
    await page.locator("#pvp-scoreboard-filter").selectOption("guild");
    await expect(scoreRows).toHaveCount(1);
    await expect(scoreRows.first()).toContainText(CHARACTERS[0]!.name);
    await page.locator("#pvp-scoreboard-search").fill("grim");
    await expect(page.locator("#pvp-scoreboard-empty")).toBeVisible();
    await page.locator("#pvp-scoreboard-filter").selectOption("horde");
    await expect(scoreRows).toHaveCount(1);
    await expect(scoreRows.first()).toContainText("Grimtusk");
  });

  test("missing scoreboard rows never suggest a winning player or zero team totals", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.goto(`/pvp/match/?id=${PVP_MATCHES[1]!.id}`);
    await expect(page.locator("#pvp-scoreboard-empty")).toContainText("No scoreboard");
    await expect(page.locator("#pvp-match-overview")).toBeHidden();
    await expect(page.locator("#pvp-match-meta")).toContainText(PVP_MATCHES[1]!.recorded_by);
  });

  test("recorded matches without guild scores do not look like empty history", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.route("**/api/pvp/boards", (route) =>
      route.fulfill({
        json: {
          matches: 4,
          guild_wins: 2,
          guild_losses: 1,
          wins: [],
          honorable_kills: [],
          killing_blows: [],
          honor_gained: [],
          damage_done: [],
          healing_done: [],
        },
      }),
    );
    await page.goto("/pvp/");
    await expect(page.locator("#pvp-record")).toContainText("4 matches · 2W / 1L · 67% win rate (decided matches)");
    if (page.viewportSize()!.width <= 760) await page.getByRole("tab", { name: "Rankings" }).click();
    await expect(page.locator("#pvp-board-status")).toContainText("No guild scores could be matched");
    await expect(page.getByText("No battlegrounds recorded yet.")).toHaveCount(0);
  });

  test("history remembers the current page and keeps draws distinct from missing results", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.route("**/api/pvp/matches?*", (route) => {
      const current = Number(new URL(route.request().url()).searchParams.get("page"));
      return route.fulfill({
        json: {
          page: current,
          page_count: 2,
          matches:
            current === 1
              ? [PVP_MATCHES[0]]
              : [
                  { ...PVP_MATCHES[0], won: null, winner: "draw" },
                  { ...PVP_MATCHES[1], won: null, winner: null },
                ],
        },
      });
    });
    await page.goto("/pvp/");
    await page.locator("#pvp-next").click();
    await expect(page.locator("#pvp-matches .pvp-result")).toHaveText(["Draw", "Unknown"]);
    await page.reload();
    await expect(page.locator("#pvp-matches .pvp-result")).toHaveText(["Draw", "Unknown"]);
    await expect(page.locator("#pvp-next")).toBeDisabled();
    await page.locator("#pvp-prev").click();
    await expect(page.locator("#pvp-matches .pvp-result")).toHaveText(["Won"]);
  });

  test("an unknown battleground says so", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.goto("/pvp/match/?id=00000000-0000-4000-8000-000000000000");
    await expect(page.locator("#pvp-match-status")).toContainText("no such battleground");
    await expect(page.locator("#pvp-match-content")).toBeHidden();
  });
});

test.describe("characters", () => {
  test("the roster lists every current member, linking to their detail page", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/characters/");
    const rows = page.locator("#char-roster-list li");
    const roster = CHARACTERS.filter((c) => c.in_roster);
    await expect(rows).toHaveCount(roster.length);
    await expect(rows.first()).toContainText(`${roster[0]!.name} ${roster[0]!.surname}`);
    await expect(rows.first().locator("a")).toHaveAttribute("href", `/characters/detail/?slug=${roster[0]!.slug}`);
  });

  test("the Milestones section lists recent level 40/60 characters", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/characters/");
    const rows = page.locator("#char-milestones-list li");
    await expect(rows).toHaveCount(CHARACTER_MILESTONES.length);
    const first = CHARACTER_MILESTONES[0]!;
    await expect(rows.first()).toContainText(`${first.name} ${first.surname} reached level ${first.level}`);
    await expect(rows.first().locator("a")).toHaveAttribute("href", `/characters/detail/?slug=${first.slug}`);
  });

  test("an exact two-word search offers a direct Battle.net lookup, which navigates to the character's page", async ({
    page,
    site,
  }) => {
    site.signIn(null);
    const target = CHARACTER_PAGES[2]!;
    await page.goto("/characters/");
    await page.locator("#char-query").fill(`${target.name} ${target.surname}`);
    await page.locator("#characters-search-form button[type=submit]").click();
    const exactLink = page.locator("#char-exact-link");
    await expect(exactLink).toBeVisible();
    await expect(exactLink).toHaveAttribute("href", `/characters/detail/?slug=${target.slug}`);
    await exactLink.click();
    await expect(page).toHaveURL(`/characters/detail/?slug=${target.slug}`);
    await expect(page.locator(".char-detail-name")).toContainText(`${target.name} ${target.surname}`);
  });

  test("one sheet keeps paired slots and enchants together while tabs switch in place", async ({ page, site }) => {
    site.signIn(null);
    const character = structuredClone(CHARACTER_PAGES[0]!);
    const gear = character.sheet!.gear;
    const ring = { ...gear[0]!, name: "Don Mauricio's Band of Domination", item_id: 22433, item_level: null };
    gear.push(
      { ...ring, slot: "FINGER_2", slot_name: "Ring 2" },
      { ...ring, slot: "FINGER_1", slot_name: "Ring 1", name: "Songstone of Ironforge", item_id: 12543 },
      { ...ring, slot: "MAIN_HAND", slot_name: "Main Hand", name: "Blade of the New Moon", item_id: 18372 },
    );
    await page.route(`**/api/characters/${character.slug}`, (route) => route.fulfill({ json: character }));
    await page.goto(`/characters/detail/?slug=${character.slug}`);
    await expect(page.locator("#char-armor a", { hasText: "Breastplate" })).toContainText("+8 Stamina");
    await expect(page.locator("#char-accessories a").first()).toHaveAttribute("href", "/items/detail/?id=12543");
    await expect(page.locator("#char-accessories a").last()).toContainText("Don Mauricio");
    await expect(page.locator("#char-weapons a")).toHaveAttribute("href", "/items/detail/?id=18372");
    const stats = page.locator("#char-stats-list");
    if (page.viewportSize()!.width <= 900) {
      await expect(stats).toBeHidden();
      await page.getByText("Character stats", { exact: true }).click();
    }
    await expect(stats).toContainText("4820");
    await page.getByRole("tab", { name: "Gear" }).press("ArrowRight");
    await expect(page.getByRole("tabpanel")).toContainText("Blacksmithing");
    await expect(page.getByRole("tabpanel")).toContainText("Protection");
    await expect(page.locator("#char-gear-section")).toBeHidden();
    await page.getByRole("tab", { name: "Reputation" }).click();
    await expect(page.getByRole("progressbar", { name: "Argent Dawn" })).toHaveAttribute("value", "18000");
    await page.getByRole("tab", { name: "Records" }).click();
    await page.reload();
    await expect(page.getByRole("tabpanel")).toContainText("Onyxia's Downfall");
    await expect(page.getByRole("tabpanel")).toContainText("Quests completed");
    await page.getByRole("tab", { name: "Records" }).press("Home");
    await expect(page.getByRole("tabpanel")).toContainText("Lionheart Helm");
  });

  test("History groups pull links under runs and pages through older attendance and matches", async ({
    page,
    site,
  }) => {
    site.signIn(MEMBER);
    const slug = CHARACTER_PAGES[0]!.slug;
    const started_at = "2026-12-23T20:00:00Z";
    const pull = { id: "wipe", started_at, encounter: "Ancient of Decay", success: false };
    const attendance = { kind: "raid", title: "Onyxia's Lair", started_at, standby: true, pulls: [] };
    await page.route(`**/api/characters/${slug}/history`, (route) =>
      route.fulfill({
        json: [
          { kind: "guild", title: "Hyjal Summit", started_at, pulls: [pull, { ...pull, id: "kill", success: true }] },
          { kind: "pug", title: "Hyjal Summit", started_at, pulls: [{ ...pull, id: "pickup" }] },
          { kind: "event", title: "Stratholme", started_at, event_id: "strat", pulls: [] },
          { kind: "pvp", title: "Warsong Gulch", started_at, match_id: "wsg", pulls: [] },
          attendance,
          { ...attendance, title: "The Barrow Deeps" },
          { ...attendance, title: "Molten Core" },
        ],
      }),
    );
    await page.goto(`/characters/detail/?slug=${slug}#history`);
    const panel = page.getByRole("tabpanel", { name: "History" });
    await expect(panel.getByText("My PUG")).toBeVisible();
    await expect(panel.getByText("Raid attendance · Standby").first()).toBeVisible();
    await expect(panel.getByRole("link", { name: "Event details" })).toHaveAttribute(
      "href",
      "/events/detail/?id=strat",
    );
    await expect(panel.getByRole("link", { name: "Scoreboard" })).toHaveAttribute("href", "/pvp/match/?id=wsg");
    await expect(panel.getByRole("link", { name: "Raid report" }).first()).toHaveAttribute(
      "href",
      "/pulls/pull/?id=wipe&fights=all",
    );
    await panel.getByText("2 pulls · 1 kill").click();
    await expect(panel.getByRole("link", { name: /Ancient of Decay.*Kill/ })).toHaveAttribute(
      "href",
      "/pulls/pull/?id=kill",
    );
    await panel.getByText("1 pull · 0 kills").click();
    await expect(panel.getByRole("link", { name: /Ancient of Decay.*Wipe/ })).toHaveAttribute(
      "href",
      "/pulls/pull/?id=pickup",
    );
    await panel.getByRole("button", { name: "Older" }).click();
    await expect(panel).toContainText("Molten Core");
    await expect(panel.getByRole("button", { name: "Older" })).toBeDisabled();
    await panel.getByRole("button", { name: "Newer" }).click();
    await expect(panel).toContainText("Hyjal Summit");
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  });

  test("Parses lists each raid's bosses, and a failed lookup can be tried again", async ({ page, site }) => {
    site.signIn(null);
    const { slug } = CHARACTER_PAGES[0]!;
    const boss = { encounter_id: 3348, name: "Nythus the Dreambound", best: 99.6, median: 40, kills: 3, amount: 858.7 };
    let up = false;
    await page.route(`**/api/characters/${slug}/warcraftlogs`, (route) =>
      up
        ? route.fulfill({
            json: {
              url: "https://forever.warcraftlogs.com/character/id/7",
              raids: [{ name: "Hyjal Summit", metric: "hps", average: 70.9, bosses: [{ ...boss, spec: "Holy" }] }],
            },
          })
        : route.fulfill({ status: 503 }),
    );
    await page.goto(`/characters/detail/?slug=${slug}`);
    const panel = page.getByRole("tabpanel", { name: "Parses" });
    await page.getByRole("tab", { name: "Parses" }).click();
    await expect(panel).toContainText("Couldn't load Warcraft Logs");
    up = true;
    await page.getByRole("tab", { name: "Records" }).click();
    await page.getByRole("tab", { name: "Parses" }).click();
    await expect(panel.getByRole("row", { name: /^Nythus/ })).toHaveText(
      /Nythus the Dreambound\s*Holy\s*99\s*40\s*3\s*859/,
    );
    await expect(panel.getByRole("columnheader", { name: "Best HPS" })).toBeVisible();
    const wide = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(wide).toBeLessThanOrEqual(0);
    if (site.errors.length) expect(site.errors.shift()).toMatch(/Failed to load resource: .*status of 503\b/);
  });

  test("Trends compares nights on each boss and lists every pull, newest night first", async ({ page, site }) => {
    site.signIn(MEMBER);
    const { slug } = CHARACTER_PAGES[0]!;
    const pull = { success: false, fight_ms: 200_000, healing: 0, raid_alive_ms: 160_000 };
    const first = { ...pull, id: "one", started_at: "2026-12-21T20:00:00Z", boss_hp_pct_end: 41.2 };
    const last = { ...pull, id: "two", started_at: "2026-12-28T20:00:00Z", boss_hp_pct_end: 12.3 };
    const kill = { ...last, id: "three", success: true, boss_hp_pct_end: 0 };
    const nythus = {
      name: "Nythus the Dreambound",
      zone: "Hyjal Summit",
      nights: [
        { pug: false, pulls: [{ ...first, damage: 100_000, alive_ms: 100_000 }] },
        {
          pug: true,
          pulls: [
            { ...last, damage: 100_000, alive_ms: 140_000 },
            { ...kill, damage: 150_000, alive_ms: 200_000 },
          ],
        },
      ],
    };
    const healed = { ...first, id: "four", damage: 10, healing: 180_000, alive_ms: 200_000 };
    const gloomlurker = { ...nythus, name: "Old Gloomlurker", nights: [{ pug: false, pulls: [healed] }] };
    await page.route(`**/api/characters/${slug}/trends`, (route) => route.fulfill({ json: [nythus, gloomlurker] }));
    await page.goto(`/characters/detail/?slug=${slug}#trends`);
    const panel = page.getByRole("tabpanel", { name: "Trends" });
    const boss = panel.locator("details", { hasText: "Nythus" });
    await expect(boss.locator("summary")).toHaveText(
      /2 nights · 3 pulls · Killed\s*625 DPSUp 25% since Dec 21\s*85% aliveRaid 80%/,
    );
    await expect(boss.locator(".trend-bars > i")).toHaveCount(3);
    await expect(boss.getByRole("row")).toHaveText([
      /Night.*DPS/,
      /Dec 28 My PUG\s*Killed\s*625\s*85%\s*80%/,
      /Pull 1\s*Wipe 12%\s*500\s*70%/,
      /Pull 2\s*Kill\s*750\s*100%/,
      /Dec 21\s*Best 41%\s*500\s*50%/,
      /Pull 1\s*Wipe 41/,
    ]);
    await expect(boss.getByRole("link", { name: "Dec 28" })).toHaveAttribute("href", "/pulls/pull/?id=two&fights=all");
    await expect(boss.getByRole("link", { name: "Pull 2" })).toHaveAttribute("href", "/pulls/pull/?id=three");
    // A first night on a boss has nothing to compare with, and a healer is measured by healing.
    const other = panel.locator("details", { hasText: "Old Gloomlurker" });
    await expect(other.locator("summary")).toContainText("900 HPS");
    await expect(other.locator("summary")).not.toContainText("since");
    await expect(other.getByRole("table")).toBeHidden();
    await other.locator("summary").click();
    await expect(other.getByRole("table")).toBeVisible();
    const wide = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(wide).toBeLessThanOrEqual(0);
  });

  test("History and Trends are gated even for a roster entry with no published gear", async ({ page, site }) => {
    site.signIn(null);
    const { slug } = CHARACTER_PAGES.find((c) => !c.sheet)!;
    for (const tab of ["History", "Trends"]) {
      const key = tab.toLowerCase();
      await page.route(`**/api/characters/${slug}/${key}`, (route) => route.fulfill({ status: 401 }));
      await page.goto(`/characters/detail/?slug=${slug}`);
      await page.getByRole("tab", { name: tab }).click();
      await expect(page.getByRole("tabpanel").getByRole("link", { name: "Sign in with Discord" })).toHaveAttribute(
        "href",
        `/auth/discord/login?next=${encodeURIComponent(`/characters/detail/?slug=${slug}#${key}`)}`,
      );
    }
    await expect(page.getByRole("tab", { name: "Skills" })).toBeHidden();
  });

  test("History distinguishes a failed lookup from a character with no recorded runs", async ({ page, site }) => {
    site.signIn(MEMBER);
    const { slug } = CHARACTER_PAGES[0]!;
    const path = `**/api/characters/${slug}/history`;
    await page.route(path, (route) => route.fulfill({ json: [] }));
    await page.route(path, (route) => route.fulfill({ status: 503 }), { times: 1 });
    await page.goto(`/characters/detail/?slug=${slug}#history`);
    await page.getByRole("tabpanel").getByRole("button", { name: "Try again" }).click();
    await expect(page.getByRole("tabpanel")).toContainText("No recorded runs");
    if (site.errors.length) expect(site.errors.shift()).toMatch(/Failed to load resource: .*status of 503\b/);
  });

  test("hunter pets are visible alongside skills even with no professions", async ({ page, site }) => {
    site.signIn(null);
    await page.goto(`/characters/detail/?slug=${CHARACTER_PAGES[2]!.slug}#skills`);
    await expect(page.getByRole("tabpanel")).toContainText("No professions shared");
    await expect(page.locator("#char-hunter-pets-list li").first()).toContainText("Great Goretusk");
    await expect(page.locator("#char-hunter-pets-list li").first()).toContainText("Active");
  });

  test("a roster character without a Battle.net profile shows the not-published line", async ({ page, site }) => {
    site.signIn(null);
    const noProfile = CHARACTER_PAGES.find((c) => c.sheet === null)!;
    await page.goto(`/characters/detail/?slug=${noProfile.slug}`);
    await expect(page.locator("#char-no-profile")).toContainText("hasn't published");
    await expect(page.locator("#char-gear-section")).toBeHidden();
    await expect(page.locator("#char-model-controls")).toBeHidden();
  });

  test("a character we never managed to load doesn't blame Battle.net's publishing", async ({ page, site }) => {
    site.signIn(null);
    const neverFetched = { ...CHARACTER_PAGES.find((c) => c.sheet === null)!, fetched_at: null };
    await page.route(`**/api/characters/${neverFetched.slug}`, (route) => route.fulfill({ json: neverFetched }));
    await page.goto(`/characters/detail/?slug=${neverFetched.slug}`);
    await expect(page.locator("#char-no-profile")).toContainText("couldn't load");
  });

  test("Gear opens in 3D without moving focus and remembers a switch to stats", async ({ page, site }) => {
    site.signIn(null);
    // Stands in for Wowhead's viewer script, keeping what the page asked it to draw.
    await page.route("https://wow.zamimg.com/modelviewer/live/viewer/viewer.min.js", (route) =>
      route.fulfill({
        contentType: "text/javascript",
        body: "window.ZamModelViewer = class { constructor(o) { window.__viewerOptions = { ...o, container: null }; } destroy() {} };",
      }),
    );
    await page.goto(`/characters/detail/?slug=${CHARACTER_PAGES[0]!.slug}`);
    await expect(page.locator("#char-model-status")).toHaveText("Drag to turn the character.");
    await expect(page.locator("#char-model-close")).not.toBeFocused();
    await expect(page.locator("#char-model")).toBeVisible();
    await expect(page.locator("#char-model-controls")).toBeHidden();
    const options: unknown = await page.evaluate(() => Reflect.get(window, "__viewerOptions"));
    expect(options).toMatchObject({
      contentPath: "/api/modelviewer/",
      models: { id: CHARACTER_MODEL.model_id, type: 16 },
      charCustomization: {
        options: [
          { optionId: 58, choiceId: 918 },
          { optionId: 60, choiceId: 944 },
        ],
      },
      items: CHARACTER_MODEL.items.map((item) => [item.slot, item.display_id]),
    });
    await expect(page.locator("#char-armor")).toBeVisible();
    await page.getByRole("button", { name: "Show stats" }).click();
    await expect(page.locator("#char-model")).toBeHidden();
    await expect(page.locator("#char-model-button")).toBeFocused();
    await expect(page.locator("#char-stats-list")).toBeVisible();
    await page.getByRole("tab", { name: "Skills" }).click();
    await page.getByRole("tab", { name: "Gear" }).click();
    await expect(page.locator("#char-stats-list")).toBeVisible();
    await page.getByRole("button", { name: "View in 3D" }).click();
    await expect(page.locator("#char-model-status")).toHaveText("Drag to turn the character.");
  });

  test("a shared Skills tab waits for Gear before loading the model", async ({ page, site }) => {
    site.signIn(null);
    const modelPath = `/api/characters/${CHARACTER_PAGES[0]!.slug}/model`;
    let requested = false;
    await page.route(`**${modelPath}`, (route) => {
      requested = true;
      return route.fulfill({ status: 404, json: { detail: "No appearance" } });
    });
    await page.goto(`/characters/detail/?slug=${CHARACTER_PAGES[0]!.slug}#skills`);
    await expect(page.getByRole("tabpanel")).toContainText("Blacksmithing");
    expect(requested).toBe(false);
    await page.getByRole("tab", { name: "Gear" }).click();
    await expect(page.locator("#char-model-status")).toContainText("hasn't published");
    await expect(page.locator("#char-stats-section")).toBeVisible();
    await expect(page.locator("#char-model-button")).toBeEnabled();
  });

  test("View in 3D says so plainly when Wowhead's viewer can't load, and can be tried again", async ({
    page,
    site,
  }) => {
    site.signIn(null);
    await page.goto(`/characters/detail/?slug=${CHARACTER_PAGES[0]!.slug}`);
    // The fixtures answer every outside request empty, so Wowhead's viewer script never defines the viewer.
    await expect(page.locator("#char-model-status")).toHaveText("Wowhead's 3D viewer didn't load. Try again later.");
    await expect(page.locator("#char-model")).toBeHidden();
    await expect(page.locator("#char-model-button")).toBeEnabled();
  });

  test("an unknown character shows a clear not-found message", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/characters/detail/?slug=nobody-nowhere");
    await expect(page.locator("#character-status")).toContainText("No character named Nobody Nowhere");
    await expect(page.locator("#character-content")).toBeHidden();
  });
});

test.describe("attendance", () => {
  test("an officer marks attendance and a walk-in, and the PUT carries the right body", async ({ page, site }) => {
    site.signIn(OFFICER);
    const puts: { url: string; body: unknown }[] = [];
    page.on("request", (req) => {
      if (req.method() === "PUT" && /\/api\/events\/.+\/attendance$/.test(req.url())) {
        puts.push({ url: req.url(), body: JSON.parse(req.postData() ?? "{}") });
      }
    });
    await page.goto("/officers/#attendance");
    await expect(page.locator("#tab-attendance")).toHaveAttribute("aria-selected", "true");
    const event = ATTENDANCE_EVENTS[0];
    const eventRow = page.locator(`[data-select-attendance-event="${event.id}"]`);
    await expect(eventRow).toContainText("Needs attendance");
    await eventRow.click();
    await expect(page.locator("#attendance-form")).toBeVisible();
    await expect(page.locator("#attendance-signup-list")).toContainText("In voice 42m");
    await page.selectOption('#attendance-signup-list select[aria-label="Attendance for Wanderer"]', "no_show");
    await page.selectOption("#attendance-walkin-member", { label: "Quest Guide" });
    await page.locator("#attendance-walkin-add").click();
    await expect(page.locator("#attendance-walkin-list")).toContainText("Quest Guide");
    await page.locator("#attendance-save").click();
    await expect(page.locator("#attendance-form-status")).toHaveText("Attendance saved.");
    expect(puts).toHaveLength(1);
    expect(puts[0].url).toContain(`/api/events/${event.id}/attendance`);
    expect(puts[0].body).toEqual({
      entries: [{ signup_id: "att-Wanderer", attended: false }],
      walk_ins: [{ member_id: OFFICER.id, character: null, class: "warrior", role: "tank" }],
    });
  });

  test("a Quest Guide does not see the GM report", async ({ page, site }) => {
    site.signIn(OFFICER);
    await page.goto("/officers/#attendance");
    await expect(page.locator("#panel-attendance")).toBeVisible();
    await expect(page.locator("#attendance-report")).toBeHidden();
  });

  test("a GM sees the report, switches range and raids-only, and the trend chart renders", async ({ page, site }) => {
    site.signIn(GM);
    await page.goto("/officers/#attendance");
    await expect(page.locator("#attendance-report")).toBeVisible();
    await expect(page.locator("#attendance-report-table")).toContainText("Wanderer");
    await expect(page.locator("#attendance-trend-chart svg")).toBeVisible();
    await page.locator('#attendance-range-tabs [data-range="season"]').click();
    await expect(page.locator('#attendance-range-tabs [data-range="season"]')).toHaveAttribute("aria-selected", "true");
    await page.locator("#attendance-raids-only").check();
    await expect(page.locator("#attendance-raids-only")).toBeChecked();
    await expect(page.locator("#attendance-trend-chart svg")).toBeVisible();
  });
});

test.describe("API reference", () => {
  // Scalar hides its sidebar behind a toggle below its own "lg" breakpoint; the sidebar-under-header layout is a
  // desktop concern, so this runs at the width used for the final 1568px review screenshot.
  test.use({ viewport: { width: 1568, height: 980 } });

  test("shows operations from the OpenAPI document, themed, full width under the header", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/api-reference/");
    // The on-screen title lives in Scalar's own document intro now (OpenAPI info.description); the page's own
    // h1 is visually hidden, kept only for the title landmark and the page title.
    await expect(page.getByRole("heading", { level: 1, name: "API reference", exact: true })).toBeAttached();
    await expect(page.locator(".t-doc__sidebar")).toBeVisible();
    await expect(page.getByRole("heading", { name: "List events" })).toBeVisible();
    const sidebarNav = page.locator(".t-doc__sidebar");
    await expect(sidebarNav.getByRole("link", { name: "Events", exact: true })).toBeVisible();
    await expect(sidebarNav.getByRole("link", { name: "Me", exact: true })).toBeVisible();
    await expect(sidebarNav.getByRole("link", { name: "Bot", exact: true })).toBeVisible();

    const header = await page.locator(".api-reference-room .site-nav").boundingBox();
    const sidebar = await page.locator(".t-doc__sidebar").boundingBox();
    expect(sidebar?.y ?? -1, "sidebar sits below the header").toBeGreaterThanOrEqual(
      (header?.y ?? 0) + (header?.height ?? 0) - 1,
    );
    // No boxed, bordered mount with page margins: the sidebar sits flush against the left edge, and Scalar's
    // whole container spans the viewport instead of the site's centered `.wrap` measure.
    expect(sidebar?.x ?? -1, "sidebar sits flush left").toBeLessThan(1);
    const scalarApp = await page.locator(".scalar-app").first().boundingBox();
    expect(scalarApp?.width ?? 0, "Scalar's container spans the viewport").toBeGreaterThanOrEqual(1568 - 1);

    // theme: "none" with forced dark mode and withDefaultFonts: false; nothing but this page's own font and colors.
    const body = page.locator(".scalar-app").first();
    await expect(body).toHaveCSS("background-color", /rgb\(10, 15, 26\)|rgba\(10, 15, 26/);
    // Scalar's "Ask AI" chat sends the spec and questions to Scalar's servers, so it stays off.
    await expect(page.getByText("Ask AI")).toHaveCount(0);

    // The header stays in view while reading further down, so the sidebar's offset never points at empty space.
    await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
    await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(0);
    const scrolledHeader = await page.locator(".api-reference-room .site-nav").boundingBox();
    expect(scrolledHeader?.y, "header stays at the top after scrolling").toBe(0);
  });

  test("on a phone, the sidebar collapses under the header with no sideways scroll", async ({ page, site }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    site.signIn(null);
    await page.goto("/api-reference/");
    await expect(page.getByRole("heading", { name: "List events" })).toBeVisible();
    // Scalar's own sidebar hides itself below its "lg" breakpoint; it reappears behind Scalar's mobile nav
    // toggle, not as a second, site-drawn sidebar.
    await expect(page.locator(".t-doc__sidebar")).toBeHidden();
    const scrollWidth = await page.evaluate(() => document.documentElement.scrollWidth);
    const clientWidth = await page.evaluate(() => document.documentElement.clientWidth);
    expect(scrollWidth, "no horizontal scroll on a phone").toBeLessThanOrEqual(clientWidth);
  });
});

test.describe("talents", () => {
  test("spending points updates the counter and the URL", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/talents/?class=druid");
    const starlight = page.getByRole("button", { name: /^Starlight Wrath,/ });
    await expect(starlight).toBeVisible();
    await starlight.click();
    await starlight.click();
    await expect(page.locator(".talent-points-summary")).toContainText("2 / 51 points spent");
    await expect(page).toHaveURL(/\?class=druid&build=2-$/);
  });

  test("a row 2 node refuses points until 5 are spent in its tree", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/talents/?class=druid");
    const moonglow = page.getByRole("button", { name: /^Moonglow,/ });
    const starlight = page.getByRole("button", { name: /^Starlight Wrath,/ });
    await expect(moonglow).toBeDisabled();
    await expect(moonglow).toHaveAttribute("title", /Spend 5 points in Balance first/);
    for (let i = 0; i < 5; i++) {
      await starlight.click();
    }
    await expect(moonglow).toBeEnabled();
    await moonglow.click();
    await expect(moonglow).toHaveAttribute("aria-label", "Moonglow, rank 1 of 1");
  });

  test("loading a pinned build restores ranks", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/talents/");
    await page.getByRole("button", { name: "Druid", exact: true }).click();
    const pinnedList = page.locator("#pinned-builds-list");
    await expect(pinnedList).toContainText("Starfire spam");
    await pinnedList.locator("[data-load-build]").first().click();
    await expect(page.getByRole("button", { name: /^Starlight Wrath,/ })).toHaveAttribute(
      "aria-label",
      "Starlight Wrath, rank 5 of 5",
    );
    await expect(page).toHaveURL(/\?class=druid&build=5-$/);
  });

  test("a member saves a build", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.goto("/talents/?class=druid");
    await page.getByRole("button", { name: /^Starlight Wrath,/ }).click();
    await page.locator("#build-name").fill("My Balance build");
    await page.locator("#save-build-btn").click();
    await expect(page.locator("#save-build-status")).toContainText("Build saved.");
    await expect(page.locator("#my-builds-list")).toContainText("My Balance build");
  });
});

test.describe("market", () => {
  test("a signed-out visitor sees a short gate with a sign-in link", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/market/");
    await expect(page.locator("#market-gate-message")).toContainText("Sign in with Discord");
    await expect(page.locator("#market-body")).toBeHidden();
  });

  test("a signed-in non-member sees the members-only message", async ({ page, site }) => {
    site.signIn({ ...MEMBER, is_guild_member: false });
    await page.goto("/market/");
    await expect(page.locator("#market-gate-message")).toContainText("This page is for guild members.");
    await expect(page.locator("#market-body")).toBeHidden();
  });

  test("no feed yet says so plainly", async ({ page, site }) => {
    site.signIn(MEMBER);
    site.marketReport(null);
    await page.goto("/market/");
    await expect(page.locator("#market-status")).toContainText("No market data yet. Check back soon.");
    await expect(page.locator("#market-body")).toBeHidden();
  });

  test("a member sees the house, movers, best gathering pick and a stale warning", async ({ page, site }) => {
    site.signIn(MEMBER);
    site.marketReport({ ...marketReport("daily"), stale: true });
    await page.goto("/market/");
    await expect(page.locator("#market-data-line")).toContainText("Alliance Auction House 111");
    await expect(page.locator("#market-stale-warning")).toContainText("more than a day old");
    await expect(page.locator("#movers-risers")).toContainText("Loom");
    await expect(page.locator("#movers-fallers")).toContainText("Blazing Rapier");
    const firstGatherRow = page.locator("#gather-rows tr").first();
    await expect(firstGatherRow).toContainText("Black Lotus");
    await expect(firstGatherRow).toContainText("7g 54s");
    await expect(firstGatherRow).toHaveClass(/is-hero/);
  });

  test("the stack line shows a full stack's price for a stackable material", async ({ page, site }) => {
    site.signIn(MEMBER);
    site.marketReport(marketReport("daily"));
    await page.goto("/market/");
    await page.locator("#gather-tabs").getByRole("tab", { name: "Cloth" }).click();
    const runecloth = page.locator("#gather-rows tr", { hasText: "Runecloth" });
    await expect(runecloth).toContainText("\u00d720 =");
  });

  test("switching the level filter hides picks outside the band", async ({ page, site }) => {
    site.signIn(MEMBER);
    site.marketReport(marketReport("daily"));
    await page.goto("/market/");
    await expect(page.locator("#gather-rows")).toContainText("Black Lotus");
    await page.locator('#gather-level-filter button[data-band="1-24"]').click();
    await expect(page.locator("#gather-rows")).not.toContainText("Black Lotus");
    await expect(page.locator("#gather-rows")).toContainText("Gromsblood");
  });

  test("an empty gathering profession says nothing is worth it today", async ({ page, site }) => {
    site.signIn(MEMBER);
    const report = marketReport("daily");
    const gathering = report.gathering.map((section) =>
      section.profession === "Fishing" ? Object.assign({}, section, { picks: [] }) : section,
    );
    site.marketReport(Object.assign({}, report, { gathering }));
    await page.goto("/market/");
    await page.locator("#gather-tabs").getByRole("tab", { name: "Fishing" }).click();
    await expect(page.locator("#gather-rows")).toContainText("Nothing worth it today.");
  });

  test("switching craft profession tabs and opening the materials disclosure shows a vendor reagent", async ({
    page,
    site,
  }) => {
    site.signIn(MEMBER);
    site.marketReport(marketReport("daily"));
    await page.goto("/market/");
    const heroCraftRow = page.locator("#craft-rows tr").first();
    await expect(heroCraftRow).toContainText("Arcanite Bar");
    await expect(heroCraftRow).toContainText("Once every 2 days");

    await page.locator("#craft-tabs").getByRole("tab", { name: "Blacksmithing" }).click();
    await expect(page.locator("#craft-rows")).toContainText("Stalwart Helm");

    await page.locator("#craft-tabs").getByRole("tab", { name: "Alchemy" }).click();
    const flaskRow = page.locator("#craft-rows tr", { hasText: "Flask of the Titans" }).first();
    const toggle = flaskRow.locator(".market-reagents-toggle");
    await expect(toggle).toHaveAttribute("aria-expanded", "false");
    await toggle.click();
    await expect(toggle).toHaveAttribute("aria-expanded", "true");
    const reagents = page.locator("#craft-rows .market-reagent-row:not([hidden]) .market-reagents").first();
    await expect(reagents).toBeVisible();
    await expect(reagents).toContainText("Crystal Vial");
    await expect(reagents).toContainText("vendor");
  });

  test("the view switch keeps the URL in sync", async ({ page, site }) => {
    site.signIn(MEMBER);
    site.marketReport(marketReport("daily"));
    await page.goto("/market/");
    await page.getByRole("tab", { name: "This week" }).click();
    await expect(page).toHaveURL("/market/?view=week");
    await page.getByRole("tab", { name: "Today" }).click();
    await expect(page).toHaveURL("/market/");
  });
});
