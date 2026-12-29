// What everyone had on as the pull started: flask, elixirs, food, and the class buffs somebody there could have cast.
// Pure, so it's unit-tested directly (pull-readiness.test.ts); pull-verdict-panel.ts draws it.
import type { CharClass, PullSummary } from "./api";
import data from "../data/pull-buffs.json" with { type: "json" };
import type { Role } from "./pull-report-totals.ts";
import { specClass } from "./pull-review-helpers.ts";

const BUFFS = data.buffs as unknown as Record<
  string,
  [kind: "flask" | "elixir" | "food" | "extra" | "class", name: string]
>;

export type Readiness = {
  unit: number;
  flask: string | null;
  elixirs: string[];
  food: string | null;
  extras: string[];
  /** Class buffs they should have had. */
  missing: string[];
};

const NO_MANA = new Set<CharClass | null>(["warrior", "rogue"]);

/** Which class buffs a player wants, and whose they are. */
const CLASS_BUFFS: [
  name: string,
  from: CharClass,
  wants: (klass: CharClass | null, role: Role | undefined) => boolean,
][] = [
  ["Fortitude", "priest", () => true],
  ["Mark of the Wild", "druid", () => true],
  ["Intellect", "mage", (klass) => !NO_MANA.has(klass)],
  ["Spirit", "priest", (klass, role) => role === "healer" || klass === "mage" || klass === "priest"],
  ["Kings", "paladin", () => true],
  ["Might", "paladin", (klass) => klass === "warrior" || klass === "rogue"],
  ["Wisdom", "paladin", (klass, role) => role === "healer" || klass === "mage" || klass === "priest"],
];
/** Every priest, druid and mage can cast these. The rest take a talent, so they count once someone has one. */
const EVERYONES = new Set(["Fortitude", "Mark of the Wild", "Intellect"]);
const BLESSINGS = new Set(["Kings", "Might", "Wisdom", "Salvation", "Light", "Sanctuary"]);

/** Worst prepared first. Null when the upload is from a Companion that didn't send buffs. */
export function readinessOf(summary: PullSummary, roles: Map<number, Role>): Readiness[] | null {
  const players = summary.units.flatMap((unit, index) =>
    unit.kind === "player" && unit.buffs ? [{ index, klass: specClass(unit.spec_id), buffs: unit.buffs }] : [],
  );
  if (!players.length) return null;
  const rows = players.map(({ index, klass, buffs }) => {
    const named = (kind: string) => [
      ...new Set(buffs.flatMap((id) => (BUFFS[id]?.[0] === kind ? [BUFFS[id]![1]] : []))),
    ];
    return { index, klass, named, classes: new Set(named("class")) };
  });
  const paladins = rows.filter(({ klass }) => klass === "paladin").length;
  const offered = CLASS_BUFFS.filter(
    ([name, from]) =>
      rows.some(({ classes }) => classes.has(name)) ||
      (EVERYONES.has(name) && rows.some(({ klass }) => klass === from)),
  );
  return rows
    .map(({ index, klass, named, classes }): Readiness => {
      const blessings = [...classes].filter((name) => BLESSINGS.has(name)).length;
      return {
        unit: index,
        flask: named("flask")[0] ?? null,
        elixirs: named("elixir"),
        food: named("food")[0] ?? null,
        extras: named("extra"),
        missing: offered.flatMap(([name, , wants]) =>
          // One blessing per paladin: with every paladin's on them, there was no room for another.
          classes.has(name) || !wants(klass, roles.get(index)) || (BLESSINGS.has(name) && blessings >= paladins)
            ? []
            : [name],
        ),
      };
    })
    .toSorted((a, b) => gaps(b) - gaps(a));
}

/** The buffs nobody could cast, and the class that wasn't there: `["Fortitude", "priest"]`. */
export function absentClasses(summary: PullSummary): [buff: string, klass: CharClass][] {
  const there = new Set(summary.units.map((unit) => (unit.kind === "player" ? specClass(unit.spec_id) : null)));
  return CLASS_BUFFS.flatMap(([name, from]) => (EVERYONES.has(name) && !there.has(from) ? [[name, from]] : []));
}

/** How unprepared, for the order: a flask is worth the most. */
export function gaps(row: Readiness): number {
  return (row.flask ? 0 : 4) + (row.elixirs.length ? 0 : 2) + (row.food ? 0 : 2) + row.missing.length;
}

/** "No flask: Beast and Crista", one line for each thing somebody went without. */
export function gapLines(rows: Readiness[], name: (unit: number) => string): { what: string; who: string[] }[] {
  const who = (test: (row: Readiness) => boolean) => rows.filter(test).map(({ unit }) => name(unit));
  return [
    { what: "No flask", who: who((row) => !row.flask) },
    { what: "No elixir", who: who((row) => !row.elixirs.length) },
    { what: "No food", who: who((row) => !row.food) },
    ...CLASS_BUFFS.map(([buff]) => ({ what: `No ${buff}`, who: who((row) => row.missing.includes(buff)) })),
  ].filter((line) => line.who.length);
}
