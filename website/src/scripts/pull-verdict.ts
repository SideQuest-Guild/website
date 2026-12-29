// Why a pull wiped, from the combat log alone: which deaths the raid never recovered from, what each of those players
// was going through, and what the raid guide says to do about it. Pure, so it's unit-tested directly
// (pull-verdict.test.ts); pull-verdict-panel.ts draws it.
import type { PullDeath, PullReportFight, PullSummary, RaidGuideDataBoss } from "./api";
import type { Role } from "./pull-report-totals.ts";
import {
  formatDuration,
  formatPercent,
  matchGuideAbility,
  normalizeGuideName,
  playerTotals,
} from "./pull-review-helpers.ts";

/** Deaths closer together than this belong to the same collapse. */
const BURST_GAP_MS = 15_000;
/** The part of the collapse the headline is about; everyone dies in the end, whatever started it. */
const OPENING_MS = 20_000;
const LONE_DEATH_MS = 45_000;
/** The cause is looked for this soon after the first death. */
const EARLY_MS = 10_000;
/** A mark the raid spends this much of the fight under is background damage, not something that happened to them. */
const BACKGROUND_SHARE = 0.3;
/** Deaths to one ability this close together are one hit, or one string of them. */
const SAME_BLOW_MS = 5000;
/** Seen this long after dying means brought back, like the replay's rule. */
const REVIVE_AFTER_MS = 1500;
const MAX_STEPS = 5;
/** Marks the game puts on everyone after a shield, a bubble or a battle res. They never killed anyone. */
const HARMLESS = /^(weakened soul|forbearance|exhaustion|sated|recently bandaged|recently mystified|hellfire)$/i;
const RECOVERY = /\bhealing potion\b|healthstone/i;
const TANK_DEFENSIVES = new Set([
  "Shield Wall",
  "Last Stand",
  "Ardent Defender",
  "Divine Protection",
  "Divine Shield",
  "Lay on Hands",
  "Templar's Bulwark",
  "Stoneform",
  "Barkskin",
  "Frenzied Regeneration",
]);

/** One enemy or ability, and everyone it killed in one go. */
export type Killer = { cause: string; spellId: number; units: number[] };
export type VerdictStep = Killer & { t: number; notes: string[] };
export type Verdict = {
  headline: string;
  detail: string;
  /** When the raid started to lose, or null for a kill or a reset. */
  start: number | null;
  /** Dead before that and not brought back. */
  down: number[];
  steps: VerdictStep[];
  /** Deaths in the collapse after the last step. */
  more: number;
  /** Died after seconds under half health without a healthstone or a healing potion. */
  unhealed: number[];
  killers: Killer[];
  focus: { title: string; text: string }[];
  /** When the boss would have died at the speed the raid had before it started to lose. */
  killAt: number | null;
  /** Percent of the damage the raid would have done that died with its players. */
  lost: number;
};

type Name = (unit: number) => string;

/** This long under half health was time to use something. */
const LOW_MS = 4000;
const yards = (length: number) => {
  const whole = Math.max(1, Math.round(length));
  return `${whole} ${whole === 1 ? "yard" : "yards"}`;
};
const seconds = (ms: number) => `${Math.max(1, Math.round(ms / 1000))}s`;

export function listNames(names: string[], limit = 4): string {
  const shown = names.length > limit + 1 ? names.slice(0, limit) : names;
  const rest = names.length - shown.length;
  const all = rest ? [...shown, `${rest} more`] : shown;
  return all.length > 1 ? `${all.slice(0, -1).join(", ")} and ${all.at(-1)}` : (all[0] ?? "");
}

/** When a player was back on their feet after dying at `t`, or null. */
function backAt(summary: PullSummary, unit: number, t: number): number | null {
  const after = t + REVIVE_AFTER_MS;
  const seen = summary.tracks.units[unit]?.find(([at, , , hp]) => at > after && hp > 0)?.[0];
  const cast = summary.player_casts?.find((row) => row.unit === unit && row.t > after)?.t;
  return seen == null ? (cast ?? null) : cast == null ? seen : Math.min(seen, cast);
}

