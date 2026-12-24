// Run with `node --test src/scripts/*.test.ts` (see package.json's "test:unit"). Pure module, no browser needed.
import assert from "node:assert/strict";
import { test } from "node:test";

import { recommendLoot, type RaidSuggestions } from "./softres-gear.ts";
import type { SoftresItem } from "./softres.ts";

function item(id: number, quality = "epic"): SoftresItem {
  return { id, name: `Item ${id}`, slot: "Finger", quality, boss: "Some Boss" };
}

function entry(
  id: number,
  overrides: Partial<RaidSuggestions["items"][number]> = {},
): RaidSuggestions["items"][number] {
  return { id, score: 0, gain: null, replaces: null, becomes: null, ...overrides };
}

function suggestions(items: RaidSuggestions["items"], usable: number[]): RaidSuggestions {
  return { specs: [{ key: "fire", label: "Fire" }], spec: "fire", character: "Nox", items, usable };
}

test("recommendLoot keeps only items present in both the sheet and usable", () => {
  const sheetItems = [item(1), item(2)];
  const data = suggestions([entry(1), entry(2), entry(3)], [1, 3]); // 2 not usable, 3 not on the sheet
  const result = recommendLoot(sheetItems, data);
  assert.deepEqual(
    result.map((r) => r.item.id),
    [1],
  );
});

test("recommendLoot preserves the server's own sort order", () => {
  const sheetItems = [item(1), item(2), item(3)];
  const data = suggestions([entry(3), entry(1), entry(2)], [1, 2, 3]);
  const result = recommendLoot(sheetItems, data);
  assert.deepEqual(
    result.map((r) => r.item.id),
    [3, 1, 2],
  );
});

test("recommendLoot caps at 8", () => {
  const sheetItems = Array.from({ length: 12 }, (_, i) => item(i));
  const data = suggestions(
    Array.from({ length: 12 }, (_, i) => entry(i)),
    Array.from({ length: 12 }, (_, i) => i),
  );
  assert.equal(recommendLoot(sheetItems, data).length, 8);
});

test("recommendLoot prefers clear upgrades over non-upgrades when there are more than 8 candidates", () => {
  const sheetItems = Array.from({ length: 10 }, (_, i) => item(i));
  const upgrades = [6, 7].map((id) => entry(id, { gain: 5, replaces: "Old Ring" }));
  const nonUpgrades = [0, 1, 2, 3, 4, 5, 8, 9].map((id) => entry(id, { gain: 0 }));
  const data = suggestions(
    [...nonUpgrades.slice(0, 6), ...upgrades, ...nonUpgrades.slice(6)],
    sheetItems.map((i) => i.id),
  );
  const result = recommendLoot(sheetItems, data);
  assert.equal(result.length, 8);
  assert.ok(result.slice(0, 2).every((r) => r.reason.startsWith("Possible upgrade")));
});

test("a token names the resulting item and the piece it improves, without recommending downgrades", () => {
  const data = suggestions(
    [
      entry(1, { gain: 12, replaces: "Old Shoulders", becomes: "Justice Pauldrons" }),
      entry(2, { gain: -2, replaces: "Old Ring" }),
    ],
    [1, 2],
  );
  const result = recommendLoot([item(1), item(2)], data);
  assert.deepEqual(
    result.map((row) => row.item.id),
    [1],
  );
  assert.match(result[0].reason, /Justice Pauldrons.*Old Shoulders/);
});

test("recommendLoot returns nothing when no sheet item matches the server's suggestions", () => {
  const result = recommendLoot([item(1)], suggestions([entry(2)], [2]));
  assert.deepEqual(result, []);
});
