// The raid guides' click-to-load video player (the whole guide, and a clip per stop with its own timestamps), the
// click-to-load boss model viewer, and the soft-reserve sheet's Guide and Video links from each boss to its
// raid guide stop.
import { OFFICER, SOFTRES_SHEET } from "./data";
import { expect, test } from "./fixtures";

test("boss search and role changes keep a deep-linked encounter in view", async ({ page, site }) => {
  site.signIn(null);
  await page.goto("/raid-guides/");
  const search = page.getByRole("searchbox");
  await search.fill("Sonya Darkhallow");
  await search.press("Enter");
  await expect(page).toHaveURL(/barrow-deeps\/#stop-8$/);
  const boss = page.locator("#stop-8");
  const outline = page.locator("[data-reading-outline]");
  await expect(outline.locator("[aria-current=location]")).toContainText("Sonya");
  const tank = boss.getByRole("button", { name: "Tank", exact: true });
  // The room transition intercepts clicks. Measure from the interactive page, not its outgoing snapshot.
  await page.locator("html:not([data-astro-transition])").waitFor();
  await tank.scrollIntoViewIfNeeded();
  const y = (await tank.boundingBox())!.y;
  await tank.click();
  await expect(tank).toHaveAttribute("aria-pressed", "true");
  await expect(boss.locator(".role-notes")).toContainText("Taunt Sonya");
  await expect(boss.locator(".role-notes")).toContainText("Shadow Strike");
  await expect(boss.locator(".role-notes")).toContainText("Avatar of Vengeance");
  expect(Math.abs((await tank.boundingBox())!.y - y)).toBeLessThan(3);
  await page.goto("/dungeons/deadmines/#stop-2");
  await expect(page.locator("#stop-2 [data-role-pick=tank]")).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator("#stop-2 h2")).toBeInViewport({ ratio: 1 });
  await expect(outline.locator("[aria-current=location]")).toContainText("Miner Johnson");
  if (await outline.isVisible()) {
    await outline.getByRole("link", { name: /Mr. Smite/ }).click();
  } else {
    await page.getByRole("combobox", { name: "Choose an encounter" }).selectOption("stop-5");
  }
  await expect(outline.locator("[aria-current=location]")).toContainText("Mr. Smite");
  await expect(page.locator("#stop-5 h2")).toBeInViewport({ ratio: 1 });
});

test("dungeon phases move on the ship map and survive a trip to another boss", async ({ page, site }) => {
  site.signIn(null);
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.goto("/dungeons/deadmines/#stop-5-positions");
  const current = page.locator("article.is-boss:visible");
  await expect(current).toHaveId("stop-5");
  const formation = current.getByRole("tabpanel");
  const map = formation.locator("img");
  await map.scrollIntoViewIfNeeded();
  await expect(map).toHaveAttribute("alt", /room from above, .*Ironclad Cove/);
  await expect.poll(() => map.evaluate((el: HTMLImageElement) => el.naturalWidth)).toBeGreaterThan(0);
  const tank = formation.locator("[data-unit=tank]");
  const origin = await tank.getAttribute("transform");
  await current.getByRole("tab", { name: "Fall back" }).click();
  await expect(tank).not.toHaveAttribute("transform", origin!);
  await current.getByRole("button", { name: "Replay movement" }).click();
  expect(await tank.evaluate((el) => el.getAnimations().some((a) => a.playState === "running"))).toBe(true);
  await page.getByRole("button", { name: "Next: Cookie" }).click();
  await expect(current).toHaveId("stop-6");
  await page.goBack();
  await expect(current).toHaveId("stop-5");
  await expect(formation).toContainText("Back down the ramp");
  await page.emulateMedia({ reducedMotion: "reduce" });
  await current.getByRole("tab", { name: "Weapon swaps" }).click();
  await expect(formation).toContainText("66% and 33%");
  await expect(current.getByRole("button", { name: "Replay movement" })).toBeHidden();
  expect(await formation.evaluate((el) => el.getAnimations({ subtree: true }).length)).toBe(0);
});

