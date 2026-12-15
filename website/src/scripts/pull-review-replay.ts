// The pull review page's 2D replay: a DPR-aware, resize-safe <canvas> that plays back a pull's `tracks` as moving,
// class-colored dots over a soft hull of every position seen, with HP rings, death markers and hover/selection
// labels. No map art (the contract gives world coordinates, not a floor texture): the floor is drawn from the data
// itself. Precomputes everything track-shaped once at load, then only interpolates per frame (pull-review-helpers'
// `sampleTrackAt`), so a 10-minute, 80-unit pull stays smooth without per-frame allocation.
import type { CharClass, PullDeath, PullSummary, PullTrack, PullUnit } from "./api";
import {
  convexHull,
  projectPosition,
  sampleTrackAt,
  specClass,
  type ScreenPoint,
  type TrackSample,
} from "./pull-review-helpers";

type UnitKindStyle = { radius: number; fallbackColor: string };

const KIND_STYLE: Record<PullUnit["kind"], UnitKindStyle> = {
  player: { radius: 5, fallbackColor: "#c4cddd" }, // --mist, unknown spec
  pet: { radius: 3, fallbackColor: "#8d93a6" },
  npc: { radius: 6, fallbackColor: "#8d93a6" },
  boss: { radius: 9, fallbackColor: "#e24b4b" },
};

type PreparedUnit = {
  index: number;
  unit: PullUnit;
  track: PullTrack[];
  color: string;
  cursor: number;
  /** When this unit died, ascending; a unit is drawn as dead from each death until it moves again (a res). */
  deathTimes: number[];
};

/** A unit counts as back up after a death once a sample arrives this long after it (a battle res, a soulstone). */
const REVIVE_AFTER_MS = 1500;

function isDeadAt(prepared: PreparedUnit, timeMs: number): boolean {
  let death: number | undefined;
  for (const t of prepared.deathTimes) {
    if (t > timeMs) break;
    death = t;
  }
  if (death === undefined) {
    return false;
  }
  const reviveFrom = death + REVIVE_AFTER_MS;
  const track = prepared.track;
  let lo = 0;
  let hi = track.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (track[mid]![0] <= reviveFrom) lo = mid + 1;
    else hi = mid;
  }
  return lo >= track.length || track[lo]![0] > timeMs;
}

type PreparedDeath = PullDeath & { screen: ScreenPoint };

/** The viewport fit: a uniform scale plus offset mapping screen-space yards into canvas pixels, y-down, with a
 * margin so dots near the hull's edge aren't clipped. */
type Viewport = { scale: number; offsetX: number; offsetY: number };

/** A calibrated floor map for the pull's raid (see "Raid maps", local://pull-review-contract.md): a loaded image
 * plus the screen-space (already `projectPosition`-ed) box its pixels cover, so it can be drawn with the same
 * viewport transform as the dots. */
export type ReplayMap = { image: HTMLImageElement; bounds: { minX: number; maxX: number; minY: number; maxY: number } };

function readClassColor(klass: CharClass): string {
  const value = getComputedStyle(document.documentElement).getPropertyValue(`--c-${klass}`).trim();
  return value || "#c4cddd";
}

function unitColor(unit: PullUnit): string {
  if (unit.kind === "player") {
    const klass = specClass(unit.spec_id);
    return klass ? readClassColor(klass) : KIND_STYLE.player.fallbackColor;
  }
  return KIND_STYLE[unit.kind].fallbackColor;
}

/** Builds the hull (and its bounding box) from every sample in every unit's track, so the floor reflects the whole
 * pull regardless of playback time. */
function buildHull(units: PreparedUnit[]): { hull: ScreenPoint[]; points: ScreenPoint[] } {
  const points: ScreenPoint[] = [];
  for (const prepared of units) {
    for (const [, x, y] of prepared.track) {
      points.push(projectPosition(x, y));
    }
  }
  return { hull: convexHull(points), points };
}