type Loss = { death: PullDeath; back: number | null };

/** Every player's death in order, with the moment they were brought back. */
function losses(summary: PullSummary): Loss[] {
  return summary.deaths
    .filter(({ unit }) => summary.units[unit]?.kind === "player" && summary.units[unit]?.owner == null)
    .toSorted((a, b) => a.t - b.t)
    .map((death) => ({ death, back: backAt(summary, death.unit, death.t) }));
}

const downAt = (all: Loss[], t: number) => [
  ...new Set(all.filter(({ death, back }) => death.t <= t && (back == null || back > t)).map((l) => l.death.unit)),
];

/** The first death of the collapse: the last time the raid lost its 15% and never got back above it. */
function collapse(all: Loss[], players: number): number | null {
  const lost = Math.max(2, Math.round(players * 0.15));
  let crossed: number | null = null;
  const moments = all
    .flatMap(({ death, back }) => (back == null ? [death.t] : [death.t, back]))
    .toSorted((a, b) => a - b);
  for (const t of moments) {
    if (downAt(all, t).length < lost) crossed = null;
    else crossed ??= t;
  }
  if (crossed == null) return null;
  let start = crossed;
  for (const { death } of all.toReversed()) {
    if (death.t <= start && start - death.t <= BURST_GAP_MS) start = death.t;
  }
  // One more death on a slow night isn't the collapse when the real one is seconds away.
  const next = all.find(({ death }) => death.t > start)?.death.t;
  const alone = next != null && next - start > BURST_GAP_MS && next - start <= LONE_DEATH_MS;
  return alone && downAt(all, start - 1).length ? next : start;
}

type Blow = { key: string; cause: string; spell: string; spellId: number; add: boolean };

/** What killed them. An add is one cause however it kills: its melee and its explosion belong together. */
function blowOf(summary: PullSummary, name: Name, { killing_blow: kill }: PullDeath): Blow {
  const by = kill ? summary.units[kill.source] : undefined;
  const spell = kill?.spell || "an unknown cause";
  const spellId = kill?.spell_id ?? 0;
  if (kill && by?.kind === "npc")
    return { key: `add ${kill.source}`, cause: name(kill.source), spell, spellId, add: true };
  const cause = by?.kind === "boss" && spell === "Melee" ? `${name(kill!.source)}'s melee` : spell;
  return { key: cause, cause, spell, spellId, add: false };
}

function distance(summary: PullSummary, unit: number, from: number, to: number): number | null {
  const track = summary.tracks.units[unit]?.filter(([t]) => t >= from && t <= to) ?? [];
  if (track.length < 3) return null;
  const [, x, y] = track[0]!;
  return Math.max(...track.map((point) => Math.hypot(point[1] - x, point[2] - y)));
}

/** Half health or less until they died, for how long. */
function lowFor(summary: PullSummary, { unit, t }: PullDeath): number {
  const track = (summary.tracks.units[unit] ?? []).filter(([at]) => at >= t - 15_000 && at < t);
  const first = track[track.findLastIndex(([, , , hp]) => hp >= 50) + 1];
  return first ? t - first[0] : 0;
}

function background(summary: PullSummary, players: number): Set<string> {
  const uptime = new Map<string, number>();
  for (const row of summary.debuffs) uptime.set(row.spell, (uptime.get(row.spell) ?? 0) + row.uptime_ms);
  const limit = BACKGROUND_SHARE * players * summary.encounter.fight_ms;
  return new Set([...uptime].flatMap(([spell, ms]) => (ms > limit ? [spell] : [])));
}

