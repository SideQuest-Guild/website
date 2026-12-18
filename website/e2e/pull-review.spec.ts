// The pull review page's replay, scrubber and panels, the AI coach's pending -> done polling, and the recent-pulls
// list's night grouping. Uses the Deepscar Matriarch fixture (PULL_DETAIL/PULLS_LIST, e2e/data.ts), built so its
// avoidable damage matches Barrow Deeps' real raid guide ability ("Stalagmite Upheaval", local://pull-review-contract.md).
import { MEMBER, PULL_DETAIL, PULLS_LIST } from "./data";
import { expect, test } from "./fixtures";

test.describe("pull review replay", () => {
  test("the canvas draws a non-blank floor and dots, and scrubbing moves the clock", async ({ page, site }) => {
    site.signIn(null); // a pull review is public, shareable to PUGs
    await page.goto(`/pulls/pull/?id=${PULL_DETAIL.id}`);
    await page.waitForLoadState("networkidle");
    await expect(page.locator("#pull-content")).toBeVisible();

    const canvas = page.locator("#pull-replay-canvas");
    await expect(canvas).toBeVisible();
    const hasPixels = await canvas.evaluate((el: HTMLCanvasElement) => {
      const ctx = el.getContext("2d");
      if (!ctx || el.width === 0 || el.height === 0) {
        return false;
      }
      const { data } = ctx.getImageData(0, 0, el.width, el.height);
      for (let i = 3; i < data.length; i += 4) {
        if (data[i] > 0) {
          return true; // some pixel has non-zero alpha: the floor/units drew something
        }
      }
      return false;
    });
    expect(hasPixels, "the replay canvas never drew anything").toBe(true);

    await expect(page.locator("#pull-time")).toHaveText("0:00 / 0:12");
    const scrubber = page.locator("#pull-scrubber");
    await scrubber.fill("500"); // halfway through the 12 s pull
    await scrubber.dispatchEvent("input");
    await expect(page.locator("#pull-time")).toHaveText("0:06 / 0:12");
  });

  test("ranked hits seek to the survivor, step through simultaneous hits and replay the lead-up", async ({
    page,
    site,
  }, testInfo) => {
    site.signIn(null);
    const pull = structuredClone(PULL_DETAIL);
    const hit = { unit: 1, source: 2, spell_id: 1302987, spell: "Stalagmite Upheaval", amount: 650 };
    pull.summary.damage_hits = {
      total: 53,
      hits: [
        ...Array.from({ length: 48 }, (_, i) => ({
          ...hit,
          t: i * 120,
          spell: "Rime Slam",
          amount: 20 + ((i * 101) % 410),
        })),
        { ...hit, t: 6725, amount: 975 },
        { ...hit, t: 6725, unit: 0 },
        { ...hit, t: 7000, unit: 0, amount: 220, spell: "Rime Slam" },
        { ...hit, t: 8000, unit: 0, amount: 900 },
        { ...hit, t: 11000, source: null },
      ],
    };
    await page.route(`**/api/pulls/${pull.id}`, (r) => r.fulfill({ json: pull }));
    await page.goto(`/pulls/pull/?id=${pull.id}`);
    await page.locator("#pull-ranked").click();
    const rows = page.locator("#pull-timeline button");
    await expect(rows.first()).toContainText("Nox Zul");
    await expect(rows.first()).toContainText("975");
    await expect(page.locator("#pull-event-count")).toHaveText("1–40 of 53");
    await rows.first().click();
    await expect(page.locator("#pull-focus")).toHaveValue("1");
    const moment = page.locator("#pull-moment");
    await expect(moment).toContainText("0:06.725");
    await expect(moment).toContainText("83% of max HP");
    await expect(page.locator("#pull-scrubber")).toHaveAttribute("aria-valuetext", "0:06.725 of 0:12.000");
    await expect(page.locator("#pull-time")).toHaveText("0:06.725 / 0:12");
    const director = page.locator(".pull-director");
    await expect.poll(() => director.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1);
    if (process.env.PULL_SHOTS) {
      await page.evaluate(() => document.fonts.ready);
      await page
        .locator(".pull-replay-chamber")
        .screenshot({ path: `${process.env.PULL_SHOTS}/${testInfo.project.name}.png` });
    }
    await page.locator("#pull-event-next").click();
    await expect(moment).toContainText("Coffee");
    await expect(moment).toContainText("0:06.725");
    await page.locator("#pull-event-prev").click();
    await expect(moment).toContainText("Nox Zul");
    await page.locator("#pull-lead").click();
    await expect(page.locator("#pull-play-btn")).toHaveAttribute("aria-label", "Pause");
    await expect(page.locator("#pull-time")).toHaveText("0:04 / 0:12");
    await page.locator('[data-speed="4"]').click();
    await expect(page.locator("#pull-play-btn")).toHaveAttribute("aria-label", "Play");
    await expect(moment).toContainText("0:06.725");
    await expect(moment).toContainText("Nox Zul");
    await page.locator("#pull-later").click();
    await expect(page.locator("#pull-event-count")).toHaveText("41–53 of 53");
    await page.locator("#pull-find").fill("coffee");
    await expect(rows).toHaveCount(3);
    await page.locator("#pull-find").fill("missing spell");
    await expect(page.locator("#pull-timeline")).toContainText("No matching events");
    await expect(page.locator("#pull-event-next")).toBeDisabled();
  });

  test("older uploads: snap to recap spikes, filter utility and drag across the HP track", async ({ page, site }) => {
    site.signIn(null);
    await page.goto(`/pulls/pull/?id=${PULL_DETAIL.id}`);
    await expect(page.locator("#pull-coverage")).toContainText("only records individual hits in death recaps");
    const range = page.locator("#pull-wave");
    const width = await range.evaluate((el) => el.clientWidth);
    await range.click({ position: { x: (width * 7) / 12, y: 76 } });
    await expect(page.locator("#pull-moment")).toContainText("Rime Slam");
    await expect(page.locator("#pull-moment")).toContainText("220");
    await range.dragTo(range, {
      sourcePosition: { x: width * 0.75, y: 20 },
      targetPosition: { x: width * 0.25, y: 20 },
    });
    await expect(page.locator("#pull-scrubber")).toHaveAttribute("aria-valuetext", /^0:0(?:2\.9|3\.0)/);
    await page.locator("#pull-scrubber").press("ArrowRight");
    await expect(page.locator("#pull-scrubber")).toHaveAttribute("aria-valuetext", /^0:0(?:3\.9|4\.0)/);
    await page.locator("#pull-kind").selectOption("interrupt");
    await expect(page.locator("#pull-timeline button")).toHaveCount(1);
    await page.locator("#pull-timeline button").click();
    await expect(page.locator("#pull-moment")).toContainText("Nox Zul interrupts Stalagmite Upheaval");
    await expect(page.locator("#pull-focus")).toHaveValue("1");
    await page.locator("#pull-ranked").click();
    await expect(page.locator("#pull-timeline button")).toHaveCount(2);
  });

  test("guide pins give the fight context without claiming calibration", async ({ page, site }) => {
    site.signIn(null);
    await page.goto(`/pulls/pull/?id=${PULL_DETAIL.id}`);
    await expect(page.locator("#pull-map-note")).toContainText("Approximate map placement");
    await expect(page.locator("#pull-map-note a")).toContainText("Santiago Reyes");
    const map = page.locator("#pull-map-toggle-btn");
    await map.click();
    await expect(map).toHaveText("Fit to pull");
    await map.click();
    await expect(map).toHaveText("Whole map");
  });

  test("Onyxia: preserve time and tank class across cameras and credit totems to their caster", async ({
    page,
    site,
  }) => {
    site.signIn(null);
    const pull = structuredClone(PULL_DETAIL);
    pull.encounter_name = pull.summary.encounter.name = "Onyxia";
    pull.summary.units[0]!.spec_id = 1491;
    Object.assign(pull.summary.units[2]!, { name: "Onyxia", npc_id: 10184 });
    for (const track of Object.values(pull.summary.tracks.units)) {
      for (const row of track) {
        row[1] -= 1271;
        row[2] += 3594;
        row.length = 4;
      }
    }
    pull.summary.deaths = [];
    for (const name of ["Magma Totem IV", "Unknown"]) {
      const unit = pull.summary.units.length;
      pull.summary.units.push({ name, kind: "pet", owner: 1, guid: `Creature-${unit}`, max_hp: 5 });
      pull.summary.totals.push({ unit, damage_done: 1000, healing_done: 250, overhealing: 0, damage_taken: 0 });
    }
    await page.route(`**/api/pulls/${pull.id}`, (route) =>
      route.fulfill({
        json: {
          ...pull,
          review: {
            ...pull.review,
            analysis: { tanks: [0], healers: [1], dps: [], players: [], callouts: [], targets: null },
          },
        },
      }),
    );
    await page.goto(`/pulls/pull/?id=${pull.id}`);
    await expect(page.locator("#pull-map-note")).toContainText("Onyxia");
    await expect(page.locator("#pull-class-key")).toContainText("Warrior");
    await expect(page.locator("#pull-class-key .role-tank")).toHaveText("Tank");
    await expect(page.locator("#pull-class-key .role-healer")).toHaveText("Healer");
    await page.locator("#pull-focus").selectOption("1");
    await expect(page.locator("#pull-replay-label")).toHaveText("Nox Zul · Shaman · Healer");
    await page.locator("#pull-focus").selectOption("0");
    await expect(page.locator("#pull-replay-label")).toHaveText("Coffee · Warrior · Tank");
    await page.locator("#pull-scrubber").fill("500");
    const canvas = page.locator("#pull-replay-canvas");
    const pixels = () => canvas.evaluate((c: HTMLCanvasElement) => c.toDataURL());
    await page.locator('[data-view="2d"]').click();
    const flat = await pixels();
    await page.locator('[data-view="3d"]').click();
    const supported = await page.evaluate(() => !!document.createElement("canvas").getContext("webgl2"));
    if (supported) {
      await expect(page.locator("#pull-scene")).toBeVisible();
      const raised = await pixels();
      expect(raised !== flat).toBe(true);
      await canvas.dragTo(canvas, { sourcePosition: { x: 20, y: 30 }, targetPosition: { x: 110, y: 85 } });
      expect((await pixels()) !== raised).toBe(true);
      await page.locator("#pull-reset").click();
      expect((await pixels()) === raised).toBe(true);
      await canvas.press("d");
      expect((await pixels()) !== raised).toBe(true);
    } else {
      await expect(page.locator("#pull-scene-note")).toContainText("WebGL 2");
      await expect(page.locator('[data-view="2d"]')).toHaveAttribute("aria-pressed", "true");
    }
    await expect(page.locator("#pull-time")).toHaveText("0:06 / 0:12");
    await page.getByRole("tab", { name: "All", exact: true }).click();
    const rows = page.locator("#pull-totals li");
    await expect(rows).toHaveCount(2);
    const shaman = rows.filter({ hasText: "Nox Zul" });
    await expect(shaman).toContainText("40,500");
    await expect(shaman).toContainText("15,500");
  });

  test("Del'lynar opens the positioning guide and follows a tracked player without losing the timeline", async ({
    page,
    site,
  }, info) => {
    site.signIn(null);
    const pull = structuredClone(PULL_DETAIL);
    pull.encounter_name = pull.summary.encounter.name = pull.summary.units[2]!.name = "Del'lynar Songwood";
    delete pull.summary.units[2]!.npc_id;
    await page.route(`**/api/pulls/${pull.id}`, (route) => route.fulfill({ json: pull }));
    await page.goto(`/pulls/pull/?id=${pull.id}`);
    await expect(page.locator("#pull-explainer")).toHaveAttribute(
      "href",
      "https://wowfguides.com/barrow-deeps/#dellynar-step-pos",
    );
    await page.locator("#pull-scrubber").fill("500");
    await page.locator("#pull-focus").selectOption("1");
    await page.locator('[data-view="3d"]').click();
    if (!(await page.evaluate(() => !!document.createElement("canvas").getContext("webgl2")))) {
      await expect(page.locator("#pull-scene-note")).toContainText("WebGL 2");
      return;
    }
    const room = page.locator("#pull-scene");
    await expect(room).toBeVisible();
    await expect(page.locator("#pull-scene-note")).toContainText("Illustrative");
    // The overlay alone isn't evidence of a rendered room. Read the GL frame synchronously before compositing.
    const rendered = await room.evaluate((canvas: HTMLCanvasElement) => {
      const gl = canvas.getContext("webgl2")!;
      document.getElementById("pull-reset")!.click();
      const pixel = new Uint8Array(4);
      const colors = new Set<number>();
      for (let i = 1; i <= 12; i++) {
        gl.readPixels(
          Math.floor((canvas.width * i) / 13),
          Math.floor(canvas.height / 2),
          1,
          1,
          gl.RGBA,
          gl.UNSIGNED_BYTE,
          pixel,
        );
        colors.add(pixel[0]! * 65536 + pixel[1]! * 256 + pixel[2]!);
      }
      return colors.size;
    });
    expect(rendered).toBeGreaterThan(3);
    const frame = page.locator(".pull-replay-wrap");
    const overview = await frame.screenshot();
    const expand = page.locator("#pull-expand");
    if (info.project.name === "desktop" && (await expand.isVisible())) {
      const height = (await frame.boundingBox())!.height;
      await expand.click();
      await expect(expand).toHaveText("Exit full screen");
      await expect.poll(async () => (await frame.boundingBox())!.height).toBeGreaterThan(height);
      if (process.env.PULL_SHOTS) await page.screenshot({ path: `${process.env.PULL_SHOTS}/full.png` });
      await expand.click();
      await expect(expand).toHaveText("Full screen");
      await expect.poll(async () => (await frame.boundingBox())!.height).toBe(height);
    }
    const follow = page.locator("#pull-follow");
    await follow.click();
    await expect(follow).toHaveAttribute("aria-pressed", "true");
    expect((await frame.screenshot()).equals(overview)).toBe(false);
    if (process.env.PULL_SHOTS) {
      await frame.screenshot({ path: `${process.env.PULL_SHOTS}/${info.project.name}-follow.png` });
      await follow.click();
      await page
        .locator(".pull-replay-chamber")
        .screenshot({ path: `${process.env.PULL_SHOTS}/${info.project.name}-room.png` });
    }
    await page.locator('[data-view="2d"]').click();
    await expect(room).toBeHidden();
    await expect(page.locator("#pull-focus")).toHaveValue("1");
    await expect(page.locator("#pull-time")).toHaveText("0:06 / 0:12");
  });

  test("Hyjal keeps the selected moment on graphics context loss", async ({ page, site }, info) => {
    site.signIn(null);
    const pull = structuredClone(PULL_DETAIL);
    pull.encounter_name = pull.summary.encounter.name = pull.summary.units[2]!.name = "The Wild King";
    delete pull.summary.units[2]!.npc_id;
    await page.route(`**/api/pulls/${pull.id}`, (route) => route.fulfill({ json: pull }));
    await page.goto(`/pulls/pull/?id=${pull.id}`);
    await expect(page.locator("#pull-explainer")).toHaveAttribute("href", "https://wowfguides.com/");
    await page.locator("#pull-scrubber").fill("500");
    await page.locator("#pull-focus").selectOption("1");
    await page.locator('[data-view="3d"]').click();
    if (!(await page.evaluate(() => !!document.createElement("canvas").getContext("webgl2")))) {
      await expect(page.locator("#pull-scene-note")).toContainText("WebGL 2");
      return;
    }
    const room = page.locator("#pull-scene");
    await expect(room).toBeVisible();
    if (process.env.PULL_SHOTS) {
      await page
        .locator(".pull-replay-wrap")
        .screenshot({ path: `${process.env.PULL_SHOTS}/${info.project.name}-hyjal.png` });
    }
    await room.dispatchEvent("webglcontextlost");
    await expect(room).toBeHidden();
    await expect(page.locator("#pull-scene-note")).toContainText("3D interrupted");
    await expect(page.locator('[data-view="2d"]')).toHaveAttribute("aria-pressed", "true");
    await expect(page.locator("#pull-focus")).toHaveValue("1");
    await expect(page.locator("#pull-time")).toHaveText("0:06 / 0:12");
  });

  test("WebGL unavailable leaves the floor, player selection and scrubber usable", async ({ page, site }) => {
    site.signIn(null);
    await page.addInitScript(() => {
      HTMLCanvasElement.prototype.getContext = new Proxy(HTMLCanvasElement.prototype.getContext, {
        apply(target, canvas, args) {
          return args[0] === "webgl2" ? null : Reflect.apply(target, canvas, args);
        },
      });
    });
    await page.goto(`/pulls/pull/?id=${PULL_DETAIL.id}`);
    await page.locator("#pull-focus").selectOption("1");
    await page.locator('[data-view="3d"]').click();
    await expect(page.locator("#pull-scene-note")).toContainText("WebGL 2");
    await expect(page.locator("#pull-scene")).toBeHidden();
    await expect(page.locator("#pull-replay-label")).toContainText("Nox Zul");
    await page.locator("#pull-scrubber").fill("500");
    await expect(page.locator("#pull-time")).toHaveText("0:06 / 0:12");
    await page.locator("#pull-map-toggle-btn").click();
    await expect(page.locator("#pull-map-toggle-btn")).toHaveText("Fit to pull");
  });

  test("raid rankings switch metrics and keep late deaths reachable", async ({ page, site }) => {
    site.signIn(null);
    const pull = structuredClone(PULL_DETAIL);
    const { units, deaths, totals } = pull.summary;
    for (let i = 0; i < 38; i++) {
      const unit = units.push({ ...units[0]!, guid: `Player-extra-${i}`, name: `Player ${i}` }) - 1;
      totals.push({ ...totals[0]!, unit, damage_done: 12000 - i, healing_done: 0 });
      deaths.push({ ...deaths[0]!, t: 8150 + i * 50, unit });
    }
    await page.route(`**/api/pulls/${pull.id}`, (r) => r.fulfill({ json: pull }));
    const icon =
      "data:image/svg+xml,%3Csvg%20xmlns='http://www.w3.org/2000/svg'%20width='26'%20height='26'%3E%3Ccircle%20cx='13'%20cy='13'%20r='9'/%3E%3C/svg%3E";
    await page.route("**/api/game/classes", (r) => r.fulfill({ json: [{ class: "rogue", icon_url: icon }] }));
    await page.goto(`/pulls/pull/?id=${pull.id}`);
    const first = page.locator("#pull-totals li").first();
    await expect(first).toContainText("Coffee");
    await expect(first).toContainText("3,500");
    await expect(first.locator(".class-icon")).toBeVisible();
    await page.getByRole("tab", { name: "Heals" }).click();
    await expect(first).toContainText("Nox Zul");
    await expect(first).toContainText("1,250");
    await expect(page.locator("#pull-totals li")).toHaveCount(1);
    await page.getByRole("tab", { name: "Heals" }).press("ArrowRight");
    await expect(page.getByRole("tab", { name: "All", exact: true })).toHaveAttribute("aria-selected", "true");
    await page.getByRole("button", { name: "Show all 40 entries" }).click();
    await expect(page.locator("#pull-totals li")).toHaveCount(40);
    await expect(page.locator(".pull-death")).toHaveCount(5);
    await page.getByRole("button", { name: "Show all 39 deaths" }).click();
    const last = page.locator(".pull-death").last();
    await expect(last).toContainText("Player 37");
    await last.locator("summary").click();
    await expect(last.locator(".pull-death-recap")).toContainText("Rime Slam");
    await last.locator(".pull-death-jump").click();
    await expect(page.locator("#pull-time")).toHaveText("0:07 / 0:12");
  });

  test("an unmapped fight keeps the replay usable without a whole map", async ({ page, site }) => {
    site.signIn(null);
    await page.route("**/raid-guides/data.json", (route) => route.fulfill({ json: { raids: [], arenas: [] } }));
    await page.goto(`/pulls/pull/?id=${PULL_DETAIL.id}`);
    await expect(page.locator("#pull-map-note")).toContainText("No room map");
    await expect(page.locator("#pull-map-toggle-btn")).toBeHidden();
    await page.locator("#pull-focus").selectOption("1");
    await expect(page.locator("#pull-replay-label")).toContainText("Shaman");
  });

  test("space plays/pauses, arrow keys step, [ and ] change speed", async ({ page, site }) => {
    site.signIn(null);
    await page.goto(`/pulls/pull/?id=${PULL_DETAIL.id}`);
    await page.waitForLoadState("networkidle");

    const playBtn = page.locator("#pull-play-btn");
    await expect(playBtn).toHaveAttribute("aria-label", "Play");
    await page.keyboard.press("Space");
    await expect(playBtn).toHaveAttribute("aria-label", "Pause");
    await page.keyboard.press("Space");
    await expect(playBtn).toHaveAttribute("aria-label", "Play");

    await expect(page.locator("#pull-time")).toHaveText("0:00 / 0:12");
    await page.keyboard.press("ArrowRight");
    await expect(page.locator("#pull-time")).toHaveText("0:01 / 0:12");
    await page.keyboard.press("ArrowLeft");
    await expect(page.locator("#pull-time")).toHaveText("0:00 / 0:12");

    await expect(page.locator('[data-speed="1"]')).toHaveClass(/is-active/);
    await page.keyboard.press("]");
    await expect(page.locator('[data-speed="2"]')).toHaveClass(/is-active/);
    await page.keyboard.press("[");
    await expect(page.locator('[data-speed="1"]')).toHaveClass(/is-active/);
  });

  test("clicking a death jumps the scrubber to 3 seconds before it", async ({ page, site }) => {
    site.signIn(null);
    await page.goto(`/pulls/pull/?id=${PULL_DETAIL.id}`);
    await page.waitForLoadState("networkidle");

    await page.locator(".pull-death-jump", { hasText: "0:08" }).click();
    // The one death is at t=8000ms; 3s before it is 0:05.
    await expect(page.locator("#pull-time")).toHaveText("0:05 / 0:12");
    const value = Number(await page.locator("#pull-scrubber").inputValue());
    expect(Math.abs(value - Math.round((5000 / 12000) * 1000))).toBeLessThanOrEqual(1);
  });

  test("a death tick on the scrubber timeline also jumps to 3 seconds before it", async ({ page, site }) => {
    site.signIn(null);
    await page.goto(`/pulls/pull/?id=${PULL_DETAIL.id}`);
    await page.waitForLoadState("networkidle");

    await page.locator(".pull-tick-death").click();
    await expect(page.locator("#pull-time")).toHaveText("0:05 / 0:12");
  });
});

