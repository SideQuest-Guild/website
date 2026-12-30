// The raid report on the pull page: a night's fights added together, class-colored bars, and what everyone wore.
import { MEMBER, PULL_DETAIL, PULL_NIGHT, PULLS_LIST, TALENTS_DRUID } from "./data";
import { expect, test } from "./fixtures";

const RAID: [name: string, spec: number][] = [
  ["Rookz", 1488],
  ["Outer", 1490],
  ["Cherul", 1488],
  ["Laguna", 1485],
  ["Thanos", 1487],
  ["Trazzyn", 1482],
  ["Protodermis", 1489],
  ["Rui", 1485],
  ["Maxi Longsurname", 1490],
  ["Ishina", 1491],
  ["Ratamahata", 1491],
  ["Warchief", 1487],
  ["Tah", 1484],
  ["Silverdevil", 1484],
  ["Jobie", 1489],
  ["Noc", 1486],
  ["Tekks", 1491],
  ["Fiil", 1486],
];
const HEALERS = new Set([11, 12, 13, 14]);

function raid() {
  const pull = structuredClone(PULL_DETAIL);
  const { summary } = pull;
  const boss = summary.units[2]!;
  const node = TALENTS_DRUID.trees[0]!.nodes[0]!;
  summary.units = RAID.map(([name, spec_id], i) => ({
    guid: `Player-1-${i}`,
    name,
    kind: "player" as const,
    spec_id,
    ilvl: 60 + (i % 4),
    max_hp: 5000,
    gear: Array.from(
      { length: 17 },
      (_, slot) => [slot + 1, 1000 + ((i * 7 + slot) % 40), 0] as [number, number, number],
    ),
    talents: spec_id === 1484 ? [[node.id, 1, 1] as [number, number, number]] : null,
  }));
  summary.units.push(boss);
  summary.tracks.units = {};
  summary.totals = RAID.map((_, i) => ({
    unit: i,
    damage_done: HEALERS.has(i) ? 4000 * i : 1_455_247 - i * 61_000,
    healing_done: HEALERS.has(i) ? 945_342 - (i - 11) * 170_000 : i * 2100,
    overhealing: 0,
    damage_taken: 20_000,
  }));
  summary.damage_taken = ["Auto Attack", "Abyssal Scream", "Moonfire", "Hurricane", "Gruesome Wail"].map(
    (spell, i) => ({
      unit: i,
      spell_id: i ? 1000 + i : 1,
      spell,
      source_npc_id: 1,
      hits: 40 - i,
      amount: 980_110 / (i * 3 + 1),
    }),
  );
  summary.player_casts = [
    { t: 100, unit: 12, spell_id: 17531, spell: "Restore Mana" },
    { t: 200, unit: 12, spell_id: 5, spell: "Major Healthstone" },
    { t: 300, unit: 12, spell_id: 6, spell: "Rejuvenation" },
  ];
  const [death] = summary.deaths;
  summary.deaths = [3, 8, 13].map((unit, i) => Object.assign(structuredClone(death!), { unit, t: 8000 + i * 900 }));
  pull.fight_ms = summary.encounter.fight_ms = 191_000;
  for (const unit of [15, 16]) {
    summary.damage_taken.push({ unit, spell_id: 1, spell: "Melee", source_npc_id: 1, hits: 200, amount: 90_000 });
  }
  pull.review!.analysis!.tanks = [15, 16];
  pull.review!.analysis!.healers = [...HEALERS];
  pull.review!.analysis!.dps = RAID.flatMap((_, i) => (HEALERS.has(i) || i === 15 || i === 16 ? [] : [i]));
  return pull;
}

