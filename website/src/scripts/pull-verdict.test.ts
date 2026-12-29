// Run with `node --test src/scripts/*.test.ts` (see package.json's "test:unit"). Pure module, no browser needed.
import assert from "node:assert/strict";
import { test } from "node:test";

import type { PullReportFight, PullSummary, RaidGuideDataBoss } from "./api";
import type { Role } from "./pull-report-totals.ts";
import { comparePulls, discordText, listNames, verdictOf } from "./pull-verdict.ts";

const BOSS = 20;
const SPIRIT = 21;
const OTHER_SPIRIT = 22;
const NAMES =
  "Tank Offtank Neap Tree Bigjose Breach Idio Vaxh Aewie Elzam Azife Nyra Beast Pure Miracle Crista He Kaz Orion Kid".split(
    " ",
  );
const name = (unit: number) => ["King", "Wild Spirit", "Wild Spirit"][unit - BOSS] ?? NAMES[unit]!;
const ROLES = new Map<number, Role>([
  [0, "tank"],
  [1, "tank"],
  [3, "healer"],
  [6, "healer"],
]);
const GUIDE = {
  name: "The King",
  abilities: [
    { name: "Wild Spirits", spell_id: null, what: "Kite it.", answer: "everyone", front: false },
    { name: "Cosmic Wrath", spell_id: null, what: "Swap.", answer: "tank", front: false },
  ],
} as unknown as RaidGuideDataBoss;

type Blow = [t: number, unit: number, spell: string, source: number];
function pull(blows: Blow[], over: Partial<PullSummary> = {}, success = false): PullSummary {
  return {
    encounter: { name: "The King", fight_ms: 240_000, success },
    units: [
      ...NAMES.map((n) => ({ name: n, kind: "player" })),
      { name: "King", kind: "boss" },
      { name: "Wild Spirit", kind: "npc" },
      { name: "Wild Spirit", kind: "npc" },
    ],
    tracks: { step_ms: 500, units: {} },
    deaths: blows.map(([t, unit, spell, source]) => ({
      t,
      unit,
      killing_blow: { source, spell, spell_id: 5, amount: 1, overkill: 0 },
      recap: [],
    })),
    debuffs: [],
    debuff_windows: [],
    player_casts: [],
    boss_hp: [
      [0, 100],
      [100_000, 50],
    ],
    totals: NAMES.map((_, unit) => ({ unit, damage_done: 1000, healing_done: 0, overhealing: 0, damage_taken: 0 })),
    ...over,
  } as unknown as PullSummary;
}
const judge = (summary: PullSummary) => verdictOf(summary, ROLES, GUIDE, name);

test("an add that kills one player and explodes on two more is one cause, named with what the guide says", () => {
  const verdict = judge(
    pull(
      [
        [100_000, 2, "Melee", SPIRIT],
        [100_060, 3, "Detonate", SPIRIT],
        [100_060, 4, "Detonate", SPIRIT],
        [150_000, 9, "Melee", BOSS],
      ],
      {
        debuff_windows: [{ unit: 2, spell: "Fixate", spell_id: 9, t: 90_000, end: 100_000 }],
        tracks: { step_ms: 500, units: { 2: [90_000, 95_000, 99_000].map((t, i) => [t, i * 3, 0, 90]) } },
      } as unknown as Partial<PullSummary>,
    ),
  );
  assert.equal(verdict.headline, "A Wild Spirit killed Neap, Tree and Bigjose");
  assert.equal(verdict.detail, "3 died within 1s, 1 of them a healer.");
  assert.equal(verdict.start, 100_000);
  assert.deepEqual(verdict.steps[0]!.notes, ["Neap: Fixate for 10s, moved 6 yards, 90% health 1s before"]);
  assert.deepEqual(verdict.focus, [{ title: "Wild Spirits", text: "Kite it." }]);
  assert.equal(verdict.killAt, 200_000);
  assert.equal(verdict.killers[0]!.cause, "Wild Spirit");
});

test("two adds in a row are named together", () => {
  const verdict = judge(
    pull([
      [100_000, 2, "Melee", SPIRIT],
      [107_000, 4, "Detonate", OTHER_SPIRIT],
      [107_100, 5, "Detonate", OTHER_SPIRIT],
    ]),
  );
  assert.equal(verdict.headline, "Wild Spirits killed Neap, Bigjose and Breach");
});

test("dead tanks beat the raid damage around them", () => {
  const verdict = judge(
    pull([
      [90_000, 4, "Malignancy", BOSS],
      [95_000, 0, "Cosmic Wrath", BOSS],
      [95_100, 1, "Cosmic Wrath", BOSS],
      [97_000, 5, "Dreamfall", BOSS],
    ]),
  );
  assert.equal(verdict.headline, "Tank and Offtank (tanks) died to Cosmic Wrath");
  assert.equal(verdict.start, 90_000);
});