test.describe("avoidable damage", () => {
  test("matches a damage row to the raid guide's ability and labels it", async ({ page, site }) => {
    site.signIn(null);
    await page.goto(`/pulls/pull/?id=${PULL_DETAIL.id}`);
    await page.waitForLoadState("networkidle");

    await expect(page.locator("#pull-avoidable-note")).toContainText("Per the raid guide");
    await expect(page.locator("#pull-avoidable")).toContainText("Stalagmite Upheaval");
    await expect(page.locator("#pull-guide-link")).toHaveAttribute("href", "/raid-guides/barrow-deeps/#stop-1");
  });
});

test.describe("AI coach notes", () => {
  test("shows a calm pending state, then the headline once a poll finds it done", async ({ page, site }) => {
    site.signIn(null);
    const pendingDetail = { ...PULL_DETAIL, review_status: "pending" as const, review: null };
    // Keep the response pending through preload and player selection, regardless of browser speed.
    let ready = false;
    await page.route(`**/api/pulls/${PULL_DETAIL.id}`, (route) =>
      route.fulfill({ json: ready ? PULL_DETAIL : pendingDetail }),
    );

    await page.goto(`/pulls/pull/?id=${PULL_DETAIL.id}`);
    await page.waitForLoadState("networkidle");
    await expect(page.locator("#pull-coach-pending")).toHaveText("New pull found. Analyzing…");
    await expect(page.locator("#pull-coach-done")).toBeHidden();
    await page.locator("#pull-focus").selectOption("1");
    await expect(page.locator("#pull-replay-label")).toHaveText("Nox Zul · Shaman");

    ready = true;
    await expect(page.locator("#pull-coach-done")).toBeVisible({ timeout: 6000 });
    await expect(page.locator("#pull-coach-headline")).toHaveText(PULL_DETAIL.review!.headline);
    await expect(page.locator("#pull-coach-pending")).toBeEmpty();
    await expect(page.locator("#pull-replay-label")).toHaveText("Nox Zul · Shaman · Healer");
    await expect(page.locator("#pull-focus")).toHaveValue("1");
  });

  test("a kill shows how the boss went down instead of a plan for the next pull", async ({ page, site }) => {
    site.signIn(null);
    const kill = structuredClone(PULL_DETAIL);
    Object.assign(kill, { success: true, boss_hp_pct_end: 0, attempt: 3 });
    kill.summary.encounter.success = true;
    kill.review!.next_pull = ["Spread earlier"]; // a review saved before kills dropped the plan
    await page.route(`**/api/pulls/${PULL_DETAIL.id}`, (route) => route.fulfill({ json: kill }));

    await page.goto(`/pulls/pull/?id=${PULL_DETAIL.id}`);
    await expect(page.locator("#h-pull-coach")).toHaveText("Downed");
    const deaths = kill.summary.deaths.length;
    await expect(page.locator("#pull-kill-line")).toHaveText(
      `Deepscar Matriarch fell on attempt 3, in 0:12 with ${deaths} ${deaths === 1 ? "death" : "deaths"}.`,
    );
    await expect(page.locator("#pull-coach-headline")).toHaveText(kill.review!.headline);
    await expect(page.locator("#pull-coach-next-title")).toBeHidden();
    await expect(page.locator("#pull-coach-next")).toBeHidden();
  });
});