/** What a player was going through when they died: marks on them, how fast it went, and a tank's cooldowns. */
function circumstances(
  summary: PullSummary,
  role: Role | undefined,
  death: PullDeath,
  add: boolean,
  always: Set<string>,
): string[] {
  const { unit, t } = death;
  const notes: string[] = [];
  for (const row of summary.debuff_windows ?? []) {
    const held = t - row.t;
    if (row.unit !== unit || held < 1000 || (row.end != null && row.end < t - 250)) continue;
    if (HARMLESS.test(row.spell) || always.has(row.spell)) continue;
    const fixated = /fixat/i.test(row.spell);
    if (fixated && !add) continue; // chased by an add, but something else killed them
    const ran = fixated && held >= 5000 ? distance(summary, unit, row.t, t) : null;
    notes.push(`${row.spell} for ${seconds(held)}${ran != null && ran < 15 ? `, moved ${yards(ran)}` : ""}`);
  }
  const healthy = summary.tracks.units[unit]?.findLast(([at, , , hp]) => at < t && at >= t - 2500 && hp >= 80);
  const low = lowFor(summary, death);
  if (healthy) notes.push(`${Math.round(healthy[3])}% health ${seconds(t - healthy[0])} before`);
  else if (low >= LOW_MS) notes.push(`under half health for ${seconds(low)}`);
  const casts = summary.player_casts_truncated ? [] : (summary.player_casts ?? []);
  const own = casts.filter((row) => row.unit === unit && row.t <= t);
  if (role === "tank" && own.length && !own.some((row) => row.t > t - 15_000 && TANK_DEFENSIVES.has(row.spell))) {
    notes.push("no defensive cooldown in the last 15s");
  }
  return notes;
}

const singular = (text: string) => normalizeGuideName(text).replace(/s$/, "");

function guideAbility(boss: RaidGuideDataBoss | null, { spell, spellId, cause, add }: Blow) {
  if (!boss) return null;
  // The guide has no "Detonate", but it has the Wild Spirit that casts it, as "Wild Spirits".
  return (
    matchGuideAbility(boss, spellId, spell) ??
    (add ? boss.abilities.find((ability) => singular(ability.name) === singular(cause)) : null) ??
    null
  );
}

function killersOf(blows: { death: PullDeath; blow: Blow }[]): Killer[] {
  const found = new Map<string, Killer>();
  for (const { death, blow } of blows) {
    const row = found.get(blow.cause) ?? { cause: blow.cause, spellId: blow.add ? 0 : blow.spellId, units: [] };
    row.units.push(death.unit);
    found.set(blow.cause, row);
  }
  return [...found.values()].toSorted((a, b) => b.units.length - a.units.length);
}

function lostDamage(summary: PullSummary, all: Loss[]): number {
  const fight = summary.encounter.fight_ms;
  let done = 0;
  let lost = 0;
  for (const { unit, damage_done } of playerTotals(summary)) {
    done += damage_done;
    if (unit == null) continue;
    const dead = all
      .filter(({ death }) => death.unit === unit)
      .reduce((sum, { death, back }) => sum + Math.max(0, (back ?? fight) - death.t), 0);
    if (dead > 0 && dead < fight) lost += (damage_done * dead) / (fight - dead);
  }
  return done + lost > 0 ? (100 * lost) / (done + lost) : 0;
}

