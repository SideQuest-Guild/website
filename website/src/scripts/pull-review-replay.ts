// Both cameras use the same sampled positions, event clock and canvas for labels and hit testing.
import type { PullScene } from "./pull-scene";
import { BadgeLayout } from "./pull-badges";
import type { PullDeath, PullSummary, PullTrack, PullUnit } from "./api";
import type { Bounds, ReplayMap } from "./pull-review-arena";
import { campPlan, type CampPlan } from "./pull-camp-plan";
import { after, type Moment } from "./pull-events";
import { POOL_RADIUS, ReplayEffects, poolArt, type Effect } from "./pull-effects";
import {
  convexHull,
  normalizeGuideName,
  playerOwner,
  projectPosition,
  sampleTrackAt,
  specClass,
  type ScreenPoint,
  type TrackSample,
} from "./pull-review-helpers";

// Same silhouettes in the canvas and its key, centered on the actor's position.
export const ROLE_PATHS = {
  tank: "M0 -6 L5 -4 V0 Q5 3 0 6 Q-5 3 -5 0 V-4 Z",
  healer: "M-2 -6 H2 V-2 H6 V2 H2 V6 H-2 V2 H-6 V-2 H-2 Z",
  dps: "M-6 5 L-3 2 L-5 0 L-4 -1 L-2 0 L3 -5 L6 -6 L5 -3 L0 2 L1 4 L0 5 L-2 3 L-5 6 Z",
};
type Role = keyof typeof ROLE_PATHS;
type Badge = { path: Path2D; color: string };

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
  unknown: boolean;
  badge: Badge | undefined;
  role?: Role;
  position: ScreenPoint;
  cursor: number;
  x: number;
  y: number;
  footX: number;
  ground: number;
  body: number;
  hp: number;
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

function extent(points: ScreenPoint[]): Bounds {
  let minX = Infinity,
    minY = Infinity,
    maxX = -Infinity,
    maxY = -Infinity;
  for (const p of points) {
    minX = Math.min(minX, p.x);
    minY = Math.min(minY, p.y);
    maxX = Math.max(maxX, p.x);
    maxY = Math.max(maxY, p.y);
  }
  return { minX, minY, maxX, maxY };
}

type ReplayHandlers = {
  onEffects: (active: ReadonlySet<Effect>) => void;
  onFocus: (unitIndex: number | null) => void;
  onSelect: (unitIndex: number | null) => void;
};

export class PullReplay {
  readonly durationMs: number;
  readonly events: Moment[];
  private readonly reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
  private readonly canvas: HTMLCanvasElement;
  private readonly ctx: CanvasRenderingContext2D;
  private readonly units: PreparedUnit[];
  private readonly deaths: PreparedDeath[];
  private readonly effects: ReplayEffects;
  private poolTile?: HTMLCanvasElement;
  private readonly hull: ScreenPoint[];
  private readonly resizeObserver: ResizeObserver;
  private readonly bounds: Bounds;
  readonly camp?: CampPlan;
  private readonly visible: PreparedUnit[] = [];
  private readonly markers: PreparedUnit[] = [];
  private readonly badgeLayout = new BadgeLayout();
  private spread = false;
  private readonly labelBounds: number[] = [];
  private readonly listeners = new AbortController();
  private readonly plane = new DOMMatrix();
  private readonly badges: Record<Role, Badge>;
  private scene: PullScene | null = null;
  private following = false;
  private yaw = 0;
  private tilt = 0;
  private zoom = 1;
  private panX = 0;
  private panY = 0;
  private drag: { id: number; x: number; y: number; moved: boolean; pan: boolean } | null = null;
  private cssWidth = 1;
  private cssHeight = 1;
  private readonly floor: HTMLCanvasElement = document.createElement("canvas");
  private timeMs = 0;
  private speed: 1 | 2 | 4 = 1;
  private playing = false;
  private stopAt = 0;
  private rafId: number | null = null;
  private lastFrameAt = 0;
  private hoveredUnit: number | null = null;
  private selectedUnit: number | null = null;
  private readonly handlers: ReplayHandlers;
  private readonly dpr: number;
  private readonly map: ReplayMap | null;
  private viewMode: "fit" | "whole" = "fit";