test("early deaths that were battle-ressed aren't the start, and one stray death isn't either", () => {
  const dead: Blow[] = [
    [10_000, 2, "Melee", BOSS],
    [11_000, 4, "Melee", BOSS],
    [12_000, 5, "Melee", BOSS],
  ];
  const back = [2, 4, 5].map((unit) => ({ t: 30_000, unit, spell: "Smite", spell_id: 1 }));
  const verdict = judge(
    pull(
      [
        ...dead,
        [60_000, 7, "Rot", BOSS],
        [62_000, 8, "Rot", BOSS],
        [120_000, 9, "Rot", BOSS],
        [145_000, 0, "Melee", BOSS],
        [147_000, 6, "Rot", BOSS],
      ],
      { player_casts: back },
    ),
  );
  assert.equal(verdict.start, 145_000);
  assert.equal(verdict.headline, "Tank (tank) died to King's melee");
  assert.deepEqual(verdict.down, [7, 8, 9]);
});

test("raid-wide damage isn't a mark on one player, and a healthstone counts as trying", () => {
  const low = [90_000, 95_000, 99_000].map((t) => [t, 0, 0, 30]);
  const verdict = judge(
    pull(
      [
        [100_000, 4, "Rot", BOSS],
        [100_100, 5, "Rot", BOSS],
        [100_200, 8, "Rot", BOSS],
      ],
      {
        debuffs: NAMES.map((_, unit) => ({ unit, spell: "Dreamfall", spell_id: 3, count: 1, uptime_ms: 200_000 })),
        debuff_windows: [{ unit: 4, spell: "Dreamfall", spell_id: 3, t: 95_000, end: null }],
        tracks: { step_ms: 500, units: { 4: low, 5: low } },
        player_casts: [{ t: 80_000, unit: 5, spell: "Major Healthstone", spell_id: 1 }],
      } as unknown as Partial<PullSummary>,
    ),
  );
  assert.deepEqual(verdict.steps[0]!.notes, [
    "Bigjose: under half health for 10s",
    "Breach: under half health for 10s",
  ]);
  assert.deepEqual(verdict.unhealed, [4]);
});

test("a kill, a reset and a pull nobody died in have no cause", () => {
  assert.equal(judge(pull([[5000, 2, "Rot", BOSS]], {}, true)).headline, "Killed in 4:00");
  assert.equal(judge(pull([[5000, 2, "Rot", BOSS]], {}, true)).detail, "1 death on the way.");
  const reset = judge(pull([[5000, 2, "Rot", BOSS]]));
  assert.equal(reset.start, null);
  assert.equal(reset.detail, "Only Neap died, so the raid probably reset.");
  assert.equal(judge(pull([])).detail, "Nobody died, so the raid probably reset.");
});

test("damage lost counts the time spent dead", () => {
  const verdict = judge(pull(NAMES.map((_, unit) => [120_000, unit, "Rot", BOSS])));
  assert.equal(Math.round(verdict.lost), 50);
});

test("listNames: a long list ends in a count, never '1 more'", () => {
  assert.equal(listNames([]), "");
  assert.equal(listNames(["A"]), "A");
  assert.equal(listNames(["A", "B", "C", "D", "E"]), "A, B, C, D and E");
  assert.equal(listNames(["A", "B", "C", "D", "E", "F"]), "A, B, C, D and 2 more");
});

const fight = (id: string, attempt: number, left: number, boss = "King"): PullReportFight =>
  ({
    id,
    attempt,
    encounter_name: boss,
    boss_hp_pct_end: left,
    success: false,
    fight_ms: 10_000,
    players: [{ damage: 5000 }],
    deaths: [],
  }) as unknown as PullReportFight;

test("comparePulls: the try before and the best one, same boss only", () => {
  const night = [fight("x", 1, 1, "Other"), fight("a", 1, 30), fight("b", 2, 60), fight("c", 3, 50)];
  assert.deepEqual(
    comparePulls(night, "c").map((row) => [row.id, row.left, row.dps]),
    [
      ["c", "50%", 500],
      ["b", "60%", 500],
      ["a", "30%", 500],
    ],
  );
  assert.deepEqual(
    comparePulls(night, "b").map(({ label }) => label),
    ["This pull", "The one before, and the best other try"],
  );
  assert.deepEqual(comparePulls(night, "x"), []);
});

test("the Discord text has the cause, the first steps, the advice and who came unprepared", () => {
  const summary = pull([
    [100_000, 2, "Melee", SPIRIT],
    [100_060, 3, "Detonate", SPIRIT],
    [100_060, 4, "Detonate", SPIRIT],
  ]);
  const about = { encounter_name: "The King", attempt: 8, boss_hp_pct_end: 42, fight_ms: 238_000, success: false };
  assert.equal(
    discordText(judge(summary), about, [{ what: "No flask", who: ["Beast", "Crista"] }], name, "https://x.test/p"),
    [
      "**The King #8** · 42% left · 3:58",
      "**A Wild Spirit killed Neap, Tree and Bigjose** at 1:40. 3 died within 1s, 1 of them a healer.",
      "- 1:40 Wild Spirit: Neap, Tree and Bigjose",
      "**Next pull:** Wild Spirits. Kite it.",
      "**No flask:** Beast and Crista",
      "<https://x.test/p>",
    ].join("\n"),
  );
});