/** `boss` is the raid guide's page for this fight, when there is one. */
export function verdictOf(
  summary: PullSummary,
  roles: Map<number, Role>,
  boss: RaidGuideDataBoss | null,
  name: Name,
): Verdict {
  const { fight_ms: fight, success } = summary.encounter;
  const players = summary.units.filter((row) => row.kind === "player" && row.owner == null).length;
  const all = losses(summary);
  const blows = all.map(({ death }) => ({ death, blow: blowOf(summary, name, death) }));
  const base: Verdict = {
    headline: "",
    detail: "",
    start: null,
    down: [],
    steps: [],
    more: 0,
    unhealed: [],
    killers: killersOf(blows),
    focus: [],
    killAt: null,
    lost: lostDamage(summary, all),
  };
  if (success) {
    const detail = all.length ? `${all.length} ${all.length === 1 ? "death" : "deaths"} on the way.` : "Nobody died.";
    return { ...base, headline: `Killed in ${formatDuration(fight)}`, detail };
  }
  const start = collapse(all, players);
  if (start == null) {
    const detail = all.length
      ? `Only ${listNames(all.map(({ death }) => name(death.unit)))} died, so the raid probably reset.`
      : "Nobody died, so the raid probably reset.";
    return { ...base, headline: "The pull ended early", detail };
  }

  const burst = blows.filter(({ death }) => death.t >= start);
  const hits: { t: number; blow: Blow; deaths: PullDeath[] }[] = [];
  for (const { death, blow } of burst) {
    const hit = hits.find((row) => row.blow.key === blow.key && death.t - row.t <= SAME_BLOW_MS);
    if (hit) hit.deaths.push(death);
    else hits.push({ t: death.t, blow, deaths: [death] });
  }
  const opening = burst.filter(({ death }) => death.t - start <= OPENING_MS).map(({ death }) => death);
  const isTank = ({ unit }: PullDeath) => roles.get(unit) === "tank";
  // Several at once beats one, and a dead tank beats the raid damage around it. Whichever came first is the cause.
  const early = hits.filter((hit) => hit.t - start <= EARLY_MS);
  const main = early.find((hit) => hit.deaths.length > 1 || hit.deaths.some(isTank)) ?? early[0]!;
  const same = opening.filter((death) => blowOf(summary, name, death).cause === main.blow.cause);
  const names = (deaths: PullDeath[]) => [...new Set(deaths.map(({ unit }) => name(unit)))];
  const tanks = names(main.deaths.filter(isTank));
  const victims = names(same);
  const adds = new Set(same.map(({ killing_blow }) => killing_blow?.source)).size;
  const { cause } = main.blow;
  const by = !main.blow.add
    ? cause
    : adds > 1 && !cause.endsWith("s")
      ? `${cause}s`
      : `${/^[aeiou]/i.test(cause) ? "an" : "a"} ${cause}`;
  const headline =
    tanks.length && main.deaths.length < 3
      ? `${listNames(tanks)} (${tanks.length === 1 ? "tank" : "tanks"}) died to ${by}`
      : `${by[0]!.toUpperCase()}${by.slice(1)} killed ${victims.length > 4 ? `${victims.length} players` : listNames(victims)}`;
  const span = opening.at(-1)!.t - start;
  const healers = new Set(opening.filter(({ unit }) => roles.get(unit) === "healer").map(({ unit }) => unit)).size;
  const detail =
    opening.length > 1
      ? `${opening.length} died within ${seconds(span)}${healers ? `, ${healers} of them ${healers === 1 ? "a healer" : "healers"}` : ""}.`
      : "The raid never recovered from it.";

  const always = background(summary, players);
  const shown = hits.slice(0, MAX_STEPS);
  const steps = shown.map(({ t, blow, deaths }): VerdictStep => ({
    t,
    cause: blow.cause,
    spellId: blow.add ? 0 : blow.spellId,
    units: deaths.map(({ unit }) => unit),
    notes: deaths.flatMap((death) => {
      const about = circumstances(summary, roles.get(death.unit), death, blow.add, always);
      return about.length ? [`${name(death.unit)}: ${about.join(", ")}`] : [];
    }),
  }));

  const focus = new Map<string, string>();
  for (const { blow } of [main, ...shown]) {
    const ability = guideAbility(boss, blow);
    if (ability) focus.set(ability.name, ability.what);
  }
  for (const { unit, t } of boss ? opening : []) {
    for (const row of summary.debuff_windows ?? []) {
      if (row.unit !== unit || row.t > t || (row.end != null && row.end < t - 250)) continue;
      const ability = matchGuideAbility(boss!, row.spell_id, row.spell);
      if (ability && (ability.answer !== "tank" || roles.get(unit) === "tank")) focus.set(ability.name, ability.what);
    }
  }

  const drank = (summary.player_casts ?? []).filter((row) => RECOVERY.test(row.spell));
  const unhealed = summary.player_casts?.length
    ? burst.filter(
        ({ death }) =>
          lowFor(summary, death) >= LOW_MS &&
          !drank.some((row) => row.unit === death.unit && row.t <= death.t && row.t > death.t - 120_000),
      )
    : [];
  const hp = summary.boss_hp.findLast(([t]) => t <= start)?.[1] ?? null;
  return {
    ...base,
    headline,
    detail,
    start,
    down: downAt(all, start - 1),
    steps,
    more: burst.length - shown.reduce((sum, { deaths }) => sum + deaths.length, 0),
    unhealed: [...new Set(unhealed.map(({ death }) => death.unit))],
    focus: [...focus].slice(0, 3).map(([title, text]) => ({ title, text })),
    // Too early in the fight, the guess swings by minutes.
    killAt: hp != null && start >= 60_000 && hp > 0 && hp <= 90 ? start / (1 - hp / 100) : null,
  };
}