test("dungeon navigation keeps run steps, events and floor pins reachable", async ({ page, site }) => {
  site.signIn(null);
  await page.goto("/dungeons/blackrock-depths/#run-arena-1");
  const picker = page.getByRole("combobox", { name: "Choose an encounter" });
  await expect(picker).toHaveValue("runs");
  await expect(page.locator("#run-arena-1")).toBeVisible();
  await picker.selectOption("stop-4");
  await expect(page.locator("article[data-spread]:visible")).toHaveId("stop-4");
  await page.getByRole("button", { name: /Next: Theldren/ }).click();
  await expect(page.locator("article[data-spread]:visible")).toHaveId("stop-5");
  await page.goto("/dungeons/deadmines/#floor-1");
  await expect(page.locator("#floor-1")).toBeVisible();
  await page.locator('#floor-1 .route-hit[href="#stop-8"]').click();
  await expect(picker).toHaveValue("stop-8");
  await expect(page.locator("article.is-boss:visible")).toContainText("Edwin VanCleef");
});

test("every charted dungeon boss shows its real room", async ({ page, site }, { project }) => {
  test.skip(project.name !== "desktop", "The rooms are the same files at every size.");
  test.slow();
  site.signIn(null);
  await page.goto("/dungeons/");
  const guides = await page
    .locator('main a[href^="/dungeons/"]')
    .evaluateAll((links) => [...new Set(links.map((a) => new URL((a as HTMLAnchorElement).href).pathname))]);
  expect(guides.length).toBeGreaterThanOrEqual(34);
  for (const guide of guides) {
    await page.goto(guide);
    // A parchment crop here means a boss was renamed or added without drawing its room.
    await expect(page.locator(".positions img.parchment"), guide).toHaveCount(0);
    const broken = await page.locator(".positions .arena img").evaluateAll(async (images) => {
      const sources = [...new Set(images.map((img) => (img as HTMLImageElement).src))];
      const loaded = await Promise.all(
        sources.map(async (src) => {
          const image = new Image();
          image.src = src;
          return image.decode().then(
            () => image.naturalWidth === 960,
            () => false,
          );
        }),
      );
      return sources.filter((_, i) => !loaded[i]);
    });
    expect(broken, guide).toEqual([]);
  }
});

