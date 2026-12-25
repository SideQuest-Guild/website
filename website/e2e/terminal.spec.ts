import { ITEMS, MEMBER, marketReport } from "./data";
import { expect, test } from "./fixtures";
import type { Catalog, MarketPoint, Point, Quote } from "../src/scripts/terminal-data";

const at = 1797548400;
const names = [
  "Black Lotus",
  "Arcane Crystal",
  "Runecloth",
  "Thorium Ore",
  "Dreamfoil",
  "Rugged Leather",
  "Stonescale Eel",
  "Plaguebloom",
  "Essence of Fire",
  "Mountain Silversage",
  "Golden Sansam",
  "Elemental Earth",
  "Arcanite Bar",
  "Ironweb Spider Silk",
  "Dark Rune",
  "Major Healing Potion",
  "Wild Steelbloom",
  "Felcloth",
  "Mageweave Cloth",
  "Stranglekelp",
];
const items: Catalog["items"] = {},
  quotes: Record<number, Quote> = {};
for (const [i, name] of names.entries()) {
  const price = (names.length - i) * 1745;
  items[i + 1] = [name, i === 1 ? "RARE" : i % 3 === 0 ? "UNCOMMON" : "COMMON", 100];
  quotes[i + 1] = [
    Math.round(price * 0.8),
    price,
    (i + 3) * 19,
    12,
    34 + i,
    price,
    Math.round(price * (i % 2 === 0 ? 0.75 + i / 100 : 1.43 - i / 100)),
  ];
}
const history = Array.from({ length: 168 }, (_, i): MarketPoint => [
  at - (167 - i) * 3600,
  Math.round(1000 + i * 0.6 + Math.sin(i / 8) * 18 + Math.sin(i * 1.7) * 4),
  200 + i,
  120 + Math.round(60 * Math.sin(i / 4)),
  4000 + i,
  48000,
]);
const catalog: Catalog = {
  version: 1,
  shards: 16,
  items,
  houses: [
    { id: 11, name: "Alliance Auction House", at, cut: 0.05, history, quotes },
    { id: 22, name: "Blackwater Auction House", at, cut: 0.15, history, quotes: {} },
  ],
};
const gathering = ["Herbalism", "Mining", "Cloth", "Mining", "Herbalism", "Skinning", "Fishing"].map(
  (profession, i) => ({ profession, skill: 250, zones: ["Winterspring", "Eastern Plaguelands"], item_id: i + 1 }),
);
const hourly = history.map(([t, value, , sold], i): Point => [t, value * 32, value * 27, 100 + i, 23, sold]);
const daily = Array.from({ length: 90 }, (_, i): Point => [
  Math.floor(at / 86400) * 86400 - (89 - i) * 86400,
  30000 + i * 10,
  23000,
  50,
  11,
  null,
]);

test("personal prices follow the detected house, but shared charts keep their own house", async ({
  page,
  site,
}, info) => {
  site.signIn({ ...MEMBER, terminal_name: "Exchange" });
  const access = { name: "Exchange", member_id: MEMBER.id, gathering, detected_house: 22, report_house: 11 };
  await page.route("**/api/terminal", (route) => route.fulfill({ json: access }));
  const home = { ...catalog.houses[0], id: 22, quotes: { 1: [279999, 299999, 31, 12, 45, 330000, 320000] } };
  await page.route("**/api/terminal/terminal.json.gz", (route) =>
    route.fulfill({ json: { ...catalog, houses: [catalog.houses[0], home] } }),
  );
  const prices = [
    [at - 2 * 86400, 400000, 0, 0, 0, null],
    [at, 310000, 0, 0, 0, null],
  ];
  const snapshots = [
    [at - 86400, 320000, 300000, 40, 14, 3],
    [at - 3600, 302849, 299999, 35, 14, 2],
    [at, 299999, 279999, 31, 12, 4],
  ];
  await page.route("**/api/terminal/terminal-1.json.gz", (route) =>
    route.fulfill({ json: { series: { 1: { 11: { hourly, daily: [] }, 22: { hourly: snapshots, daily: prices } } } } }),
  );
  await page.goto("/terminal/?item=1");
  await expect(page.locator("#tm-house")).toHaveValue("22");
  await expect(page.locator("#tm-market")).toHaveText("34g");
  await expect(page.locator("#tm-facts")).toContainText("Recent price29g 99s 99c");
  await expect(page.locator("#tm-facts")).toContainText("Lowest ask27g 99s 99c");
  if (process.env.TERMINAL_SHOTS)
    await page.screenshot({ path: `${process.env.TERMINAL_SHOTS}/${info.project.name}-prices.png`, scale: "css" });
  await page.goto("/terminal/?house=11&item=1");
  await expect(page.locator("#tm-house")).toHaveValue("11");
  await expect(page.locator("#tm-facts")).toContainText("Market · last price3g 49s");
  await page.getByRole("button", { name: "Your AH #22" }).click();
  await expect(page.locator("#tm-market")).toHaveText("34g");

  access.detected_house = 999;
  await page.goto("/terminal/");
  await expect(page.locator("#tm-house")).toHaveValue("11");
  await page.locator("#tm-house").selectOption("22");
  await page.goto("/terminal/");
  await expect(page.locator("#tm-house")).toHaveValue("22");
});