test("ticking fights adds the night together, and the address keeps it", async ({ page, site }) => {
  site.signIn(null);
  await page.goto(`/pulls/pull/?id=${PULL_DETAIL.id}`);
  const fights = page.locator("#report-fights li");
  await expect(fights).toHaveCount(3);
  await expect(page.locator("#report-count")).toHaveText("1 of 3");
  const coffee = page.locator("#report-damage li", { hasText: "Coffee" });
  await expect(coffee).toContainText("42,000");
  await expect(coffee.locator("strong")).toHaveText("3,500");
  await expect(page.locator(".pull-death-jump")).toHaveText("0:08");

  await fights.filter({ hasText: "Tangleclaw" }).getByRole("checkbox").check();
  await expect(page.locator("#report-scope")).toHaveText("2 fights · 1 kill · 0:42");
  await expect(coffee).toContainText("102,000");
  await expect(coffee.locator("strong")).toHaveText("2,429"); // 102,000 over 42 seconds

  await page.getByRole("button", { name: "All", exact: true }).click();
  await expect(page).toHaveURL(/fights=all/);
  await expect(page.locator("#report-healing li").first()).toContainText("45,000");
  await expect(page.locator("#report-taken li", { hasText: "Rime Slam" })).toContainText("1,000");
  await expect(page.locator("#report-deaths li")).toHaveCount(2);
  await page.reload();
  await expect(page.locator("#report-count")).toHaveText("3 of 3");
  await expect(coffee).toContainText("111,000");

  await page.getByRole("button", { name: "Kills" }).click();
  await expect(page.locator("#report-scope")).toHaveText("Elder Tangleclaw · 0:30");
  await expect(page.locator("#report-deaths")).toHaveText("Nobody died.");
  await page.locator("#report-fights input:checked").uncheck();
  await expect(page.locator("#report-count"), "nothing ticked goes back to the open pull").toHaveText("1 of 3");
  await expect(page).not.toHaveURL(/fights=/);
  await expect(fights.first().getByRole("link")).toHaveAttribute("href", "/pulls/pull/?id=pull-deepscar-0");
});

test("short player names open the same character from the pull and the whole night", async ({ page, site }, info) => {
  site.signIn(null);
  const pull = structuredClone(PULL_DETAIL);
  const player = pull.summary.units[0]!;
  player.name = "Ophidia";
  pull.character_slugs = { [player.guid]: "ophidia-lock" };
  pull.summary.totals[0]!.healing_done = 1200;
  const night = structuredClone(PULL_NIGHT);
  const guest = { name: "Beast", character_slug: "beast-mode", character_class: "druid" as const };
  night[0]!.players.push({ ...guest, damage: 15000, healing: 0 });
  night[0]!.deaths.push({ ...guest, t: 5000, spell: "Rime Slam" });
  await page.route("**/api/pulls/*/night", (route) => route.fulfill({ json: night }));
  await page.route(`**/api/pulls/${pull.id}`, (route) => route.fulfill({ json: pull }));
  await page.goto(`/pulls/pull/?id=${pull.id}`);
  const href = "/characters/detail/?slug=ophidia-lock";
  const link = (id: string) => page.locator(`#${id}`).getByRole("link", { name: "Ophidia", exact: true });
  for (const id of ["report-damage", "report-healing", "pull-deaths", "report-group", "report-characters"]) {
    await expect(link(id)).toHaveAttribute("href", href);
  }
  await expect(page.locator("#report-taken a[href*='characters/detail']")).toHaveCount(0);
  await page.locator(".pull-death-blow").click();
  await expect(page.locator(".pull-death-recap")).toBeVisible();
  await page.getByRole("button", { name: "All", exact: true }).click();
  await expect(link("report-deaths")).toHaveAttribute("href", href);
  for (const id of ["report-damage", "report-deaths"]) {
    await expect(page.locator(`#${id}`).getByRole("link", { name: "Beast" })).toHaveAttribute(
      "href",
      "/characters/detail/?slug=beast-mode",
    );
  }
  await link("report-damage").focus();
  await page.locator(".report-panels").screenshot({ path: info.outputPath("linked-report.png") });
  await link("report-damage").click();
  await expect(page).toHaveURL((url) => url.pathname + url.search === href);
});

test("the graph runs the chosen fights end to end and says when an older log can only estimate", async ({
  page,
  site,
}) => {
  site.signIn(null);
  await page.goto(`/pulls/pull/?id=${PULL_DETAIL.id}`);
  const lines = page.locator("#report-plot .graph-line");
  const path = (series: string) => page.locator(`#report-plot [data-series="${series}"]`).getAttribute("d");
  await expect(lines).toHaveCount(3);
  await expect(page.locator("#report-plot")).toHaveAttribute(
    "aria-label",
    /over 0:12\. Damage peaks at 30,000, 0:02 in/,
  );
  await expect(page.locator("#report-graph-note")).toBeVisible();
  await expect(page.locator(".report-legend [data-series=healing]")).toBeHidden();
  expect(await path("healing")).toBe("");
  expect((await path("damage"))!.match(/M/g)).toHaveLength(1);

  await page.getByRole("button", { name: "All", exact: true }).click();
  await expect(page.locator(".graph-split")).toHaveCount(2);
  expect((await path("damage"))!.match(/M/g), "one line per fight, never joined across the gap").toHaveLength(2);
  await expect(page.locator(".report-legend [data-series=healing]")).toBeVisible();
  const box = (await page.locator("#report-plot").boundingBox())!;
  await page.locator("#report-plot").dispatchEvent("pointermove", { clientX: box.x + 48, clientY: box.y + 50 });
  await expect(page.locator("#report-readout")).toContainText("Deepscar Matriarch 0:02 1,000 damage3,000 healing");
  await page.getByRole("button", { name: "Kills" }).click();
  await expect(page.locator("#report-graph"), "that fight kept nothing over time").toBeHidden();
});

