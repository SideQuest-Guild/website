import { MEMBER } from "./data";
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

test("overview, profession ranking, search, history, watch, house switch and revoked role", async ({
  page,
  site,
}, info) => {
  site.signIn({ ...MEMBER, terminal_name: "Exchange" });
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