test.describe("recent pulls list", () => {
  test("signed-out visitors see an explanation, not the list", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/pulls/");
    await page.waitForLoadState("networkidle");
    await expect(page.locator("#pulls-gate")).toBeVisible();
    await expect(page.locator("#pulls-gate-message")).toContainText("Sign in with Discord");
    await expect(page.locator("#pulls-body")).toBeHidden();
  });

  test("the first upload appears on an open empty list and updates in place", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.clock.install();
    let rows: typeof PULLS_LIST = [];
    await page.route("**/api/pulls?*", (route) => route.fulfill({ json: rows }));
    await page.goto("/pulls/");
    const nights = page.locator("#pulls-nights");
    await expect(nights).toContainText("No pulls recorded yet");
    rows = [{ ...PULLS_LIST[0]!, review_status: "pending" }];
    await page.clock.fastForward(3100);
    await expect(nights).toContainText("New pull found. Analyzing…");
    await expect(nights.getByRole("link")).toHaveAttribute("href", `/pulls/pull/?id=${PULL_DETAIL.id}`);
    rows = [PULLS_LIST[0]!];
    await page.clock.fastForward(3100);
    await expect(nights.locator(".pull-row-badge")).toHaveText("AI notes");
    await expect(nights.locator(".pull-row")).toHaveCount(1);
  });

  test("members see pulls grouped by night, newest first, with an AI-notes badge", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.goto("/pulls/");
    await page.waitForLoadState("networkidle");
    await expect(page.locator("#pulls-body")).toBeVisible();

    const nights = page.locator(".pull-night");
    await expect(nights).toHaveCount(2);
    await expect(nights.nth(0)).toContainText("The Barrow Deeps");
    await expect(nights.nth(0).locator(".pull-row")).toHaveCount(2); // pull-deepscar-1 and pull-deepscar-0
    await expect(nights.nth(1).locator(".pull-row")).toHaveCount(1); // pull-elder-0

    const doneRow = nights.nth(1).locator(".pull-row", { hasText: "Elder Tangleclaw" });
    await expect(doneRow.locator(".pull-row-badge")).toHaveText("AI notes");
    expect(PULLS_LIST.find((p) => p.id === "pull-deepscar-0")?.review_status).toBe("skipped");
  });
});