  constructor(
    canvas: HTMLCanvasElement,
    summary: PullSummary,
    events: Moment[],
    handlers: ReplayHandlers,
    map: ReplayMap | null = null,
  ) {
    this.canvas = canvas;
    const ctx = canvas.getContext("2d");
    if (!ctx) {
      throw new Error("Canvas 2D context unavailable");
    }
    this.ctx = ctx;
    this.handlers = handlers;
    this.events = events;
    this.effects = new ReplayEffects(events);
    // Companion keeps a two-second tail for events logged just after ENCOUNTER_END.
    this.durationMs = Math.max(summary.encounter.fight_ms, events.at(-1)?.t ?? 0);
    this.dpr = Math.min(window.devicePixelRatio || 1, 3);
    this.map = map;

    const deathTimesByUnit = new Map<number, number[]>();
    for (const death of summary.deaths) {
      const times = deathTimesByUnit.get(death.unit) ?? [];
      times.push(death.t);
      deathTimesByUnit.set(death.unit, times);
    }
    const styles = getComputedStyle(document.documentElement);
    this.badges = {
      tank: { path: new Path2D(ROLE_PATHS.tank), color: styles.getPropertyValue("--role-tank").trim() },
      healer: { path: new Path2D(ROLE_PATHS.healer), color: styles.getPropertyValue("--role-healer").trim() },
      dps: { path: new Path2D(ROLE_PATHS.dps), color: "#f0a58a" },
    };
    const points: ScreenPoint[] = [];
    this.units = summary.units.map((unit, index) => {
      const owner = playerOwner(summary.units, index);
      const klass = owner == null ? null : specClass(summary.units[owner]?.spec_id);
      const track = summary.tracks.units[index] ?? [];
      for (const [, x, y] of track) points.push(projectPosition(x, y));
      return {
        index,
        unit,
        track,
        color: klass ? styles.getPropertyValue(`--c-${klass}`).trim() : KIND_STYLE[unit.kind].fallbackColor,
        unknown: unit.kind === "player" && !klass,
        badge: undefined,
        position: { x: 0, y: 0 },
        cursor: 0,
        x: 0,
        y: 0,
        footX: 0,
        ground: 0,
        body: 0,
        hp: 0,
        deathTimes: (deathTimesByUnit.get(index) ?? []).toSorted((a, b) => a - b),
      };
    });
    this.deaths = summary.deaths.map((death) => ({ ...death, screen: projectPosition(death.x, death.y) }));
    for (const d of this.deaths) points.push(d.screen);
    this.bounds = points.length ? extent(points) : (map?.bounds ?? { minX: -20, minY: -20, maxX: 20, maxY: 20 });
    if (normalizeGuideName(summary.encounter.name) === "timelost battalion") {
      const starts = new Map<string, ScreenPoint>();
      for (const { unit, track } of this.units) {
        const first = track[0];
        if (first && unit.kind === "boss") starts.set(unit.name, projectPosition(first[1], first[2]));
      }
      this.camp = campPlan(this.bounds, starts);
    }
    this.hull = map || this.camp ? [] : convexHull(points);

    this.resizeObserver = new ResizeObserver(() => this.handleResize());
    this.resizeObserver.observe(canvas);
    this.handleResize();

    const { signal } = this.listeners;
    canvas.addEventListener(
      "pointerdown",
      (event) => {
        if (event.button !== 0 || !event.isPrimary) return;
        canvas.setPointerCapture(event.pointerId);
        this.drag = {
          id: event.pointerId,
          x: event.clientX,
          y: event.clientY,
          moved: false,
          pan: !this.scene || event.shiftKey,
        };
      },
      { signal },
    );
    canvas.addEventListener(
      "keydown",
      (event) => {
        if (event.ctrlKey || event.altKey || event.metaKey) return;
        const key = event.key.toLowerCase();
        const dx = Number(key === "d") - Number(key === "a");
        const dy = Number(key === "s") - Number(key === "w");
        if (!dx && !dy) return;
        event.preventDefault();
        this.moveCamera(dx * 24, dy * 24, !this.scene || event.shiftKey);
      },
      { signal },
    );
    canvas.addEventListener("pointermove", (event) => this.handlePointer(event), { signal });
    canvas.addEventListener("pointerleave", () => this.setHover(null), { signal });
    canvas.addEventListener(
      "lostpointercapture",
      () => {
        this.drag = null;
      },
      { signal },
    );
    canvas.addEventListener(
      "pointerup",
      (event) => {
        if (this.drag?.id !== event.pointerId) return;
        if (!this.drag.moved) this.select(this.unitAt(event));
        this.drag = null;
      },
      { signal },
    );
  }