function fitViewport(points: ScreenPoint[], width: number, height: number, margin: number): Viewport {
  if (points.length === 0) {
    return { scale: 1, offsetX: width / 2, offsetY: height / 2 };
  }
  let minX = Infinity;
  let maxX = -Infinity;
  let minY = Infinity;
  let maxY = -Infinity;
  for (const p of points) {
    if (p.x < minX) minX = p.x;
    if (p.x > maxX) maxX = p.x;
    if (p.y < minY) minY = p.y;
    if (p.y > maxY) maxY = p.y;
  }
  const spanX = Math.max(maxX - minX, 1);
  const spanY = Math.max(maxY - minY, 1);
  const availW = Math.max(width - margin * 2, 1);
  const availH = Math.max(height - margin * 2, 1);
  const scale = Math.min(availW / spanX, availH / spanY);
  const centerX = (minX + maxX) / 2;
  const centerY = (minY + maxY) / 2;
  return { scale, offsetX: width / 2 - centerX * scale, offsetY: height / 2 - centerY * scale };
}

/** A calibrated map's texture is drawn at the same zoom as the dots, so a short or near-stationary pull (its own
 * bounding box a few yards across) would blow the image up into an unrecognizable blur. Widens `points`' bounding
 * box to at least `minSpan` yards on each axis, around its own centre, before fitting — the map still reads as a
 * map, and "fit" still zooms in for a pull that actually covers more ground than that. */
function withMinSpan(points: ScreenPoint[], minSpan: number): ScreenPoint[] {
  if (points.length === 0) {
    return points;
  }
  let minX = Infinity;
  let maxX = -Infinity;
  let minY = Infinity;
  let maxY = -Infinity;
  for (const p of points) {
    if (p.x < minX) minX = p.x;
    if (p.x > maxX) maxX = p.x;
    if (p.y < minY) minY = p.y;
    if (p.y > maxY) maxY = p.y;
  }
  const centerX = (minX + maxX) / 2;
  const centerY = (minY + maxY) / 2;
  const halfSpan = minSpan / 2;
  return [
    ...points,
    { x: centerX - halfSpan, y: centerY - halfSpan },
    { x: centerX + halfSpan, y: centerY + halfSpan },
  ];
}

/** The smallest area (screen-space yards, either axis) a calibrated map is ever zoomed to in "fit" mode — about a
 * boss room's width, so its texture stays legible instead of blowing up into a blur for a short or stationary
 * pull. */
const MIN_MAP_FIT_SPAN = 120;

export type ReplayHandlers = {
  /** The unit index under the pointer, or `null`; drives the hover label outside the canvas too (a panel row). */
  onHover: (unitIndex: number | null) => void;
  onSelect: (unitIndex: number | null) => void;
};

export class PullReplay {
  readonly durationMs: number;
  private readonly canvas: HTMLCanvasElement;
  private readonly ctx: CanvasRenderingContext2D;
  private readonly units: PreparedUnit[];
  private readonly deaths: PreparedDeath[];
  private readonly hull: ScreenPoint[];
  private readonly resizeObserver: ResizeObserver;
  private viewport: Viewport = { scale: 1, offsetX: 0, offsetY: 0 };
  private cssWidth = 1;
  private cssHeight = 1;
  /** The floor (map image or blurred hull) drawn once per size and view; each frame copies it in. Its blur filter
   * alone cost a frame's whole budget on some machines when it was redrawn every frame. */
  private readonly floor: HTMLCanvasElement = document.createElement("canvas");
  private timeMs = 0;
  private speed: 1 | 2 | 4 = 1;
  private playing = false;
  private rafId: number | null = null;
  private lastFrameAt = 0;
  private hoveredUnit: number | null = null;
  private selectedUnit: number | null = null;
  private readonly handlers: ReplayHandlers;
  private readonly dpr: number;
  private readonly map: ReplayMap | null;
  private viewMode: "fit" | "whole" = "fit";