test("a Discord chart link restores the selection and posts only its selectors", async ({ page, site }, info) => {
  site.signIn({ ...MEMBER, terminal_name: "Exchange" });
  await page.route("**/api/terminal", (route) =>
    route.fulfill({ json: { name: "Exchange", member_id: MEMBER.id, gathering } }),
  );
  await page.route("**/api/terminal/terminal.json.gz", (route) => route.fulfill({ json: catalog }));
  await page.route("**/api/terminal/terminal-1.json.gz", (route) =>
    route.fulfill({ json: { series: { 1: { 11: { hourly, daily } } } } }),
  );
  const url = "https://discord.com/channels/1/2/3";
  let attempts = 0;
  await page.route("**/api/terminal/share", (route) => {
    expect(route.request().method()).toBe("POST");
    expect(route.request().postDataJSON()).toEqual({ house: 11, item: 1, at, days: 30, metric: 2, average: true });
    return ++attempts === 1
      ? route.fulfill({ status: 429, json: { detail: "Two posts per second. Try again shortly." } })
      : route.fulfill({ status: 201, json: { url } });
  });
  await page.goto("/terminal/?house=11&item=1&days=30&metric=2&ma7=1");
  await expect(page.locator("#tm-metric")).toHaveValue("Lowest ask");
  await expect(page.locator("#tm-average")).toHaveAttribute("aria-pressed", "true");
  const post = page.getByRole("button", { name: "Post to Discord" });
  await post.click();
  await expect(page.locator("#tm-post-status")).toContainText("Two posts");
  // Browsers also log the deliberately rate-limited fetch as a resource error.
  if (site.errors.length) expect(site.errors.shift()).toMatch(/Failed to load resource: .*status of 429/);
  await post.click();
  await expect(page.getByRole("link", { name: "View post" })).toHaveAttribute("href", url);
  if (process.env.TERMINAL_SHOTS)
    await page.screenshot({ path: `${process.env.TERMINAL_SHOTS}/${info.project.name}-share.png`, scale: "css" });
  await page.locator("#tm-metric").selectOption({ label: "Est. sold" });
  await expect(post).toBeDisabled();
  await expect(page.getByRole("link", { name: "View post" })).toHaveCount(0);
});

test("signed out and wrong-role visits never request a snapshot", async ({ page, site }) => {
  let status = 401;
  await page.route("**/api/terminal", (route) => route.fulfill({ status, json: {} }));
  await page.goto("/terminal/?house=11&view=flips");
  await expect(page.getByRole("link", { name: "Sign in with Discord" })).toHaveAttribute(
    "href",
    "/auth/discord/login?next=%2Fterminal%2F%3Fhouse%3D11%26view%3Dflips",
  );
  site.signIn(MEMBER);
  status = 404;
  await page.reload();
  await expect(page.locator("#tm-gate")).toContainText("requires a guild role");
  await expect(page.locator("#tm-workspace")).toBeHidden();
  await page.goto("/market/");
  await expect(page.locator("[data-terminal-nav]:visible")).toHaveCount(0);
  await expect(page.locator("#gather-rows .item-link").first()).toBeVisible();
  await expect(page.locator('main a[href^="/terminal/"]:visible')).toHaveCount(0);
  await page.goto(`/items/detail/?id=${ITEMS[0]!.item_id}`);
  await expect(page.locator("#auction-summary")).toContainText("listed");
  await expect(page.locator('main a[href^="/terminal/"]:visible')).toHaveCount(0);
});

