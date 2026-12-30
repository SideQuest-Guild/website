// The pull review page's replay, scrubber and panels, the AI coach's pending -> done polling, and the recent-pulls
// list's night grouping. Uses the Deepscar Matriarch fixture (PULL_DETAIL/PULLS_LIST, e2e/data.ts), built so its
// avoidable damage matches Barrow Deeps' real raid guide ability ("Stalagmite Upheaval", local://pull-review-contract.md).
import { MEMBER, PULL_DETAIL, PULL_DETAIL_PUG, PULL_LEADERBOARD, PULLS_LIST, PULLS_PUG_LIST } from "./data";
import { expect, test } from "./fixtures";

const header = (...words: number[]) => Buffer.from(new Uint32Array(words).buffer);

// A triangle that moves sideways during Cast. No idle motion: pixel changes isolate the replay clock.
function castModel(external = false) {
  const bin = Buffer.from(new Float32Array([-1, 0, 0, 1, 0, 0, 0, 2, 0, 0, 1, 0, 0, 0, 1, 0, 0]).buffer);
  const json = JSON.stringify({
    asset: { version: "2.0" },
    scene: 0,
    scenes: [{ nodes: [0] }],
    nodes: [{ mesh: 0 }],
    meshes: [{ primitives: [{ attributes: { POSITION: 0 }, material: 0 }] }],
    materials: [{ doubleSided: true }],
    buffers: [{ byteLength: bin.length, uri: external ? "/not-embedded.bin" : undefined }],
    bufferViews: [
      { buffer: 0, byteLength: 36 },
      { buffer: 0, byteOffset: 36, byteLength: 8 },
      { buffer: 0, byteOffset: 44, byteLength: 24 },
    ],
    accessors: [
      { bufferView: 0, componentType: 5126, count: 3, type: "VEC3", min: [-1, 0, 0], max: [1, 2, 0] },
      { bufferView: 1, componentType: 5126, count: 2, type: "SCALAR", min: [0], max: [1] },
      { bufferView: 2, componentType: 5126, count: 2, type: "VEC3" },
    ],
    animations: [
      {
        name: "Cast",
        samplers: [{ input: 1, output: 2 }],
        channels: [{ sampler: 0, target: { node: 0, path: "translation" } }],
      },
    ],
  });
  const chunk = Buffer.from(json.padEnd(Math.ceil(json.length / 4) * 4));
  return Buffer.concat([
    header(0x46546c67, 2, 28 + chunk.length + bin.length, chunk.length, 0x4e4f534a),
    chunk,
    header(bin.length, 0x004e4942),
    bin,
  ]);
}

