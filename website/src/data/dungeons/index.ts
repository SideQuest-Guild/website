// The guild's dungeon guides: hand-written JSON, one file per guide (a dungeon, or one wing of it), checked here at
// build time so a typo in a guide fails the build instead of shipping a broken page. Floor maps are the game's own
// parchment maps or, for dungeons the game has none for, a credited fan map; they live in
// assets/dungeons/<dungeon>/floor-<n>.jpg and every position in a guide is in that map's 1009 x 673 pixel space.
// A guide with no map has no floors, and its stops have no position. On a mapped guide, a stop the map doesn't
// draw (say, rooms past the edge of a fan map) has no position either, rather than a guessed one.
import type { ImageMetadata } from "astro";

export const MAP_WIDTH = 1009;
export const MAP_HEIGHT = 673;

export type Role = "tank" | "healer" | "dps";
/** Who deals with an ability: a role, an interrupt, crowd control, a dispel, or the whole group. */
export type Answer = Role | "kick" | "cc" | "dispel" | "everyone";
export type Quality = "common" | "uncommon" | "rare" | "epic";

export interface Ability {
  name: string;
  spell_id: number | null;
  what: string;
  answer: Answer;
  /** A frontal cone/cleave the tank is meant to stand in; hits on the tank are expected, hits on anyone else
   * aren't. Set only where the guide text clearly says the ability hits what's in front of the boss. */
  front?: boolean;
}

/** `Stop.kill_targets`: how fast a kill of this boss should go, in seconds, for the pull review's throughput
 * checks (shared contract, local://pull-analysis-contract.md). Unset on bosses without a guide target; the
 * review derives one from the boss's health instead. */
export interface KillTargets {
  reasonable: number;
  stretch: number;
  optimal: number;
}

export interface Loot {
  name: string;
  item_id: number;
  quality: Quality;
  slot: string;
  note: string;
}

export interface Stop {
  n: number;
  kind: "boss" | "pull" | "event";
  name: string;
  /** Other names this boss goes by (OneForAll/early client names, or a guide video's own name for it). */
  aliases?: string[];
  npc_id: number | null;
  /** Index into the guide's floors; null with the position when the guide has no maps. */
  floor: number | null;
  x: number | null;
  y: number | null;
  where: string;
  /** What matters most, in a sentence or two. */
  summary: string;
  /** The rest of a longer fight, one line per moment: `when` is a timer, a health point, a role or a thing. */
  calls?: { when: string; what: string }[];
  /** Health, kill times or where the numbers come from. Shown small under the calls. */
  calls_note?: string;
  /** Raid overhead asset. Dungeons instead show a window of the route map in the same 640 × 360 space. */
  arena?: string;
  arenaWidth?: number;
  /** Override the center in floor pixels when the fight moves away from the spawn (e.g. a doorway pull). */
  roomCenter?: [number, number];
  positions?: {
    name: string;
    plan: string;
    spots: Partial<
      Record<
        | "boss"
        | "add"
        | "tank"
        | "offtank"
        | "melee"
        | "ranged"
        | "healer"
        | "target"
        | "second"
        | "stack"
        | "ally"
        | "third"
        | "fourth",
        [number, number]
      >
    >;
    moves?: [number, number, number, number][];
    danger?: [number, number, number][];
    /** Successive hits on the stack leave pools that persist into all later phases. */
    drops?: [number, number][];
    marks?: Partial<Record<"star" | "moon" | "cross", [number, number]>>;
    lane?: [number, number, number, number];
  }[];
  abilities: Ability[];
  tank: string | string[];
  healer: string | string[];
  dps: string | string[];
  kicks_cc: string;
  loot: Loot[];
  /** Set on stops a group may skip (a rare spawn, a class quest). */
  optional?: boolean;
  /** Seconds into the guide's video where this boss starts; only set when the guide has a `video`. */
  video_at?: number;
  /** Wowhead's creature display id for this boss's model, for the guide's click-to-load "View model" viewer. */
  model_id?: number;
  /** How fast a kill of this boss should go, for the pull review's throughput checks. Only set where the guide
   * gives a real target (e.g. Onyxia); other bosses' targets are derived from the boss's health instead. */
  kill_targets?: KillTargets;
}