test("a PUG without coach's notes still knows who tanked and healed", async ({ page, site }) => {
  site.signIn(null);
  const pull = raid();
  pull.review = null;
  pull.review_status = "skipped";
  await page.route(`**/api/pulls/${pull.id}`, (route) => route.fulfill({ json: pull }));
  await page.goto(`/pulls/pull/?id=${pull.id}`);
  const group = page.locator("#report-group > div");
  await expect(group.locator("dt")).toHaveText(["Tanks 2", "Healers 4", "DPS 12"]);
  await expect(group.first()).toContainText("Tekks");
  await expect(page.locator("#report-ilvl")).toHaveText("Average item level 61.4");
});

test("a night moves to PUGs and back from the pull list", async ({ page, site }) => {
  site.signIn(MEMBER);
  let pug = false;
  const asked: unknown[] = [];
  await page.route("**/api/pulls/*/run", (route) => {
    pug = route.request().postDataJSON().pug;
    asked.push([new URL(route.request().url()).pathname, pug]);
    return route.fulfill({ json: { moved: 2, owners: ["Coffee"] } });
  });
  await page.route("**/api/pulls?*", (route) => route.fulfill({ json: pug ? PULLS_LIST.slice(2) : PULLS_LIST }));
  await page.goto("/pulls/");
  const nights = page.locator(".pull-night");
  await expect(nights).toHaveCount(2);
  await expect(nights.last().locator("[data-move]"), "somebody else's night").toHaveCount(0);
  await nights.first().getByRole("button", { name: "Move to PUGs" }).click();
  await expect(page.locator("#pulls-moved")).toContainText("Moved 2 pulls to Coffee's PUGs.");
  await expect(nights).toHaveCount(1);
  await page.getByRole("button", { name: "Undo" }).click();
  await expect(page.locator("#pulls-moved")).toContainText("the guild's raids");
  await expect(nights).toHaveCount(2);
  expect(asked).toEqual([
    [`/api/pulls/${PULL_DETAIL.id}/run`, true],
    [`/api/pulls/${PULL_DETAIL.id}/run`, false],
  ]);
});

test("the open pull still reports when the rest of the night can't load", async ({ page, site }) => {
  site.signIn(null);
  await page.route("**/api/pulls/*/night", (route) => route.fulfill({ body: "not the night" }));
  await page.goto(`/pulls/pull/?id=${PULL_DETAIL.id}&fights=all`);
  await expect(page.locator("#report-damage li")).toHaveCount(2);
  await expect(page.locator("#report-status")).toContainText("Couldn't load");
  await expect(page.locator("#report-presets")).toBeHidden();
});