  destroy(): void {
    this.pause();
    this.listeners.abort();
    this.resizeObserver.disconnect();
  }

  get hasMap(): boolean {
    return this.map !== null;
  }

  setViewMode(mode: "fit" | "whole"): void {
    if (mode === this.viewMode || (mode === "whole" && !this.map)) {
      return;
    }
    this.viewMode = mode;
    this.resetCamera();
  }

  setRoles(roles: ReadonlyMap<number, Role>): void {
    for (const u of this.units) {
      const role = roles.get(u.index);
      u.role = u.unit.kind === "player" ? role : undefined;
      u.badge = u.role && this.badges[u.role];
    }
    this.handlers.onFocus(this.hoveredUnit ?? this.selectedUnit);
    this.draw();
  }

  setScene(scene: PullScene | null): void {
    if (this.scene === scene) return;
    this.scene = scene;
    this.viewMode = "fit";
    this.resetCamera();
  }

  setSpread(enabled: boolean): void {
    this.spread = enabled;
    this.badgeLayout.reset();
    this.draw();
  }

  follow(enabled: boolean): void {
    this.badgeLayout.reset();
    this.following = enabled;
    this.zoom = 1;
    this.panX = this.panY = 0;
    this.updateCamera();
  }

  resetCamera(): void {
    this.badgeLayout.reset();
    this.yaw = 0;
    this.tilt = this.camp ? 1.23 : Math.PI / 5;
    this.following = false;
    this.zoom = 1;
    this.panX = this.panY = 0;
    this.updateCamera();
  }

  zoomBy(factor: number): void {
    this.zoom = Math.max(0.5, Math.min(5, this.zoom * factor));
    this.updateCamera();
  }

  private handleResize(): void {
    const rect = this.canvas.getBoundingClientRect();
    const width = Math.max(Math.round(rect.width), 1);
    const height = Math.max(Math.round(rect.height), 1);
    if (width !== this.cssWidth || height !== this.cssHeight) this.badgeLayout.reset();
    this.cssWidth = width;
    this.cssHeight = height;
    this.canvas.width = width * this.dpr;
    this.canvas.height = height * this.dpr;
    this.ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
    this.floor.width = this.canvas.width;
    this.floor.height = this.canvas.height;
    this.updateCamera();
  }

  private updateCamera(): void {
    if (this.scene) {
      this.scene.frame(
        this.bounds,
        this.cssWidth,
        this.cssHeight,
        this.yaw,
        this.tilt,
        this.zoom,
        this.panX,
        this.panY,
      );
      this.draw();
      return;
    }
    const whole = this.viewMode === "whole" && this.map;
    const b = whole ? whole.bounds : (this.camp?.bounds ?? this.bounds);
    const min = whole || this.camp ? 1 : (this.map?.minSpan ?? (this.map ? 75 : 24));
    const w = Math.max(min, b.maxX - b.minX);
    const h = Math.max(min, b.maxY - b.minY);
    const margin = whole ? 34 : this.cssWidth < 450 ? 36 : 70;
    const scale =
      this.zoom * Math.min(Math.max(1, this.cssWidth - margin) / w, Math.max(1, this.cssHeight - margin) / h);
    this.plane
      .setMatrixValue("matrix(1,0,0,1,0,0)")
      .translateSelf(this.cssWidth / 2 + this.panX, this.cssHeight / 2 + this.panY)
      .scaleSelf(scale)
      .translateSelf(-(b.minX + b.maxX) / 2, -(b.minY + b.maxY) / 2);
    this.renderFloor();
    this.draw();
  }

  private renderFloor(): void {
    const floorCtx = this.floor.getContext("2d");
    if (!floorCtx) {
      return;
    }
    floorCtx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
    floorCtx.clearRect(0, 0, this.cssWidth, this.cssHeight);
    this.drawFloor(floorCtx);
  }