test("market picks and item pages keep the report house on the way to a chart and back", async ({
  page,
  site,
}, info) => {
  site.signIn({ ...MEMBER, terminal_name: "Exchange" });
  const report = marketReport("weekly");
  const pick = report.gathering[0]!.picks[0]!;
  const item = ITEMS[0]!;
  site.marketReport({
    ...report,
    house_id: 11,
    house_name: "Alliance Auction House",
    gathering: [{ ...report.gathering[0]!, picks: [{ ...pick, item }] }],
  });
  await page.route("**/api/terminal", (route) =>
    route.fulfill({ json: { name: "Exchange", member_id: MEMBER.id, gathering } }),
  );
  await page.route("**/api/terminal/terminal.json.gz", (route) =>
    route.fulfill({
      json: { ...catalog, items: { ...items, [item.item_id]: [item.name, item.quality, 0] } },
    }),
  );
  await page.route("**/api/terminal/terminal-*.json.gz", (route) =>
    route.fulfill({ json: { series: { [item.item_id]: { 11: { hourly, daily } } } } }),
  );
  await page.goto("/market/?view=week");
  await expect(page.locator("#market-flips")).toHaveAttribute("href", "/terminal/?house=11&view=flips");
  const chart = `/terminal/?house=11&item=${item.item_id}`;
  await expect(page.locator("#gather-rows .terminal-chart")).toHaveAttribute("href", chart);
  await expect(page.locator("#craft-rows .c-item .terminal-chart").first()).toHaveAttribute(
    "href",
    "/terminal/?house=11&item=12360",
  );
  await page.locator(".market-reagents-toggle").first().click();
  await expect(page.getByRole("link", { name: "Chart for Arcane Crystal" }).first()).toHaveAttribute(
    "href",
    "/terminal/?house=11&item=12363",
  );
  await expect(page.locator("#movers-risers .terminal-chart").first()).toHaveAttribute(
    "href",
    "/terminal/?house=11&item=279959",
  );
  if (process.env.TERMINAL_SHOTS)
    await page.locator("#gather-panel").screenshot({
      path: `${process.env.TERMINAL_SHOTS}/${info.project.name}-gather.png`,
      scale: "css",
    });
  await page.locator("#gather-rows .item-link").click();
  await expect(page.locator("#item-chart")).toHaveAttribute("href", chart);
  await expect(page.locator("#auction-house-rows a").first()).toHaveAttribute(
    "href",
    `/terminal/?house=110&item=${item.item_id}`,
  );
  if (process.env.TERMINAL_SHOTS)
    await page.locator("#auction-links").screenshot({
      path: `${process.env.TERMINAL_SHOTS}/${info.project.name}-actions.png`,
      scale: "css",
    });
  await page.getByRole("link", { name: "Price chart in Exchange" }).click();
  await expect(page.locator("#tm-heading")).toHaveText(item.name);
  await expect(page.locator("#tm-house")).toHaveValue("11");
  await page.getByRole("link", { name: "Item details" }).click();
  await expect(page.locator("#item-chart")).toHaveAttribute("href", chart);
  await page.locator("#auction-links").getByText("Market report").click();
  await expect(page).toHaveURL("/market/");
});

test("refresh distinguishes an unchanged stale dump from a newer snapshot and reloads history", async ({
  page,
  site,
}) => {
  site.signIn({ ...MEMBER, terminal_name: "Exchange" });
  const now = Math.floor(Date.now() / 1000);
  let snapshot = now - 3 * 3600;
  let price = 10000;
  await page.route("**/api/terminal", (route) =>
    route.fulfill({ json: { name: "Exchange", member_id: MEMBER.id, gathering } }),
  );
  await page.route("**/api/terminal/terminal.json.gz", (route) =>
    route.fulfill({
      json: { ...catalog, items: { 647: ["Destiny", null, 0] }, houses: [{ ...catalog.houses[0], at: snapshot }] },
    }),
  );
  await page.route("**/api/terminal/terminal-7.json.gz", (route) =>
    route.fulfill({ json: { series: { 647: { 11: { hourly: [[snapshot, price, price, 1, 1, 0]], daily: [] } } } } }),
  );
  await page.goto("/terminal/?house=11&item=647");
  await expect(page.locator("#tm-heading")).toHaveText("Destiny");
  await expect(page.locator("#tm-time")).toContainText("Stale");
  await expect(page.locator("#tm-lower tbody")).toContainText("1g");
  await page.locator("#tm-refresh").click();
  await expect(page.locator("#tm-time")).toContainText("No newer snapshot");
  await expect(page.locator("#tm-lower tbody")).toContainText("1g");
  snapshot = now;
  price = 20000;
  await page.locator("#tm-refresh").click();
  await expect(page.locator("#tm-lower tbody")).toContainText("2g");
  await expect(page.locator("#tm-time")).not.toContainText("Stale");
  await expect(page.locator("#tm-heading")).toHaveText("Destiny");
  await page.getByRole("link", { name: "Item details" }).click();
  await expect(page.locator("#item-detail-status")).toContainText("Battle.net has no details");
  await expect(page.locator("#item-chart")).toHaveAttribute("href", "/terminal/?house=11&item=647");
});