test("a full raid fits: ranked bars, then everyone's gear, talents and potions", async ({ page, site }, info) => {
  site.signIn(MEMBER);
  const pull = raid();
  await page.route(`**/api/pulls/${pull.id}`, (route) => route.fulfill({ json: pull }));
  const icon =
    "data:image/svg+xml,%3Csvg%20xmlns='http://www.w3.org/2000/svg'%20width='28'%20height='28'%3E%3Crect%20width='28'%20height='28'%20fill='%23789'/%3E%3C/svg%3E";
  const qualities = ["RARE", "EPIC", "UNCOMMON"];
  // All but one: an item nobody can name still gets its slot.
  await page.route("**/api/pulls/*/gear", (route) =>
    route.fulfill({
      json: Array.from({ length: 39 }, (_, i) => ({
        item_id: 1000 + i,
        name: `Helm ${i}`,
        quality: qualities[i % 3],
        icon_url: icon,
      })),
    }),
  );
  await page.route("https://wow.zamimg.com/**", (route) => route.fulfill({ status: 404 }));
  await page.goto(`/pulls/pull/?id=${pull.id}`);
  await expect(page.locator("#report-damage li")).toHaveCount(10);
  await expect(page.locator("#report-damage li").first()).toHaveClass(/cls-rogue/);
  const table = page.locator("#report-characters");
  await table.scrollIntoViewIfNeeded();
  await expect(table.locator(".report-group th:first-child")).toHaveText(["Tanks", "Healers", "DPS"]);
  const druid = table.getByRole("row", { name: /^Tah/ });
  await expect(druid.locator(".report-gear")).toHaveCount(16); // the shirt stays out of it
  await expect(druid.locator(".report-talents")).toHaveText(/^1( \/ 0)+$/);
  await expect(druid.locator(".report-used")).toHaveText(["1", "1"]);
  await expect(table.getByRole("link", { name: "Helm 1", exact: true }).first()).toHaveClass(/q-epic/);
  await expect(table.locator('.report-gear[aria-label="Item 1039"]').first()).toBeVisible();
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(wide).toBeLessThanOrEqual(0);
  await page.evaluate(() => scrollTo({ top: 0, behavior: "instant" }));
  await page.screenshot({ path: info.outputPath("report.png"), fullPage: true, scale: "css" });
});

test("a wipe says what killed the raid, how, and who came without a flask", async ({ page, site, context }, info) => {
  site.signIn(MEMBER);
  const pull = raid();
  const { summary } = pull;
  pull.success = summary.encounter.success = false;
  pull.boss_hp_pct_end = summary.boss_hp_pct_end = 34;
  summary.units.push({ guid: "Creature-1", name: "Wild Spirit", kind: "npc", npc_id: 9, max_hp: 900 });
  const spirit = summary.units.length - 1;
  const [death] = summary.deaths;
  summary.deaths = [
    [3, "Melee"],
    [11, "Detonate"],
    [12, "Detonate"],
  ].map(([unit, spell], i) =>
    Object.assign(structuredClone(death!), {
      unit: unit as number,
      t: 120_000 + i * 50,
      killing_blow: { source: spirit, spell_id: 7, spell: spell as string, amount: 4000, overkill: 10 },
    }),
  );
  summary.boss_hp = [
    [0, 100],
    [119_000, 50],
  ];
  summary.debuff_windows = [{ unit: 3, spell_id: 8, spell: "Fixate", t: 110_000, end: 120_000 }];
  // Everyone has a flask, an elixir and food, except the first.
  summary.units.forEach((unit, i) => {
    if (unit.kind === "player") unit.buffs = i ? [17626, 17538, 1248406] : [];
  });
  await page.route(`**/api/pulls/${pull.id}`, (route) => route.fulfill({ json: pull }));
  await page.goto(`/pulls/pull/?id=${pull.id}`);
  const verdict = page.locator("#pull-verdict");
  await expect(verdict.getByRole("heading", { name: "What went wrong" })).toBeVisible();
  await expect(verdict.locator(".pull-verdict-headline")).toHaveText("A Wild Spirit killed Laguna, Warchief and Tah");
  await expect(verdict).toContainText("on pace for a kill at 4:00");
  await expect(verdict).toContainText("Laguna: Fixate for 10s");
  const ready = page.locator("#pull-readiness");
  await expect(ready).toContainText("No flask: Rookz");
  await ready.getByText("Everyone's buffs").click();
  await expect(ready.getByRole("row", { name: /^Outer/ })).toContainText("Titans");
  await expect(ready.getByRole("row", { name: /^Outer/ })).toContainText("Stamina");
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(wide).toBeLessThanOrEqual(0);
  await verdict.getByRole("button", { name: "Replay 2:00" }).click();
  await expect(page.locator("#pull-time")).toContainText("1:57"); // three seconds before, to see it coming
  if (info.project.name === "desktop") {
    await context.grantPermissions(["clipboard-read", "clipboard-write"]);
    await verdict.getByRole("button", { name: "Copy for Discord" }).click();
    await expect(verdict.getByRole("status")).toHaveText("Copied. Paste it in Discord.");
    expect(await page.evaluate(() => navigator.clipboard.readText())).toContain("**No flask:** Rookz");
  }
});