  setTime(ms: number): void {
    const next = Math.min(Math.max(ms, 0), this.durationMs);
    if (Math.abs(next - this.timeMs) > 500) this.badgeLayout.reset();
    this.timeMs = next;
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

  play(until = this.durationMs): void {
    this.stopAt = until;
    if (this.timeMs >= this.durationMs) {
      this.badgeLayout.reset();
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
    this.hoveredUnit = null;
    this.handlers.onFocus(unitIndex);
    this.handlers.onSelect(unitIndex);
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
    if (this.timeMs >= this.stopAt) {
      this.timeMs = this.stopAt;
      this.playing = false;
      this.rafId = null;
      this.draw();
      return;
    }
    this.draw();
    this.rafId = requestAnimationFrame((t) => this.tick(t));
  }

  private toCanvas(p: ScreenPoint): ScreenPoint {
    if (this.scene) return this.scene.project(p);
    const m = this.plane;
    return { x: m.a * p.x + m.e, y: m.d * p.y + m.f };
  }

  /** Where `prepared` is at the current time, or `null` when it isn't on the field (dead, or an add not spawned
   * yet). Players and the boss are there from the pull, so before their first sample they stand
   * where it puts them (drawn faint: see `drawUnits`). */
  private sampleNow(prepared: PreparedUnit): TrackSample | null {
    if (isDeadAt(prepared, this.timeMs)) {
      return null;
    }
    const result = sampleTrackAt(prepared.track, prepared.cursor, this.timeMs);
    prepared.cursor = result.cursor;
    const first = prepared.track[0];
    if (result.sample || !first || prepared.unit.kind === "npc" || prepared.unit.kind === "pet") {
      return result.sample;
    }
    return { x: first[1], y: first[2], hpPct: first[3] };
  }

  private unitAt(event: PointerEvent): number | null {
    const rect = this.canvas.getBoundingClientRect();
    const x = event.clientX - rect.left,
      y = event.clientY - rect.top;
    let best = 14,
      index = null;
    for (const u of this.visible) {
      const dist = Math.min(Math.hypot(u.x - x, u.y - y), Math.hypot(u.footX - x, u.ground - y) + 3);
      if (dist <= best) {
        best = dist;
        index = u.index;
      }
    }
    return index;
  }

  private handlePointer(event: PointerEvent): void {
    const drag = this.drag;
    if (!drag) {
      this.setHover(this.unitAt(event));
      return;
    }
    if (drag.id !== event.pointerId) return;
    const dx = event.clientX - drag.x,
      dy = event.clientY - drag.y;
    if (!drag.moved && Math.hypot(dx, dy) < 4) return;
    drag.moved = true;
    drag.x = event.clientX;
    drag.y = event.clientY;
    this.moveCamera(dx, dy, drag.pan);
  }

  private moveCamera(dx: number, dy: number, pan: boolean) {
    this.setHover(null);
    if (pan) {
      this.panX += dx;
      this.panY += dy;
    } else {
      this.yaw += dx / 130;
      this.tilt = Math.min(1.48, Math.max(0.28, this.tilt + dy / 160));
    }
    this.updateCamera();
  }

  private setHover(unitIndex: number | null): void {
    if (unitIndex === this.hoveredUnit) {
      return;
    }
    this.hoveredUnit = unitIndex;
    this.handlers.onFocus(unitIndex ?? this.selectedUnit);
    this.draw();
  }

  private draw(): void {
    const ctx = this.ctx;
    ctx.clearRect(0, 0, this.cssWidth, this.cssHeight);
    const changed = this.effects.seek(this.timeMs);
    if (changed) this.handlers.onEffects(changed);
    const pools = this.effects.pools;
    this.visible.length = 0;
    for (const u of this.units) {
      const sample = this.sampleNow(u);
      if (!sample) continue;
      u.position = projectPosition(sample.x, sample.y);
      u.hp = sample.hpPct;
      this.visible.push(u);
    }
    if (this.scene) {
      const subject = this.selectedUnit;
      const lastDeath =
        this.following && subject != null && !this.visible.includes(this.units[subject]!)
          ? this.deaths.findLast((d) => d.unit === subject && d.t <= this.timeMs)?.screen
          : undefined;
      this.scene.render(
        this.visible,
        this.timeMs,
        subject,
        this.following,
        pools,
        this.reducedMotion.matches,
        lastDeath,
      );
    } else {
      ctx.drawImage(this.floor, 0, 0, this.cssWidth, this.cssHeight);
      const r = POOL_RADIUS * this.plane.a;
      for (const pool of pools) {
        const { x, y } = this.toCanvas(pool);
        ctx.drawImage((this.poolTile ??= poolArt()), x - r, y - r, r * 2, r * 2);
      }
    }
    for (const u of this.visible) {
      const ground = this.toCanvas(u.position);
      u.footX = u.x = ground.x;
      u.ground = u.y = u.body = ground.y;
      if (this.scene?.hasModel(u.index)) {
        const head = this.scene.project(u.position, u);
        u.x = head.x;
        u.y = head.y - 25;
        u.body = (head.y + ground.y) / 2;
      } else if (this.scene && this.spread) {
        if (u.unit.kind === "player") u.y -= 19;
        if (u.unit.kind === "boss") u.y -= 25;
      }
    }
    this.drawDeathMarkers(ctx);
    if (this.scene) this.placeBadges(ctx);
    this.drawUnits(ctx);
    this.drawImpacts(ctx);
    if (this.scene) {
      this.drawCompass(ctx);
      if (this.cssWidth >= 540) this.drawInset(ctx);
    }
  }

  private drawImpacts(ctx: CanvasRenderingContext2D): void {
    // Drive the effect from fight time, so pauses freeze it and scrubbing backwards is deterministic.
    for (let i = after(this.events, this.timeMs) - 1; i >= 0; i--) {
      const e = this.events[i]!;
      const age = (this.timeMs - e.t) / 750;
      if (age >= 1) break;
      if (e.unit == null) continue;
      const actor = this.units[e.unit];
      if (!actor || !this.visible.includes(actor)) continue;
      if (e.kind === "dispel") {
        ctx.save();
        ctx.globalAlpha = 1 - age;
        ctx.translate(actor.x, actor.y);
        ctx.strokeStyle = "#081a22";
        ctx.lineWidth = 6;
        ctx.beginPath();
        ctx.moveTo(-9, 0);
        ctx.lineTo(9, 0);
        ctx.moveTo(0, -9);
        ctx.lineTo(0, 9);
        ctx.stroke();
        ctx.strokeStyle = "#81debd";
        ctx.lineWidth = 3;
        ctx.stroke();
        ctx.restore();
      }
      if ((this.scene || e.kind === "dispel") && e.caster != null) {
        const caster = this.units[e.caster];
        if (!caster || caster === actor || !this.visible.includes(caster)) continue;
        ctx.save();
        ctx.globalAlpha = 1 - age;
        ctx.strokeStyle = e.kind === "dispel" ? "#81debd" : "#a4d9ff";
        ctx.lineWidth = 2;
        ctx.setLineDash([6, 4]);
        ctx.beginPath();
        ctx.moveTo(caster.x, caster.body);
        ctx.quadraticCurveTo((actor.x + caster.x) / 2, Math.min(actor.y, caster.y) - 32, actor.x, actor.body);
        ctx.stroke();
        ctx.restore();
      }
      if (e.kind !== "hit") continue;
      const radius = 17 + (this.reducedMotion.matches ? 0 : 12 * (1 - (1 - age) ** 3));
      ctx.save();
      ctx.globalAlpha = 1 - age;
      ctx.strokeStyle = "#ff9378";
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.arc(actor.x, actor.body, radius, 0, Math.PI * 2);
      ctx.stroke();
      ctx.restore();
    }
  }

  private drawFloor(ctx: CanvasRenderingContext2D): void {
    const m = this.plane;
    ctx.save();
    ctx.transform(m.a, m.b, m.c, m.d, m.e, m.f);
    const floor = this.viewMode === "whole" ? this.map : (this.camp ?? this.map);
    if (floor) {
      const { bounds: b, image } = floor;
      ctx.globalAlpha = image instanceof HTMLCanvasElement ? 1 : 0.77;
      ctx.drawImage(image, b.minX, b.minY, b.maxX - b.minX, b.maxY - b.minY);
    } else {
      ctx.beginPath();
      for (const p of this.hull) ctx.lineTo(p.x, p.y);
      ctx.closePath();
      ctx.fillStyle = "rgba(150,172,210,0.12)";
      ctx.fill();
      ctx.strokeStyle = "rgba(150,172,210,0.35)";
      ctx.lineWidth = 0.25;
      ctx.stroke();
      const b = this.bounds;
      ctx.beginPath();
      const x = (b.minX + b.maxX) / 2,
        y = (b.minY + b.maxY) / 2;
      for (let i = 0; i <= 20; i++) {
        ctx.moveTo(x + i * 10 - 100, y - 100);
        ctx.lineTo(x + i * 10 - 100, y + 100);
        ctx.moveTo(x - 100, y + i * 10 - 100);
        ctx.lineTo(x + 100, y + i * 10 - 100);
      }
      ctx.strokeStyle = "rgba(150,172,210,0.16)";
      ctx.stroke();
    }
    ctx.restore();
  }

  // North-up context stays put when orbiting or following a player. Reuse the guide image when it has a pin.
  private drawInset(ctx: CanvasRenderingContext2D): void {
    const b = this.camp?.bounds ?? this.bounds;
    const size = Math.min(116, this.cssHeight / 3);
    const scale = (size - 20) / Math.max(this.camp ? 1 : 40, b.maxX - b.minX, b.maxY - b.minY);
    const x = (b.minX + b.maxX) / 2;
    const y = (b.minY + b.maxY) / 2;
    ctx.save();
    ctx.translate(this.cssWidth - size / 2 - 12, this.cssHeight - size / 2 - 12);
    ctx.beginPath();
    ctx.rect(-size / 2, -size / 2, size, size);
    ctx.fillStyle = "#07101eef";
    ctx.fill();
    ctx.clip();
    const floor = this.camp ?? this.map;
    if (floor) {
      const { image, bounds } = floor;
      ctx.globalAlpha = 0.66;
      ctx.drawImage(
        image,
        (bounds.minX - x) * scale,
        (bounds.minY - y) * scale,
        (bounds.maxX - bounds.minX) * scale,
        (bounds.maxY - bounds.minY) * scale,
      );
      ctx.globalAlpha = 1;
    }
    ctx.lineWidth = 2;
    ctx.strokeStyle = "#d8ab5c";
    ctx.stroke();
    if (!floor) {
      ctx.strokeStyle = "#96acd234";
      ctx.lineWidth = 1;
      ctx.beginPath();
      for (let i = -2; i <= 2; i++) {
        const pos = (i * size) / 6;
        ctx.moveTo(-size / 2, pos);
        ctx.lineTo(size / 2, pos);
        ctx.moveTo(pos, -size / 2);
        ctx.lineTo(pos, size / 2);
      }
      ctx.stroke();
    }
    for (const pool of this.effects.pools) {
      ctx.beginPath();
      ctx.arc((pool.x - x) * scale, (pool.y - y) * scale, Math.max(5, POOL_RADIUS * scale), 0, Math.PI * 2);
      ctx.fillStyle = "#8bb51bbd";
      ctx.fill();
      ctx.strokeStyle = "#d6f778";
      ctx.stroke();
    }
    for (const u of this.visible) {
      const active = u.index === this.selectedUnit;
      ctx.beginPath();
      ctx.arc(
        (u.position.x - x) * scale,
        (u.position.y - y) * scale,
        u.unit.kind === "boss" || active ? 4 : 2.5,
        0,
        Math.PI * 2,
      );
      ctx.lineWidth = active ? 3 : 2;
      ctx.strokeStyle = active ? "#fff" : "#060a12";
      ctx.stroke();
      ctx.fillStyle = u.color;
      ctx.fill();
    }
    ctx.restore();
  }

  private drawCompass(ctx: CanvasRenderingContext2D): void {
    ctx.save();
    ctx.translate(this.cssWidth - 28, 32);
    ctx.rotate(this.yaw);
    ctx.strokeStyle = "#101622";
    ctx.lineWidth = 3;
    ctx.fillStyle = "#f2efe9";
    ctx.textAlign = "center";
    ctx.font = "bold 13px serif";
    ctx.strokeText("N", 0, -8);
    ctx.fillText("N", 0, -8);
    ctx.beginPath();
    ctx.moveTo(0, -6);
    ctx.lineTo(5, 9);
    ctx.lineTo(0, 5);
    ctx.lineTo(-5, 9);
    ctx.closePath();
    ctx.stroke();
    ctx.fill();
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

  // Keep the exact foot anchors and trail, moving only the clickable badges out of each other's way.
  private placeBadges(ctx: CanvasRenderingContext2D) {
    this.markers.length = 0;
    for (const u of this.visible) {
      if (u.unit.kind !== "boss" && u.unit.kind !== "player") continue;
      if (!this.spread && !this.scene!.hasModel(u.index)) continue;
      if (u.x < 0 || u.x > this.cssWidth || u.ground < 0 || u.ground > this.cssHeight) continue;
      this.markers.push(u);
    }
    if (!this.markers.length) return;
    if (this.spread) this.badgeLayout.place(this.markers, this.cssWidth, this.cssHeight, this.timeMs);
    ctx.save();
    for (const u of this.markers) {
      const boss = u.unit.kind === "boss";
      const active = u.index === (this.hoveredUnit ?? this.selectedUnit);
      if (!this.scene!.hasModel(u.index)) {
        u.body = u.y;
        ctx.beginPath();
        ctx.moveTo(u.footX, u.ground);
        ctx.lineTo(u.x, u.y);
        ctx.strokeStyle = "#04080ed9";
        ctx.lineWidth = 3;
        ctx.stroke();
        ctx.strokeStyle = active ? "#fff" : u.color;
        ctx.lineWidth = 1;
        ctx.stroke();
      }
      ctx.beginPath();
      ctx.ellipse(u.footX, u.ground, boss ? 15 : 6, boss ? 6 : 2.5, 0, 0, Math.PI * 2);
      ctx.fillStyle = "#05091480";
      ctx.fill();
      ctx.strokeStyle = "#070912bb";
      ctx.lineWidth = 3;
      ctx.stroke();
      ctx.strokeStyle = active ? "#fff" : u.color;
      ctx.lineWidth = 1.4;
      ctx.stroke();
    }
    ctx.restore();
  }

  private drawUnits(ctx: CanvasRenderingContext2D): void {
    const focus = this.hoveredUnit ?? this.selectedUnit;
    this.labelBounds.length = 0;
    // A slight change in depth must not flip which player is on top of a stack.
    const grounded = this.scene && !this.spread;
    this.visible.sort(
      (a, b) =>
        Number(a.index === focus) - Number(b.index === focus) ||
        Number(a.unit.kind === "boss") - Number(b.unit.kind === "boss") ||
        Number(!!a.badge) - Number(!!b.badge) ||
        (grounded ? a.index - b.index : a.ground - b.ground),
    );
    for (const u of this.visible) {
      const boss = u.unit.kind === "boss";
      if (u.x < -16 || u.x > this.cssWidth + 16 || u.ground < 0 || u.y > this.cssHeight + 16) continue;
      const active = u.index === focus;
      const player = u.unit.kind === "player";
      const r = this.scene
        ? boss
          ? 11
          : player
            ? 9
            : 4
        : u.badge
          ? 9
          : KIND_STYLE[u.unit.kind].radius + (boss ? 3 : 1);
      ctx.save();
      ctx.translate(u.x, u.y);
      if (grounded && player) ctx.scale(0.8, 0.8);
      if (u.track[0]![0] > this.timeMs) ctx.globalAlpha = 0.55;
      ctx.beginPath();
      if (boss) {
        ctx.moveTo(0, -r);
        ctx.lineTo(r, 0);
        ctx.lineTo(0, r);
        ctx.lineTo(-r, 0);
        ctx.closePath();
      } else if (u.unknown) {
        ctx.rect(-r * 0.8, -r * 0.8, r * 1.6, r * 1.6);
      } else {
        ctx.arc(0, 0, r, 0, Math.PI * 2);
      }
      if (active) {
        ctx.lineWidth = 7;
        ctx.strokeStyle = "#fff";
        ctx.stroke();
      }
      ctx.lineWidth = 4;
      ctx.strokeStyle = "#090e17";
      ctx.stroke();
      ctx.fillStyle = u.badge || u.unknown || (player && this.scene) ? "#090e17" : u.color;
      ctx.fill();
      if (u.unit.kind === "player") {
        ctx.lineWidth = u.badge ? 2.5 : 1.5;
        ctx.strokeStyle = u.color;
        ctx.stroke();
      }
      if (u.badge) {
        ctx.fillStyle = u.badge.color;
        ctx.fill(u.badge.path);
      } else if (this.scene && player && !u.unknown) {
        ctx.beginPath();
        ctx.arc(0, 0, 5, 0, Math.PI * 2);
        ctx.fillStyle = u.color;
        ctx.fill();
      }
      if (u.hp < 100) {
        ctx.beginPath();
        ctx.arc(0, 0, r + (active ? 5 : 3), -Math.PI / 2, -Math.PI / 2 + (Math.PI * 2 * u.hp) / 100);
        ctx.strokeStyle = u.hp <= 35 ? "#ff5959" : "#d8ab5c";
        ctx.lineWidth = 2;
        ctx.stroke();
      }
      if (boss) {
        ctx.fillStyle = "#300e13";
        ctx.beginPath();
        ctx.moveTo(-6, -4);
        ctx.lineTo(0, -1);
        ctx.lineTo(6, -4);
        ctx.lineTo(0, 6);
        ctx.closePath();
        ctx.fill();
      }
      const debuffed = this.effects.debuffed.has(u.index);
      if (debuffed) {
        const radius = r + 9;
        ctx.beginPath();
        ctx.arc(0, 0, radius, 0, Math.PI * 2);
        ctx.strokeStyle = "#14200a";
        ctx.lineWidth = 5;
        ctx.stroke();
        ctx.strokeStyle = "#d6f778";
        ctx.lineWidth = 2.5;
        ctx.stroke();
        ctx.beginPath();
        ctx.moveTo(0, -radius - 6);
        ctx.lineTo(6, -radius);
        ctx.lineTo(0, -radius + 6);
        ctx.lineTo(-6, -radius);
        ctx.closePath();
        ctx.fillStyle = "#d6f778";
        ctx.fill();
      }
      if (active || (boss && (focus == null || this.cssWidth > 500))) {
        ctx.font = "bold 14px serif";
        ctx.textAlign = "center";
        ctx.lineWidth = 4;
        ctx.lineJoin = "round";
        ctx.strokeStyle = "#060a12";
        ctx.fillStyle = "#fff";
        const label = u.unit.name === u.unit.guid ? `Unit ${u.index + 1}` : u.unit.name;
        const half = ctx.measureText(label).width / 2 + 4;
        const offset = debuffed ? r + 14 : r;
        // Keep names on the same side as other players pass. The highlighted actor draws last.
        if (grounded && player) ctx.scale(1.25, 1.25);
        // Prefer above the badge, then either side and below. A second commander can be only a pixel away.
        const placed = this.labelBounds;
        candidates: for (let i = 0; i < 8; i++) {
          const side = i === 1 ? -1 : i === 2 ? 1 : 0;
          const x = Math.max(half, Math.min(u.x + side * (offset + half + 5), this.cssWidth - half));
          const y = u.y + (side ? 0 : (i % 2 ? 1 : -1) * (offset + 13 + Math.max(0, Math.floor(i / 2) - 1) * 18));
          if (y < 10 || y > this.cssHeight - 10) continue;
          for (let j = 0; j < placed.length; j += 3) {
            if (Math.abs(placed[j]! - x) < half + placed[j + 2]! && Math.abs(placed[j + 1]! - y) < 17)
              continue candidates;
          }
          if (!grounded) {
            for (const other of this.visible) {
              if (other !== u && Math.abs(other.x - x) < half + 13 && Math.abs(other.y - y) < 21) continue candidates;
            }
          }
          placed.push(x, y, half);
          ctx.strokeText(label, x - u.x, y - u.y + 5);
          ctx.fillText(label, x - u.x, y - u.y + 5);
          break;
        }
      }
      ctx.restore();
    }
  }
}