/** A dungeon formation spans 120 × 90 floor pixels at four board units per pixel. */
export function positionWidth(stop: Stop): number {
  return stop.arena ? (stop.arenaWidth ?? 640) : 480;
}

/** A stop placed on one of its guide's maps. */
export type MappedStop = Stop & { floor: number; x: number; y: number };

export function isMapped(stop: Stop): stop is MappedStop {
  return stop.floor !== null && stop.x !== null && stop.y !== null;
}

export interface Floor {
  /** File name under assets/dungeons/<dungeon>/. */
  map: string;
  title: string;
  note: string;
  /** Who drew the map, when it isn't the game's own; shown under it. */
  credit?: { name: string; url: string };
  /**
   * The part of the map the whole-floor view shows, in map pixels, for a dungeon drawn small in one corner of its
   * sheet. Absent: the whole sheet.
   */
  view?: { x: number; y: number; width: number; height: number };
  /** The combat log's map id for this floor (a raid guide only; see local://pull-review-contract.md "Raid maps"),
   * so the pull review replay can pick this floor's image for a pull whose tracks carry a matching uiMapID. */
  ui_map_id?: number;
  /** This floor image's world-yard bounds, `{x0, x1, y0, y1}` like a `MAP_CHANGE` line, covering exactly its
   * `MAP_WIDTH x MAP_HEIGHT` rectangle (a raid guide only, alongside `ui_map_id`). */
  world_bounds?: { x0: number; x1: number; y0: number; y1: number };
}

export interface KeyOrQuest {
  name: string;
  note: string;
  /** Wowhead id: an item for keys, a quest otherwise. */
  wowhead_id: number | null;
  kind: "item" | "quest";
}

/** A line drawn over one floor map, in that map's pixels. */
export interface RoutePath {
  floor: number;
  points: [number, number][];
}

/** The slower, safer way through for groups under the level range or short on gear. */
export interface SaferRoute {
  /** Who should take it. */
  when: string;
  how: string;
  /** Only the stretches that differ from the fast route; empty when the difference can't be drawn. */
  route_paths: RoutePath[];
}

/** A step of a special run: one of the guide's stops, met again on this run, or a move the main route never makes. */
export type RunStep = { stop: number; note: string; optional?: boolean } | RunMove;

/** A jump, a swim, a lever: placed like a stop, all three null where the map doesn't draw it. */
export interface RunMove {
  name: string;
  floor: number | null;
  x: number | null;
  y: number | null;
  note: string;
  optional?: boolean;
}

export function isMove(step: RunStep): step is RunMove {
  return !("stop" in step);
}

/** A move placed on one of its guide's maps. */
export type MappedMove = RunMove & { floor: number; x: number; y: number };

export function isMappedMove(step: RunStep): step is MappedMove {
  return isMove(step) && step.floor !== null && step.x !== null && step.y !== null;
}

/** A named shortcut run groups advertise (a lava run, a princess run): its own steps and line over the maps. */
export interface SpecialRun {
  /** Its anchor on the guide page, `#run-<slug>`. */
  slug: string;
  name: string;
  /** What groups call it in LFG. */
  aka: string[];
  /** Why a group runs it, and what it skips. */
  goal: string;
  /** Keys, levels and kit it needs. */
  needs: string;
  steps: RunStep[];
  /** The run's line; it breaks where the map doesn't draw the way (a swim through undrawn lava). */
  route_paths: RoutePath[];
  /** What we couldn't confirm for this run in Forever yet. */
  unverified: string[];
}