test("a pull from an older Companion says its buffs weren't sent", async ({ page, site }) => {
  site.signIn(MEMBER);
  await page.goto(`/pulls/pull/?id=${PULL_DETAIL.id}`);
  await expect(page.locator("#pull-readiness")).toContainText("uploaded without buffs");
});

test("everyone's Warcraft Logs percentile for this kill sits beside their gear", async ({ page, site }) => {
  site.signIn(MEMBER);
  const pull = raid();
  pull.success = true;
  const slug = (unit: number) => RAID[unit]![0].toLowerCase();
  pull.character_slugs = Object.fromEntries(RAID.map((_, unit) => [`Player-1-${unit}`, slug(unit)]));
  await page.route(`**/api/pulls/${pull.id}`, (route) => route.fulfill({ json: pull }));
  // The night's other kill numbers its players differently, and Outer sat it out.
  const other = structuredClone(PULL_NIGHT[1]!);
  other.players = [11, 0].map((unit) => ({
    name: RAID[unit]![0],
    character_slug: slug(unit),
    character_class: null,
    damage: unit ? 100 : 500_000,
    healing: unit ? 400_000 : 0,
  }));
  await page.route("**/api/pulls/*/night", (route) => route.fulfill({ json: [PULL_NIGHT[0], other, PULL_NIGHT[2]] }));
  const about = { metric: "dps", url: "https://forever.warcraftlogs.com/character/id/7", kills: 2 };
  const asked: string[] = [];
  await page.route("**/api/pulls/*/warcraftlogs", (route) => {
    const id = route.request().url().split("/").at(-2)!;
    asked.push(id);
    return route.fulfill({
      json:
        id === other.id
          ? [
              { unit: 0, slug: slug(11), ...about, metric: "hps", this_kill: 81.2, best: 81.2 },
              { unit: 1, slug: slug(0), ...about, this_kill: 50.6, best: 95.2 },
            ]
          : [
              { unit: 0, slug: slug(0), ...about, this_kill: 86.6, best: 95.2 },
              { unit: 1, slug: slug(1), ...about, this_kill: null, best: 12.4 },
              { unit: 11, slug: slug(11), ...about, metric: "hps", this_kill: 63.2, best: 63.2 },
            ],
    });
  });
  await page.goto(`/pulls/pull/?id=${pull.id}`);
  const table = page.locator("#report-characters");
  await table.scrollIntoViewIfNeeded();
  const cell = (name: RegExp) => table.getByRole("row", { name }).locator(".report-wcl");
  await expect(cell(/^Rookz/)).toHaveText(/86\s*best 95 of 2 kills/);
  await expect(cell(/^Rookz/).getByRole("link")).toHaveAttribute("href", about.url);
  await expect(cell(/^Outer/)).toHaveText(/12\s*2 kills/);
  await expect(cell(/^Cherul/)).toHaveText("—");

  // A healer's rank is for healing, so it isn't beside their damage. A better kill last week isn't this kill's rank.
  const parse = (board: string, name: string) =>
    page.locator(`#report-${board} li`, { hasText: name }).locator(".report-parse");
  await expect(parse("damage", "Rookz")).toHaveText("86");
  await expect(parse("damage", "Outer")).toBeEmpty();
  await expect(parse("healing", "Warchief")).toHaveText("63");
  await page.locator("#report-damage-more").click();
  await expect(parse("damage", "Warchief")).toBeEmpty();
  await expect(page.locator("#report-taken .report-parse")).toHaveCount(0);

  // Fights added together show the average of their kills. A wipe has no percentile and isn't asked about.
  const scope = page.locator("#report-scope");
  await expect(scope).not.toContainText("average");
  await page.locator("#report-fights input").nth(0).check();
  await page.locator("#report-fights input").nth(1).check();
  await expect(parse("damage", "Rookz")).toHaveText("68"); // 86.6 and 50.6
  await expect(parse("healing", "Warchief")).toHaveText("72"); // 63.2 and 81.2
  await expect(parse("damage", "Outer")).toBeEmpty();
  await expect(scope).toContainText("parses are the average of the kills");
  expect(asked).toEqual([pull.id, other.id]);
  // The other kill on its own shows its own, and ticking it again doesn't ask again.
  await page.locator("#report-fights input").nth(0).uncheck();
  await page.locator("#report-fights input").nth(2).uncheck();
  await expect(parse("damage", "Rookz")).toHaveText("50");
  expect(asked).toHaveLength(2);
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(wide).toBeLessThanOrEqual(0);
});
