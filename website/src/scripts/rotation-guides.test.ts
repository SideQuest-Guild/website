import { test } from "node:test";
import assert from "node:assert/strict";
import { castEvidence, matchRotation, priorityText, spellAllowed, talentAdvice } from "./rotation-guides.ts";
import type { LoggedTalents, PriorityStep } from "./rotation-guides.ts";
import type { PullSummary, TalentTree } from "./api";
import { casters } from "./rotation-casters.ts";
import { physical } from "./rotation-physical.ts";

const guides = [...casters, ...physical];

const mage = casters.filter((g) => g.className === "mage");
const fire = mage.find((g) => g.tree === "Fire")!;
const spell = (unit: number, t: number, name: string) => ({ unit, t, spell_id: 1, spell: name });

test("shared spells and tied talents don't assign a build, a distinctive cast can break the tie", () => {
  const tied = [
    { name: "Fire", points: 20 },
    { name: "Frost", points: 20 },
  ];
  assert.equal(matchRotation(mage, tied, [spell(1, 1, "Wand")]), undefined);
  assert.equal(matchRotation(mage, tied, [spell(1, 1, "Pyroblast")]), fire);
  assert.equal(matchRotation(mage, [{ name: "Frost", points: 31 }], [spell(1, 1, "Pyroblast")])?.tree, "Frost");
  assert.equal(
    matchRotation(
      physical.filter((g) => g.className === "druid"),
      [{ name: "Feral Combat", points: 33 }],
      [],
    ),
    undefined,
  );
});

test("talent suggestions only name recognized, underinvested nodes of full builds", () => {
  const trees = [{ nodes: [{ name: "Ignite", id: 42, max_rank: 5 }] }] as TalentTree[];
  assert.deepEqual(talentAdvice(fire, trees, new Map([[42, 2]])), []);
  const ranks = new Map(Array.from({ length: 10 }, (_, i) => [i + 1, 5] as [number, number]));
  ranks.set(42, 1);
  assert.match(talentAdvice(fire, trees, ranks).join(""), /^Ignite \(1\/5\)/);
  ranks.set(42, 5);
  ranks.set(1, 1);
  assert.deepEqual(talentAdvice(fire, trees, ranks), []);
});

test("only successful casts by the selected player count; a death and resurrection aren't an idle gap", () => {
  const log = {
    player_casts: [
      spell(0, 100, "Fireball"),
      spell(1, 1000, "Ice Lance"),
      spell(0, 6500, "Fireball"),
      spell(0, 31000, "Pyroblast"),
    ],
    deaths: [
      { unit: 0, t: 8000 },
      { unit: 1, t: 500 },
    ],
  } as PullSummary;
  const result = castEvidence(log, 0);
  assert.deepEqual(
    [...result.counts],
    [
      ["Fireball", 2],
      ["Pyroblast", 1],
    ],
  );
  assert.deepEqual(result.gap, { start: 100, ms: 6400 });
  assert.deepEqual(castEvidence({ deaths: [] } as unknown as PullSummary, 0).casts, []);
});

function mentions(step: PriorityStep, name: string): boolean {
  return new RegExp(`\\b${name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}\\b`, "i").test(step.text);
}

/** `checkable` spells and a priority paragraph for one player, the same way `pull-rotation.ts`'s `advice` builds
 * them — kept in this test file rather than importing `pull-rotation.ts`, which (unlike this module) pulls in
 * real runtime values from `./api` that plain `node --test` can't resolve without a bundler. */
function render(guide: (typeof guides)[number], build: LoggedTalents, counts: Record<string, number>) {
  const lower = new Map(Object.entries(counts).map(([name, n]) => [name.toLowerCase(), n]));
  const relevant = guide.spells.map((name) => ({ spell: name, count: lower.get(name.toLowerCase()) ?? 0 }));
  const checkable = relevant.filter(({ spell: name }) => spellAllowed(guide, name, build));
  const missing = checkable.some(({ count }) => count) ? checkable.find(({ count }) => !count) : null;
  return { priority: priorityText(guide, build), missing: missing?.spell };
}