/** A short boss-guide video credited near the top of a guide, with per-stop timestamps via `Stop.video_at`. */
export interface GuideVideo {
  youtube_id: string;
  title: string;
  author: string;
  author_url: string;
}

export interface Guide {
  /** The page's URL segment. */
  slug: string;
  /** The dungeon's folder under assets/dungeons/; wings of one dungeon share it. */
  dungeon: string;
  dungeon_name: string;
  /** "" for a dungeon in one piece. */
  wing: string;
  name: string;
  subzone: string;
  levels: string;
  players: number;
  duration: string;
  summary: string;
  entrance: string;
  keys_and_quests: KeyOrQuest[];
  floors: Floor[];
  stops: Stop[];
  other_loot?: { Trash?: Loot[]; Unassigned?: Loot[] };
  /** The fastest sensible way through for a geared group at level. */
  route_paths: RoutePath[];
  /** Null when there's no meaningfully safer way. */
  safer_route: SaferRoute | null;
  /** Shortcut runs that skip most of the dungeon for one goal; absent when the guide describes none yet. */
  special_runs?: SpecialRun[];
  tips: Record<Role | "kicks_cc", string[]>;
  sources: string[];
  /** What we couldn't confirm for Forever yet, said plainly on the page. */
  unverified: string[];
  /** A short boss-guide video, credited near the top of the page; absent when none was found. */
  video?: GuideVideo;
}

/** The lowest level a guide's range starts at, for ordering. */
export function minLevel(guide: Guide): number {
  return Number.parseInt(guide.levels, 10);
}

const files = import.meta.glob<Guide>("./*.json", {
  eager: true,
  import: "default",
});

/** Every guide, lowest level first. */
export const GUIDES: Guide[] = Object.values(files).toSorted(
  (a, b) => minLevel(a) - minLevel(b) || a.name.localeCompare(b.name),
);

// JPEG for the game's own maps; WebP where a map needs transparent sides to fit the MAP_WIDTH x MAP_HEIGHT frame.
const maps = import.meta.glob<ImageMetadata>("../../../assets/dungeons/*/*.{jpg,webp}", {
  eager: true,
  import: "default",
});

const rooms = import.meta.glob<ImageMetadata>("../../../assets/arenas/dungeons/*/*.webp", {
  eager: true,
  import: "default",
});

/**
 * A dungeon boss's room from above, drawn from the game's files by tools/dungeon_arenas/arenas.py. It covers the same
 * 480 × 360 board as the floor map crop it replaces; undefined for a boss that hasn't been drawn.
 */
export function roomImage(guide: Guide, stop: Stop): ImageMetadata | undefined {
  const name = stop.name
    .toLowerCase()
    .replaceAll("'", "")
    .replace(/[^a-z0-9]+/g, " ")
    .trim()
    .replaceAll(" ", "-");
  return rooms[`../../../assets/arenas/dungeons/${guide.slug}/${name}.webp`];
}

/** Whether a stop has a picture to put position markers on: a raid arena, a drawn room, or its spot on a floor map. */
export function isPlaced(guide: Guide, stop: Stop): boolean {
  return Boolean(stop.arena || isMapped(stop) || roomImage(guide, stop));
}

/** The floor map's image, or a build error naming the missing file. */
export function floorImage(guide: Guide, floor: Floor): ImageMetadata {
  const image = maps[`../../../assets/dungeons/${guide.dungeon}/${floor.map}`];
  if (!image) {
    throw new Error(`Guide ${guide.slug}: no map ${floor.map} in assets/dungeons/${guide.dungeon}/`);
  }
  return image;
}

// Each instance's link-preview picture: its loading screen, cut to 1200x630 by tools/og_art.py (`make og-art`).
const ogPictures = import.meta.glob<ImageMetadata>("../../../assets/og/*.webp", { eager: true, import: "default" });