test("raid pages switch without reload and preserve the selected formation through history", async ({ page, site }) => {
  site.signIn(null);
  await page.goto("/raid-guides/barrow-deeps/#stop-8");
  const picker = page.getByRole("combobox", { name: "Choose an encounter" });
  await expect(picker).toHaveValue("stop-8");
  const boss = page.locator("article.is-boss:visible");
  await expect(boss).toHaveCount(1);
  const phase = boss.getByRole("tab", { name: "75% · Star" });
  await phase.click();
  await expect(boss.getByRole("tabpanel")).toContainText("Shadow Barrage");
  await expect
    .poll(() =>
      boss
        .getByRole("tabpanel")
        .locator("img")
        .evaluate((img) => (img as HTMLImageElement).naturalWidth),
    )
    .toBeGreaterThan(0);
  await boss.getByRole("button", { name: "Enlarge arena" }).click();
  const arena = page.getByRole("dialog", { name: "Sonya Darkhallow positioning" });
  await arena.getByRole("tab", { name: "25% · Cross" }).click();
  await expect(arena.getByRole("tabpanel")).toContainText("left rim");
  await page.keyboard.press("Escape");
  await expect(arena).toBeHidden();
  await expect(boss.getByRole("tabpanel")).toContainText("left rim");
  await phase.press("End");
  await expect(boss.getByRole("tabpanel")).toContainText("Assimilate");
  await page.getByRole("button", { name: /Previous: Ravus/ }).click();
  await expect(page).toHaveURL(/#stop-7$/);
  await expect(boss).toHaveId("stop-7");
  await page.goBack();
  await expect(boss).toHaveId("stop-8");
  await expect(boss.getByRole("tabpanel")).toContainText("Assimilate");
  await page.goForward();
  await expect(picker).toHaveValue("stop-7");
  await page.getByRole("button", { name: /Next: Sonya/ }).click();
  await expect(boss).toHaveId("stop-8");
  await expect(boss.getByRole("tabpanel")).toContainText("Assimilate");
  const outline = page.locator("[data-reading-outline]");
  if (await outline.isVisible()) {
    await outline.locator('a[href="#stop-1"]').click();
  } else {
    await picker.selectOption("route");
    await expect(page.locator("#route h2")).toBeInViewport();
    await picker.selectOption("stop-1");
  }
  await expect(boss).toHaveId("stop-1");
  await expect(picker).toHaveValue("stop-1");
  await expect(boss.locator("h2")).toBeInViewport();
});

test("Sonya's stack follows the three baits, can replay and stops on a new selection", async ({ page, site }) => {
  site.signIn(null);
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.goto("/raid-guides/barrow-deeps/#stop-8-positions");
  const map = page.locator("#stop-8-positions");
  const star = map.getByRole("tab", { name: "75% · Star" });
  await star.click();
  const stack = map.getByRole("tabpanel").locator("[data-unit=stack]");
  // Seek the live animation rather than depending on wall time or the device's frame rate.
  const route = await stack.evaluate((unit) => {
    const animation = unit.getAnimations()[0]!;
    const { delay, duration } = animation.effect!.getComputedTiming();
    animation.pause();
    return [0, 1 / 3, 2 / 3, 1].map((fraction) => {
      animation.currentTime = Number(delay) + Number(duration) * fraction;
      const marker = unit as SVGGElement;
      const { e, f } = marker.ownerSVGElement!.getCTM()!.inverse().multiply(marker.getCTM()!);
      return [Math.round(e), Math.round(f)];
    });
  });
  expect(route).toEqual([
    [444, 197],
    [443, 155],
    [428, 115],
    [391, 78],
  ]);
  await map.getByRole("button", { name: "Replay movement" }).click();
  const stackY = () =>
    stack.evaluate((unit) => {
      const marker = unit as SVGGElement;
      return Math.round(marker.ownerSVGElement!.getCTM()!.inverse().multiply(marker.getCTM()!).f);
    });
  expect(await stackY()).toBeGreaterThan(180);
  await star.press("ArrowRight");
  await expect(map.getByRole("tabpanel")).toContainText("One beam");
  await page.emulateMedia({ reducedMotion: "reduce" });
  await star.click();
  await expect(map.getByRole("button", { name: "Replay movement" })).toBeHidden();
  await expect.poll(() => map.evaluate((el) => el.getAnimations({ subtree: true }).length)).toBe(0);
  expect(await stackY()).toBe(78);
});

test("a late Onyxia phase opens on the same page as her ground positioning", async ({ page, site }) => {
  site.signIn(null);
  await page.goto("/raid-guides/onyxias-lair/#stop-4");
  await expect(page.getByRole("combobox", { name: "Choose an encounter" })).toHaveValue("stop-4");
  await expect(page.locator("#stop-4 h2")).toBeInViewport();
  await expect(page.locator("#stop-2")).toBeVisible();
  await expect(page.locator("#stop-1")).toBeHidden();
  await page.getByRole("tab", { name: "Deep Breath" }).click();
  await expect(page.getByRole("tabpanel")).toContainText("Move sideways");
});

test("Well of Sorrow lists Purified Loop as a ring with its own item page", async ({ page, site }) => {
  site.signIn(null);
  await page.goto("/raid-guides/barrow-deeps/#stop-4");
  const well = page
    .locator("article[data-spread]")
    .filter({ has: page.getByRole("heading", { name: "Well of Sorrow" }) });
  const ring = well.locator(".loot li").filter({ hasText: "Purified Loop" });
  await expect(ring.locator(".loot-slot")).toHaveText("Finger");
  await expect(ring.getByRole("link")).toHaveAttribute("href", "/items/detail/?id=278927");
});

test.describe("raid guide video", () => {
  test("loads nothing from YouTube until the visitor presses play, then fills the frame with the nocookie player", async ({
    page,
    site,
  }) => {
    site.signIn(null);
    const thirdPartyRequests: string[] = [];
    page.on("request", (request) => {
      const url = request.url();
      if (url.includes("youtube.com") || url.includes("ytimg.com") || url.includes("youtube-nocookie.com")) {
        thirdPartyRequests.push(url);
      }
    });

    await page.goto("/raid-guides/barrow-deeps/");
    await page.waitForLoadState("networkidle");
    expect(thirdPartyRequests, "a request to YouTube before the video was played").toEqual([]);

    const playButton = page.locator("[data-video-play]");
    await expect(playButton).toBeVisible();
    await playButton.focus();
    await expect(playButton).toBeFocused();
    await playButton.press("Enter");

    const iframe = page.locator("[data-video-frame] iframe");
    await expect(iframe).toHaveAttribute("src", /^https:\/\/www\.youtube-nocookie\.com\/embed\/Rxwn_khWclA\?start=0/);
    // The iframe is created by a script, past Astro's scoped <style>; it must size itself inline to fill the frame
    // rather than falling back to the browser's tiny default iframe box (fixed px thresholds would be wrong on a
    // narrow phone viewport, so compare against the frame's own box instead).
    const box = await iframe.boundingBox();
    const frameBox = await page.locator("[data-video-frame]").boundingBox();
    expect(box?.width).toBeCloseTo(frameBox?.width ?? Number.NaN, 0);
    expect(box?.height).toBeCloseTo(frameBox?.height ?? Number.NaN, 0);
  });

  test("a stop's own clip plays only that stop's part of the video, and only one clip plays at a time", async ({
    page,
    site,
  }) => {
    site.signIn(null);
    await page.goto("/raid-guides/barrow-deeps/#stop-1");
    await page.waitForLoadState("networkidle");

    const clip1Play = page.locator("#stop-1 [data-clip-play]");
    await expect(clip1Play).toHaveText(/Watch this boss · 0:25–1:07/);
    await clip1Play.focus();
    await expect(clip1Play).toBeFocused();
    await clip1Play.press("Enter");

    const clip1Frame = page.locator("#stop-1 [data-clip-frame] iframe");
    await expect(clip1Frame).toHaveAttribute(
      "src",
      /^https:\/\/www\.youtube-nocookie\.com\/embed\/Rxwn_khWclA\?start=25&end=67/,
    );

    // Leaving a page must also stop its player, even without starting the next one.
    const picker = page.getByRole("combobox", { name: "Choose an encounter" });
    await picker.selectOption("briefing");
    await expect(clip1Frame).toHaveCount(0);
    await page.locator("[data-video-play]").click();
    await expect(page.locator("[data-video-frame] iframe")).toHaveCount(1);
    await picker.selectOption("stop-2");
    await expect(page.locator("[data-video-frame] iframe")).toHaveCount(0);
    const clip2Play = page.locator("#stop-2 [data-clip-play]");
    await clip2Play.click();
    const clip2Frame = page.locator("#stop-2 [data-clip-frame] iframe");
    await expect(clip2Frame).toHaveAttribute("src", /start=67&end=122/);
  });

  test("the last stop timed in the video has no end, so its clip plays to the video's own end", async ({
    page,
    site,
  }) => {
    site.signIn(null);
    await page.goto("/raid-guides/barrow-deeps/#stop-3");
    await page.waitForLoadState("networkidle");

    await page.locator("#stop-3 [data-clip-play]").click();
    const iframe = page.locator("#stop-3 [data-clip-frame] iframe");
    await expect(iframe).toHaveAttribute("src", /start=212/);
    await expect(iframe).not.toHaveAttribute("src", /end=/);
  });

  test("a stop the video doesn't cover gets no clip button", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/raid-guides/barrow-deeps/#stop-6");
    await page.waitForLoadState("networkidle");
    await expect(page.locator("#stop-6 [data-clip-play]")).toHaveCount(0);
  });
});

