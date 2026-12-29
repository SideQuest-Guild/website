// Pure helpers for the pull review page (/pulls/pull/, src/pages/pulls/pull/index.astro): world-to-screen
// projection, track interpolation, raid-guide matching and small formatters. No DOM, so these are unit-tested
// directly (pull-review-helpers.test.ts) the way market.ts and epgp-calculator.ts are.
import type {
  ParsePlayer,
  CharClass,
  PullListItem,
  PullSummary,
  PullUnit,
  PullTrack,
  PullTracks,
  RaidGuideDataAbility,
  RaidGuideDataBoss,
  RaidGuideDataRaid,
} from "./api";

/** A screen-space point, north-up: x grows east (right), y grows south (down). */
export type ScreenPoint = { x: number; y: number };

/**
 * World coordinates to north-up screen coordinates (shared contract): world posX grows north, posY grows west;
 * screenX = -posY, screenY = -posX. The result is in the same yard units as the world; the canvas renderer scales
 * and offsets it to fit the floor.
 */
export function projectPosition(posX: number, posY: number): ScreenPoint {
  return { x: -posY, y: -posX };
}

/** The `uiMapID` most of a pull's track samples carry (a Companion upload since 0.10; see "Raid maps",
 * local://pull-review-contract.md), or `null` if none do (an older upload, or a raid with no calibrated map). Used
 * to pick which of a raid's floor maps to draw under the replay's dots. */
export function dominantUiMapId(tracks: PullTracks): number | null {
  const counts = new Map<number, number>();
  for (const rows of Object.values(tracks.units)) {
    for (const row of rows) {
      const uiMapId = row[4];
      if (uiMapId) {
        counts.set(uiMapId, (counts.get(uiMapId) ?? 0) + 1);
      }
    }
  }
  let best: number | null = null;
  let bestCount = 0;
  for (const [uiMapId, count] of counts) {
    if (count > bestCount) {
      best = uiMapId;
      bestCount = count;
    }
  }
  return best;
}

/** A floor map's world-yard bounds (a `MAP_CHANGE` line's corners) projected to the replay's screen space, so
 * `PullReplay` can fit and draw the image with the same transform as the dots. */
export function projectWorldBounds(bounds: { x0: number; x1: number; y0: number; y1: number }): {
  minX: number;
  maxX: number;
  minY: number;
  maxY: number;
} {
  const a = projectPosition(bounds.x0, bounds.y0);
  const b = projectPosition(bounds.x1, bounds.y1);
  return { minX: Math.min(a.x, b.x), maxX: Math.max(a.x, b.x), minY: Math.min(a.y, b.y), maxY: Math.max(a.y, b.y) };
}

/** Forever COMBATANT_INFO uses class-wide IDs, not roles or talent trees.
 * https://wago.tools/db2/ChrSpecialization/csv?build=1.60.1.71139 */
export const SPEC_CLASS: Record<number, CharClass> = {
  1482: "mage",
  1484: "druid",
  1485: "hunter",
  1486: "paladin",
  1487: "priest",
  1488: "rogue",
  1489: "shaman",
  1490: "warlock",
  1491: "warrior",
};

/** A player unit's class from its `spec_id`, or `null` if the id isn't in `SPEC_CLASS` yet. */
export function specClass(specId: number | undefined): CharClass | null {
  return specId != null ? (SPEC_CLASS[specId] ?? null) : null;
}

/** Follow summon chains by unit index, including owner zero. Never credit a broken link or cycle. */
export function playerOwner(units: PullUnit[], index: number): number | null {
  for (let hop = 0; hop < units.length; hop++) {
    const unit = units[index];
    if (!unit) break;
    if (unit.owner == null) return unit.kind === "player" && !/^(Creature|Pet|Vehicle)-/.test(unit.guid) ? index : null;
    index = unit.owner;
  }
  return null;
}

type PlayerTotal = { unit: number | null; damage_done: number; healing_done: number; summons: number };