test("an Arcane 35 / Fire 13 / Frost 3 mage's advice never names a spell outside that build", () => {
  const arcane = mage.find((g) => g.tree === "Arcane")!;
  // Arcane Blast, Arcane Wrath, Presence of Mind and Arcane Power are all invested (plausible at 35 Arcane
  // points); the 13 Fire points never touched the single-rank Pyroblast node.
  const trees = [
    {
      name: "Arcane",
      nodes: [
        { id: 1, name: "Arcane Blast", max_rank: 1 },
        { id: 2, name: "Arcane Wrath", max_rank: 1 },
        { id: 3, name: "Presence of Mind", max_rank: 1 },
        { id: 4, name: "Arcane Power", max_rank: 1 },
      ],
    },
    { name: "Fire", nodes: [{ id: 5, name: "Pyroblast", max_rank: 1 }] },
    { name: "Frost", nodes: [] },
  ] as TalentTree[];
  const ranks = new Map([
    [1, 1],
    [2, 1],
    [3, 1],
    [4, 1],
    [5, 0],
  ]);
  const { priority, missing } = render(
    arcane,
    { trees, ranks },
    {
      "Arcane Blast": 5,
      "Fire Blast": 3,
      "Arcane Missiles": 2,
      "Arcane Wrath": 4,
    },
  );
  assert.doesNotMatch(priority, /Pyroblast/);
  assert.equal(missing, undefined);
});

test("no guide reminds players of buffs or creature-type spells, which a recording can't confirm", () => {
  const ret = physical.find((g) => g.className === "paladin" && g.role === "dps")!;
  const { missing } = render(ret, null, { Judgement: 39, "Holy Strike": 32, "Hammer of Wrath": 7 });
  assert.equal(missing, undefined, "a paladin who used everything they could is told nothing is missing");
  const unknowable =
    /Exorcism|Holy Wrath|Undead|Blessing of|Retribution Aura|Devotion Aura|Trueshot Aura|Aspect of|Battle Shout|Pre-pull: Lightning Shield/;
  for (const guide of guides) {
    assert.doesNotMatch(priorityText(guide, null), unknowable, `${guide.className}/${guide.tree}`);
    assert.ok(!guide.spells.some((name) => unknowable.test(name)), `${guide.className}/${guide.tree} spells`);
    // Any step may be the first one shown, so none can lean on the step before it.
    for (const step of guide.priority) assert.doesNotMatch(step.text, /^(Or|Then|And) /);
  }
});

test("every priority step naming a spell or proc a talent gives needs that talent", () => {
  // Verified against wowsims/forever's talent tree data (ui/sim/talents/trees/*.json on GitHub), not memory: every
  // one of these is a real talent node in WoW Forever, several (Pyroblast, Incinerate, Mutilate...) unlike
  // vanilla/Classic where the same-named spell is a baseline trainer spell.
  const talentTaughtSpells = [
    "Pyroblast",
    "Arcane Blast",
    "Arcane Wrath",
    "Presence of Mind",
    "Arcane Power",
    "Ice Lance",
    "Ice Barrier",
    "Siphon Life",
    "Conflagrate",
    "Shadowburn",
    "Incinerate",
    "Mind Flay",
    "Prayer of Mending",
    "Penance",
    "Inner Focus",
    "Insect Swarm",
    "Swiftmend",
    "Wild Growth",
    "Lightning Mastery",
    "Holy Shock",
    "Light's Vigil",
    "Summon Hawk",
    "Trueshot Aura",
    "Blade Flurry",
    "Bloodthirst",
    "Shield Slam",
    "Mortal Strike",
    "Spearing Strike",
    "Seal of Command",
    "Holy Shield",
    "Hemorrhage",
    "Premeditation",
    "Mutilate",
    "Primal Bite",
    "Lacerate",
    "Shifting Power",
    "Feral Charge",
    "Stormstrike",
    "Sniper Shot",
    "Strider Kick",
    "Lone Wolf",
    // Spells and procs found by checking every guide against the site's own talent trees.
    "Wrack",
    "Missile Barrage",
    "Heating Up",
    "Fingers of Frost",
    "Winter's Chill",
    "Incineration",
    "Nightfall",
    "Decimation",
    "Litany of Light",
    "Renewed Hope",
    "Eclipse",
    "Infusion of Light",
    "Unsealed Wrath",
    "Maelstrom Weapon",
    "Spirit Weapons",
    "Improved Tracking",
    "Expose Prey",
    "Venom",
  ];
  for (const guide of guides) {
    for (const step of guide.priority) {
      for (const name of talentTaughtSpells) {
        if (mentions(step, name)) {
          assert.ok(
            step.needs?.includes(name),
            `${guide.className}/${guide.tree}: "${step.text}" names ${name} without its talent condition`,
          );
        }
      }
    }
  }
});
