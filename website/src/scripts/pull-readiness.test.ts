// Run with `node --test src/scripts/*.test.ts` (see package.json's "test:unit"). Pure module, no browser needed.
import assert from "node:assert/strict";
import { test } from "node:test";

import type { PullSummary } from "./api";
import { absentClasses, gapLines, readinessOf } from "./pull-readiness.ts";

// Real ids: Flask of the Titans, Elixir of the Mongoose, stamina and spell damage food, the XP that comes with food.
const [TITANS, MONGOOSE, STAMINA, SPELL, XP] = [17626, 17538, 1248406, 1249520, 1243969];
const [KINGS, MIGHT, WISDOM, MARK, BRILLIANCE] = [25898, 25782, 25894, 21850, 23028];
const [WARRIOR, PALADIN, MAGE, DRUID] = [1491, 1486, 1482, 1484];

const raid = (players: [spec: number, buffs: number[] | undefined][]) =>
  ({
    units: players.map(([spec_id, buffs], i) => ({ name: `P${i}`, kind: "player", spec_id, buffs })),
  }) as unknown as PullSummary;
const name = (unit: number) => `P${unit}`;

test("a pull without buffs says nothing about anyone", () => {
  assert.equal(readinessOf(raid([[WARRIOR, undefined]]), new Map()), null);
});

test("worst prepared first, and food is named by what it gives", () => {
  const rows = readinessOf(
    raid([
      [WARRIOR, [TITANS!, MONGOOSE!, STAMINA!, XP!]],
      [WARRIOR, [XP!]],
      [MAGE, [SPELL!, BRILLIANCE!]],
    ]),
    new Map(),
  )!;
  assert.deepEqual(
    rows.map(({ unit }) => unit),
    [1, 2, 0],
  );
  assert.deepEqual(
    rows.map(({ flask, elixirs, food }) => [flask, elixirs, food]),
    [
      [null, [], null],
      [null, [], "Spell damage food"],
      ["Flask of the Titans", ["Elixir of the Mongoose"], "Stamina food"],
    ],
  );
  assert.deepEqual(gapLines(rows, name).slice(0, 3), [
    { what: "No flask", who: ["P1", "P2"] },
    { what: "No elixir", who: ["P1", "P2"] },
    { what: "No food", who: ["P1"] },
  ]);
});

test("only buffs somebody there could cast, and only for those who want them", () => {
  const rows = readinessOf(
    raid([
      [WARRIOR, [KINGS!]],
      [MAGE, [MARK!, KINGS!]],
      [DRUID, [MARK!, BRILLIANCE!]],
      [PALADIN, [MARK!, BRILLIANCE!, KINGS!]],
    ]),
    new Map(),
  )!;
  const missing = Object.fromEntries(rows.map((row) => [row.unit, row.missing]));
  // No priest, so nobody is short of Fortitude; a warrior has no mana for Intellect.
  assert.deepEqual(missing, { 0: ["Mark of the Wild"], 1: ["Intellect"], 2: ["Kings"], 3: [] });
});

test("one paladin's blessing is all a player can have", () => {
  const one = readinessOf(
    raid([
      [WARRIOR, [MIGHT!]],
      [PALADIN, [KINGS!]],
    ]),
    new Map(),
  )!;
  assert.deepEqual(one.find((row) => row.unit === 0)!.missing, []);
  const two = readinessOf(
    raid([
      [WARRIOR, [MIGHT!]],
      [PALADIN, [KINGS!]],
      [PALADIN, [KINGS!, WISDOM!]],
    ]),
    new Map(),
  )!;
  assert.deepEqual(two.find((row) => row.unit === 0)!.missing, ["Kings"]);
});

test("absentClasses: the buff nobody was there to cast", () => {
  assert.deepEqual(
    absentClasses(
      raid([
        [MAGE, []],
        [DRUID, []],
      ]),
    ),
    [["Fortitude", "priest"]],
  );
});
