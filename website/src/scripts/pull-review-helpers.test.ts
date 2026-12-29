// Run with `node --test src/scripts/*.test.ts` (see package.json's "test:unit"). Pure module, no browser needed.
import assert from "node:assert/strict";
import { test } from "node:test";

import type { PullListItem, PullTrack, RaidGuideDataRaid } from "./api";
import {
  bossHealth,
  convexHull,
  formatDuration,
  formatPercent,
  formatPercentile,
  groupPullsByNight,
  isAvoidableAbility,
  isAvoidableHit,
  matchGuideAbility,
  matchGuideBoss,
  normalizeGuideName,
  percentileTier,
  playerTotals,
  projectPosition,
  sampleTrackAt,
  specClass,
  wclBadge,
} from "./pull-review-helpers.ts";

test("projectPosition: north-up screen coordinates flip and swap the world axes", () => {
  assert.deepEqual(projectPosition(1269.5, -3818.9), { x: 3818.9, y: -1269.5 });
  assert.deepEqual(projectPosition(0, 0), { x: -0, y: -0 });
});

test("specClass: Forever class IDs include all tank classes and keep missing IDs distinct from priests", () => {
  assert.equal(specClass(1491), "warrior");
  assert.equal(specClass(1484), "druid");
  assert.equal(specClass(1486), "paladin");
  assert.equal(specClass(1485), "hunter");
  assert.equal(specClass(1487), "priest");
  assert.equal(specClass(1489), "shaman");
  assert.equal(specClass(1490), "warlock");
  assert.equal(specClass(1488), "rogue");
  assert.equal(specClass(1482), "mage");
  assert.equal(specClass(9999), null);
  assert.equal(specClass(undefined), null);
});

test("player totals: same-named totems, indirect guardians and unknown pets count once under the right owner", () => {
  const player = { kind: "player" as const, name: "Storm", guid: "Player-1", max_hp: 500 };
  const pet = { kind: "pet" as const, name: "Magma Totem IV", guid: "Creature-1", max_hp: 5 };
  const units = [
    player,
    { ...pet, owner: 0 },
    { ...player, guid: "Player-2" },
    { ...pet, owner: 2 },
    { ...pet, name: "Unknown", owner: 1 },
    { ...pet, owner: 99 },
    { ...pet, owner: 6 },
    pet,
  ];
  const totals = [1, 0, 3, 4, 5, 6, 7].map((unit) => ({
    unit,
    damage_done: 10 + unit,
    healing_done: 4,
    overhealing: 0,
    damage_taken: 0,
  }));
  assert.deepEqual(playerTotals({ units, totals }), [
    { unit: null, damage_done: 48, healing_done: 12, summons: 3 },
    { unit: 0, damage_done: 35, healing_done: 12, summons: 2 },
    { unit: 2, damage_done: 13, healing_done: 4, summons: 1 },
  ]);
});

test("normalizeGuideName: lowercases, strips punctuation, drops a leading 'the '", () => {
  assert.equal(normalizeGuideName("The Ancient of Decay"), "ancient of decay");
  assert.equal(normalizeGuideName("Chillhowl"), "chillhowl");
  assert.equal(normalizeGuideName("Rot-Cloud!"), "rotcloud");
});

const RAIDS: RaidGuideDataRaid[] = [
  {
    slug: "barrow-deeps",
    name: "Barrow Deeps",
    bosses: [
      {
        name: "Deepscar Matriarch",
        aliases: ["Chillhowl"],
        npc_id: 259867,
        anchor: "stop-1",
        url: "/raid-guides/barrow-deeps/#stop-1",
        kill_targets: null,
        abilities: [
          {
            name: "Stalagmite Upheaval",
            spell_id: 1302987,
            what: "Every 10 seconds, bursts under a random player for frost damage to them and everyone within 5 yards.",
            answer: "everyone",
            front: false,
          },
          {
            name: "Rime Slam",
            spell_id: 1302623,
            what: "A frost hit on the tank every 10 seconds.",
            answer: "tank",
            front: false,
          },
          {
            name: "Frost Breath",
            spell_id: 1302999,
            what: "A frontal cone; only the tank should ever be in front of her.",
            answer: "tank",
            front: true,
          },
        ],
        tank: "Swap stacks.",
        healer: "Heal through the Blizzard.",
        dps: "Spread out and dodge the boulders.",
        kicks_cc: "",
      },
    ],
    floors: [],
  },
];

test("matchGuideBoss: matches by exact name", () => {
  const match = matchGuideBoss(RAIDS, "Deepscar Matriarch");
  assert.equal(match?.boss.name, "Deepscar Matriarch");
  assert.equal(match?.raid.slug, "barrow-deeps");
});

test("matchGuideBoss: matches by alias and is case/punctuation insensitive", () => {
  assert.equal(matchGuideBoss(RAIDS, "chillhowl")?.boss.name, "Deepscar Matriarch");
  assert.equal(matchGuideBoss(RAIDS, "THE Deepscar Matriarch!")?.boss.name, "Deepscar Matriarch");
});

