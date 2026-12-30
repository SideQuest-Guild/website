// The raid report's arithmetic: any of a night's fights added together. Pure, so it's unit-tested directly
// (pull-report-totals.test.ts); pull-report.ts draws it.
import type { CharClass, PullDetail, PullReportFight, PullSummary, PullWclParse } from "./api";
import { playerTotals, specClass } from "./pull-review-helpers.ts";

export type ReportPlayerTotal = PullReportFight["players"][number];
export type ReportDeathTotal = Omit<PullReportFight["deaths"][number], "t" | "spell"> & {
  count: number;
  spells: string[];
};
export type ReportTotals = {
  ms: number;
  players: ReportPlayerTotal[];
  taken: { spell_id: number; spell: string; hits: number; amount: number }[];
  deaths: ReportDeathTotal[];
};

/** Unit indices change between pulls, and two characters can share a first name. */
export function combineFights(
  fights: Pick<PullReportFight, "fight_ms" | "players" | "taken" | "deaths">[],
): ReportTotals {
  const players = new Map<string | null, ReportPlayerTotal>();
  const taken = new Map<string, ReportTotals["taken"][number]>();
  const deaths = new Map<string, ReportDeathTotal>();
  let ms = 0;
  for (const fight of fights) {
    ms += fight.fight_ms;
    for (const row of fight.players) {
      const key = row.character_slug ?? row.name;
      const player = players.get(key);
      if (player) {
        player.damage += row.damage;
        player.healing += row.healing;
        player.character_class ??= row.character_class;
      } else players.set(key, { ...row });
    }
    for (const row of fight.taken) {
      const ability = taken.get(row.spell);
      if (ability) {
        ability.hits += row.hits;
        ability.amount += row.amount;
      } else taken.set(row.spell, { ...row });
    }
    for (const row of fight.deaths) {
      const key = row.character_slug ?? row.name;
      let death = deaths.get(key);
      if (!death) {
        death = {
          name: row.name,
          character_class: row.character_class,
          character_slug: row.character_slug,
          count: 0,
          spells: [],
        };
        deaths.set(key, death);
      }
      death.count++;
      if (row.spell && !death.spells.includes(row.spell)) death.spells.push(row.spell);
    }
  }
  return {
    ms,
    players: [...players.values()],
    taken: [...taken.values()].toSorted((a, b) => b.amount - a.amount),
    deaths: [...deaths.values()].toSorted((a, b) => b.count - a.count || a.name.localeCompare(b.name)),
  };
}

/** A character's Warcraft Logs percentile over some fights: the average of the kills that ranked them for `metric`.
 * `ranked` is by fight. */
export function averageParse(
  fights: Pick<PullReportFight, "id">[],
  ranked: ReadonlyMap<string, readonly PullWclParse[]>,
  slug: string | null | undefined,
  metric: PullWclParse["metric"],
): number | undefined {
  const found = fights.flatMap(
    ({ id }) => ranked.get(id)?.find((row) => row.slug === slug && row.metric === metric)?.this_kill ?? [],
  );
  return found.length ? found.reduce((sum, value) => sum + value, 0) / found.length : undefined;
}

export function characterSlug(detail: PullDetail, index: number): string | undefined {
  const unit = detail.summary.units[index];
  return unit?.kind === "player" ? detail.character_slugs?.[unit.guid] : undefined;
}

/** The open pull as a fight of the report, from the detail the page already has. */
export function fightOf(detail: PullDetail, unitName: (index: number) => string): PullReportFight {
  const { summary } = detail;
  const klass = (index: number) => specClass(summary.units[index]?.spec_id);
  return {
    id: detail.id,
    encounter_name: detail.encounter_name,
    success: detail.success,
    boss_hp_pct_end: detail.boss_hp_pct_end,
    fight_ms: detail.fight_ms,
    started_at: detail.started_at,
    attempt: detail.attempt,
    players: playerTotals(summary).map((row) => ({
      name: row.unit == null ? null : unitName(row.unit),
      character_slug: row.unit == null ? null : characterSlug(detail, row.unit),
      character_class: row.unit == null ? null : klass(row.unit),
      damage: row.damage_done,
      healing: row.healing_done,
    })),
    taken: summary.damage_taken.map(({ spell_id, spell, hits, amount }) => ({ spell_id, spell, hits, amount })),
    timeline: null,
    deaths: summary.deaths.map((death) => ({
      name: unitName(death.unit),
      character_slug: characterSlug(detail, death.unit),
      character_class: klass(death.unit),
      t: death.t,
      spell: death.killing_blow?.spell ?? null,
    })),
  };
}

export type Role = "tank" | "healer" | "dps";
/** Abilities only a tank keeps using: taunts, shield blocks, Forever's shield seal and bear attacks. */
const TANK_ABILITIES = new Set([
  "Taunt",
  "Growl",
  "Mocking Blow",
  "Challenging Shout",
  "Challenging Roar",
  "Hand of Reckoning",
  "Righteous Defense",
  "Shield Slam",
  "Shield Block",
  "Shield Wall",
  "Revenge",
  "Holy Shield",
  "Avenger's Shield",
  "Seal of Fury",
  "Templar's Bulwark",
  "Maul",
]);
const TANK_CLASSES = new Set<CharClass | null>([null, "warrior", "paladin", "druid", "shaman"]);