test("Discord links open the requested house, chart, pulse and flip list", async ({ page, site }, info) => {
  site.signIn({ ...MEMBER, terminal_name: "Exchange" });
  await page.route("**/api/terminal", (route) =>
    route.fulfill({ json: { name: "Exchange", member_id: MEMBER.id, gathering } }),
  );
  await page.route("**/api/terminal/terminal.json.gz", (route) =>
    route.fulfill({ json: { ...catalog, houses: catalog.houses.toReversed() } }),
  );
  await page.route("**/api/terminal/terminal-1.json.gz", (route) =>
    route.fulfill({ json: { series: { 1: { 11: { hourly, daily } } } } }),
  );
  await page.goto("/terminal/?house=11&view=pulse");
  await expect(page.locator("#tm-house")).toHaveValue("11");
  await expect(page.locator('#tm-range [aria-pressed="true"]')).toHaveText("24H");
  await expect(page.locator("#tm-facts")).toContainText("8,532g");
  await page.goto("/terminal/?house=11&view=flips");
  await expect(page.locator("#tm-sort")).toHaveValue("flips");
  const first = page.locator("#tm-results button").first();
  await expect(first).toBeVisible();
  await expect(first).toContainText("Black Lotus");
  await expect(first).toContainText("34 sold/day");
  await expect(first).toContainText("ROI");
  await expect(first).toContainText("net");
  if (process.env.TERMINAL_SHOTS)
    await page.screenshot({ path: `${process.env.TERMINAL_SHOTS}/${info.project.name}-flips.png`, scale: "css" });
  await first.click();
  await expect(page).toHaveURL(/house=11&item=1$/);
  await expect(page.getByRole("slider")).toBeVisible();
  await page.goto("/terminal/?house=22&item=1");
  await expect(page.locator("#tm-house")).toHaveValue("22");
  await expect(page.locator("#tm-lower")).toContainText("No history");
  await page.goto("/terminal/?item=1");
  await expect(page.locator("#tm-house")).toHaveValue("11");
  await expect(page.locator("#tm-heading")).toHaveText("Black Lotus");
  await page.goto("/terminal/?house=999&item=1");
  await expect(page.locator("#tm-gate")).toContainText("not tracked");
  await page.goto("/terminal/?item=999");
  await expect(page.locator("#tm-gate a").first()).toHaveAttribute("href", "/items/detail/?id=999");
});

test("game events follow the chart range and show overlapping unlocks without changing prices", async ({
  page,
  site,
}, info) => {
  site.signIn({ ...MEMBER, terminal_name: "Exchange" });
  await page.route("**/api/terminal", (route) =>
    route.fulfill({ json: { name: "Exchange", member_id: MEMBER.id, gathering } }),
  );
  await page.route("**/api/terminal/terminal.json.gz", (route) => route.fulfill({ json: catalog }));
  await page.route("**/api/terminal/terminal-1.json.gz", (route) =>
    route.fulfill({ json: { series: { 1: { 11: { hourly, daily } } } } }),
  );
  await page.goto("/terminal/?house=11");
  const events = page.getByRole("group", { name: "Game events" });
  const notes = page.locator("[data-event-info]");
  const slider = page.getByRole("slider");
  await events.getByRole("button", { name: "US raid reset" }).click();
  await expect(slider).toHaveAttribute("aria-valuetext", /Dec 15, 15:00 UTC.*US raid reset/);
  await expect(notes).toContainText("Winter Veil begins");
  await expect(events).not.toContainText("Raids open");
  await page.locator('.tm-movers [data-stock="1"]').click();
  await page.getByRole("button", { name: "30D" }).click();
  await expect(page.locator("[data-mark]")).toHaveCount(2);
  const stats = await page.locator("#tm-stats").innerText();
  await events.getByRole("button", { name: "Dec 9 · Raids open" }).click();
  await expect(page.locator("[data-readout]")).toContainText("Dec 9 UTC");
  await expect(notes).toContainText("Barrow Deeps, Hyjal Summit and Onyxia’s Lair");
  await expect(notes.getByRole("link")).toHaveAttribute("href", /news.blizzard.com.*24320506/);
  await expect(slider).toHaveAttribute("aria-valuetext", /Dec 9, 23:00 UTC/);
  await expect(page.locator("#tm-stats")).toHaveText(stats, { useInnerText: true });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
  if (process.env.TERMINAL_SHOTS)
    await page.locator("#tm-graph").screenshot({
      path: `${process.env.TERMINAL_SHOTS}/${info.project.name}-events.png`,
      scale: "css",
    });
  await slider.press("ArrowRight");
  await expect(notes).toBeHidden();
  await slider.press("ArrowLeft");
  await expect(notes).toContainText("Hyjal Summit");
  await page.locator("[data-mark]").last().click();
  await expect(notes).toContainText("Winter Veil");
  await expect(notes).toContainText("US raid reset");
  await page.getByRole("button", { name: "90D" }).click();
  await expect(events).toContainText("Forever launch");
  await page.locator("[data-mark]").first().hover();
  await expect(notes).toContainText("went live worldwide");
  await page.getByRole("button", { name: "24H" }).click();
  await expect(events).toBeHidden();
  await expect(notes).toBeHidden();
  await expect(page.locator("[data-mark]")).toHaveCount(0);
});