test.describe("raid guide boss model", () => {
  test("loads nothing from Wowhead until the visitor presses View model, then hands the boss's display id to the viewer", async ({
    page,
    site,
  }) => {
    site.signIn(null);
    const thirdPartyRequests: string[] = [];
    page.on("request", (request) => {
      // wow.zamimg.com/js/tooltips.js loads on every guide page already, for the item/npc/spell hover tooltips (see
      // privacy#who-else); it isn't part of the model viewer, so it's excluded here.
      if (request.url().includes("modelviewer")) {
        thirdPartyRequests.push(request.url());
      }
    });
    // Stands in for Wowhead's viewer script, keeping what the page asked it to draw.
    await page.route("https://wow.zamimg.com/modelviewer/live/viewer/viewer.min.js", (route) =>
      route.fulfill({
        contentType: "text/javascript",
        body: "window.ZamModelViewer = class { constructor(o) { window.__viewerOptions = { ...o, container: null }; } destroy() {} };",
      }),
    );

    await page.goto("/raid-guides/barrow-deeps/#stop-1");
    await page.waitForLoadState("networkidle");
    expect(thirdPartyRequests, "a request to Wowhead before View model was pressed").toEqual([]);

    const modelButton = page.locator("#stop-1 [data-model-view]");
    await expect(modelButton).toBeVisible();
    await modelButton.click();
    await expect(page.locator("#stop-1 [data-model-status]")).toHaveText("Drag to turn the model.");

    const options: unknown = await page.evaluate(() => Reflect.get(window, "__viewerOptions"));
    // Deepscar Matriarch's npc, 259867, has Wowhead creature display id 141938; type 8 is Wowhead's own NPC model
    // type (confirmed against the Forever database's "View in 3D" button).
    expect(options).toMatchObject({ contentPath: "/api/modelviewer/", models: { id: 141938, type: 8 } });
  });

  test("a stop with no model_id gets no model control", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/raid-guides/hyjal-summit/#stop-3");
    await page.waitForLoadState("networkidle");
    await expect(page.locator("#stop-3 [data-model-view]")).toHaveCount(0);
  });
});

