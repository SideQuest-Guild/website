import assert from "node:assert/strict";
import test from "node:test";
import { DAY, inRange, proceeds, scan, search, summarize, type House } from "./terminal-data.ts";

const house: House = {
  id: 1,
  name: "Alliance",
  at: DAY * 100,
  cut: 0.05,
  history: [],
  quotes: {
    1: [60, 100, 90, 5, 12, 90, 80],
    2: [100, 150, 5, 2, 1, 150, 200],
    3: [0, 500, 0, 0, 12, 400, 100],
    4: [100, 105, 300, 8, 25, 110, 0],
    5: [100, 150, 300, 6, 0.5, 200, 150],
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
  assert.equal(book.active, 4);
});
test("flips use the lower resale estimate after fees and require competing listings and sales", () => {
  assert.deepEqual(
    book.flips.map((s) => [s.id, s.profit]),
    [[1, 25]],
  );
  assert.equal(proceeds(101, 0.15), 85);
  assert.equal(proceeds(100, 0.05), 95);
  assert.deepEqual(
    book.farms.get("Mining")?.map((s) => s.stock.id),
    [4, 1, 2],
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
