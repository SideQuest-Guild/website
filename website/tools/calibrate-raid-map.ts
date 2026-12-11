#!/usr/bin/env node
// Fits a raid floor's `world_bounds` (local://pull-review-contract.md, "Raid maps") from real uploaded pulls, so the
// pull review replay can draw the floor's map under the players. Run with Node 22.6+ (type stripping, no build step):
//
//   node tools/calibrate-raid-map.ts src/data/raids/<raid>.json <pull-detail.json> [pull-detail-2.json ...]
//
// Each pull argument is a PullDetail JSON as served by `GET /api/pulls/{id}` (save it with
// `curl https://sidequest-guild.com/api/pulls/<id> > pull.json`). Pulls need Companion 0.10+ (tracks carry uiMapID).
//
// How: every boss stop the guide places on a floor is a known point on the map image. In each pull, the boss's own
// track (median position over the fight, on the floor's uiMapID) is the same point in world yards. With two or more
// bosses seen, a least-squares fit of one scale plus an offset (the map drawn to scale, north up, like the game's own
// maps) gives the world rectangle the whole image covers. The fit's error per boss is printed: a large one means
// that boss's pin is in the wrong place on the map, or the map isn't drawn to scale there.
import { readFile } from "node:fs/promises";

const MAP_WIDTH = 1009; // src/data/dungeons/index.ts
const MAP_HEIGHT = 673;

type Track = [number, number, number, number, number?];
type PullDetail = {
  encounter_name: string;
  summary: {
    units: { name: string; kind: string; npc_id?: number }[];
    tracks: { units: Record<string, Track[]> };
  };
};
type Stop = {
  n: number;
  name: string;
  aliases?: string[];
  npc_id?: number | null;
  floor: number | null;
  x: number | null;
  y: number | null;
};
type Guide = { slug: string; floors: { title: string; ui_map_id?: number }[]; stops: Stop[] };

const normalize = (name: string): string =>
  name
    .toLowerCase()
    .replace(/[^a-z0-9 ]/g, "")
    .replace(/^the /, "")
    .trim();

function median(values: number[]): number {
  const sorted = values.toSorted((a, b) => a - b);
  const mid = sorted.length >> 1;
  return sorted.length % 2 ? sorted[mid]! : (sorted[mid - 1]! + sorted[mid]!) / 2;
}

/** The guide stop a pull's boss unit is, by npc id, else by name or alias. */
function stopFor(guide: Guide, unit: { name: string; npc_id?: number }): Stop | undefined {
  return (
    guide.stops.find((stop) => stop.npc_id != null && stop.npc_id === unit.npc_id) ??
    guide.stops.find((stop) =>
      [stop.name, ...(stop.aliases ?? [])].some((name) => normalize(name) === normalize(unit.name)),
    )
  );
}

async function main(): Promise<void> {
  const [guidePath, ...pullPaths] = process.argv.slice(2);
  if (!guidePath || pullPaths.length === 0) {
    console.error("usage: node tools/calibrate-raid-map.ts src/data/raids/<raid>.json <pull-detail.json> [...]");
    process.exitCode = 1;
    return;
  }
  const guide = JSON.parse(await readFile(guidePath, "utf8")) as Guide;
  const pulls = await Promise.all(
    pullPaths.map(async (path) => JSON.parse(await readFile(path, "utf8")) as PullDetail),
  );

  for (const [floorIndex, floor] of guide.floors.entries()) {
    if (floor.ui_map_id == null) {
      continue;
    }
    // Per stop, the boss's median position in each pull that saw it on this floor.
    const seen = new Map<number, { stop: Stop; xs: number[]; ys: number[] }>();
    for (const pull of pulls) {
      for (const [index, unit] of pull.summary.units.entries()) {
        if (unit.kind !== "boss") {
          continue;
        }
        const stop = stopFor(guide, unit);
        if (!stop || stop.floor !== floorIndex || stop.x === null || stop.y === null) {
          continue;
        }
        const rows = (pull.summary.tracks.units[String(index)] ?? []).filter((row) => row[4] === floor.ui_map_id);
        if (rows.length === 0) {
          continue;
        }
        const entry = seen.get(stop.n) ?? { stop, xs: [], ys: [] };
        entry.xs.push(median(rows.map((row) => row[1])));
        entry.ys.push(median(rows.map((row) => row[2])));
        seen.set(stop.n, entry);
      }
    }

    console.log(`\n${guide.slug} floor ${floorIndex} (${floor.title}, uiMapID ${floor.ui_map_id}):`);
    // Screen axes as the replay draws them (pull-review-helpers.ts `projectPosition`): u = -posY, v = -posX.
    const points = [...seen.values()].map(({ stop, xs, ys }) => ({
      stop,
      u: -median(ys),
      v: -median(xs),
      px: stop.x!,
      py: stop.y!,
      pulls: xs.length,
    }));
    for (const point of points) {
      console.log(`  ${point.stop.name}: ${point.pulls} pull(s), map (${point.px}, ${point.py})`);
    }
    if (points.length < 2) {
      console.log("  Needs pulls on at least two placed bosses of this floor to fit a scale; skipped.");
      continue;
    }
    const mean = (pick: (p: (typeof points)[number]) => number): number =>
      points.reduce((sum, p) => sum + pick(p), 0) / points.length;
    const [mu, mv, mpx, mpy] = [mean((p) => p.u), mean((p) => p.v), mean((p) => p.px), mean((p) => p.py)];
    let num = 0;
    let den = 0;
    for (const p of points) {
      num += (p.u - mu) * (p.px - mpx) + (p.v - mv) * (p.py - mpy);
      den += (p.u - mu) ** 2 + (p.v - mv) ** 2;
    }
    if (den === 0) {
      console.log("  Every boss seen stood in the same spot; can't fit a scale.");
      continue;
    }
    const scale = num / den; // map pixels per yard
    if (scale <= 0) {
      console.log("  The pins and the pulls disagree on which way the map faces (negative scale); check the pins.");
      continue;
    }
    const bx = mpx - scale * mu;
    const by = mpy - scale * mv;
    for (const p of points) {
      const error = Math.hypot(scale * p.u + bx - p.px, scale * p.v + by - p.py) / scale;
      console.log(`  ${p.stop.name}: fit is ${error.toFixed(1)} yd from the pin`);
    }
    // The image's corners in screen units, back to world yards (posY = -u, posX = -v).
    const [u0, u1] = [-bx / scale, (MAP_WIDTH - bx) / scale];
    const [v0, v1] = [-by / scale, (MAP_HEIGHT - by) / scale];
    const bounds = { x0: -v1, x1: -v0, y0: -u1, y1: -u0 };
    console.log(`  ${scale.toFixed(3)} map px per yard. Paste into floors[${floorIndex}]:`);
    console.log(
      `    "world_bounds": { "x0": ${bounds.x0.toFixed(1)}, "x1": ${bounds.x1.toFixed(1)}, "y0": ${bounds.y0.toFixed(1)}, "y1": ${bounds.y1.toFixed(1)} }`,
    );
  }
}

await main();