test.describe("WoWF Guides explainer links", () => {
  test("the raid guides index links each raid's narrated walkthroughs: a confirmed index for Barrow Deeps, the WoWF Guides homepage for the other two", async ({
    page,
    site,
  }) => {
    site.signIn(null);
    await page.goto("/raid-guides/");

    const barrowDeeps = page.locator("li", { has: page.getByRole("link", { name: "Barrow Deeps" }) });
    const barrowLink = barrowDeeps.getByRole("link", { name: "WoWF Guides" });
    await expect(barrowLink).toHaveAttribute("href", "https://wowfguides.com/barrow-deeps/");
    await expect(barrowLink).toHaveAttribute("rel", "noopener noreferrer");
    await expect(barrowLink).toHaveAttribute("target", "_blank");

    const hyjalSummit = page.locator("li", { has: page.getByRole("link", { name: "Hyjal Summit" }) });
    await expect(hyjalSummit.getByRole("link", { name: "WoWF Guides" })).toHaveAttribute(
      "href",
      "https://wowfguides.com/",
    );
  });

  test("a boss with a confirmed WoWF Guides anchor gets a fight-specific link", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/raid-guides/barrow-deeps/");
    for (const [i, [heading, fragment]] of (
      [
        ["Deepscar Matriarch", "chillhowl"],
        ["Elder Tangleclaw", "tangleclaw"],
        ["Khalith the Dreadspinner", "khalith"],
        ["Well of Sorrow", "well"],
        ["Amethrax", "amethrax"],
        ["Del'lynar Songwood", "dellynar-step-pos"],
      ] as const
    ).entries()) {
      await page.getByRole("combobox", { name: "Choose an encounter" }).selectOption(`stop-${i + 1}`);
      const spread = page.locator("article[data-spread]").filter({ has: page.getByRole("heading", { name: heading }) });
      const link = spread.getByRole("link", { name: "WoWF Guides: 3D positioning" });
      await expect(link).toHaveAttribute("href", `https://wowfguides.com/barrow-deeps/#${fragment}`);
      await expect(link).toHaveAttribute("rel", "noopener noreferrer");
      await expect(link).toHaveAttribute("target", "_blank");
    }
  });

  test("a boss without a confirmed anchor falls back to the raid-level link instead, labeled honestly", async ({
    page,
    site,
  }) => {
    site.signIn(null);
    await page.goto("/raid-guides/onyxias-lair/#stop-2");
    const onyxia = page.locator("article[data-spread]").filter({ has: page.getByRole("heading", { name: /Onyxia$/ }) });
    const link = onyxia.getByRole("link", { name: "WoWF Guides" });
    await expect(link).toHaveAttribute("href", "https://wowfguides.com/");
  });

  test("a non-boss stop gets no WoWF Guides link", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/raid-guides/onyxias-lair/#stop-1");
    const warders = page
      .locator("article[data-spread]")
      .filter({ has: page.getByRole("heading", { name: "Onyxian Warders" }) });
    await expect(warders).toHaveCount(1);
    await expect(warders.getByRole("link", { name: /WoWF Guides/ })).toHaveCount(0);
  });

  test("a dungeon guide gets no WoWF Guides link, since the site only covers raids", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/dungeons/deadmines/");
    await expect(page.getByRole("link", { name: /WoWF Guides/ })).toHaveCount(0);
  });
});