/** Each row in the upload is a single actor, not an owner-inclusive total. */
export function playerTotals({ units, totals }: Pick<PullSummary, "units" | "totals">): PlayerTotal[] {
  const rows = new Map<number | null, PlayerTotal>();
  for (const t of totals) {
    const unit = playerOwner(units, t.unit);
    if (unit !== t.unit && !t.damage_done && !t.healing_done) continue;
    let row = rows.get(unit);
    if (!row) {
      row = { unit, damage_done: 0, healing_done: 0, summons: 0 };
      rows.set(unit, row);
    }
    row.damage_done += t.damage_done;
    row.healing_done += t.healing_done;
    if (unit !== t.unit) row.summons++;
  }
  return Array.from(rows.values()).toSorted((a, b) => b.damage_done - a.damage_done);
}

/** Lowercase, strip punctuation, strip a leading "the " (shared contract's boss-name matching rule). */
export function normalizeGuideName(name: string): string {
  return name
    .toLowerCase()
    .replace(/^the\s+/, "")
    .replace(/[^a-z0-9\s]/g, "")
    .replace(/\s+/g, " ")
    .trim();
}

export type GuideMatch = { raid: RaidGuideDataRaid; boss: RaidGuideDataBoss };

/** Matches an encounter to a raid guide boss by normalized name or alias, across every raid (an encounter name is
 * unique across Forever's raids). `null` when no guide has this boss yet. */
export function matchGuideBoss(raids: RaidGuideDataRaid[], encounterName: string): GuideMatch | null {
  const needle = normalizeGuideName(encounterName);
  for (const raid of raids) {
    for (const boss of raid.bosses) {
      if (normalizeGuideName(boss.name) === needle) {
        return { raid, boss };
      }
      if (boss.aliases.some((alias) => normalizeGuideName(alias) === needle)) {
        return { raid, boss };
      }
    }
  }
  return null;
}

/** Matches a damage/cast source to a guide ability: by `spell_id` first, else by normalized name. `null` when
 * neither matches (the ability isn't in the guide, or the guide has no `spell_id` for it and the name differs). */
export function matchGuideAbility(
  boss: RaidGuideDataBoss,
  spellId: number | null | undefined,
  spellName: string,
): RaidGuideDataAbility | null {
  if (spellId != null) {
    const bySpellId = boss.abilities.find((a) => a.spell_id === spellId);
    if (bySpellId) {
      return bySpellId;
    }
  }
  const needle = normalizeGuideName(spellName);
  return boss.abilities.find((a) => normalizeGuideName(a.name) === needle) ?? null;
}

const AVOIDABLE_HINT = /\b(avoid|dodge|spread|move away|get (out|clear)|stand (apart|clear)|step out)\b/i;

/** "Avoidable" per the shared contract: the guide marks it `answer: "everyone"` (a dodge/spread mechanic), or its
 * text reads as avoidable. Best effort; callers should label results as such. */
export function isAvoidableAbility(ability: RaidGuideDataAbility): boolean {
  return ability.answer === "everyone" || AVOIDABLE_HINT.test(ability.what);
}

/**
 * Whether a hit from `ability` on `unit` counts as avoidable damage. Shared contract: a `front` ability (a
 * frontal cone/cleave the tank is meant to stand in) is only avoidable on a non-tank; any other hit follows the
 * existing `isAvoidableAbility` rule. `tanks` is `review.analysis.tanks`; before a review exists (`null`), `front`
 * is ignored and today's behaviour (just `isAvoidableAbility`) applies.
 */
export function isAvoidableHit(ability: RaidGuideDataAbility, unit: number, tanks: number[] | null): boolean {
  if (tanks !== null && ability.front) {
    return !tanks.includes(unit);
  }
  return isAvoidableAbility(ability);
}

/** `191000` -> `"3:11"`. Negative or non-finite input clamps to `"0:00"`. */
export function formatDuration(ms: number): string {
  const totalSeconds = Number.isFinite(ms) && ms > 0 ? Math.round(ms / 1000) : 0;
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return `${minutes}:${String(seconds).padStart(2, "0")}`;
}

/** The most health of any boss that hurt the group, or of any boss when none did. Companion 0.16.0 and older also flag
 * the largest enemy in sight: four druids with more health than Bandalar watch his whole fight. */
export function bossHealth({ units, damage_taken }: Pick<PullSummary, "units" | "damage_taken">): number {
  const bosses = units.filter((unit) => unit.kind === "boss");
  const fought = bosses.filter((boss) => damage_taken.some((row) => row.source_npc_id === boss.npc_id));
  return Math.max(0, ...(fought.length ? fought : bosses).map((boss) => boss.max_hp ?? 0));
}