test("matchGuideBoss: null for an encounter no guide has", () => {
  assert.equal(matchGuideBoss(RAIDS, "Totally Unknown Boss"), null);
});

test("matchGuideAbility: matches by spell_id first, falls back to name", () => {
  const boss = RAIDS[0]!.bosses[0]!;
  assert.equal(matchGuideAbility(boss, 1302987, "renamed in-game")?.name, "Stalagmite Upheaval");
  assert.equal(matchGuideAbility(boss, null, "Rime Slam")?.name, "Rime Slam");
  assert.equal(matchGuideAbility(boss, 999, "Nonexistent"), null);
});

test("isAvoidableAbility: everyone-answer abilities and dodge/spread text count as avoidable", () => {
  const boss = RAIDS[0]!.bosses[0]!;
  assert.equal(isAvoidableAbility(boss.abilities[0]!), true); // answer: "everyone"
  assert.equal(isAvoidableAbility(boss.abilities[1]!), false); // answer: "tank", no avoidable text
});

test("isAvoidableHit: without an analysis, front is ignored (today's behaviour)", () => {
  const front = RAIDS[0]!.bosses[0]!.abilities[2]!; // Frost Breath, front: true
  assert.equal(isAvoidableHit(front, 0, null), isAvoidableAbility(front));
  assert.equal(isAvoidableHit(front, 0, null), false); // answer "tank", no avoidable text
});

test("isAvoidableHit: with an analysis, a front hit on a tank is never avoidable", () => {
  const front = RAIDS[0]!.bosses[0]!.abilities[2]!; // Frost Breath, front: true
  assert.equal(isAvoidableHit(front, 0, [0]), false); // unit 0 is a tank
  assert.equal(isAvoidableHit(front, 1, [0]), true); // unit 1 isn't a tank, so it's on them
});

test("isAvoidableHit: a non-front ability still follows isAvoidableAbility even with an analysis", () => {
  const boss = RAIDS[0]!.bosses[0]!;
  assert.equal(isAvoidableHit(boss.abilities[0]!, 1, [0]), true); // answer: "everyone"
  assert.equal(isAvoidableHit(boss.abilities[1]!, 1, [0]), false); // answer: "tank", no avoidable text
});

test("formatDuration: ms to m:ss, clamped at zero", () => {
  assert.equal(formatDuration(191000), "3:11");
  assert.equal(formatDuration(5000), "0:05");
  assert.equal(formatDuration(-100), "0:00");
  assert.equal(formatDuration(Number.NaN), "0:00");
});

test("formatPercent: rounds to a whole percent, '?' for null", () => {
  assert.equal(formatPercent(42.1), "42%");
  assert.equal(formatPercent(0), "0%");
  assert.equal(formatPercent(null), "?");
});

test("percentileTier: six bands, gray below 50 and for null (no percentile yet)", () => {
  assert.equal(percentileTier(null), "gray");
  assert.equal(percentileTier(0), "gray");
  assert.equal(percentileTier(49.9), "gray");
  assert.equal(percentileTier(50), "green");
  assert.equal(percentileTier(74.9), "green");
  assert.equal(percentileTier(75), "blue");
  assert.equal(percentileTier(94.9), "blue");
  assert.equal(percentileTier(95), "purple");
  assert.equal(percentileTier(98.9), "purple");
  assert.equal(percentileTier(99), "orange");
  assert.equal(percentileTier(99.9), "orange");
  assert.equal(percentileTier(100), "pink");
});

test("formatPercentile: rounds to a whole number, em dash for null", () => {
  assert.equal(formatPercentile(92.4), "92");
  assert.equal(formatPercentile(0), "0");
  assert.equal(formatPercentile(null), "—");
});

function pull(overrides: Partial<PullListItem>): PullListItem {
  return {
    id: "p1",
    url: "https://sidequest-guild.com/pulls/pull/?id=p1",
    zone: "The Barrow Deeps",
    encounter_name: "Deepscar Matriarch",
    success: false,
    boss_hp_pct_end: 42.1,
    fight_ms: 191000,
    started_at: "2026-12-11T02:15:03.123Z",
    attempt: 1,
    night_id: "night-1",
    death_count: 2,
    review_status: "done",
    pug: false,
    ...overrides,
  };
}

test("groupPullsByNight: keeps newest-first order, groups consecutive same-night pulls", () => {
  const pulls = [
    pull({ id: "a", night_id: "night-2", started_at: "2026-12-12T01:00:00Z" }),
    pull({ id: "b", night_id: "night-1", started_at: "2026-12-11T02:00:00Z" }),
    pull({ id: "c", night_id: "night-1", started_at: "2026-12-11T01:30:00Z" }),
  ];
  const groups = groupPullsByNight(pulls);
  assert.equal(groups.length, 2);
  assert.deepEqual(
    groups.map((g) => g.pulls.map((p) => p.id)),
    [["a"], ["b", "c"]],
  );
  assert.equal(groups[0]!.night_id, "night-2");
});