test.describe("rotation helper", () => {
  test("a missed healing check has a direct route to advice even before the Companion upgrade", async ({
    page,
    site,
  }) => {
    site.signIn(null);
    await page.route("**/api/characters/nox-zul", (route) =>
      route.fulfill({
        json: {
          slug: "nox-zul",
          class: "shaman",
          sheet: { talents: [{ name: "Restoration", points: 40 }], gear: [] },
        },
      }),
    );
    await page.goto(`/pulls/pull/?id=${PULL_DETAIL.id}`);
    const heal = page.locator("#pull-analysis-healers");
    const button = heal.getByRole("button", { name: "Rotation helper for Nox Zul" });
    await expect(button).toHaveClass(/rotation-short/);
    await button.press("Enter");
    await expect(heal).toContainText("450 HPS below");
    await expect(heal).toContainText("no player cast history");
    await expect(heal).toContainText("Latest Battle.net profile, not this pull");
    await expect(heal).toContainText("Chain Heal");
    await expect(heal.getByText("Sim DPS alternatives")).toHaveCount(0);
    await button.click();
    await expect(heal.locator(".pull-rotation")).toBeHidden();
    await button.click();
    await expect(heal.locator("select option:checked")).toContainText("Restoration healer");
    expect(await heal.evaluate((el) => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
  });

  test("player rankings show the top 5 of each role until expanded", async ({ page, site }) => {
    site.signIn(null);
    const pull = structuredClone(PULL_DETAIL);
    pull.review!.analysis!.players = Array.from({ length: 8 }, (_, i) => ({
      ...PULL_DETAIL.review!.analysis!.players[0]!,
      unit: 100 + i, // nobody in the log, so no recorded tanking changes their role
      name: `Raider ${i + 1}`,
      role: "dps" as const,
      dps: 900 - i * 100,
    }));
    await page.route(`**/api/pulls/${pull.id}`, (route) => route.fulfill({ json: pull }));
    await page.route(`**/api/pulls/${pull.id}/parses`, (route) => route.fulfill({ status: 404, json: {} }));
    await page.goto(`/pulls/pull/?id=${pull.id}`);
    const rows = page.locator("#pull-analysis-dps .pull-analysis-row");
    await expect(rows).toHaveCount(5);
    await expect(rows.first()).toContainText("Raider 1");
    const more = page.locator("#pull-analysis-dps-more");
    await expect(more).toHaveText("Show all 8");
    await expect(page.locator("#pull-analysis-healers-more")).toBeHidden();
    await more.press("Enter");
    await expect(rows).toHaveCount(8);
    await expect(more).toHaveAttribute("aria-expanded", "true");
    await expect(more).toBeFocused();
    await more.click();
    await expect(rows).toHaveCount(5);
  });

  test("no column in a DPS, healing or ranking row covers another at any window size", async ({ page, site }) => {
    site.signIn(null);
    const parse = { url: "https://forever.warcraftlogs.com/", this_kill: 100, best: 100, kills: 1 };
    await page.route("**/api/pulls/*/warcraftlogs", (route) =>
      route.fulfill({
        json: [
          { unit: 0, slug: "coffee", metric: "dps", ...parse },
          { unit: 1, slug: "nox-zul", metric: "hps", ...parse },
        ],
      }),
    );
    // Every column the Characters table can have, at its widest.
    const pull = structuredClone(PULL_DETAIL);
    for (const unit of pull.summary.units.filter(({ kind }) => kind === "player")) {
      unit.gear = [1, 2, 3, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18].map((slot) => [slot, 1000 + slot, 0]);
      unit.talents = [[1, 101, 5]];
    }
    pull.summary.player_casts = [{ t: 1000, unit: 0, spell_id: 1, spell: "Sinister Strike" }];
    pull.character_slugs = {
      [pull.summary.units[0]!.guid]: "coffee",
      [pull.summary.units[1]!.guid]: "nox-zul",
    };
    await page.route(`**/api/pulls/${pull.id}`, (route) => route.fulfill({ json: pull }));
    await page.goto(`/pulls/pull/?id=${pull.id}`);
    await expect(page.locator(".report-rows .report-parse").first()).toBeVisible();
    await expect(page.locator("#report-characters .report-gears").first().locator("a")).toHaveCount(17);
    await expect(page.locator('#report-characters [data-label="Healthstones"]').first()).toBeAttached();
    await expect(page.locator("#pull-analysis-dps .rotation-trigger").first()).toBeVisible();
    await expect(page.locator("#report-damage > li").first()).toBeVisible();
    // The rows change layout by the content column's width, so step through every breakpoint.
    for (let width = 340; width <= 1540; width += 20) {
      await page.setViewportSize({ width, height: 900 });
      const covered = await page.evaluate(() =>
        [...document.querySelectorAll(".pull-analysis-row, .report-row, #report-fights > li")].flatMap((row) => {
          const cells = [...row.children].map((cell) => cell.getBoundingClientRect()).filter((box) => box.width > 0);
          return cells.some((a, i) =>
            cells
              .slice(i + 1)
              .some(
                (b) =>
                  Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1 &&
                  Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1,
              ),
          )
            ? [row.textContent?.replace(/\s+/g, " ").trim()]
            : [];
        }),
      );
      expect(covered, `at ${width}px`).toEqual([]);
      const spill = await page.evaluate(() => {
        const table = document.querySelector("#report-characters")!;
        return table.getBoundingClientRect().right - table.parentElement!.getBoundingClientRect().right;
      });
      expect(spill, `Characters past its panel at ${width}px`).toBeLessThanOrEqual(1);
    }
  });

  test("logged player casts, missing talents and DPS comparisons stay separate from other players", async ({
    page,
    site,
  }, info) => {
    site.signIn(MEMBER);
    const pull = structuredClone(PULL_DETAIL);
    const player = pull.summary.units[0]!;
    player.gear = [
      [16, 1234, 0],
      [18, 4321, 0],
    ];
    const ranks = [5, 5, 5, 5, 5, 5, 1, 5, 5, 5, 5];
    player.talents = ranks.map((rank, i) => [i + 1, 101 + i, rank]);
    const nodes = ranks.map((rank, i) => ({ id: i + 1, name: `Talent ${i}`, row: 1, requires: null, max_rank: rank }));
    const trees = [
      {
        name: "Combat",
        nodes: [...nodes.slice(0, 7), { id: 20, name: "Aggression", row: 1, requires: null, max_rank: 3 }],
      },
      { name: "Assassination", nodes: nodes.slice(7) },
      { name: "Subtlety", nodes: [] },
    ];
    pull.summary.player_casts = [
      { t: 1000, unit: 0, spell_id: 1, spell: "Sinister Strike" },
      { t: 1500, unit: 1, spell_id: 2, spell: "Chain Heal" },
      { t: 7000, unit: 0, spell_id: 1, spell: "Sinister Strike" },
    ];
    const dps = pull.review!.analysis!.players[0]!;
    dps.dps = 300;
    dps.verdict = "short";
    await page.route(`**/api/pulls/${pull.id}`, (route) => route.fulfill({ json: pull }));
    await page.route("**/api/talents/rogue", (route) => route.fulfill({ json: { class: "rogue", trees } }));
    await page.route("**/api/items/1234", (route) =>
      route.fulfill({ json: { name: "Blade of Testing", item_subclass: "Sword" } }),
    );
    // Battle.net doesn't list every Forever item; Wowhead does.
    await page.route("**/api/items/4321", (route) => route.fulfill({ status: 404, json: { detail: "No item 4321" } }));
    await page.route("https://nether.wowhead.com/forever/tooltip/item/4321", (route) =>
      route.fulfill({
        json: { name: "Wand of Forgotten Wails", quality: 4 },
        headers: { "access-control-allow-origin": "*" },
      }),
    );
    let runs = 0;
    await page.route(`**/api/pulls/${pull.id}/rotation/0`, (route) => {
      expect(route.request().method()).toBe("POST");
      runs++;
      return route.fulfill({
        json: {
          baseline: 350,
          label: "As logged",
          duration: 120,
          iterations: 500,
          notes: [],
          alternatives: [
            { label: "Combat swords", dps: 411.5, changes: ["Aggression 0 → 3"], noise: false },
            { label: "Swap opener", dps: 351, changes: [], noise: true },
          ],
        },
      });
    });
    // A cast can be clicked before the floor map and replay are ready, especially on the live site.
    const { promise: guideReady, resolve: releaseGuide } = Promise.withResolvers<void>();
    await page.route("**/raid-guides/data.json", async (route) => {
      await guideReady;
      await route.fallback();
    });
    await page.goto(`/pulls/pull/?id=${pull.id}`);
    const chart = page.locator("#pull-analysis-dps");
    await chart.getByRole("button", { name: "Rotation helper for Coffee" }).click();
    await expect(chart).toContainText("150 DPS below");
    await expect(chart).toContainText("Sinister Strike ×2");
    await expect(chart).not.toContainText("Chain Heal");
    await expect(chart).toContainText("Aggression (0/3)");
    await expect(chart).toContainText("Blade of Testing");
    await expect(chart).toContainText("Wand of Forgotten Wails");
    expect(runs).toBe(0);
    await chart.getByRole("button", { name: "Sim DPS alternatives" }).click();
    await expect(chart).toContainText("+61.5 DPS");
    await expect(chart).toContainText("Within noise");
    await chart.getByText("Changes", { exact: true }).click();
    await expect(chart.getByText("Aggression 0 → 3")).toBeVisible();
    expect(await chart.evaluate((el) => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
    await info.attach("Expanded comparison", { body: await chart.screenshot(), contentType: "image/png" });
    await chart.getByRole("button", { name: "Replay 0:01" }).click();
    releaseGuide();
    await expect(page.locator("#pull-time")).toHaveText("0:01 / 0:12");
    await chart.getByText("2 recorded casts").click();
    await chart.getByRole("button", { name: /0:07.*Sinister Strike/ }).click();
    await expect(page.locator("#pull-time")).toHaveText("0:07 / 0:12");
    expect(runs).toBe(1);
  });
});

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
    await page.clock.install({ time: new Date("2026-01-01T00:00:00Z") });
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
    // Sample the start of the lead-up before a slow WebGL frame can advance the clock.
    await page.clock.pauseAt(new Date("2026-01-01T00:01:00Z"));
    await page.locator("#pull-lead").click();
    await expect(page.locator("#pull-play-btn")).toHaveAttribute("aria-label", "Pause");
    await expect(page.locator("#pull-time")).toHaveText("0:04 / 0:12");
    await page.locator('[data-speed="4"]').click();
    await page.clock.resume();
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
    pull.summary.damage_taken.push({
      unit: 0,
      spell_id: 1,
      spell: "Melee",
      source_npc_id: 10184,
      hits: 9,
      amount: 900,
    });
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
            analysis: { tanks: [], healers: [1], dps: [], players: [], callouts: [], targets: null },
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
    await expect(page.locator("#report-damage li")).toHaveCount(2);
    await expect(page.locator("#report-damage li", { hasText: "Nox Zul" })).toContainText("40,500");
    await expect(page.locator("#report-healing li", { hasText: "Nox Zul" })).toContainText("15,500");
  });

  test("a view picked while the replay is loading opens once it's ready", async ({ page, site }) => {
    site.signIn(null);
    let guides = Promise.withResolvers<void>();
    await page.route("**/raid-guides/data.json", async (route) => {
      await guides.promise;
      await route.continue();
    });
    await page.goto(`/pulls/pull/?id=${PULL_DETAIL.id}`);
    const threeD = page.locator('[data-view="3d"]');
    await threeD.click();
    const supported = await page.evaluate(() => !!document.createElement("canvas").getContext("webgl2"));
    await expect(page.locator("#pull-scene-note")).toHaveText("Loading 3D room…");
    guides.resolve();
    if (supported) await expect(page.locator("#pull-scene")).toBeVisible();
    else await expect(page.locator("#pull-scene-note")).toContainText("WebGL 2");

    // Wide screens open in 3D on their own, unless 2D was picked first.
    guides = Promise.withResolvers<void>();
    await page.reload();
    await page.locator('[data-view="2d"]').click();
    guides.resolve();
    await expect(page.locator("#pull-map-note")).not.toBeEmpty();
    await expect(page.locator(".pull-director")).not.toHaveAttribute("inert");
    await expect(threeD).toHaveAttribute("aria-pressed", "false");
    await expect(page.locator("#pull-scene")).toBeHidden();
  });

  test("Onyxia: a crowded raid returns to the same markers after dispersing, orbiting or inspecting a stack", async ({
    page,
    site,
  }, info) => {
    site.signIn(null);
    const pull = structuredClone(PULL_DETAIL);
    const s = pull.summary;
    pull.encounter_name = s.encounter.name = "Onyxia";
    Object.assign(s.units[2]!, { name: "Onyxia", npc_id: 10184 });
    s.deaths = [];
    s.interrupts = [];
    s.enemy_casts = [];
    s.tracks.units[2] = [[0, -21, -216, 100]];
    for (let i = 0; i < 40; i++) {
      const index = i < 2 ? i : s.units.length;
      if (i >= 2) {
        s.units.push({ ...s.units[i % 2]!, name: `Raider ${i}`, guid: `Player-1-${10000 + i}` });
      }
      const x = -21 + (i % 8) * 2;
      const y = -222 - Math.floor(i / 8) * 2;
      s.tracks.units[index] = [
        [0, x, y, 100],
        [1200, x + ((i % 3) - 1) * 9, y + ((i % 5) - 2) * 6, 100],
        [2400, x, y, 100],
      ];
    }
    await page.route(`**/api/pulls/${pull.id}`, (route) => route.fulfill({ json: pull }));
    await page.goto(`/pulls/pull/?id=${pull.id}`);
    await page.locator('[data-view="3d"]').click();
    if (!(await page.evaluate(() => !!document.createElement("canvas").getContext("webgl2")))) return;
    await expect(page.locator("#pull-scene")).toBeVisible();
    const spread = page.getByRole("button", { name: "Spread markers" });
    await expect(spread).toHaveAttribute("aria-pressed", "false");
    const canvas = page.locator("#pull-replay-canvas");
    const pixels = () => canvas.evaluate((el: HTMLCanvasElement) => el.toDataURL());
    const crowd = await pixels();
    const seek = page.locator("#pull-scrubber");
    for (let t = 25; t <= 200; t += 25) {
      await seek.fill(String(t));
      if (t === 100) expect((await pixels()) === crowd).toBe(false);
    }
    expect((await pixels()) === crowd).toBe(true);
    await canvas.press("d");
    await canvas.press("a");
    expect((await pixels()) === crowd).toBe(true);
    const frame = page.locator(".pull-replay-wrap");
    if (process.env.PULL_SHOTS)
      await frame.screenshot({ path: `${process.env.PULL_SHOTS}/${info.project.name}-stack.png` });
    await spread.click();
    expect((await pixels()) === crowd).toBe(false);
    if (process.env.PULL_SHOTS)
      await frame.screenshot({ path: `${process.env.PULL_SHOTS}/${info.project.name}-spread.png` });
    await spread.click();
    expect((await pixels()) === crowd).toBe(true);
    await expect(page.locator("#pull-scrubber")).toHaveValue("200");
    await page.locator('[data-view="2d"]').click();
    await expect(spread).toBeHidden();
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

  test("Mycosis follows each carrier, then leaves a stationary pool at the dispel target", async ({
    page,
    site,
  }, info) => {
    site.signIn(null);
    const pull = structuredClone(PULL_DETAIL);
    const s = pull.summary;
    pull.encounter_name = s.encounter.name = s.units[2]!.name = "Ancient of Decay";
    s.units[2]!.npc_id = 250076;
    s.enemy_casts = [];
    s.interrupts = [];
    s.deaths = [];
    s.debuff_windows = [
      { t: 2000, end: 3500, unit: 1, spell_id: 42, spell: "Mycosis" },
      { t: 2000, end: 4500, unit: 0, spell_id: 42, spell: "Mycosis" },
    ];
    s.dispels = [
      { t: 3500, source: 0, target: 1, spell_id: 4987, spell: "Cleanse", extra_spell_id: 42, extra_spell: "Mycosis" },
    ];
    // Walk east after the cleanse. Keep the dispeller well to the east throughout.
    for (const row of s.tracks.units[1]!) {
      row[2] = -3800 - Math.max(0, row[0] - 3500) * 0.002;
    }
    await page.route(`**/api/pulls/${pull.id}`, (route) => route.fulfill({ json: pull }));
    await page.goto(`/pulls/pull/?id=${pull.id}`);
    await page.locator("#pull-kind").selectOption("debuff");
    await page.locator("#pull-find").fill("Mycosis");
    const effects = page.locator("#pull-effects");
    const canvas = page.locator("#pull-replay-canvas");
    const shot = async (name: string) => {
      if (process.env.PULL_SHOTS)
        await page
          .locator(".pull-director")
          .screenshot({ path: `${process.env.PULL_SHOTS}/${info.project.name}-${name}.png` });
    };
    await expect(effects.locator("button")).toHaveCount(0);
    await page.locator('#pull-timeline [data-kind="debuff"]').first().click();
    await expect(effects.locator("button")).toHaveText(["Nox Zul · Mycosis", "Coffee · Mycosis"]);
    await effects.getByText("Coffee").click();
    await expect(page.locator("#pull-focus")).toHaveValue("0");
    await page.locator('[data-view="2d"]').click();
    await shot("carriers");
    await page.locator('#pull-timeline [data-kind="dispel"]').click();
    await expect(page.locator("#pull-moment")).toContainText("Coffee dispels with Cleanse");
    await expect(page.locator("#pull-focus")).toHaveValue("1");
    await expect(effects.locator('[data-effect="pool"]')).toHaveText("Nox Zul · Mycosis pool");
    await expect(effects.locator('[data-effect="debuff"]')).toHaveText("Coffee · Mycosis");
    const scrubber = page.locator("#pull-scrubber");
    await scrubber.fill("400");
    await expect(effects.locator("button")).toHaveCount(1);
    // Find the bright rim in the actual floor pixels, not an internal renderer coordinate.
    const rim = () =>
      canvas.evaluate((el: HTMLCanvasElement) => {
        const pixels = el.getContext("2d")!.getImageData(0, 0, el.width, el.height).data;
        let left = el.width,
          right = 0;
        for (let i = 0; i < pixels.length; i += 4) {
          if (
            pixels[i]! < 205 ||
            pixels[i]! > 226 ||
            pixels[i + 1]! < 247 ||
            pixels[i + 2]! < 100 ||
            pixels[i + 2]! > 132
          )
            continue;
          const x = (i / 4) % el.width;
          left = Math.min(left, x);
          right = Math.max(right, x);
        }
        return right ? (left + right) / (2 * el.width) : null;
      });
    const start = await rim();
    expect(start).not.toBeNull();
    expect(start!).toBeLessThan(0.5);
    await scrubber.fill("800");
    expect(await rim()).toBeCloseTo(start!, 1);
    await shot("pool-floor");
    await page.locator('[data-view="3d"]').click();
    if (await page.evaluate(() => !!document.createElement("canvas").getContext("webgl2"))) {
      await expect(page.locator("#pull-scene")).toBeVisible();
      await shot("pool-room");
      await page.locator("#pull-scene").dispatchEvent("webglcontextlost");
      await expect(page.locator("#pull-scene")).toBeHidden();
      expect(await rim()).toBeCloseTo(start!, 1);
    }
    await scrubber.fill("1000");
    await expect(effects.locator("button")).toHaveCount(0);
    expect(await rim()).toBeNull();
    await scrubber.fill("250");
    await expect(effects.locator('[data-effect="debuff"]')).toHaveCount(2);
    await expect(effects.locator('[data-effect="pool"]')).toHaveCount(0);
  });

  test("a local boss model rewinds on the fight clock and rejects external resources", async ({ page, site }) => {
    site.signIn(null);
    const pull = structuredClone(PULL_DETAIL);
    const s = pull.summary;
    pull.encounter_name = s.encounter.name = s.units[2]!.name = "Ancient of Decay";
    s.units[2]!.npc_id = 250076;
    const cast = { source: 2, spell_id: 42, spell: "Putrefaction", target: null };
    s.enemy_casts = [
      { ...cast, t: 3000, event: "start" },
      { ...cast, t: 6000, event: "success" },
    ];
    s.interrupts = [];
    s.deaths = [];
    // No actor moves; the only change in the WebGL pixels must be the pose and its shadow.
    for (const track of Object.values(s.tracks.units)) track.splice(1);
    await page.route(`**/api/pulls/${pull.id}`, (route) => route.fulfill({ json: pull }));
    await page.goto(`/pulls/pull/?id=${pull.id}`);
    await page.locator("#pull-focus").selectOption("2");
    await page.locator('[data-view="3d"]').click();
    if (!(await page.evaluate(() => !!document.createElement("canvas").getContext("webgl2")))) {
      await expect(page.locator("#pull-scene-note")).toContainText("WebGL 2");
      return;
    }
    await expect(page.locator("#pull-scene-note")).toContainText("Illustrative terrain");
    await expect(page.locator("#pull-model-link")).toHaveAttribute("href", "/raid-guides/hyjal-summit/#stop-2-model");
    const file = page.locator("#pull-model-file");
    const status = page.locator("#pull-model-status");
    const external: string[] = [];
    page.on("request", (request) => {
      if (request.url().endsWith("/not-embedded.bin")) external.push(request.url());
    });
    await file.setInputFiles({ name: "external.glb", mimeType: "model/gltf-binary", buffer: castModel(true) });
    await expect(status).toContainText("self-contained");
    expect(external).toEqual([]);
    await file.setInputFiles({ name: "cast.glb", mimeType: "model/gltf-binary", buffer: castModel() });
    await expect(status).toContainText("cast.glb · Local to this tab");
    const follow = page.getByRole("button", { name: "Follow boss" });
    await follow.click();
    await expect(follow).toHaveAttribute("aria-pressed", "true");
    const scrubber = page.locator("#pull-scrubber");
    const pose = async (value: string) => {
      await scrubber.fill(value);
      return scrubber.evaluate((input) => {
        const gl = document.querySelector<HTMLCanvasElement>("#pull-scene")!.getContext("webgl2")!;
        // Read synchronously on redraw, before the compositor clears the drawing buffer.
        input.dispatchEvent(new Event("input"));
        const w = Math.floor(gl.drawingBufferWidth / 2),
          h = Math.floor(gl.drawingBufferHeight / 2);
        const pixels = new Uint8Array(w * h * 4);
        gl.readPixels(w >> 1, h >> 1, w, h, gl.RGBA, gl.UNSIGNED_BYTE, pixels);
        return pixels.reduce((sum, channel) => sum + channel, 0);
      });
    };
    const rest = await pose("200");
    const casting = await pose("375");
    expect(casting).not.toBe(rest);
    expect(await pose("200")).toBe(rest);
    expect(await pose("375")).toBe(casting);
    await page.emulateMedia({ reducedMotion: "reduce" });
    expect(await pose("200")).toBe(await pose("375"));
    await page.locator("#pull-clear-model").click();
    await expect(page.locator("#pull-clear-model")).toBeHidden();
    expect(await pose("375")).not.toBe(rest);
    await page.locator('[data-view="2d"]').click();
    await expect(scrubber).toHaveAttribute("aria-valuetext", "0:04.500 of 0:12.000");
    await expect(page.locator("#pull-focus")).toHaveValue("2");
  });

  test("a damaged arena keeps the standard 3D room and selected moment", async ({ page, site }) => {
    site.signIn(null);
    const pull = structuredClone(PULL_DETAIL);
    pull.encounter_name = pull.summary.encounter.name = pull.summary.units[2]!.name = "Ancient of Decay";
    delete pull.summary.units[2]!.npc_id;
    await page.route(`**/api/pulls/${pull.id}`, (route) => route.fulfill({ json: pull }));
    await page.route("**/*.glb", (route) => route.fulfill({ body: "invalid GLB" }));
    await page.goto(`/pulls/pull/?id=${pull.id}`);
    await page.locator("#pull-scrubber").fill("500");
    await page.locator('[data-view="3d"]').click();
    if (!(await page.evaluate(() => !!document.createElement("canvas").getContext("webgl2")))) {
      await expect(page.locator("#pull-scene-note")).toContainText("WebGL 2");
      return;
    }
    await expect(page.locator("#pull-scene-note")).toContainText("Illustrative room");
    await expect(page.locator("#pull-scene")).toBeVisible();
    await expect(page.locator("#pull-time")).toHaveText("0:06 / 0:12");
  });

  test("legacy Mycosis dispels need a recorded target position, not a cast or debuff total", async ({ page, site }) => {
    site.signIn(null);
    const pull = structuredClone(PULL_DETAIL);
    const s = pull.summary;
    pull.encounter_name = s.encounter.name = s.units[2]!.name = "Ancient of Decay";
    s.debuffs = [{ unit: 1, spell_id: 42, spell: "Mycosis", count: 2, uptime_ms: 5000 }];
    s.tracks.units[1] = s.tracks.units[1]!.slice(6);
    const cleanse = {
      t: 1000,
      source: 0,
      target: 1,
      spell_id: 4987,
      spell: "Cleanse",
      extra_spell_id: 42,
      extra_spell: "Mycosis",
    };
    s.dispels = [
      cleanse,
      { ...cleanse, t: 4000, extra_spell: "Rotting Breath", extra_spell_id: 21 },
      { ...cleanse, t: 5000 },
    ];
    await page.route(`**/api/pulls/${pull.id}`, (route) => route.fulfill({ json: pull }));
    await page.goto(`/pulls/pull/?id=${pull.id}`);
    await page.locator("#pull-kind").selectOption("debuff");
    await expect(page.locator("#pull-coverage")).toContainText("no debuff start times");
    const rows = page.locator("#pull-timeline button");
    await expect(rows).toHaveCount(3);
    await rows.first().click();
    await expect(page.locator("#pull-moment")).toContainText("Position unknown");
    await expect(page.locator("#pull-effects button")).toHaveCount(0);
    await rows.nth(1).click();
    await expect(page.locator("#pull-effects button")).toHaveCount(0);
    await rows.last().click();
    await expect(page.locator("#pull-effects button")).toHaveText("Nox Zul · Mycosis pool");
  });

  test("Battalion commanders logged as adds can be followed independently", async ({ page, site }, info) => {
    site.signIn(null);
    const pull = structuredClone(PULL_DETAIL);
    const s = pull.summary;
    pull.encounter_name = s.encounter.name = "Time-Lost Battalion";
    pull.zone = s.encounter.zone = "Hyjal Summit";
    for (const track of Object.values(s.tracks.units)) for (const row of track) row[4] = 2981;
    s.units[2]!.name = "Vaelorian";
    delete s.units[2]!.npc_id;
    for (const name of ["Basaltus", "Astraea", "Archer"]) {
      const index = s.units.length;
      s.units.push({ name, kind: "npc", guid: `Creature-${index}`, max_hp: 5000 });
      s.tracks.units[index] = s.tracks.units[2]!.map(([t, x, y, hp]) => [t, x + (index - 2) * 3, y + 5, hp]);
    }
    await page.route(`**/api/pulls/${pull.id}`, (route) => route.fulfill({ json: pull }));
    await page.goto(`/pulls/pull/?id=${pull.id}`);
    const focus = page.locator("#pull-focus");
    await expect(focus.locator("option").filter({ hasText: "· Boss" })).toHaveText([
      "Vaelorian · Boss",
      "Basaltus · Boss",
      "Astraea · Boss",
    ]);
    await expect(page.locator("#pull-model-link")).toBeHidden();
    await expect(page.locator("#pull-map-note")).toContainText("Battalion camp");
    await page.locator('[data-view="2d"]').click();
    await page.locator("#pull-scrubber").fill("500");
    const sample = () =>
      page.locator("#pull-replay-canvas").evaluate((el: HTMLCanvasElement) => {
        const ctx = el.getContext("2d")!;
        const span = Math.min(el.width, el.height);
        return Array.from(ctx.getImageData(el.width / 2 - span * 0.24, el.height / 2 - span * 0.16, 4, 4).data);
      });
    const camp = await sample();
    await page.locator("#pull-map-toggle-btn").click();
    expect(await sample()).not.toEqual(camp);
    await page.locator("#pull-map-toggle-btn").click();
    expect(await sample()).toEqual(camp);
    await page.locator('[data-view="3d"]').click();
    if (!(await page.evaluate(() => !!document.createElement("canvas").getContext("webgl2")))) return;
    await expect(page.locator("#pull-scene")).toBeVisible();
    if (process.env.PULL_SHOTS)
      await page
        .locator(".pull-director")
        .screenshot({ path: `${process.env.PULL_SHOTS}/${info.project.name}-battalion.png` });
    await focus.selectOption({ label: "Basaltus · Boss" });
    await page.getByRole("button", { name: "Follow boss" }).click();
    await focus.selectOption({ label: "Astraea · Boss" });
    await expect(page.locator("#pull-follow")).toHaveAttribute("aria-pressed", "true");
    await expect(page.locator("#pull-load-model")).toBeVisible();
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
    await expect(page.locator("#pull-model-link")).toBeHidden();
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
    await page.route("**/api/game/classes", (r) =>
      r.fulfill({ json: [{ class: "rogue", icon_url: icon, specs: [] }] }),
    );
    await page.goto(`/pulls/pull/?id=${pull.id}`);
    const first = page.locator("#report-damage li").first();
    await expect(first).toContainText("Coffee");
    await expect(first).toContainText("3,500");
    await expect(first.locator(".class-icon")).toBeVisible();
    await expect(page.locator("#report-healing li")).toHaveCount(1);
    await expect(page.locator("#report-healing li")).toContainText("1,250");
    await expect(page.locator("#report-damage li")).toHaveCount(10);
    await page.getByRole("button", { name: "Show all 40" }).click();
    await expect(page.locator("#report-damage li")).toHaveCount(40);
    await expect(page.locator(".pull-death")).toHaveCount(6);
    await page.getByRole("button", { name: "Show all 39" }).click();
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
    // Even a slow WebGL frame between key presses must not add wall time to the one-second steps.
    await page.clock.install({ time: new Date("2026-01-01T00:00:00Z") });
    await page.goto(`/pulls/pull/?id=${PULL_DETAIL.id}`);
    await page.waitForLoadState("networkidle");
    await page.clock.pauseAt(new Date("2026-01-01T00:01:00Z"));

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
    await expect(page.locator("#pull-model-link")).toHaveAttribute("href", "/raid-guides/barrow-deeps/#stop-1-model");
    await expect(page.locator("#pull-class-key .role-dps")).toHaveText("DPS");
  });
});

test.describe("AI coach notes", () => {
  test("shows a calm pending state, then the headline once a poll finds it done", async ({ page, site }) => {
    site.signIn(null);
    const pendingDetail = { ...PULL_DETAIL, review_status: "pending" as const, review: null };
    await page.route("**/api/characters/nox-zul", (route) =>
      route.fulfill({ status: 404, json: { detail: "No profile" } }),
    );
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
    await expect(page.locator("#pull-replay-label")).toContainText("Nox Zul · Shaman");
    const meter = page.locator("#pull-analysis-chamber");
    await meter.getByRole("button", { name: "Rotation helper for Nox Zul" }).click();
    await expect(meter).not.toContainText("450 HPS below");

    ready = true;
    await expect(meter).toContainText("450 HPS below", { timeout: 6000 });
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
  test("filters stay active when a new pull arrives and clearing restores every night", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.clock.install();
    let rows = PULLS_LIST.slice(1);
    await page.route("**/api/pulls?*", (route) => route.fulfill({ json: rows }));
    await page.goto("/pulls/");
    await page.getByRole("searchbox", { name: "Boss or raid" }).fill("deepscar");
    const result = page.getByLabel("Result", { exact: true });
    await result.selectOption("kill");
    await expect(page.locator("#pulls-count")).toContainText("No pulls match");
    await result.selectOption("wipe");
    const links = page.locator("#pulls-nights .pull-row-link");
    await expect(links).toHaveCount(1);
    rows = PULLS_LIST;
    await page.clock.fastForward(3100);
    await expect(links).toHaveCount(2);
    await expect(links.first()).toContainText("42% left");
    await page.getByRole("button", { name: "Clear filters" }).click();
    await expect(page.locator(".pull-night")).toHaveCount(2);
    await expect(links).toHaveCount(3);
  });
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
    await expect(nights.locator(".pull-row-link")).toHaveAttribute("href", `/pulls/pull/?id=${PULL_DETAIL.id}`);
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

  test("the My PUGs tab lists unlisted pick-up pulls and shows a by-link caution, not a 'private' claim", async ({
    page,
    site,
  }) => {
    site.signIn(MEMBER);
    await page.goto("/pulls/");
    await page.waitForLoadState("networkidle");
    await expect(page.locator("#pulls-pug-caution")).toBeHidden();
    await expect(page.locator(".pull-row", { hasText: "Elder Tangleclaw" })).not.toHaveCount(0);

    await page.getByRole("tab", { name: "My PUGs" }).click();
    const caution = page.locator("#pulls-pug-caution");
    await expect(caution).toBeVisible();
    await expect(caution).not.toContainText("private");
    await expect(caution).toContainText("link");
    await expect(page.locator(".pull-row")).toHaveCount(PULLS_PUG_LIST.length);
    await expect(page.locator(".pull-row-leaderboard").first()).toHaveAttribute(
      "href",
      `/pulls/leaderboard/?id=${PULL_DETAIL_PUG.id}&encounter=${encodeURIComponent(PULL_DETAIL_PUG.encounter_name)}`,
    );

    await page.getByRole("tab", { name: "Guild" }).click();
    await expect(page.locator("#pulls-pug-caution")).toBeHidden();
    await expect(page.locator(".pull-night")).toHaveCount(2);
  });
});

test.describe("parses and percentiles", () => {
  test("a colored percentile and PB mark sit next to DPS/HPS once parses load, scoped and non-official", async ({
    page,
    site,
  }) => {
    site.signIn(MEMBER);
    await page.goto(`/pulls/pull/?id=${PULL_DETAIL.id}`);
    await page.waitForLoadState("networkidle");

    const dpsRow = page.locator("#pull-analysis-dps .pull-analysis-row", { hasText: "Coffee" });
    const chip = dpsRow.locator(".pull-percentile");
    await expect(chip).toHaveText("82");
    await expect(chip).toHaveAttribute("data-tier", "blue");
    await expect(chip).toHaveAttribute("title", /SideQuest percentile: 82 .*not an official rank/);

    // Nox Zul's healing metric has fewer than 5 parses in scope: gray chip with an em dash, plus a PB mark.
    const healerRow = page.locator("#pull-analysis-healers .pull-analysis-row", { hasText: "Nox Zul" });
    const healerChip = healerRow.locator(".pull-percentile");
    await expect(healerChip).toHaveText("—");
    await expect(healerChip).toHaveAttribute("data-tier", "gray");
    await expect(healerRow.locator(".pull-pb")).toHaveText("PB");

    await expect(page.locator("#pull-leaderboard-link")).toHaveAttribute(
      "href",
      `/pulls/leaderboard/?id=${PULL_DETAIL.id}&encounter=${encodeURIComponent(PULL_DETAIL.encounter_name)}`,
    );
  });

  test("tank performance shows measured damage taken, survival, taunt casts and real mitigation, no threat score", async ({
    page,
    site,
  }) => {
    site.signIn(MEMBER);
    const pull = structuredClone(PULL_DETAIL);
    // The stored review missed the tank; the page works it out from the log.
    pull.review!.analysis!.tanks = [];
    pull.summary.damage_taken.push({
      unit: 0,
      spell_id: 1,
      spell: "Melee",
      source_npc_id: 259867,
      hits: 18,
      amount: 1800,
    });
    pull.summary.player_casts = [
      { t: 2000, unit: 0, spell_id: 871, spell: "Shield Wall" },
      { t: 9000, unit: 0, spell_id: 355, spell: "Taunt" },
      { t: 9000, unit: 0, spell_id: 355, spell: "Taunt" },
    ];
    pull.summary.totals[0]!.mitigation = { blocked: 4, resisted: 1, absorbed: 300, melee_hits: 18 };
    await page.route(`**/api/pulls/${pull.id}`, (route) => route.fulfill({ json: pull }));
    await page.goto(`/pulls/pull/?id=${pull.id}`);
    await page.waitForLoadState("networkidle");

    const chamber = page.locator("#pull-tanks-chamber");
    await expect(chamber).toBeVisible();
    await expect(chamber).toContainText("Coffee");
    await expect(page.locator("#pull-class-key .role-tank")).toHaveText("Tank");
    await expect(chamber).toContainText("Died at 0:08");
    await expect(chamber).toContainText("Taunt ×2");
    await expect(chamber).toContainText("Shield Wall ×1");
    await expect(chamber).toContainText("not a threat score");
    await expect(chamber.locator(".pull-tank-facts")).toContainText("2,700"); // damage_taken for unit 0
    await expect(chamber.locator(".pull-tank-facts")).toContainText("300"); // absorbed
  });

  test("a PUG link shows parses and tanks without the guild coach", async ({ page, site }) => {
    site.signIn(null);
    const pull = structuredClone(PULL_DETAIL_PUG);
    pull.summary.units[0]!.spec_id = 1491;
    pull.summary.totals[0]!.mitigation = { blocked: 420, resisted: 0, absorbed: 90, melee_hits: 12 };
    pull.summary.damage_taken.push({
      unit: 0,
      spell_id: 1,
      spell: "Melee",
      source_npc_id: 259867,
      hits: 12,
      amount: 1200,
    });
    await page.route(`**/api/pulls/${pull.id}`, (route) => route.fulfill({ json: pull }));
    await page.goto(`/pulls/pull/?id=${pull.id}`);
    await expect(page.locator("#pull-analysis-dps .pull-percentile")).toHaveText("82");
    await expect(page.locator("#pull-analysis-healers")).toContainText("1,250 HPS");
    await expect(page.locator("#h-pull-tanks")).toHaveText("Tank performance");
    await expect(page.locator("#pull-tank-cards")).toContainText("420");
  });

  test("a pull where nobody took melee hits hides the tank chamber", async ({ page, site }) => {
    site.signIn(MEMBER);
    const pull = structuredClone(PULL_DETAIL);
    pull.review = null;
    pull.review_status = "skipped";
    await page.route(`**/api/pulls/${pull.id}`, (route) => route.fulfill({ json: pull }));
    await page.goto(`/pulls/pull/?id=${pull.id}`);
    await page.waitForLoadState("networkidle");
    await expect(page.locator("#pull-tanks-chamber")).toBeHidden();
  });
});

test.describe("encounter leaderboard", () => {
  test("signed-out visitors see an explanation, not the board", async ({ page, site }) => {
    site.signIn(null);
    await page.goto(`/pulls/leaderboard/?id=${PULL_DETAIL.id}&encounter=${PULL_DETAIL.encounter_name}`);
    await page.waitForLoadState("networkidle");
    await expect(page.locator("#board-gate")).toBeVisible();
    await expect(page.locator("#board-gate-message")).toContainText("Sign in with Discord");
    await expect(page.locator("#board-body")).toBeHidden();
  });

  test("a non-uploader on a PUG pull sees a plain explanation instead of the board", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.route(`**/api/pulls/${PULL_DETAIL_PUG.id}/leaderboard`, (route) =>
      route.fulfill({ status: 404, json: { detail: "No such pull" } }),
    );
    await page.goto(`/pulls/leaderboard/?id=${PULL_DETAIL_PUG.id}&encounter=${PULL_DETAIL_PUG.encounter_name}`);
    await page.waitForLoadState("networkidle");
    await expect(page.locator("#board-gate-message")).toContainText("uploaded this PUG pull");
  });

  test("ranks by the chosen metric, filters by class/spec, and opens a player's progression", async ({
    page,
    site,
  }) => {
    site.signIn(MEMBER);
    await page.goto(`/pulls/leaderboard/?id=${PULL_DETAIL.id}&encounter=${PULL_DETAIL.encounter_name}`);
    await page.waitForLoadState("networkidle");

    await expect(page.locator("#board-scope-note")).toHaveText(
      `Guild · ${PULL_LEADERBOARD.kills} kills · Best per player and spec`,
    );
    const rows = page.locator("#board-rows .pull-board-row");
    await expect(rows).toHaveCount(2); // the two players with a damage parse (Coffee, Miradon); Nox Zul has none
    await expect(rows.nth(0)).toContainText("Coffee"); // 5600 DPS beats Miradon's 4900

    await page.getByLabel("Class", { exact: true }).selectOption("hunter");
    await expect(rows).toHaveCount(1);
    await expect(rows.first()).toContainText("Miradon");

    await page.getByLabel("Class", { exact: true }).selectOption("");
    await page.getByLabel("Metric", { exact: true }).selectOption("hps");
    await expect(rows).toHaveCount(1);
    await expect(rows.first()).toContainText("Nox Zul");

    await rows.first().locator("summary").click();
    await expect(rows.first().locator(".pull-board-value")).toBeInViewport();
    await expect(rows.first().locator(".pull-board-name")).toBeInViewport();
    await expect(rows.first().locator(".pull-progression-point")).toHaveCount(
      PULL_LEADERBOARD.players[2]!.healing!.history.length,
    );
    await expect(rows.first()).toContainText("Personal best: 1,300");
  });
});