/** `42.1` -> `"42%"` (the UI rounds the contract's 0.1-precision percentages to whole points). `null` -> `"?"`. */
export function formatPercent(pct: number | null): string {
  return pct == null ? "?" : `${Math.round(pct)}%`;
}

/** The six-step color tier a SideQuest percentile paints onto, same bands as the familiar parsing sites so the
 * colors read at a glance — this is a within-guild/PUG comparison, never an official rank. */
export type PercentileTier = "gray" | "green" | "blue" | "purple" | "orange" | "pink";

/** `null`/below 0 (no percentile yet, e.g. fewer than 5 parses) -> `"gray"`. */
export function percentileTier(percentile: number | null): PercentileTier {
  if (percentile == null) return "gray";
  if (percentile >= 100) return "pink";
  if (percentile >= 99) return "orange";
  if (percentile >= 95) return "purple";
  if (percentile >= 75) return "blue";
  if (percentile >= 50) return "green";
  return "gray";
}

/** `92.4` -> `"92"`; `null` (no percentile yet — fewer than 5 distinct parses for this class/spec/scope) -> `"—"`. */
export function formatPercentile(percentile: number | null): string {
  return percentile == null ? "—" : `${Math.round(percentile)}`;
}

/** Only numeric API fields enter this markup. The pool is distinct characters, not attempts. */
/** A Warcraft Logs percentile the way Warcraft Logs shows it: rounded down, in its own colors. */
export function wclBadge(percentile: number | null): string {
  if (percentile == null) return `<span class="aside">—</span>`;
  const score = Math.floor(percentile);
  const tier =
    score >= 100
      ? "gold"
      : score >= 99
        ? "pink"
        : score >= 95
          ? "orange"
          : score >= 75
            ? "purple"
            : score >= 50
              ? "blue"
              : score >= 25
                ? "green"
                : "gray";
  return `<span class="wcl-parse" data-tier="${tier}">${score}</span>`;
}

export function percentileBadge(metric: ParsePlayer["damage"]): string {
  if (!metric) return "";
  const score = formatPercentile(metric.percentile);
  const title =
    metric.percentile == null
      ? "Requires a known talent tree and five distinct players with positive results."
      : `SideQuest percentile: ${score} vs. ${metric.samples} players of this class and spec, not an official rank.`;
  const pb = metric.record ? `<span class="pull-pb" title="New personal best">PB</span>` : "";
  return `<span class="pull-percentile" data-tier="${percentileTier(metric.percentile)}" title="${title}" aria-label="${title}">${score}</span>${pb}`;
}

/** Known taunt and defensive-cooldown ability names across the Forever classes (vanilla-era kit, best effort —
 * matched by cast name since `PullSummary.player_casts` carries names, not a role tag). Used only to count real
 * casts a tank made; never to score threat or invent a mitigation number. */
export const TANK_COOLDOWN_CASTS: Record<string, true> = {
  // Taunts.
  Taunt: true,
  "Challenging Shout": true,
  "Challenging Roar": true,
  Growl: true,
  "Righteous Defense": true,
  // Warrior.
  "Shield Wall": true,
  "Shield Block": true,
  Retaliation: true,
  "Last Stand": true,
  "Spell Reflection": true,
  // Paladin.
  "Divine Shield": true,
  "Divine Protection": true,
  "Holy Shield": true,
  "Templar's Bulwark": true,
  "Blessing of Protection": true,
  "Blessing of Sacrifice": true,
  // Druid.
  Barkskin: true,
  "Survival Instincts": true,
  "Frenzied Regeneration": true,
};

export type NightGroup = { night_id: string; zone: string; date: string; pulls: PullListItem[] };

/**
 * Groups `GET /api/pulls` results (newest first) by their server-assigned `night_id`, keeping that order. Each
 * group's `date` is its first (newest) pull's `started_at` day, for the night's heading.
 */
export function groupPullsByNight(pulls: PullListItem[]): NightGroup[] {
  const groups: NightGroup[] = [];
  for (const pull of pulls) {
    const current = groups.at(-1);
    if (current && current.night_id === pull.night_id) {
      current.pulls.push(pull);
    } else {
      groups.push({ night_id: pull.night_id, zone: pull.zone, date: pull.started_at, pulls: [pull] });
    }
  }
  return groups;
}

