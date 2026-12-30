import assert from "node:assert/strict";
import { test } from "node:test";
import type { TrendPull } from "./api";
import { nightTotals, summarizeBoss } from "./trend-totals.ts";

const pull = (row: Partial<TrendPull>): TrendPull => ({
  id: "a",
  started_at: "2026-12-28T08:00:00Z",
  success: false,
  boss_hp_pct_end: 50,
  fight_ms: 100_000,
  damage: 50_000,
  healing: 1000,
  alive_ms: 100_000,
  raid_alive_ms: 80_000,
  ...row,
});
const boss = (...nights: TrendPull[][]) => ({
  name: "Nythus",
  zone: "Hyjal Summit",
  nights: nights.map((pulls) => ({ pug: false, pulls })),
});

test("nightTotals: weighs pulls by length, and a kill's 0% isn't a best wipe", () => {
  const night = nightTotals([
    pull({ boss_hp_pct_end: 31.5, alive_ms: 40_000 }),
    pull({ success: true, boss_hp_pct_end: 0, fight_ms: 300_000, damage: 350_000, alive_ms: 300_000 }),
    pull({ boss_hp_pct_end: null, fight_ms: 0, damage: 0, alive_ms: 0, raid_alive_ms: 0 }),
  ]);
  assert.deepEqual(
    [night.pulls, night.kills, night.best, night.dps, night.alive, night.raidAlive],
    [3, 1, 31.5, 1000, 85, 40],
  );
  const empty = nightTotals([pull({ fight_ms: 0, damage: 5 })]);
  assert.deepEqual([empty.dps, empty.alive], [0, 0]);
});

test("summarizeBoss: compares with the night before, only in the same role", () => {
  assert.equal(summarizeBoss(boss([pull({})])).change, null);
  assert.equal(summarizeBoss(boss([pull({ damage: 1 })], [pull({})], [pull({ damage: 40_000 })])).change, -20);
  const healed = summarizeBoss(boss([pull({})], [pull({ healing: 90_000 })]));
  assert.deepEqual([healed.metric, healed.change], ["hps", null]);
  assert.equal(summarizeBoss(boss([pull({ damage: 0, healing: 0 })], [pull({})])).change, null);
});
