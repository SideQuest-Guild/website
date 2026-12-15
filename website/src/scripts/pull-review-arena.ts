import type { GuideArena, PullSummary, PullTrack, RaidGuideData } from "./api";
import {
  dominantUiMapId,
  normalizeGuideName,
  projectPosition,
  projectWorldBounds,
  type ScreenPoint,
} from "./pull-review-helpers";

export type Bounds = { minX: number; maxX: number; minY: number; maxY: number };
export type ReplayMap = {
  image: HTMLImageElement | HTMLCanvasElement;
  bounds: Bounds;
  caption: string;
  credit?: GuideArena["credit"];
  rim?: ScreenPoint[];
};

async function texture(src: string): Promise<HTMLImageElement | null> {
  const image = new Image();
  image.src = src;
  try {
    await image.decode();
    return image;
  } catch {
    return null;
  }
}

export async function loadReplayMap(data: RaidGuideData, summary: PullSummary): Promise<ReplayMap | null> {
  const mapId = dominantUiMapId(summary.tracks);
  const floor = data.raids.flatMap((r) => r.floors).find((f) => f.ui_map_id === mapId);
  if (floor) {
    const image = await texture(floor.webp);
    if (image) return { image, bounds: projectWorldBounds(floor.world_bounds), caption: "Calibrated floor map" };
  }

  const encounter = normalizeGuideName(summary.encounter.name);
  const bosses = summary.units.flatMap((u, i) =>
    u.kind === "boss" ? [{ unit: u, track: summary.tracks.units[i] }] : [],
  );
  const primary = bosses.find((b) => normalizeGuideName(b.unit.name) === encounter) ?? bosses[0];
  if (encounter === "onyxia" || primary?.unit.npc_id === 10184) return lair(primary?.track?.[0]);

  for (const arena of data.arenas) {
    if (mapId && arena.mapId && arena.mapId !== mapId) continue;
    const pin =
      arena.bosses.find((p) => p.names.some((n) => normalizeGuideName(n) === encounter)) ??
      arena.bosses.find((p) => p.npc != null && p.npc === primary?.unit.npc_id);
    if (!pin) continue;
    const track = (bosses.find((b) => b.unit.npc_id === pin.npc) ?? primary)?.track;
    if (!track?.length) continue;
    return pinnedRoom(arena, pin, track);
  }
  return null;
}

// One guide pin gives an origin, not a scale. Center it on the boss's median position,
// keeping a fixed scale per map across wipes. Never treat this as a calibrated floor.
async function pinnedRoom(arena: GuideArena, pin: ScreenPoint, track: PullTrack[]): Promise<ReplayMap | null> {
  const image = await texture(arena.src);
  if (!image) return null;
  const median = (axis: 1 | 2) => track.toSorted((a, b) => a[axis] - b[axis])[track.length >> 1]![axis];
  const center = projectPosition(median(1), median(2));
  const width = arena.mapId ? 1000 : 400;
  const height = (width * image.naturalHeight) / image.naturalWidth;
  const minX = center.x - pin.x * width;
  const minY = center.y - pin.y * height;
  return {
    image,
    bounds: { minX, minY, maxX: minX + width, maxY: minY + height },
    caption: `${arena.title} · Approximate map placement and scale`,
    credit: arena.credit,
  };
}

