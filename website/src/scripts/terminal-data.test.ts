import assert from "node:assert/strict";
import test from "node:test";
import {
  DAY,
  inRange,
  proceeds,
  scan,
  search,
  summarize,
  weightedMarket,
  type Catalog,
  type House,
  type Point,
} from "./terminal-data.ts";

test("market weights UTC days, ignoring sale-only points and prices outside the snapshot window", () => {
  const today = 100 * DAY;
  const point = (age: number, price: number): Point => [today - age * DAY, price, 0, 0, 0, 1];
  const at = today + DAY - 1;
  assert.equal(
    weightedMarket([point(14, 1), point(2, 400000), point(1, 0), point(0, 310000), point(-1, 1)], at),
    340000,
  );
  assert.equal(weightedMarket([point(13, 115)], at), 115);
  assert.equal(weightedMarket([point(14, 115), point(0, 0)], at), null);
});

const house: House = {
  id: 1,
  name: "Alliance",
  at: DAY * 100,
  cut: 0.05,
  history: [],
  quotes: {
    1: [600, 1000, 90, 5, 12, 900, 800],
    2: [1500, 1500, 5, 3, 10, 1500, 2000],
    3: [0, 1500, 0, 0, 12, 1400, 1000],
    4: [1000, 1050, 300, 8, 25, 1100, 0],
    5: [1500, 1500, 300, 6, 10, 2000, 1500],
    7: [100, 150, 5, 2, 1, 150, 200],
    8: [100, 150, 300, 6, 0.5, 200, 150],
  },
};
const book = scan(
  {
    1: ["Copper Ore", "COMMON", 1],
    2: ["Gold Ore", "UNCOMMON", 2],
    3: ["Copper Bar", null, 0],
    4: ["Tin Ore", null, 0],
    5: ["Stone", null, 0],
    6: ["Unused", null, 0],
    7: ["Few listings", null, 0],
    8: ["Few sales", null, 0],
  },
  house,
  [1, 2, 4].map((item_id) => ({ item_id, profession: "Mining", skill: 1, zones: [] })),
);

test("breadth excludes sold out, missing baselines and unobserved items", () => {
  assert.deepEqual(
    book.gainers.map((s) => s.id),
    [1],
  );
  assert.deepEqual(
    book.losers.map((s) => s.id),
    [2],
  );
  assert.equal(book.steady, 1);
  assert.equal(book.active, 6);
});
test("unsupported moves in either direction stay searchable but never count toward breadth", () => {
  const quotes: House["quotes"] = {
    4102: [950100, 950100, 2, 2, 0.96, 87, 97],
    264129: [1000, 5470, 116, 116, 31.41, 92, 2],
    10: [1000, 1000, 200, 2, 20, 1000, 900],
    11: [1000, 1000, 200, 20, 9.99, 1000, 1100],
    12: [1000, 1000, 200, 20, 20, 0, 1000],
    13: [600, 600, 200, 20, 20, 600, 499],
    14: [499, 499, 200, 20, 20, 600, 600],
    15: [1000, 2001, 200, 20, 20, 1000, 1000],
    16: [1000, 1000, 200, 20, 20, 1000, 2001],
    17: [999, 999, 200, 20, 20, 2000, 2000],
    18: [2000, 2000, 200, 20, 20, 2000, 999],
  };
  const items: Catalog["items"] = {};
  for (const id of Object.keys(quotes)) items[Number(id)] = [`Item ${id}`, null, 0];
  const filtered = scan(items, { ...house, quotes }, []);
  assert.deepEqual(filtered.gainers, []);
  assert.deepEqual(filtered.losers, []);
  assert.equal(filtered.steady, 0);
  assert.equal(filtered.active, Object.keys(quotes).length);
  const note = search(filtered.traded, "#4102")[0]!;
  assert.equal(note.quote[0], 950100);
  assert.equal(note.change, null);
});

test("supported moves at the liquidity and price boundaries keep their real percentages", () => {
  const { gainers, losers } = scan(
    { 1: ["Ore", null, 0], 2: ["Herb", null, 0] },
    { ...house, quotes: { 1: [500, 1000, 3, 3, 10, 1000, 500], 2: [1000, 1000, 3, 3, 10, 1000, 2000] } },
    [],
  );
  assert.equal(gainers[0]?.change, 100);
  assert.equal(losers[0]?.change, -50);
});

test("flips use the lower resale estimate after fees and require competing listings and sales", () => {
  assert.deepEqual(
    book.flips.map((s) => [s.id, s.profit]),
    [[1, 255]],
  );
  assert.equal(proceeds(101, 0.15), 85);
  assert.equal(proceeds(100, 0.05), 95);
  assert.deepEqual(
    book.farms.get("Mining")?.map((s) => s.stock.id),
    [4, 2, 1],
  );
});
test("search covers unlisted items, fragments in any order and exact ID", () => {
  assert.deepEqual(
    search(book.traded, "BaR cop").map((s) => s.id),
    [3],
  );
  assert.deepEqual(
    search(book.traded, "#6").map((s) => s.name),
    ["Unused"],
  );
  assert.deepEqual(search(book.traded, "11"), []);
});
test("daily windows include the current UTC day, never the next snapshot", () => {
  const rows: [number][] = [[70 * DAY], [71 * DAY], [100 * DAY], [101 * DAY]];
  assert.deepEqual(inRange(rows, 100 * DAY + 200, 30, true), rows.slice(1, 3));
  assert.deepEqual(inRange(rows, 100 * DAY + 200, 1), [[100 * DAY]]);
  assert.equal(summarize([]), null);
  assert.deepEqual(summarize([50, 100]), { low: 50, high: 100, mean: 75, median: 75, deviation: 25, move: 100 });
});