test("convexHull: returns the outer points of a position cloud, drops interior points", () => {
  const hull = convexHull([
    { x: 0, y: 0 },
    { x: 10, y: 0 },
    { x: 10, y: 10 },
    { x: 0, y: 10 },
    { x: 5, y: 5 }, // interior
  ]);
  assert.equal(hull.length, 4);
  assert.equal(
    hull.some((p) => p.x === 5 && p.y === 5),
    false,
  );
});

test("convexHull: fewer than 3 distinct points returns them unchanged", () => {
  assert.deepEqual(convexHull([{ x: 1, y: 1 }]), [{ x: 1, y: 1 }]);
  assert.deepEqual(convexHull([]), []);
});

const TRACK: PullTrack[] = [
  [0, 0, 0, 100],
  [500, 10, 0, 90],
  [1000, 20, 0, 80],
];

test("sampleTrackAt: interpolates between bracketing samples", () => {
  const { sample } = sampleTrackAt(TRACK, 0, 250);
  assert.equal(sample?.x, 5);
  assert.equal(sample?.hpPct, 95);
});

test("sampleTrackAt: a short correction after a long silence stays in the last second", () => {
  const gap: PullTrack[] = [
    [0, 0, 0, 100],
    [10_000, 6, 0, 50],
  ];
  assert.equal(sampleTrackAt(gap, 0, 9000).sample?.x, 0);
  assert.equal(sampleTrackAt(gap, 0, 9500).sample?.x, 3);
});

test("sampleTrackAt: long runs don't snap across the room or bring damage forward", () => {
  const gap: PullTrack[] = [
    [0, 0, 0, 100],
    [10_000, 0, 21, 50],
  ];
  assert.deepEqual(sampleTrackAt(gap, 0, 8000).sample, { x: 0, y: 7, hpPct: 100 });
  assert.deepEqual(sampleTrackAt(gap, 0, 9500).sample, { x: 0, y: 17.5, hpPct: 75 });
  assert.deepEqual(sampleTrackAt(gap, 0, 10000).sample, { x: 0, y: 21, hpPct: 50 });
  gap[1]![1] = 70;
  assert.equal(sampleTrackAt(gap, 1, 6000).sample?.x, 0, "don't invent a run across the whole gap");
  assert.equal(sampleTrackAt(gap, 0, 8000).sample?.x, 35);
});

test("sampleTrackAt: exact sample times return that sample unmodified", () => {
  assert.equal(sampleTrackAt(TRACK, 0, 500).sample?.x, 10);
});

test("sampleTrackAt: before the first sample is null (not on the field yet)", () => {
  assert.equal(sampleTrackAt(TRACK, 0, -100).sample, null);
});

test("sampleTrackAt: after the last sample holds its last value", () => {
  const { sample } = sampleTrackAt(TRACK, 0, 5000);
  assert.equal(sample?.x, 20);
  assert.equal(sample?.hpPct, 80);
});

test("sampleTrackAt: the cursor can walk backward for scrubbing", () => {
  const forward = sampleTrackAt(TRACK, 0, 1000);
  const backward = sampleTrackAt(TRACK, forward.cursor, 100);
  assert.equal(backward.sample?.x, 2);
});

test("sampleTrackAt: an empty track is always null", () => {
  assert.deepEqual(sampleTrackAt([], 0, 100), { cursor: 0, sample: null });
});

test("bossHealth: an onlooker with more health isn't the boss", () => {
  const units = [
    { guid: "Player-1", name: "Legs", kind: "player" as const, max_hp: 9000 },
    { guid: "Creature-1", name: "Lady Starsong", kind: "boss" as const, npc_id: 250083, max_hp: 2_125_489 },
    { guid: "Creature-2", name: "Bandalar", kind: "boss" as const, npc_id: 249790, max_hp: 1_505_108 },
  ];
  const hit = { unit: 0, spell_id: 1, spell: "Melee", source_npc_id: 249790, hits: 1, amount: 900 };
  assert.equal(bossHealth({ units, damage_taken: [hit] }), 1_505_108);
  assert.equal(bossHealth({ units, damage_taken: [] }), 2_125_489); // nobody was hit: nothing tells them apart
  assert.equal(bossHealth({ units: [], damage_taken: [] }), 0);
});

test("wclBadge: rounds down, so 99.9 is never a 100, and keeps Warcraft Logs' color bands", () => {
  const seen = [0, 24.9, 25, 50, 74.99, 75, 95, 99.9, 100].map((value) =>
    /data-tier="(\w+)">(\d+)</.exec(wclBadge(value))!.slice(1),
  );
  assert.deepEqual(seen, [
    ["gray", "0"],
    ["gray", "24"],
    ["green", "25"],
    ["blue", "50"],
    ["blue", "74"],
    ["purple", "75"],
    ["orange", "95"],
    ["pink", "99"],
    ["gold", "100"],
  ]);
  assert.match(wclBadge(null), /—/);
});