test("reset picker shows the nearest recorded date across a price gap", async ({ page, site }) => {
  site.signIn({ ...MEMBER, terminal_name: "Exchange" });
  const day = 86400;
  const last = Date.parse("2026-12-30T00:00Z") / 1000;
  const series = [14, 9, 7, 1, 0].map((ago) => [last - ago * day, 20000, 19000, 10, 5, null]);
  await page.route("**/api/terminal", (route) =>
    route.fulfill({ json: { name: "Exchange", member_id: MEMBER.id, gathering } }),
  );
  await page.route("**/api/terminal/terminal.json.gz", (route) =>
    route.fulfill({ json: { ...catalog, houses: [{ ...catalog.houses[0], at: last }] } }),
  );
  await page.route("**/api/terminal/terminal-1.json.gz", (route) =>
    route.fulfill({ json: { series: { 1: { 11: { hourly: [], daily: series } } } } }),
  );
  await page.goto("/terminal/?house=11&item=1");
  await page.getByRole("button", { name: "30D" }).click();
  const resets = page.getByRole("combobox", { name: "US raid resets" });
  await resets.selectOption({ label: "Dec 22 · US raid reset" });
  await expect(page.locator("[data-event-info]")).toContainText("Dec 22, 15:00 UTC");
  await expect(page.locator("[data-readout]")).toContainText("Dec 23 UTC");
  await resets.selectOption({ label: "Dec 29 · US raid reset" });
  await expect(page.locator("[data-readout]")).toContainText("Dec 29 UTC");
});

test("a speculative listing stays in search but not in the overview or full gainers list", async ({ page, site }) => {
  site.signIn({ ...MEMBER, terminal_name: "Exchange" });
  await page.route("**/api/terminal", (route) =>
    route.fulfill({ json: { name: "Exchange", member_id: MEMBER.id, gathering } }),
  );
  await page.route("**/api/terminal/terminal.json.gz", (route) =>
    route.fulfill({
      json: {
        ...catalog,
        items: { ...items, 4102: ["Torn Note", "POOR", 0] },
        houses: [{ ...catalog.houses[0], quotes: { ...quotes, 4102: [950100, 950100, 2, 2, 0.96, 87, 97] } }],
      },
    }),
  );
  await page.goto("/terminal/?house=11");
  await expect(page.locator(".tm-movers")).toContainText("Black Lotus");
  await expect(page.locator(".tm-movers")).not.toContainText("Torn Note");
  await page.locator('[data-sort="gainers"]').click();
  await expect(page.locator("#tm-results")).toContainText("Black Lotus");
  await expect(page.locator("#tm-results")).not.toContainText("Torn Note");
  await page.locator("#tm-search").fill("Torn Note");
  const row = page.locator('#tm-results [data-stock="4102"]');
  await expect(row).toContainText("95g");
  await expect(row).not.toContainText("%");
});