// Original tactical relief. Classic flight points and whelp spawns bracket the chamber
// (cmangos/mangos-classic, onyxias_lair/boss_onyxia.cpp); the wall contour is illustrative.
function lair(first?: PullTrack): ReplayMap {
  const origin =
    first && Math.hypot(first[1] + 21, first[2] + 216) > 85 ? projectPosition(first[1], first[2]) : { x: 216, y: 21 };
  const image = document.createElement("canvas");
  image.width = 1280;
  image.height = 1400;
  const ctx = image.getContext("2d")!;
  ctx.setTransform(10, 0, 0, 10, 640, 600);
  let seed = 73;
  const noise = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const rim: ScreenPoint[] = [];
  const room = new Path2D();
  room.moveTo(-10, 80);
  for (let i = 0; i <= 64; i++) {
    const a = Math.PI / 2 + 0.22 + ((Math.PI * 2 - 0.44) * i) / 64;
    const x = Math.cos(a) * (42 + noise() * 4);
    const y = Math.sin(a) * (51 + noise() * 4);
    rim.push({ x: x + origin.x, y: y + origin.y });
    room.lineTo(x, y);
  }
  room.lineTo(10, 80);
  room.closePath();
  for (const side of [-1, 1]) {
    room.moveTo(42 * side + 17, 12);
    room.ellipse(42 * side, 12, 17, 26, -side * 0.18, 0, Math.PI * 2);
  }
  ctx.clip(room);
  ctx.fillStyle = "#301913";
  ctx.fillRect(-64, -60, 128, 140);
  // A shared, irregular lattice keeps neighbouring basalt slabs flush around the fissures.
  const rows = Array.from({ length: 38 }, (_row, j) =>
    Array.from({ length: 34 }, (_column, i) => ({
      x: i * 4.2 - 70 + noise() * 3.2 + (j % 2) * 1.6,
      y: j * 4.1 - 66 + noise() * 3.4,
    })),
  );
  const fissures = new Path2D();
  for (let j = 1; j < rows.length; j++) {
    const row = rows[j]!,
      prev = rows[j - 1]!;
    for (let i = 1; i < row.length; i++) {
      const p = row[i]!;
      const edge = Math.hypot(p.x / 43, p.y / 54);
      ctx.beginPath();
      for (const corner of [prev[i - 1]!, prev[i]!, p, row[i - 1]!]) ctx.lineTo(corner.x, corner.y);
      ctx.closePath();
      const light = 34 - Math.min(1, edge) * 14 + noise() * 9;
      const facet = ctx.createLinearGradient(p.x - 6, p.y - 5, p.x, p.y);
      facet.addColorStop(0, `hsl(35 16% ${light}%)`);
      facet.addColorStop(1, `hsl(21 12% ${light - 12}%)`);
      ctx.fillStyle = facet;
      ctx.fill();
      ctx.lineWidth = 0.14;
      ctx.strokeStyle = "#211b19";
      ctx.stroke();
      if (noise() < (edge > 0.9 ? 0.48 : 0.045)) {
        fissures.moveTo(p.x, p.y);
        fissures.lineTo(prev[i]!.x, prev[i]!.y);
        fissures.lineTo(prev[i - 1]!.x, prev[i - 1]!.y);
      }
    }
  }
  ctx.strokeStyle = "#ff581b";
  ctx.shadowColor = "#ff4811";
  ctx.shadowBlur = 14;
  ctx.lineWidth = 0.4;
  ctx.stroke(fissures);
  ctx.shadowBlur = 0;
  ctx.lineWidth = 0.15;
  ctx.strokeStyle = "#ffcc75";
  ctx.stroke(fissures);
  for (const side of [-1, 1]) {
    const x = side * 46;
    const pool = ctx.createRadialGradient(x, 11, 3, x, 11, 20);
    pool.addColorStop(0, "#201416");
    pool.addColorStop(1, "#230f0600");
    ctx.fillStyle = pool;
    ctx.fillRect(x - 20, -9, 40, 40);
    for (let i = 0; i < 28; i++) {
      const ex = x + Math.sin(i * 2.4) * Math.sqrt(i) * 1.3;
      const ey = 11 + Math.cos(i * 2.4) * Math.sqrt(i) * 2.7;
      const egg = ctx.createRadialGradient(ex - 0.4, ey - 0.6, 0, ex, ey, 1.7);
      egg.addColorStop(0, "#b99973");
      egg.addColorStop(1, "#362324");
      ctx.fillStyle = egg;
      ctx.beginPath();
      ctx.ellipse(ex, ey, 1.15, 1.65, noise() - 0.5, 0, Math.PI * 2);
      ctx.fill();
    }
  }
  return {
    image,
    rim,
    bounds: { minX: origin.x - 64, maxX: origin.x + 64, minY: origin.y - 60, maxY: origin.y + 80 },
    caption: "Onyxia’s Lair · Approximate chamber, egg caves and south entrance",
  };
}
