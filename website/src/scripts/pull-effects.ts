import type { Moment } from "./pull-events";
import type { ScreenPoint } from "./pull-review-helpers";

// The combat log gives a drop site, not a radius or a despawn. These are review markers.
export const POOL_MARKER_MS = 8000;
export const POOL_RADIUS = 4;
export type Effect = { unit: number; label: string; end: number; pool?: ScreenPoint };

/** Walk only the boundaries crossed by the playhead, in either direction. An effect is active on [t, end). */
export class ReplayEffects {
  private readonly changes: { t: number; effect: Effect; starts: boolean }[] = [];
  private readonly active = new Set<Effect>();
  private cursor = 0;
  readonly debuffed = new Set<number>();
  readonly pools: ScreenPoint[] = [];

  constructor(events: Moment[]) {
    for (const { t, effect } of events) {
      if (!effect || effect.end <= t) continue;
      this.changes.push({ t, effect, starts: true }, { t: effect.end, effect, starts: false });
    }
    this.changes.sort((a, b) => a.t - b.t);
  }

  seek(time: number): ReadonlySet<Effect> | null {
    const previous = this.cursor;
    while (this.cursor < this.changes.length && this.changes[this.cursor]!.t <= time) {
      const { effect, starts } = this.changes[this.cursor++]!;
      if (starts) this.active.add(effect);
      else this.active.delete(effect);
    }
    while (this.cursor && this.changes[this.cursor - 1]!.t > time) {
      const { effect, starts } = this.changes[--this.cursor]!;
      if (starts) this.active.delete(effect);
      else this.active.add(effect);
    }
    if (this.cursor === previous) return null;
    this.debuffed.clear();
    this.pools.length = 0;
    for (const effect of this.active) {
      if (effect.pool) this.pools.push(effect.pool);
      else this.debuffed.add(effect.unit);
    }
    return this.active;
  }
}

/** One translucent spore stain, shared by the floor canvas and the WebGL decals. */
export function poolArt(): HTMLCanvasElement {
  const tile = document.createElement("canvas");
  tile.width = tile.height = 256;
  const ctx = tile.getContext("2d")!;
  ctx.translate(128, 128);
  const stain = ctx.createRadialGradient(0, 0, 4, 0, 0, 118);
  stain.addColorStop(0, "#20390aeb");
  stain.addColorStop(0.52, "#588509d9");
  stain.addColorStop(0.85, "#b4ef34d9");
  stain.addColorStop(1, "#86c91c80");
  ctx.beginPath();
  for (let i = 0; i < 128; i++) {
    const a = (i * Math.PI) / 64;
    const r = 108 + 6 * Math.sin(5 * a) + 4 * Math.cos(9 * a) + 3 * Math.sin(17 * a);
    ctx.lineTo(Math.cos(a) * r, Math.sin(a) * r);
  }
  ctx.closePath();
  ctx.fillStyle = stain;
  ctx.fill();
  ctx.strokeStyle = "#243908";
  ctx.lineWidth = 12;
  ctx.stroke();
  ctx.strokeStyle = "#deff78";
  ctx.lineWidth = 5;
  ctx.stroke();
  ctx.fillStyle = "#405f0a";
  ctx.lineWidth = 3;
  for (let i = 0; i < 14; i++) {
    const r = 42 + ((i * 17) % 48);
    ctx.beginPath();
    ctx.arc(Math.cos(i * 2.4) * r, Math.sin(i * 2.4) * r, 3 + (i % 4) * 2, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
  }
  return tile;
}
