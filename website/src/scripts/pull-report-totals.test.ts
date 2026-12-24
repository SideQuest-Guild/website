// Run with `node --test src/scripts/*.test.ts` (see package.json's "test:unit"). Pure module, no browser needed.
import assert from "node:assert/strict";
import { test } from "node:test";

import type { PullReportFight, PullSummary } from "./api";
import { combineFights, consumables, graphOf } from "./pull-report-totals.ts";

const fight = (over: Partial<PullReportFight>): PullReportFight => ({
  id: "a",
  encounter_name: "Bandalar",
  success: true,
  boss_hp_pct_end: 0,
  fight_ms: 10_000,
  started_at: "2026-12-20T20:00:00Z",
  attempt: 1,
  players: [],
  taken: [],
  deaths: [],
  timeline: null,
  ...over,
});

const casts = (spells: string[]) =>
  ({ player_casts: spells.map((spell, t) => ({ t, unit: 3, spell_id: 1, spell })) }) as unknown as PullSummary;

test("combineFights: adds by character and ability, and never edits the fights it was given", () => {
  const first = fight({
    players: [
      { name: "Coffee", character_class: null, damage: 100, healing: 1 },
      { name: null, character_class: null, damage: 5, healing: 0 },
    ],
    taken: [{ spell_id: 1, spell: "Melee", hits: 2, amount: 30 }],
    deaths: [{ name: "Nox", character_class: "shaman", t: 1, spell: "Rot" }],
  });
  const second = fight({
    fight_ms: 5000,
    players: [{ name: "Coffee", character_class: "rogue", damage: 50, healing: 0 }],
    taken: [
      { spell_id: 9, spell: "Rot", hits: 1, amount: 99 },
      { spell_id: 2, spell: "Melee", hits: 1, amount: 10 },
    ],
    deaths: [
      { name: "Ash", character_class: "mage", t: 1, spell: null },
      { name: "Nox", character_class: "shaman", t: 2, spell: "Rot" },
    ],
  });
  const before = structuredClone(first);
  const totals = combineFights([first, second]);
  assert.equal(totals.ms, 15_000);
  assert.deepEqual(totals.players, [
    { name: "Coffee", character_class: "rogue", damage: 150, healing: 1 },
    { name: null, character_class: null, damage: 5, healing: 0 },
  ]);
  assert.deepEqual(
    totals.taken.map(({ spell, hits, amount }) => [spell, hits, amount]),
    [
      ["Rot", 1, 99],
      ["Melee", 3, 40],
    ],
  );
  assert.deepEqual(totals.deaths, [
    { name: "Nox", character_class: "shaman", count: 2, spells: ["Rot"] },
    { name: "Ash", character_class: "mage", count: 1, spells: [] },
  ]);
  assert.deepEqual(first, before);
  assert.equal(combineFights([]).ms, 0);
});

test("consumables: counts potions by the effect they log, and tells no casts from none drunk", () => {
  assert.deepEqual(consumables(casts(["Restore Mana", "Healing Potion", "Major Healthstone", "Mana Tide"]))?.get(3), {
    potions: 2,
    healthstones: 1,
  });
  assert.equal(consumables(casts(["Rejuvenation"]))?.size, 0);
  assert.equal(consumables({ player_casts: null } as unknown as PullSummary), null);
});

test("graphOf: per-second rates, a short last step, and long nights thinned without losing damage", () => {
  const series = { healing: null, taken: null, estimated: false };
  const graph = graphOf([
    fight({ fight_ms: 7000, timeline: { step_ms: 3000, damage: [300, 600, 100], ...series } }),
    fight({ fight_ms: 3000, timeline: null }),
    fight({ fight_ms: 3000, timeline: { step_ms: 3000, damage: [30], ...series } }),
  ])!;
  assert.deepEqual(
    graph.fights.map((row) => [row.t, row.points.map((p) => [p.t, p.damage, p.healing])]),
    [
      [
        0,
        [
          [1500, 100, null],
          [4500, 200, null],
          [6500, 100, null],
        ],
      ],
      [7000, []],
      [10_000, [[11_500, 10, null]]],
    ],
  );
  const long = graphOf([
    fight({
      fight_ms: 3_000_000,
      timeline: { step_ms: 3000, damage: Array.from({ length: 1000 }, () => 3000), ...series },
    }),
  ])!;
  const { points } = long.fights[0]!;
  assert.ok(points.length <= 400);
  assert.ok(points.every((p) => p.damage === 1000));
  assert.equal(graphOf([fight({})]), null);
});