test.describe("soft-reserve sheet boss links", () => {
  test("a linked officer can mark and undo a kill without losing draft picks or signing in again", async ({
    page,
    site,
  }) => {
    site.signIn(OFFICER);
    await page.goto(`/softres/sheet/?id=${SOFTRES_SHEET.code}`);
    await expect(page.locator("#identity-signed-in")).toContainText("Wanderer#1234");
    await expect(page.getByRole("link", { name: "Sign in with Battle.net" })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Not you?" })).toHaveCount(0);
    const item = page.locator('.softres-item-btn[data-item-id="278202"]');
    const disclosure = page.getByRole("button", { name: "Bandalar", exact: true });
    await item.click();
    await page.getByRole("button", { name: "Mark Bandalar down" }).click();
    await expect(page.locator("#boss-progress")).toHaveText("1 of 2 bosses down");
    await expect(page.locator("#picks-chips")).toContainText("Dreampiercer");
    await expect(item).toBeHidden();
    await expect(page.locator('.softres-item-btn[data-item-id="278271"]')).toBeVisible();
    await disclosure.click();
    await expect(item).toBeVisible();
    await expect(page.locator("#boss-progress")).toHaveText("1 of 2 bosses down");
    await page.reload();
    await expect(disclosure).toHaveAttribute("aria-expanded", "false");
    await expect(item).toBeHidden();
    await page.getByRole("button", { name: "Undo Bandalar kill" }).click();
    await expect(page.locator("#boss-progress")).toHaveText("0 of 2 bosses down");
    await expect(item).toBeVisible();
  });

  test("a matched boss gets a Guide link and a Video link when its stop has a clip", async ({ page, site }) => {
    site.signIn(null);
    await page.goto(`/softres/sheet/?id=${SOFTRES_SHEET.code}`);
    await page.waitForLoadState("networkidle");

    const bandalarGroup = page.locator(".softres-boss-group", { has: page.getByRole("heading", { name: "Bandalar" }) });
    await expect(page.getByRole("link", { name: "Sign in with Battle.net" })).toBeVisible();
    await page.getByRole("button", { name: "Advanced mode" }).click();
    await expect(page.locator(".boss-toggle")).toHaveCount(0);
    const guideLink = bandalarGroup.getByRole("link", { name: "Guide" });
    await expect(guideLink).toHaveAttribute("href", "/raid-guides/hyjal-summit/#stop-1");

    // The Video link now deep-links to the same stop, where the clip itself lives, instead of opening YouTube.
    const videoLink = bandalarGroup.getByRole("link", { name: /Video/ });
    await expect(videoLink).toHaveAttribute("href", "/raid-guides/hyjal-summit/#stop-1");
  });
});

test("a long fight reads as a list of moments, not a wall of text", async ({ page }, testInfo) => {
  await page.goto("/raid-guides/barrow-deeps/");
  const umbrinoth = page.locator("article[data-spread]").filter({ has: page.locator("h2", { hasText: "Umbrinoth" }) });
  await page.goto(`/raid-guides/barrow-deeps/#${await umbrinoth.getAttribute("id")}`);
  await expect(umbrinoth.locator(".fight-calls dt")).toHaveCount(8);
  // Spells we have an id for are still linked inside the list.
  await expect(page.locator('.fight-calls a[href*="spell="]').first()).toBeAttached();
  // No paragraph above the mechanics runs past a few lines.
  for (const text of await page.locator("article .stat-summary").allTextContents()) {
    expect(text.trim().length, text).toBeLessThan(290);
  }
  await umbrinoth.locator(".spread-top").screenshot({ path: testInfo.outputPath("calls.png"), scale: "css" });
});