  constructor(canvas: HTMLCanvasElement, summary: PullSummary, handlers: ReplayHandlers, map: ReplayMap | null = null) {
    this.canvas = canvas;
    const ctx = canvas.getContext("2d");
    if (!ctx) {
      throw new Error("Canvas 2D context unavailable");
    }
    this.ctx = ctx;
    this.handlers = handlers;
    this.durationMs = summary.encounter.fight_ms;
    this.dpr = Math.min(window.devicePixelRatio || 1, 3);
    this.map = map;

    const deathTimesByUnit = new Map<number, number[]>();
    for (const death of summary.deaths) {
      const times = deathTimesByUnit.get(death.unit) ?? [];
      times.push(death.t);
      deathTimesByUnit.set(death.unit, times);
    }
    this.units = summary.units.map((unit, index) => ({
      index,
      unit,
      track: summary.tracks.units[String(index)] ?? [],
      color: unitColor(unit),
      cursor: 0,
      deathTimes: (deathTimesByUnit.get(index) ?? []).toSorted((a, b) => a - b),
    }));
    this.deaths = summary.deaths.map((death) => ({ ...death, screen: projectPosition(death.x, death.y) }));
    const { hull } = buildHull(this.units);
    this.hull = hull;

    this.resizeObserver = new ResizeObserver(() => this.handleResize());
    this.resizeObserver.observe(canvas);
    this.handleResize();

    canvas.addEventListener("pointermove", (event) => this.handlePointer(event));
    canvas.addEventListener("pointerleave", () => this.setHover(null));
    canvas.addEventListener("click", (event) => this.handleClick(event));

    this.draw();
  }

  destroy(): void {
    this.pause();
    this.resizeObserver.disconnect();
  }

  /** Whether a calibrated floor map is available for this pull (the astro page shows the "whole map" toggle only
   * then). */
  get hasMap(): boolean {
    return this.map !== null;
  }

  /** "fit" zooms to the area the pull actually used (the current behaviour); "whole" shows the calibrated map's
   * full extent. A no-op without a calibrated map (there's nothing else to fit to). */
  setViewMode(mode: "fit" | "whole"): void {
    if (mode === this.viewMode || (mode === "whole" && !this.map)) {
      return;
    }
    this.viewMode = mode;
    this.handleResize();
  }

  private handleResize(): void {
    const rect = this.canvas.getBoundingClientRect();
    const width = Math.max(Math.round(rect.width), 1);
    const height = Math.max(Math.round(rect.height), 1);
    this.cssWidth = width;
    this.cssHeight = height;
    this.canvas.width = width * this.dpr;
    this.canvas.height = height * this.dpr;
    this.ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
    const margin = Math.min(width, height) * 0.06 + 20;
    if (this.viewMode === "whole" && this.map) {
      const { minX, maxX, minY, maxY } = this.map.bounds;
      this.viewport = fitViewport(
        [
          { x: minX, y: minY },
          { x: maxX, y: maxY },
        ],
        width,
        height,
        margin * 0.4,
      );
    } else {
      const points = this.units.flatMap((u) => u.track.map(([, x, y]) => projectPosition(x, y)));
      this.viewport = fitViewport(this.map ? withMinSpan(points, MIN_MAP_FIT_SPAN) : points, width, height, margin);
    }
    this.renderFloor();
    this.draw();
  }

  private renderFloor(): void {
    this.floor.width = this.canvas.width;
    this.floor.height = this.canvas.height;
    const floorCtx = this.floor.getContext("2d");
    if (!floorCtx) {
      return;
    }
    floorCtx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
    this.drawFloor(floorCtx);
  }

  setTime(ms: number): void {
    this.timeMs = Math.min(Math.max(ms, 0), this.durationMs);
    this.draw();
  }

  get time(): number {
    return this.timeMs;
  }

  get isPlaying(): boolean {
    return this.playing;
  }

  setSpeed(speed: 1 | 2 | 4): void {
    this.speed = speed;
  }

  play(): void {
    if (this.timeMs >= this.durationMs) {
      this.timeMs = 0;
    }
    this.playing = true;
    this.lastFrameAt = performance.now();
    if (this.rafId === null) {
      this.rafId = requestAnimationFrame((t) => this.tick(t));
    }
  }