/** Who tanked, healed and dealt damage. The log decides who tanked, since older reviews missed some; the coach's
 * healers and damage dealers stand, and without a review a healer healed for more than they hit.
 * A tank used tank abilities at least three times and took 4% of all melee hits, or took 15% on a class that can
 * tank without healing (the bot's `_detect_tanks` is the same). Hits count whoever threw them: an upload keeps one
 * melee row per player, named after the first enemy to land one, so a boss's own hits can't be told apart. */
export function rolesOf({ summary, review }: Pick<PullDetail, "summary" | "review">): Map<number, Role> {
  const roles = new Map<number, Role>();
  for (const row of playerTotals(summary)) {
    if (row.unit != null) roles.set(row.unit, row.healing_done > row.damage_done ? "healer" : "dps");
  }
  for (const unit of review?.analysis?.dps ?? []) roles.set(unit, "dps");
  for (const unit of review?.analysis?.healers ?? []) roles.set(unit, "healer");
  const hits = meleeHits(summary);
  const all = [...hits.values()].reduce((sum, count) => sum + count, 0);
  const uses = new Map<number, number>();
  for (const cast of summary.player_casts ?? []) {
    if (TANK_ABILITIES.has(cast.spell)) uses.set(cast.unit, (uses.get(cast.unit) ?? 0) + 1);
  }
  for (const [unit, count] of hits) {
    const played = (uses.get(unit) ?? 0) >= 3 && count >= 0.04 * all;
    const held =
      count >= Math.max(3, 0.15 * all) &&
      roles.get(unit) !== "healer" &&
      TANK_CLASSES.has(specClass(summary.units[unit]?.spec_id));
    if (played || held) roles.set(unit, "tank");
  }
  return roles;
}

/** Melee hits each player took, from every enemy. */
export function meleeHits(summary: PullSummary): Map<number, number> {
  const hits = new Map<number, number>();
  for (const row of summary.damage_taken) {
    if (row.spell_id !== 1 && row.spell !== "Melee") continue;
    if (summary.units[row.unit]?.kind === "player") hits.set(row.unit, (hits.get(row.unit) ?? 0) + row.hits);
  }
  return hits;
}

export type GraphPoint = { t: number; damage: number; healing: number | null; taken: number | null };
export type Graph = { ms: number; fights: { t: number; name: string; points: GraphPoint[] }[]; estimated: boolean };

/** The chosen fights end to end, as amounts per second in about `limit` points. Null when none of them recorded
 * anything over time. */
export function graphOf(
  fights: Pick<PullReportFight, "encounter_name" | "fight_ms" | "timeline">[],
  limit = 400,
): Graph | null {
  if (!fights.some((fight) => fight.timeline)) return null;
  const steps = fights.reduce((sum, fight) => sum + (fight.timeline?.damage.length ?? 0), 0);
  const every = Math.max(1, Math.ceil(steps / limit));
  let start = 0;
  const rows = fights.map((fight) => {
    const points: GraphPoint[] = [];
    const { step_ms: step = 0, damage = [], healing = null, taken = null } = fight.timeline ?? {};
    for (let i = 0; i < damage.length; i += every) {
      const from = i * step;
      const width = Math.min(every * step, fight.fight_ms - from);
      if (width <= 0) break;
      const rate = (series: number[]) =>
        (series.slice(i, i + every).reduce((sum, amount) => sum + amount, 0) * 1000) / width;
      points.push({
        t: start + from + width / 2,
        damage: rate(damage),
        healing: healing && rate(healing),
        taken: taken && rate(taken),
      });
    }
    const row = { t: start, name: fight.encounter_name, points };
    start += fight.fight_ms;
    return row;
  });
  return { ms: start, fights: rows, estimated: fights.some((fight) => fight.timeline?.estimated) };
}

/** Potions are logged by the effect they cast, which often isn't the bottle's name ("Restore Mana"). */
const POTION =
  /\bpotion\b|^(restore mana|mighty rage|great rage|free action|greater stoneshield|stoneshield|living free action|invulnerability|limited invulnerability|dreamless sleep|greater dreamless sleep)$/i;

/** Each player's potions and healthstones in this fight, or null when the log has no player casts. */
export function consumables(summary: PullSummary): Map<number, { potions: number; healthstones: number }> | null {
  if (!summary.player_casts) return null;
  const used = new Map<number, { potions: number; healthstones: number }>();
  for (const { unit, spell } of summary.player_casts) {
    const kind = /healthstone/i.test(spell) ? "healthstones" : POTION.test(spell) ? "potions" : null;
    if (!kind) continue;
    const row = used.get(unit) ?? { potions: 0, healthstones: 0 };
    row[kind]++;
    used.set(unit, row);
  }
  return used;
}
