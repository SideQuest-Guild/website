// Run with `node --test src/scripts/*.test.ts` (see package.json's "test:unit"). Pure module, no browser needed.
import assert from "node:assert/strict";
import { test } from "node:test";

import type { PullReportFight, PullSummary, PullWclParse } from "./api";
import { averageParse, combineFights, consumables, graphOf, rolesOf } from "./pull-report-totals.ts";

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

const parse = (slug: string, this_kill: number | null, metric: PullWclParse["metric"] = "dps", unit = 0) =>
  ({ unit, slug, metric, this_kill, url: "", best: 99, kills: 3 }) satisfies PullWclParse;

test("averageParse: averages the kills that ranked a character, whatever their index in each", () => {
  const ranked = new Map([
    ["a", [parse("legs", 90), parse("skelkim", 60, "hps", 1)]],
    ["b", [parse("skelkim", 80, "hps"), parse("legs", 71, "dps", 1)]],
    ["c", [parse("legs", null)]],
  ]);
  const night = ["a", "b", "c", "not-loaded"].map((id) => ({ id }));
  assert.equal(averageParse(night, ranked, "legs", "dps"), 80.5);
  assert.equal(averageParse(night, ranked, "skelkim", "hps"), 70);
  assert.equal(averageParse(night, ranked, "legs", "hps"), undefined);
  assert.equal(averageParse([{ id: "c" }], ranked, "legs", "dps"), undefined);
  assert.equal(averageParse(night, ranked, null, "dps"), undefined);
});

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
    { name: "Nox", character_class: "shaman", character_slug: undefined, count: 2, spells: ["Rot"] },
    { name: "Ash", character_class: "mage", character_slug: undefined, count: 1, spells: [] },
  ]);
  assert.deepEqual(first, before);
  assert.equal(combineFights([]).ms, 0);
});

test("two players with the same short name keep their own totals and deaths", () => {
  const fights = ["ophidia-lock", "ophidia-moon"].map((character_slug) => {
    const player = { name: "Ophidia", character_slug, character_class: "warlock" as const };
    return fight({
      players: [{ ...player, damage: 100, healing: 0 }],
      deaths: [{ ...player, t: 1, spell: "Rot" }],
    });
  });
  const totals = combineFights(fights);
  assert.deepEqual(
    totals.players.map((row) => [row.character_slug, row.damage]),
    [
      ["ophidia-lock", 100],
      ["ophidia-moon", 100],
    ],
  );
  assert.deepEqual(
    totals.deaths.map((row) => [row.character_slug, row.count]),
    [
      ["ophidia-lock", 1],
      ["ophidia-moon", 1],
    ],
  );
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

type Hit = [unit: number, hits: number];
const pull = (specs: (number | undefined)[], hits: Hit[], uses: Record<number, number> = {}, healers: number[] = []) =>
  ({
    units: specs.map((spec_id, i) => ({ guid: `Player-${i}`, name: `P${i}`, kind: "player", spec_id })),
    totals: specs.map((_, unit) => ({
      unit,
      damage_done: healers.includes(unit) ? 1 : 100,
      healing_done: healers.includes(unit) ? 100 : 1,
    })),
    damage_taken: hits.map(([unit, count]) => ({ unit, spell_id: 1, spell: "Melee", source_npc_id: 7, hits: count })),
    player_casts: Object.entries(uses).flatMap(([unit, count]) =>
      Array.from({ length: count }, (_, t) => ({ t, unit: Number(unit), spell_id: 2, spell: "Shield Block" })),
    ),
  }) as unknown as PullSummary;
const tanks = (summary: PullSummary) =>
  [...rolesOf({ summary, review: null })]
    .flatMap(([unit, role]) => (role === "tank" ? [unit] : []))
    .toSorted((a, b) => a - b);
const DRUID = 1484;
const PALADIN = 1486;
const SHAMAN = 1489;
const WARRIOR = 1491;

test("rolesOf: finds an add tank, an off-tank and the boss tank when adds throw most of the swings", () => {
  // Our 12:24 Elder Minderel kill: the boss tank took only 12% of the hits, but kept blocking.
  const hits: Hit[] = [
    [0, 497],
    [1, 232],
    [2, 130],
    [3, 51],
    [4, 164],
  ];
  assert.deepEqual(
    tanks(pull([DRUID, PALADIN, WARRIOR, SHAMAN, undefined], hits, { 0: 300, 1: 22, 2: 220 })),
    [0, 1, 2, 4],
  );
  assert.deepEqual(tanks(pull([DRUID, PALADIN, WARRIOR, SHAMAN, 1490], hits, { 0: 300, 1: 22, 2: 220 })), [0, 1, 2]);
});

test("rolesOf: Forever's shield seal marks a paladin off-tank who was hit little and barely used Holy Shield", () => {
  // Our 4:04 Wild King wipe: 6 of the melee hits, Seal of Fury 13 times and Holy Shield twice.
  const summary = pull(
    [PALADIN, WARRIOR, PALADIN],
    [
      [0, 6],
      [1, 40],
      [2, 3],
    ],
    { 1: 30 },
  );
  const cast = (unit: number, spell: string, count: number) =>
    summary.player_casts!.push(...Array.from({ length: count }, (_, t) => ({ t, unit, spell_id: 3, spell }) as never));
  cast(0, "Holy Shield", 2);
  cast(2, "Seal of Wisdom", 13);
  assert.deepEqual(tanks(summary), [1]);
  cast(0, "Seal of Fury", 13);
  assert.deepEqual(tanks(summary), [0, 1]);
});

test("rolesOf: a chased healer, a caster and one stray taunt aren't tanks", () => {
  const hits: Hit[] = [
    [0, 50],
    [1, 25],
    [2, 20],
    [3, 5],
  ];
  assert.deepEqual(tanks(pull([WARRIOR, PALADIN, 1482, WARRIOR], hits, { 0: 9, 3: 1 }, [1])), [0]);
});

test("rolesOf: a couple of hits in a pull that ended at once names nobody", () => {
  assert.deepEqual(tanks(pull([WARRIOR, DRUID], [[1, 2]])), []);
  assert.deepEqual(tanks(pull([WARRIOR, DRUID], [])), []);
});