  pause(): void {
    this.playing = false;
    if (this.rafId !== null) {
      cancelAnimationFrame(this.rafId);
      this.rafId = null;
    }
  }

  select(unitIndex: number | null): void {
    this.selectedUnit = unitIndex;
    this.draw();
  }

  private tick(now: number): void {
    if (!this.playing) {
      this.rafId = null;
      return;
    }
    const deltaMs = (now - this.lastFrameAt) * this.speed;
    this.lastFrameAt = now;
    this.timeMs += deltaMs;
    if (this.timeMs >= this.durationMs) {
      this.timeMs = this.durationMs;
      this.playing = false;
      this.rafId = null;
      this.draw();
      return;
    }
    this.draw();
    this.rafId = requestAnimationFrame((t) => this.tick(t));
  }

  private toCanvas(p: ScreenPoint): ScreenPoint {
    return {
      x: p.x * this.viewport.scale + this.viewport.offsetX,
      y: p.y * this.viewport.scale + this.viewport.offsetY,
    };
  }

  /** Where `prepared` is at the current time, or `null` when it isn't on the field (dead, or an add not spawned
   * yet). The raid, their pets and the boss are there from the pull, so before their first sample they stand
   * where it puts them (drawn faint: see `drawUnits`). */
  private sampleNow(prepared: PreparedUnit): TrackSample | null {
    if (isDeadAt(prepared, this.timeMs)) {
      return null;
    }
    const result = sampleTrackAt(prepared.track, prepared.cursor, this.timeMs);
    prepared.cursor = result.cursor;
    const first = prepared.track[0];
    if (result.sample || !first || prepared.unit.kind === "npc") {
      return result.sample;
    }
    return { x: first[1], y: first[2], hpPct: first[3] };
  }

  private unitAt(canvasX: number, canvasY: number): number | null {
    let closest: number | null = null;
    let closestDist = 14; // px hit radius
    for (const prepared of this.units) {
      const sample = this.sampleNow(prepared);
      if (!sample) {
        continue;
      }
      const screen = this.toCanvas(projectPosition(sample.x, sample.y));
      const dist = Math.hypot(screen.x - canvasX, screen.y - canvasY);
      if (dist < closestDist) {
        closestDist = dist;
        closest = prepared.index;
      }
    }
    return closest;
  }

  private handlePointer(event: PointerEvent): void {
    const rect = this.canvas.getBoundingClientRect();
    const unitIndex = this.unitAt(event.clientX - rect.left, event.clientY - rect.top);
    this.setHover(unitIndex);
  }

  private handleClick(event: PointerEvent): void {
    const rect = this.canvas.getBoundingClientRect();
    const unitIndex = this.unitAt(event.clientX - rect.left, event.clientY - rect.top);
    this.selectedUnit = unitIndex;
    this.handlers.onSelect(unitIndex);
    this.draw();
  }

  private setHover(unitIndex: number | null): void {
    if (unitIndex === this.hoveredUnit) {
      return;
    }
    this.hoveredUnit = unitIndex;
    this.handlers.onHover(unitIndex);
    this.draw();
  }

  private draw(): void {
    const ctx = this.ctx;
    ctx.clearRect(0, 0, this.cssWidth, this.cssHeight);
    ctx.drawImage(this.floor, 0, 0, this.cssWidth, this.cssHeight);
    this.drawUnits(ctx);
    this.drawDeathMarkers(ctx);
  }

  private drawFloor(ctx: CanvasRenderingContext2D): void {
    if (this.map) {
      this.drawMapImage(ctx, this.map);
      return;
    }
    if (this.hull.length < 3) {
      return;
    }
    ctx.save();
    ctx.filter = "blur(10px)";
    ctx.beginPath();
    const first = this.toCanvas(this.hull[0]!);
    ctx.moveTo(first.x, first.y);
    for (const point of this.hull.slice(1)) {
      const p = this.toCanvas(point);
      ctx.lineTo(p.x, p.y);
    }
    ctx.closePath();
    ctx.fillStyle = "rgba(150, 172, 210, 0.1)";
    ctx.fill();
    ctx.strokeStyle = "rgba(150, 172, 210, 0.22)";
    ctx.lineWidth = 2;
    ctx.stroke();
    ctx.restore();
  }

