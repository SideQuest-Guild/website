import { test } from "node:test";
import assert from "node:assert/strict";
import { castEvidence, matchRotation, talentAdvice } from "./rotation-guides.ts";
import type { PullSummary, TalentTree } from "./api";
import { casters } from "./rotation-casters.ts";
import { physical } from "./rotation-physical.ts";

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
