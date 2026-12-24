// The raid report on the pull page: a night's fights added together, class-colored bars, and what everyone wore.
import { MEMBER, PULL_DETAIL, TALENTS_DRUID } from "./data";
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
  // Battle.net knows all but one of these; Wowhead fills that one in.
  await page.route("**/api/pulls/*/gear", (route) =>
    route.fulfill({
      json: Array.from({ length: 39 }, (_, i) => ({
        item_id: 1000 + i,
        name: `Helm ${i}`,
        quality: qualities[i % 3],
        item_level: 60,
        icon_url: icon,
      })),
    }),
  );
  let asked = 0;
  await page.route("https://nether.wowhead.com/**", (route) => {
    asked++;
    return route.fulfill({ json: { name: "Forever Blade", quality: 4, icon: "inv_sword_39" } });
  });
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
  await expect(table.getByRole("link", { name: "Forever Blade" }).first()).toHaveClass(/q-epic/);
  expect(asked).toBe(1);
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(wide).toBeLessThanOrEqual(0);
  await page.evaluate(() => scrollTo({ top: 0, behavior: "instant" }));
  await page.screenshot({ path: info.outputPath("report.png"), fullPage: true, scale: "css" });
});
