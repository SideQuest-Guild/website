import type { ScreenPoint } from "./pull-review-helpers";

export type Marker = ScreenPoint & { index: number };
type Placement = { frame: number; homeX: number; homeY: number; dx: number; dy: number };

const GAP = 24;
const EDGE = 13;
// Only new arrivals need a slot. Never re-run this search for a moving stack.
const slots: ScreenPoint[] = [{ x: 0, y: 0 }];
for (let ring = 1; ring <= 7; ring++) {
  for (let i = 0; i < 6 * ring; i++) {
    const angle = (i * Math.PI) / (3 * ring);
    slots.push({ x: Math.cos(angle) * ring * 26, y: Math.sin(angle) * ring * 26 });
  }
}

function clear(markers: Marker[], self: Marker, x: number, y: number) {
  for (const other of markers) {
    if (other !== self && (x - other.x) ** 2 + (y - other.y) ** 2 < GAP * GAP) return false;
  }
  return true;
}

/** Input: projected heads. Output: clickable centers. The ground positions never enter the solver. */
export class BadgeLayout {
  private readonly placements: Placement[] = [];
  private readonly placed: Marker[] = [];
  private frame = 0;
  private time = 0;

  reset() {
    // An unseen frame invalidates every offset, just like an actor leaving the field.
    this.frame++;
  }

  place(markers: Marker[], width: number, height: number, time: number) {
    const elapsed = Math.abs(time - this.time);
    this.time = time;
    const frame = ++this.frame;
    const placed = this.placed;
    let changed = markers.length !== placed.length;
    placed.length = 0;
    const right = width - EDGE;
    const bottom = height - EDGE;
    for (const m of markers) {
      const p = (this.placements[m.index] ??= { frame: -1, homeX: 0, homeY: 0, dx: 0, dy: 0 });
      const x = Math.max(EDGE, Math.min(right, m.x));
      const y = Math.max(EDGE, Math.min(bottom, m.y));
      if (x !== p.homeX || y !== p.homeY || p.frame !== frame - 1) changed = true;
      p.homeX = x;
      p.homeY = y;
      if (p.frame !== frame - 1) continue;
      m.x = Math.max(EDGE, Math.min(right, p.homeX + p.dx));
      m.y = Math.max(EDGE, Math.min(bottom, p.homeY + p.dy));
      placed.push(m);
    }

    if (!changed && !elapsed) {
      for (const m of placed) this.placements[m.index]!.frame = frame;
      return;
    }

    // Ease back only through free space. A pause, hover or selection cannot advance this motion.
    const step = Math.min(8, elapsed * 0.16);
    for (const m of placed) {
      const p = this.placements[m.index]!;
      const dx = p.homeX - m.x;
      const dy = p.homeY - m.y;
      if (!step || (!dx && !dy)) continue;
      const fraction = Math.min(1, step / Math.hypot(dx, dy));
      const x = m.x + dx * fraction;
      const y = m.y + dy * fraction;
      if (clear(placed, m, x, y)) {
        m.x = x;
        m.y = y;
      } else if (clear(placed, m, p.homeX, p.homeY)) {
        // When two players pass straight through each other, slide around rather than swapping sides.
        const sideX = Math.max(EDGE, Math.min(right, m.x - dy * fraction));
        const sideY = Math.max(EDGE, Math.min(bottom, m.y + dx * fraction));
        if (clear(placed, m, sideX, sideY)) {
          m.x = sideX;
          m.y = sideY;
        }
      }
    }
    // Reserve survivors' positions first, even when a returning player precedes them in the roster.
    if (placed.length !== markers.length) {
      for (const m of markers) {
        const p = this.placements[m.index]!;
        if (p.frame === frame - 1) continue;
        for (const slot of slots) {
          const x = p.homeX + slot.x;
          const y = p.homeY + slot.y;
          if (x < EDGE || x > right || y < EDGE || y > bottom || !clear(placed, m, x, y)) continue;
          m.x = x;
          m.y = y;
          break;
        }
        placed.push(m);
      }
    }

    // Share just the penetration between neighbors instead of jumping a whole ring on contact.
    for (let pass = 0; pass < 5; pass++) {
      let moved = false;
      for (let i = 0; i < placed.length; i++) {
        const a = placed[i]!;
        for (let j = 0; j < i; j++) {
          const b = placed[j]!;
          const dx = a.x - b.x;
          const dy = a.y - b.y;
          const d2 = dx * dx + dy * dy;
          if (d2 >= (GAP - 0.01) ** 2) continue;
          const d = Math.sqrt(d2);
          const push = (GAP - d) / 2;
          const x = d ? (dx / d) * push : push;
          const y = d ? (dy / d) * push : 0;
          a.x = Math.max(EDGE, Math.min(right, a.x + x));
          a.y = Math.max(EDGE, Math.min(bottom, a.y + y));
          b.x = Math.max(EDGE, Math.min(right, b.x - x));
          b.y = Math.max(EDGE, Math.min(bottom, b.y - y));
          moved = true;
        }
      }
      if (!moved) break;
    }
    for (const m of placed) {
      const p = this.placements[m.index]!;
      p.frame = frame;
      p.dx = m.x - p.homeX;
      p.dy = m.y - p.homeY;
    }
  }
}
