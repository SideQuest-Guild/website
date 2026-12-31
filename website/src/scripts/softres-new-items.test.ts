// Run with `node --test src/scripts/*.test.ts` (see package.json's "test:unit"). Pure module, no browser needed.
import assert from "node:assert/strict";
import { test } from "node:test";

import { newItems } from "./softres-new-items.ts";
import type { SoftresItem } from "./softres.ts";

const item = (id: number, added?: string): SoftresItem => ({
  id,
  name: `Item ${id}`,
  slot: "Finger",
  quality: "EPIC",
  boss: "Some Boss",
  added,
});
const ids = (items: SoftresItem[]) => items.map(({ id }) => id);
const loot = [item(1), item(2, "2026-12-31T00:30:00Z"), item(3, "2026-12-20T00:00:00Z")];

test("a returning browser sees exactly what it hasn't seen, dated or not", () => {
  assert.deepEqual(ids(newItems(loot, new Set([2, 3, 99]), "2026-12-01T00:00:00Z")), [1]);
  assert.deepEqual(newItems(loot, new Set([1, 2, 3]), null), []);
});

test("a first visit shows nothing new unless the player already saved reserves", () => {
  assert.deepEqual(newItems(loot, null, null), []);
  assert.deepEqual(ids(newItems(loot, null, "2026-12-30T12:00:00Z")), [2]);
  assert.deepEqual(newItems(loot, null, "2026-12-31T01:00:00Z"), []);
});