export type Comparison = { label: string; id: string; left: string; length: number; dps: number; deaths: number };

const left = (fight: PullReportFight) => (fight.success ? 0 : (fight.boss_hp_pct_end ?? 100));
const comparison = (label: string, fight: PullReportFight): Comparison => ({
  label,
  id: fight.id,
  left: fight.success ? "Kill" : formatPercent(fight.boss_hp_pct_end),
  length: fight.fight_ms,
  dps: fight.fight_ms ? (fight.players.reduce((sum, { damage }) => sum + damage, 0) * 1000) / fight.fight_ms : 0,
  deaths: fight.deaths.length,
});

/** This pull beside the one before it and the night's best try at the same boss. */
export function comparePulls(fights: PullReportFight[], id: string): Comparison[] {
  const current = fights.find((fight) => fight.id === id);
  if (!current) return [];
  const others = fights.filter((fight) => fight.encounter_name === current.encounter_name && fight.id !== id);
  const before = others.findLast((fight) => fight.attempt < current.attempt);
  const best = others.toSorted((a, b) => left(a) - left(b))[0];
  if (!best) return [];
  const rows = [comparison("This pull", current)];
  if (before) rows.push(comparison("The one before", before));
  if (best.id !== before?.id) rows.push(comparison("Best other try", best));
  else rows[1]!.label = "The one before, and the best other try";
  return rows;
}

/** The wipe in a few lines of Discord Markdown. */
export function discordText(
  verdict: Verdict,
  pull: { encounter_name: string; attempt: number; boss_hp_pct_end: number | null; fight_ms: number; success: boolean },
  gaps: { what: string; who: string[] }[],
  name: Name,
  url: string,
): string {
  const result = pull.success ? "Kill" : `${formatPercent(pull.boss_hp_pct_end)} left`;
  const lines = [`**${pull.encounter_name} #${pull.attempt}** · ${result} · ${formatDuration(pull.fight_ms)}`];
  const at = verdict.start == null ? "" : ` at ${formatDuration(verdict.start)}`;
  lines.push(`**${verdict.headline}**${at}. ${verdict.detail}`);
  for (const step of verdict.steps.slice(0, 3)) {
    lines.push(`- ${formatDuration(step.t)} ${step.cause}: ${listNames([...new Set(step.units)].map(name))}`);
  }
  if (verdict.focus.length) lines.push(`**Next pull:** ${verdict.focus[0]!.title}. ${verdict.focus[0]!.text}`);
  for (const { what, who } of gaps.slice(0, 5)) lines.push(`**${what}:** ${listNames(who, 8)}`);
  lines.push(`<${url}>`);
  return lines.join("\n");
}