/** The guide's link-preview picture (shared by the wings of one instance), or a build error naming the missing file. */
export function ogArt(guide: Guide): ImageMetadata {
  const image = ogPictures[`../../../assets/og/${guide.dungeon}.webp`];
  if (!image) {
    throw new Error(`Guide ${guide.slug}: no link-preview picture assets/og/${guide.dungeon}.webp (make og-art)`);
  }
  return image;
}

/** The stop's anchor id on its guide page. */
export function stopId(stop: Stop): string {
  return `stop-${stop.n}`;
}

/** Seconds into a guide video as m:ss (67 -> "1:07"), for a stop's "Watch · …" label. */
export function formatVideoTime(seconds: number): string {
  const m = Math.floor(seconds / 60);
  const s = Math.floor(seconds % 60);
  return `${m}:${String(s).padStart(2, "0")}`;
}

/** A run of guide text: plain, or an ability name with its Wowhead spell. */
export type TextPart = { text: string; spell?: number };

const REGEX_SPECIAL = /[.*+?^${}()|[\]\\]/g;

/**
 * Splits guide prose so every ability named in it (by the name its stat block gives it, with or without a trailing
 * "(who casts it)") becomes a spell link. Only abilities with a known spell id link; longer names win, so "Arcane
 * Blast" isn't cut short by a shorter "Blast". Whole words only, so "Fear" doesn't match inside "Fearless".
 */
export function spellLinker(guide: Guide): (text: string) => TextPart[] {
  const spells = new Map<string, number>();
  for (const ability of guide.stops.flatMap((stop) => stop.abilities)) {
    if (ability.spell_id !== null) {
      for (const name of [ability.name, ability.name.replace(/\s*\([^)]*\)$/, "")]) {
        spells.set(name, ability.spell_id);
      }
    }
  }
  if (spells.size === 0) {
    return (text) => [{ text }];
  }
  const names = [...spells.keys()].toSorted((a, b) => b.length - a.length);
  const pattern = new RegExp(
    `(?<![\\w'])(${names.map((name) => name.replace(REGEX_SPECIAL, "\\$&")).join("|")})(?![\\w'])`,
    "g",
  );
  return (text) =>
    text
      .split(pattern)
      .filter((part) => part !== "")
      .map((part) => (spells.has(part) ? { text: part, spell: spells.get(part) } : { text: part }));
}

/**
 * Checks one guide's floors, stops, routes and special runs against each other and the map's pixel bounds, so a
 * typo in a guide JSON (a stop on a floor that doesn't exist, a route line past the map's edge) fails the build
 * instead of shipping a broken page. Shared by the dungeon guides (`GUIDES`) and the raid guides (`RAID_GUIDES`),
 * which reuse this same `Guide` shape.
 */