test("overview, profession ranking, search, history, watch, house switch and revoked role", async ({
  page,
  site,
}, info) => {
  site.signIn({ ...MEMBER, terminal_name: "Exchange" });
  site.marketReport({ ...marketReport("daily"), house_id: 11, house_name: "Alliance Auction House" });
  let allowed = true;
  await page.route("**/api/terminal", (route) =>
    route.fulfill(
      allowed ? { json: { name: "Exchange", member_id: MEMBER.id, gathering } } : { status: 404, json: {} },
    ),
  );
  await page.route("**/api/terminal/*", (route) =>
    route.fulfill({
      json: route.request().url().endsWith("/terminal.json.gz")
        ? catalog
        : { series: { 1: { 11: { hourly, daily } } } },
    }),
  );
  await page.goto("/market/");
  await expect(page.locator("#market-terminal")).toHaveAttribute("href", "/terminal/?house=11");
  await page.getByRole("link", { name: "Exchange", exact: true }).click();
  await expect(page.locator("#tm-heading")).toHaveText("Market overview");
  await expect(page.getByRole("slider")).toBeVisible();
  await expect(page.locator(".tm-movers section").first()).toContainText("Black Lotus");
  await expect(page.locator(".tm-movers section").last()).toContainText("Arcane Crystal");
  await expect(page.locator("#tm-side")).toContainText("Top flips");
  await expect(page.locator("#tm-side")).toContainText("Winterspring");
  const fits = () =>
    page.evaluate(
      () =>
        document.documentElement.scrollWidth <= innerWidth &&
        Array.from(document.querySelectorAll<HTMLElement>(".tm-center,#tm-side,.tm-rail")).every(
          (n) => n.scrollWidth <= n.clientWidth + 1,
        ),
    );
  expect(await fits()).toBeTruthy();
  if (process.env.TERMINAL_SHOTS) {
    await page.evaluate(async () => {
      await document.fonts.ready;
      await Promise.allSettled(
        document
          .getAnimations()
          .filter((a) => a.effect?.getTiming().iterations !== Infinity)
          .map((a) => a.finished),
      );
    });
    await page.screenshot({
      path: `${process.env.TERMINAL_SHOTS}/${info.project.name}.png`,
      fullPage: true,
      scale: "css",
    });
  }
  await page.locator("#tm-profession").selectOption({ label: "Mining" });
  await expect(page.locator("#tm-side section").last()).toContainText("Thorium Ore");
  await page.locator('.tm-movers [data-stock="1"]').click();
  await expect(page.locator("#tm-heading")).toHaveText("Black Lotus");
  await expect(page.getByRole("slider")).toHaveAttribute("aria-valuenow", "167");
  await page.getByRole("slider").press("ArrowLeft");
  await expect(page.getByRole("slider")).toHaveAttribute("aria-valuenow", "166");
  await page.locator("#tm-average").click();
  await expect(page.locator(".tm-average")).toBeVisible();
  expect(await fits()).toBeTruthy();
  if (process.env.TERMINAL_SHOTS) {
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.screenshot({
      path: `${process.env.TERMINAL_SHOTS}/${info.project.name}-item.png`,
      fullPage: true,
      scale: "css",
    });
  }
  const download = page.waitForEvent("download");
  await page.locator("#tm-export").click();
  expect((await download).suggestedFilename()).toBe("house-11-1-7d.csv");
  await page.getByRole("button", { name: "30D" }).click();
  await expect(page.locator("tbody tr")).toHaveCount(30);
  await page.locator("#tm-buy").fill("1g");
  await page.locator("#tm-sell").fill("2g");
  await page.locator("#tm-qty").fill("2");
  await expect(page.locator("#tm-profit")).toContainText("1g 80s");
  await page.locator("#tm-save").click();
  await page.locator("#tm-home").click();
  await page.locator("#tm-watch").click();
  await expect(page.locator("#tm-results button")).toHaveCount(1);
  const search = page.locator("#tm-search");
  await search.fill("Glory of the Defender");
  await page.getByRole("button", { name: "Search full game catalog" }).click();
  await expect(page.locator("#tm-catalog a").first()).toHaveAttribute("href", "/items/detail/?id=30896");
  await search.fill("arc cry");
  await expect(page.locator("#tm-results button")).toHaveCount(1);
  await search.fill("#1");
  await search.press("Enter");
  await expect(page.locator("#tm-save")).toHaveText("Watching");
  await page.locator('[data-house="22"]').click();
  await expect(page.locator("#tm-lower")).toContainText("No history");
  allowed = false;
  await page.locator("#tm-refresh").click();
  await expect(page.locator("#tm-gate")).toContainText("requires a guild role");
  await expect(page.locator("#tm-workspace")).not.toContainText("Black Lotus");
});
