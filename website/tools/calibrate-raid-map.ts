#!/usr/bin/env node
// Bootstraps a raid floor's `world_bounds` (local://pull-review-contract.md, "Raid maps") from one or more real
// uploaded pulls once they exist, instead of inventing bounds. Run with Node 22.6+ (type stripping, no build step):
//
//   node tools/calibrate-raid-map.ts <pull-detail.json> [pull-detail-2.json ...]
//
// Each argument is a PullDetail JSON as served by `GET /api/pulls/{id}` (save it with
// `curl https://sidequest-guild.com/api/pulls/<id> > pull.json`, or the Companion's own queued-upload copy).
// Prints every distinct `uiMapID` seen across the pulls' `summary.tracks`, each one's observed position bounding
// box (the world yards actually visited, no invented margin), and a ready-to-paste `world_bounds` block sized to
// MAP_WIDTH x MAP_HEIGHT's 1009:673 aspect ratio with a modest margin so a drawn map's edges aren't right at the
// pull's own edge. This only tells you what the pulls you fed it saw; paste the result into the raid's
// `floors[].world_bounds` once that floor also has a real, legitimately sourced map image sized to match, and widen
// it by hand if the map covers more ground than any pull so far has reached.
//
// This script does not invent room shapes or boss positions: it only reports what real tracks logged.
import { readFile } from "node:fs/promises";

const MAP_ASPECT = 1009 / 673; // MAP_WIDTH / MAP_HEIGHT (src/data/dungeons/index.ts)
const MARGIN_YARDS = 15; // a little slack past the farthest sample seen, not a guess at the room's true edge

type PullTrackRow = [number, number, number, number, number?];
type PullDetail = {
  summary: {
    encounter: { zone: string; name: string };
    tracks: { units: Record<string, PullTrackRow[]> };
  };
};

type Bounds = { x0: number; x1: number; y0: number; y1: number };

function expandToAspect(bounds: Bounds): Bounds {
  const spanX = bounds.x1 - bounds.x0; // maps to screen height (MAP_HEIGHT)
  const spanY = bounds.y1 - bounds.y0; // maps to screen width (MAP_WIDTH)
  const wantSpanY = spanX * MAP_ASPECT;
  if (wantSpanY > spanY) {
    const grow = (wantSpanY - spanY) / 2;
    return { ...bounds, y0: bounds.y0 - grow, y1: bounds.y1 + grow };
  }
  const wantSpanX = spanY / MAP_ASPECT;
  const grow = (wantSpanX - spanX) / 2;
  return { ...bounds, x0: bounds.x0 - grow, x1: bounds.x1 + grow };
}

async function main(): Promise<void> {
  const paths = process.argv.slice(2);
  if (paths.length === 0) {
    console.error("usage: node tools/calibrate-raid-map.ts <pull-detail.json> [...]");
    process.exitCode = 1;
    return;
  }

  const byMap = new Map<number, { x0: number; x1: number; y0: number; y1: number; zone: string; samples: number }>();
  const details = await Promise.all(
    paths.map((path) => readFile(path, "utf8").then((text) => JSON.parse(text) as PullDetail)),
  );
  for (const detail of details) {
    const zone = detail.summary.encounter.zone;
    for (const rows of Object.values(detail.summary.tracks.units)) {
      for (const [, x, y, , uiMapId] of rows) {
        if (!uiMapId) {
          continue; // an upload from before Companion 0.10 carries no uiMapID; nothing to attribute it to
        }
        const entry = byMap.get(uiMapId) ?? {
          x0: Infinity,
          x1: -Infinity,
          y0: Infinity,
          y1: -Infinity,
          zone,
          samples: 0,
        };
        entry.x0 = Math.min(entry.x0, x);
        entry.x1 = Math.max(entry.x1, x);
        entry.y0 = Math.min(entry.y0, y);
        entry.y1 = Math.max(entry.y1, y);
        entry.samples += 1;
        byMap.set(uiMapId, entry);
      }
    }
  }

  if (byMap.size === 0) {
    console.log("No uiMapID samples found in the given pulls (all predate Companion 0.10, or carried none).");
    return;
  }

  for (const [uiMapId, raw] of byMap) {
    const observed: Bounds = {
      x0: raw.x0 - MARGIN_YARDS,
      x1: raw.x1 + MARGIN_YARDS,
      y0: raw.y0 - MARGIN_YARDS,
      y1: raw.y1 + MARGIN_YARDS,
    };
    const bounds = expandToAspect(observed);
    console.log(`\nuiMapID ${uiMapId} (${raw.zone}), ${raw.samples} samples:`);
    console.log(
      `  observed world extent: x [${raw.x0.toFixed(1)}, ${raw.x1.toFixed(1)}], y [${raw.y0.toFixed(1)}, ${raw.y1.toFixed(1)}]`,
    );
    console.log(`  suggested world_bounds (±${MARGIN_YARDS}yd margin, aspect-matched to a ${1009}x${673} image):`);
    console.log(
      `    { "x0": ${bounds.x0.toFixed(1)}, "x1": ${bounds.x1.toFixed(1)}, "y0": ${bounds.y0.toFixed(1)}, "y1": ${bounds.y1.toFixed(1)} }`,
    );
    console.log(
      "  This is only as wide as the pulls fed to this run reached; widen by hand for rooms no pull has visited yet.",
    );
  }
}

await main();
