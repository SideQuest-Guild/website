import type { Bounds } from "./pull-review-arena";
import type { ScreenPoint } from "./pull-review-helpers";

// Survey the two overhead views in the same grid. The close-up is the southern fork,
// not the entire road. A room unit is 30 plan pixels, not a measured yard.
export const CAMP_WIDTH = 48,
  CAMP_DEPTH = 36;
export const tents = [
  // x, z, door bearing from south, footprint radius
  [0.3, -2, 0, 1.17],
  [-10.1, 8.5, 2.3, 1.2],
  [6.4, 8.4, -2.5, 1.14],
  [8.7, 7.1, -2.36, 1.18],
  [12.7, -13.7, -0.55, 0.88],
  [-17, -14.3, 0.45, 0.83],
] as const;
export const groves = [
  [-19, 7],
  [-18, 11],
  [-15, 12],
  [-12, 13],
  [-9, 14],
  [11, 13],
  [14, 11],
  [17, 12],
  [19, 8],
  [18, 4],
  [20, 0],
  [19, -10],
  [17, -13],
  [15, -15],
  [-19, -12],
  [-14, -16],
  [-9, -16],
] as const;

// The first recorded commander samples are not necessarily spawns. Use the flanks
// only if the third point independently agrees and the entire pull fits the plan.
export function campFrame(bounds: Bounds, starts: ReadonlyMap<string, ScreenPoint>) {
  const giant = starts.get("Basaltus"),
    dragon = starts.get("Astraea"),
    hunter = starts.get("Vaelorian");
  if (giant && dragon && hunter && dragon.x > giant.x) {
    const scale = 25 / (dragon.x - giant.x);
    const x = giant.x + 13.75 / scale,
      y = giant.y + 12.5 / scale;
    if (
      Math.abs((dragon.y - y) * scale + 11.5) < 2 &&
      Math.hypot((hunter.x - x) * scale - 0.2, (hunter.y - y) * scale - 1.1) < 2 &&
      Math.max(x - bounds.minX, bounds.maxX - x) * scale <= 22 &&
      Math.max(y - bounds.minY, bounds.maxY - y) * scale <= 17
    ) {
      return { x, y, scale };
    }
  }
  const w = bounds.maxX - bounds.minX,
    h = bounds.maxY - bounds.minY;
  return {
    x: (bounds.minX + bounds.maxX) / 2,
    y: (bounds.minY + bounds.maxY) / 2,
    scale: Math.min(1, 40 / Math.max(1, w), 30 / Math.max(1, h)),
  };
}