export function validateGuide(guide: Guide): void {
  if (Number.isNaN(minLevel(guide))) {
    throw new Error(`Guide ${guide.slug}: levels "${guide.levels}" doesn't start with a number`);
  }
  for (const [i, { view }] of guide.floors.entries()) {
    if (!view) {
      continue;
    }
    if (view.x < 0 || view.y < 0 || view.x + view.width > MAP_WIDTH || view.y + view.height > MAP_HEIGHT) {
      throw new Error(`Guide ${guide.slug}: floor ${i}'s view reaches past its map`);
    }
    const hidden = guide.stops.find(
      (stop) =>
        isMapped(stop) &&
        stop.floor === i &&
        (stop.x < view.x || stop.x > view.x + view.width || stop.y < view.y || stop.y > view.y + view.height),
    );
    if (hidden) {
      throw new Error(`Guide ${guide.slug}: stop ${hidden.n} sits outside floor ${i}'s view`);
    }
  }
  for (const stop of guide.stops) {
    if (stop.kind === "boss" && !stop.positions?.length) {
      throw new Error(`${guide.slug}: missing positioning for ${stop.name}`);
    }
    const halfWidth = positionWidth(stop) / 2;
    for (const phase of stop.positions ?? []) {
      const where = `${guide.slug}: ${stop.name}, ${phase.name}`;
      if (!phase.plan || !isPlaced(guide, stop) || Object.keys(phase.spots).length === 0) {
        throw new Error(`${where}: expected a plan with markers, and a picture to put them on`);
      }
      for (const [role, [x, y]] of Object.entries(phase.spots)) {
        if (Math.abs(x - 320) > halfWidth - 14 || y < 14 || y > 346) {
          throw new Error(`${where}: ${role} outside arena view`);
        }
      }
      for (const [x, y, x2, y2] of phase.moves ?? []) {
        if (x === x2 && y === y2) throw new Error(`${where}: empty movement arrow`);
      }
    }
    if (guide.floors.length === 0) {
      if (stop.floor !== null || stop.x !== null || stop.y !== null) {
        throw new Error(`Guide ${guide.slug}: stop ${stop.n} has a position, but the guide has no maps`);
      }
      continue;
    }
    if (stop.floor === null && stop.x === null && stop.y === null) {
      continue;
    }
    if (!isMapped(stop) || !guide.floors[stop.floor]) {
      throw new Error(`Guide ${guide.slug}: stop ${stop.n} isn't on one of the guide's floors`);
    }
    if (stop.x < 0 || stop.x > MAP_WIDTH || stop.y < 0 || stop.y > MAP_HEIGHT) {
      throw new Error(`Guide ${guide.slug}: stop ${stop.n} sits outside its map`);
    }
  }
  for (const route of [...guide.route_paths, ...(guide.safer_route?.route_paths ?? [])]) {
    if (!guide.floors[route.floor]) {
      throw new Error(`Guide ${guide.slug}: a route line is on floor ${route.floor}, which the guide doesn't have`);
    }
  }
  if (guide.video) {
    for (const stop of guide.stops) {
      if (stop.video_at !== undefined && (stop.video_at < 0 || !Number.isFinite(stop.video_at))) {
        throw new Error(`Guide ${guide.slug}: stop ${stop.n}'s video_at isn't a valid number of seconds`);
      }
    }
  } else if (guide.stops.some((stop) => stop.video_at !== undefined)) {
    throw new Error(`Guide ${guide.slug}: a stop has video_at, but the guide has no video`);
  }
  for (const stop of guide.stops) {
    if (stop.model_id !== undefined && (stop.model_id <= 0 || !Number.isInteger(stop.model_id))) {
      throw new Error(`Guide ${guide.slug}: stop ${stop.n}'s model_id isn't a valid display id`);
    }
    if (stop.kill_targets) {
      const { reasonable, stretch, optimal } = stop.kill_targets;
      if (!(optimal > 0 && optimal < stretch && stretch < reasonable)) {
        throw new Error(`Guide ${guide.slug}: stop ${stop.n}'s kill_targets aren't optimal < stretch < reasonable`);
      }
    }
  }
  for (const run of guide.special_runs ?? []) {
    const where = `Guide ${guide.slug}: special run ${run.slug}`;
    for (const step of run.steps) {
      if (!isMove(step)) {
        if (!guide.stops.some((stop) => stop.n === step.stop)) {
          throw new Error(`${where} names stop ${step.stop}, which the guide doesn't have`);
        }
        continue;
      }
      if (step.floor === null && step.x === null && step.y === null) {
        continue;
      }
      if (!isMappedMove(step) || !guide.floors[step.floor]) {
        throw new Error(`${where}: move "${step.name}" isn't on one of the guide's floors`);
      }
      if (step.x < 0 || step.x > MAP_WIDTH || step.y < 0 || step.y > MAP_HEIGHT) {
        throw new Error(`${where}: move "${step.name}" sits outside its map`);
      }
    }
    for (const route of run.route_paths) {
      if (!guide.floors[route.floor]) {
        throw new Error(`${where}: a line is on floor ${route.floor}, which the guide doesn't have`);
      }
    }
  }
}

for (const guide of GUIDES) {
  validateGuide(guide);
}