  /** Draws the calibrated floor map so its pixels line up with the dots: the image's corners are its
   * `ReplayMap.bounds` (screen-space yards), carried through the same viewport transform as everything else. */
  private drawMapImage(ctx: CanvasRenderingContext2D, map: ReplayMap): void {
    const topLeft = this.toCanvas({ x: map.bounds.minX, y: map.bounds.minY });
    const bottomRight = this.toCanvas({ x: map.bounds.maxX, y: map.bounds.maxY });
    ctx.save();
    ctx.globalAlpha = 0.92;
    ctx.drawImage(
      map.image,
      0,
      0,
      map.image.naturalWidth,
      map.image.naturalHeight,
      topLeft.x,
      topLeft.y,
      bottomRight.x - topLeft.x,
      bottomRight.y - topLeft.y,
    );
    ctx.restore();
  }

  private drawDeathMarkers(ctx: CanvasRenderingContext2D): void {
    for (const death of this.deaths) {
      if (death.t > this.timeMs) {
        continue; // hasn't happened yet at this point in the replay
      }
      const p = this.toCanvas(death.screen);
      ctx.save();
      ctx.strokeStyle = "#e24b4b";
      ctx.lineWidth = 2;
      const r = 6;
      ctx.beginPath();
      ctx.moveTo(p.x - r, p.y - r);
      ctx.lineTo(p.x + r, p.y + r);
      ctx.moveTo(p.x + r, p.y - r);
      ctx.lineTo(p.x - r, p.y + r);
      ctx.stroke();
      ctx.restore();
    }
  }

  private drawUnits(ctx: CanvasRenderingContext2D): void {
    for (const prepared of this.units) {
      const sample = this.sampleNow(prepared);
      if (!sample) {
        continue;
      }
      const p = this.toCanvas(projectPosition(sample.x, sample.y));
      const style = KIND_STYLE[prepared.unit.kind];
      const isHighlighted = prepared.index === this.hoveredUnit || prepared.index === this.selectedUnit;

      // HP ring: a faint full-circle track plus an arc for the current HP fraction.
      ctx.save();
      // Not in the log yet (nothing has hit or healed them, they haven't cast): the spot is where they're first
      // seen, so the dot is faint until then rather than claiming they stood there from the pull.
      if (prepared.track[0]![0] > this.timeMs) {
        ctx.globalAlpha = 0.35;
      }
      ctx.beginPath();
      ctx.arc(p.x, p.y, style.radius + 3, 0, Math.PI * 2);
      ctx.strokeStyle = "rgba(196, 205, 221, 0.25)";
      ctx.lineWidth = 2;
      ctx.stroke();
      if (sample.hpPct < 100) {
        ctx.beginPath();
        ctx.arc(p.x, p.y, style.radius + 3, -Math.PI / 2, -Math.PI / 2 + (Math.PI * 2 * sample.hpPct) / 100);
        ctx.strokeStyle = sample.hpPct <= 35 ? "#e24b4b" : "#d8ab5c";
        ctx.lineWidth = 2;
        ctx.stroke();
      }

      ctx.beginPath();
      ctx.arc(p.x, p.y, style.radius, 0, Math.PI * 2);
      ctx.fillStyle = prepared.color;
      ctx.fill();
      if (isHighlighted) {
        ctx.lineWidth = 2;
        ctx.strokeStyle = "#ffffff";
        ctx.stroke();
      }
      ctx.restore();

      if (isHighlighted) {
        ctx.save();
        ctx.font = "12px var(--serif, serif)";
        ctx.fillStyle = "#ffffff";
        ctx.textAlign = "center";
        ctx.fillText(prepared.unit.name, p.x, p.y - style.radius - 10);
        ctx.restore();
      }
    }
  }
}