export function campPlan(bounds: Bounds, starts: ReadonlyMap<string, ScreenPoint>) {
  const { x, y, scale } = campFrame(bounds, starts);
  const image = document.createElement("canvas");
  image.width = CAMP_WIDTH * 30;
  image.height = CAMP_DEPTH * 30;
  const c = image.getContext("2d")!;
  c.setTransform(30, 0, 0, 30, image.width / 2, image.height / 2);
  let seed = 2981;
  const rng = () => (seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0) / 4294967296;
  c.fillStyle = "#364326";
  c.fillRect(-24, -18, 48, 36);
  function patch(cx: number, cz: number, r: number, color: string) {
    const wash = c.createRadialGradient(cx, cz, 0, cx, cz, r);
    wash.addColorStop(0, color);
    wash.addColorStop(1, color.slice(0, 7) + "00");
    c.fillStyle = wash;
    c.fillRect(cx - r, cz - r, 2 * r, 2 * r);
  }
  for (const size of [5, 1.6, 0.48]) {
    for (let i = 0; i < 3100 / (size * size); i++)
      patch(rng() * 48 - 24, rng() * 36 - 18, size, ["#ad994225", "#172a1040", "#5993632a"][i % 3]!);
  }
  patch(0, -2, 11, "#56946099");
  c.lineWidth = 1.1;
  c.strokeStyle = "#37281994";
  c.stroke(new Path2D("M 0.3 -2 L 0 5.8"));
  for (const color of ["#b2bd6859", "#112a1b80", "#add68b48"]) {
    c.strokeStyle = color;
    c.lineWidth = 0.036;
    c.beginPath();
    for (let i = 0; i < 26000; i++) {
      const cx = rng() * 48 - 24,
        cz = rng() * 36 - 18;
      c.moveTo(cx, cz);
      c.lineTo(cx + (rng() - 0.5) * 0.32, cz - rng() * 0.24);
    }
    c.stroke();
  }

  // One continuous texture through both junctions, with gravel thinning at the shoulders.
  const cobbles = document.createElement("canvas");
  cobbles.width = cobbles.height = 256;
  const tile = cobbles.getContext("2d")!;
  tile.fillStyle = "#4b3926";
  tile.fillRect(0, 0, 256, 256);
  for (let row = -1; row <= 32; row++) {
    for (let col = -1; col <= 26; col++) {
      const cx = col * 10 + (row & 1) * 5,
        cy = row * 8;
      tile.beginPath();
      for (let j = 0; j < 6; j++) {
        const a = ((j + 0.5) * Math.PI) / 3;
        tile.lineTo(cx + 5.15 * Math.cos(a) + rng() - 0.5, cy + 5 * Math.sin(a) + rng() - 0.5);
      }
      tile.closePath();
      tile.fillStyle = `hsl(${32 + rng() * 11} 32% ${36 + rng() * 17}%)`;
      tile.fill();
      tile.strokeStyle = "#21190885";
      tile.lineWidth = 0.85;
      tile.stroke();
      tile.fillStyle = "#ffedb145";
      tile.fillRect(cx - 2.4, cy - 3, 4, 0.85);
    }
  }
  const paving = c.createPattern(cobbles, "repeat")!;
  paving.setTransform(new DOMMatrix().rotate(32).scale(1 / 30));
  const ring = new Path2D(
    "M 0 7.2 C -4.8 6.9 -9.4 2.7 -9.7 -3.7 C -10.1 -9.7 -6.1 -11.5 -0.6 -11.6 C 4.9 -11.7 9.2 -9.5 9.8 -5.1 C 10.3 0.5 5.4 6.9 0 7.2 Z",
  );
  const exits = new Path2D("M 0 7.1 C -0.5 10.5 -0.1 14 -0.1 18 M 9.7 -5.4 Q 14 -6.2 18 -5.1");
  c.lineCap = "round";
  for (const [width, opacity] of [
    [8, 0.14],
    [7, 0.22],
    [6, 0.28],
    [5, 0.4],
    [4, 0.56],
    [3, 0.82],
  ] as const) {
    c.globalAlpha = opacity;
    c.strokeStyle = width >= 6 ? "#3b2b17" : paving;
    c.lineWidth = width;
    c.stroke(ring);
    c.lineWidth = width * 0.56;
    c.stroke(exits);
  }
  c.globalAlpha = 1;
  patch(18, -5, 4.9, "#354322f0");
  for (const [cx, cz] of groves) patch(cx, cz, 4.4, "#0c190dda");
  for (const [cx, cz, angle, r] of tents) {
    patch(cx, cz, r * 1.65, "#170e0afc");
    c.fillStyle = "#271632";
    c.beginPath();
    c.arc(cx, cz, r, 0, Math.PI * 2);
    c.fill();
    patch(cx, cz, r, "#865e8ad9");
    c.strokeStyle = "#bfa47d";
    c.lineWidth = 0.06;
    c.beginPath();
    c.moveTo(cx, cz);
    c.lineTo(cx + Math.sin(angle) * r, cz + Math.cos(angle) * r);
    c.stroke();
  }
  for (const [cx, cz] of [
    [-4.4, -7.25],
    [5.3, -7.15],
    [-4.1, 1.85],
    [3.95, 2],
  ] as const) {
    patch(cx, cz, 0.68, "#101c12");
    c.fillStyle = "#36645b";
    c.strokeStyle = "#979372";
    c.lineWidth = 0.08;
    c.beginPath();
    c.arc(cx, cz, 0.33, 0, Math.PI * 2);
    c.fill();
    c.stroke();
  }
  c.fillStyle = "#a09986";
  c.fillRect(-1.3, -7.35, 3.3, 4.1);
  c.fillStyle = "#595449";
  c.fillRect(-1.1, -7.15, 2.9, 3.7);
  patch(0.35, -5.3, 1.6, "#e2d7ba");
  c.strokeStyle = "#8a8976";
  c.lineWidth = 0.68;
  c.stroke(new Path2D("M -21 -18 L -21 16.3 L -4.6 16.3 M 4.6 16.3 L 21.8 16.3 L 21.8 -18"));
  c.fillStyle = "#88846f";
  c.fillRect(-4.6, 16, 9.2, 1.2);
  c.fillStyle = "#605f50";
  for (const side of [-1, 1]) {
    c.beginPath();
    c.arc(side * 21.4 + 0.4, 16.3, 3, 0, Math.PI * 2);
    c.fill();
    c.stroke();
  }
  const pixels = c.getImageData(0, 0, image.width, image.height);
  for (let i = 0; i < pixels.data.length; i += 4) {
    const noise = (rng() - 0.5) * 40;
    for (let j = i; j < i + 3; j++) pixels.data[j] = pixels.data[j]! + noise;
  }
  c.putImageData(pixels, 0, 0);
  const halfWidth = CAMP_WIDTH / (2 * scale),
    halfDepth = CAMP_DEPTH / (2 * scale);
  return {
    image,
    x,
    y,
    scale,
    bounds: { minX: x - halfWidth, maxX: x + halfWidth, minY: y - halfDepth, maxY: y + halfDepth },
  };
}

export type CampPlan = ReturnType<typeof campPlan>;