/** Andrew's monotone chain convex hull, for the replay floor's soft outline over every position seen in the pull.
 * Returns `[]` for fewer than 3 distinct points (nothing to enclose). */
export function convexHull(points: ScreenPoint[]): ScreenPoint[] {
  const sorted = points.toSorted((a, b) => a.x - b.x || a.y - b.y);
  const unique: ScreenPoint[] = [];
  for (const p of sorted) {
    const prev = unique.at(-1);
    if (!prev || prev.x !== p.x || prev.y !== p.y) {
      unique.push(p);
    }
  }
  if (unique.length < 3) {
    return unique;
  }
  const cross = (o: ScreenPoint, a: ScreenPoint, b: ScreenPoint): number =>
    (a.x - o.x) * (b.y - o.y) - (a.y - o.y) * (b.x - o.x);
  const lower: ScreenPoint[] = [];
  for (const p of unique) {
    while (lower.length >= 2 && cross(lower[lower.length - 2]!, lower[lower.length - 1]!, p) <= 0) {
      lower.pop();
    }
    lower.push(p);
  }
  const upper: ScreenPoint[] = [];
  for (let i = unique.length - 1; i >= 0; i--) {
    const p = unique[i]!;
    while (upper.length >= 2 && cross(upper[upper.length - 2]!, upper[upper.length - 1]!, p) <= 0) {
      upper.pop();
    }
    upper.push(p);
  }
  lower.pop();
  upper.pop();
  return lower.concat(upper);
}

/** One unit's interpolated position/HP at a given time, or `null` before its first sample. */
export type TrackSample = { x: number; y: number; hpPct: number };

// The log can be silent for seconds. Keep short corrections near the next observation, but allow
// longer runs about a second per seven yards. Don't extrapolate more than four seconds of movement.
const GLIDE_MS = 1000;
export function movementStart(current: PullTrack, next: PullTrack): number {
  if (next[0] - current[0] <= GLIDE_MS) return current[0];
  const yards = Math.hypot(next[1] - current[1], next[2] - current[2]);
  const duration = Math.min(4000, Math.max(GLIDE_MS, (yards * 1000) / 7));
  return Math.max(current[0], next[0] - duration);
}

/**
 * A forward-biased cursor into a sorted `PullTrack[]`, so scrubbing playback finds each frame's bracketing samples
 * in amortized O(1) instead of a binary search every frame. Safe to call with `t` moving in either direction (the
 * cursor just re-walks from wherever it is); a fresh cursor starts at `0`.
 */
export function sampleTrackAt(
  track: PullTrack[],
  cursor: number,
  t: number,
): { cursor: number; sample: TrackSample | null } {
  if (track.length === 0) {
    return { cursor: 0, sample: null };
  }
  let i = Math.min(Math.max(cursor, 0), track.length - 1);
  while (i > 0 && track[i]![0] > t) {
    i--;
  }
  while (i < track.length - 1 && track[i + 1]![0] <= t) {
    i++;
  }
  const current = track[i]!;
  if (current[0] > t) {
    // `t` is before the unit's first sample: not on the field yet.
    return { cursor: i, sample: null };
  }
  const next = track[i + 1];
  if (!next || next[0] === current[0]) {
    return { cursor: i, sample: { x: current[1], y: current[2], hpPct: current[3] } };
  }
  const glideFrom = movementStart(current, next);
  if (t <= glideFrom) {
    return { cursor: i, sample: { x: current[1], y: current[2], hpPct: current[3] } };
  }
  const frac = (t - glideFrom) / (next[0] - glideFrom);
  // A long run isn't evidence of earlier damage or healing.
  const hpFrom = Math.max(current[0], next[0] - GLIDE_MS);
  const hpFrac = Math.max(0, (t - hpFrom) / (next[0] - hpFrom));
  return {
    cursor: i,
    sample: {
      x: current[1] + (next[1] - current[1]) * frac,
      y: current[2] + (next[2] - current[2]) * frac,
      hpPct: current[3] + (next[3] - current[3]) * hpFrac,
    },
  };
}
