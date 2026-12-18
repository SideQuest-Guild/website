// Hyjal Summit: three wings climbing the mountain (Verdant Labyrinth, Undergrove, southern plateaus) converging
// on the peak beside Nordrassil. Each encounter gets its own floor sigil and a backdrop biased to the far (north)
// side of the clearing, past the actor radius, so the fight itself stays open.
import {
  BoxGeometry,
  BufferGeometry,
  ConeGeometry,
  CylinderGeometry,
  DodecahedronGeometry,
  IcosahedronGeometry,
  OctahedronGeometry,
  SphereGeometry,
  TorusGeometry,
} from "three";
import { battalion } from "./pull-camp";
import type { Scenery } from "./pull-scenery";

const TAU = Math.PI * 2;
const HAIRLINE = 0.05;

type Placement = { x: number; z: number; angle: number };

/** Evenly spaced around a ring (or an arc of one), with mild jitter so props read as natural, not gridded. */
function ring(rng: () => number, count: number, radius: number, jitter: number, offset = 0, span = TAU): Placement[] {
  const out: Placement[] = [];
  for (let i = 0; i < count; i++) {
    const angle = offset + (span * (i + 0.5)) / count + (rng() - 0.5) * (span / count) * 0.6;
    const r = radius + (rng() - 0.5) * jitter;
    out.push({ x: r * Math.sin(angle), z: r * Math.cos(angle), angle });
  }
  return out;
}

/** Freely scattered within an annulus - floor clutter that doesn't need even rim spacing. */
function area(rng: () => number, count: number, rMin: number, rMax: number): Placement[] {
  const out: Placement[] = [];
  for (let i = 0; i < count; i++) {
    const angle = rng() * TAU;
    const r = rMin + rng() * (rMax - rMin);
    out.push({ x: r * Math.sin(angle), z: r * Math.cos(angle), angle });
  }
  return out;
}

/** Biased to the far side of the clearing (angle === PI faces away from the camera at +Z). */
function northArc(
  rng: () => number,
  count: number,
  radius: number,
  jitter: number,
  spread = Math.PI * 0.85,
): Placement[] {
  return ring(rng, count, radius, jitter, Math.PI - spread / 2, spread);
}

function xform(geo: BufferGeometry, x: number, y: number, z: number, rotY = 0): BufferGeometry {
  if (rotY) geo.rotateY(rotY);
  geo.translate(x, y, z);
  return geo;
}

function grove(kit: Scenery, placements: Placement[], bark: number, leaf: number, glow?: number) {
  for (const p of placements) {
    const h = 3.6 + kit.rng() * 3;
    kit.add(xform(new CylinderGeometry(0.21, 0.52, h, 7), p.x, h / 2, p.z), bark);
    for (let i = 0; i < 8; i++) {
      const a = p.angle + i * 2.4;
      const y = h * (0.63 + i * 0.055);
      const branch = new CylinderGeometry(0.09, 0.22, 2.2, 5)
        .rotateX(0.94)
        .translate(0, y - 0.35, 0.85)
        .rotateY(a);
      kit.add(branch.translate(p.x, 0, p.z), bark);
      const canopy = new IcosahedronGeometry(0.95 + kit.rng() * 0.64)
        .scale(1.2, 0.8, 1.2)
        .translate(0, y + 0.56, 1.42)
        .rotateY(a);
      kit.add(canopy.translate(p.x, 0, p.z), leaf, glow);
    }
  }
}

function rockfield(kit: Scenery, placements: Placement[], color: number, sizeMin = 0.6, sizeMax = 1.7): void {
  for (const p of placements) {
    const s = sizeMin + kit.rng() * (sizeMax - sizeMin);
    const geo = kit.rng() > 0.5 ? new DodecahedronGeometry(s, 0) : new IcosahedronGeometry(s, 0);
    kit.add(xform(geo, p.x, s * 0.5, p.z, kit.rng() * TAU), color);
  }
}

function standingStones(
  kit: Scenery,
  placements: Placement[],
  color: number,
  hMin = 3,
  hMax = 5.5,
  glow?: number,
): void {
  for (const p of placements) {
    const h = hMin + kit.rng() * (hMax - hMin);
    kit.add(xform(new BoxGeometry(1.1, h, 0.55), p.x, h / 2, p.z, p.angle + (kit.rng() - 0.5) * 0.2), color);
    kit.add(xform(new BoxGeometry(1.25, 0.21, 0.72), p.x, h - 0.52, p.z, p.angle), color, glow);
    kit.add(xform(new BoxGeometry(1.55, 0.55, 0.94), p.x, 0.27, p.z, p.angle), color);
  }
}

/** A root/vine arch, feet planted at y=0, peak at height === radius. */
function arches(kit: Scenery, placements: Placement[], color: number, rMin = 3.5, rMax = 6.5): void {
  for (const p of placements) {
    const r = rMin + kit.rng() * (rMax - rMin);
    const tube = r * 0.15;
    kit.add(xform(new TorusGeometry(r, tube, 7, 18, Math.PI), p.x, tube, p.z, p.angle), color);
  }
}

function graveMarkers(kit: Scenery, placements: Placement[], stone: number, glow?: number): void {
  for (const p of placements) {
    const h = 1.3 + kit.rng() * 0.7;
    kit.add(xform(new BoxGeometry(1.25, h, 0.42), p.x, h / 2, p.z, p.angle), stone);
    kit.add(xform(new ConeGeometry(0.72, 0.55, 4), p.x, h + 0.28, p.z, p.angle + Math.PI / 4), stone, glow);
  }
}

function pedestals(kit: Scenery, placements: Placement[], stone: number, orb: number): void {
  for (const p of placements) {
    kit.add(xform(new CylinderGeometry(0.62, 0.8, 1.3, 8), p.x, 0.65, p.z), stone);
    kit.add(xform(new SphereGeometry(0.38, 10, 8), p.x, 1.55, p.z), orb, orb);
  }
}

// --- paint helpers ----------------------------------------------------------------------------------------------

function ringStroke(c: CanvasRenderingContext2D, r: number, color: string, width: number, alpha = 1): void {
  c.save();
  c.globalAlpha = alpha;
  c.strokeStyle = color;
  c.lineWidth = width * HAIRLINE;
  c.beginPath();
  c.arc(0, 0, r, 0, TAU);
  c.stroke();
  c.restore();
}

function mottle(
  c: CanvasRenderingContext2D,
  rng: () => number,
  count: number,
  rMin: number,
  rMax: number,
  color: string,
  size: [number, number],
  alpha = 0.5,
): void {
  for (let i = 0; i < count; i++) {
    const a = rng() * TAU;
    const r = rMin + rng() * (rMax - rMin);
    const s = size[0] + rng() * (size[1] - size[0]);
    c.save();
    c.globalAlpha = alpha * (0.5 + rng() * 0.5);
    c.fillStyle = color;
    c.beginPath();
    c.ellipse(Math.sin(a) * r, Math.cos(a) * r, s, s * (0.55 + rng() * 0.5), rng() * TAU, 0, TAU);
    c.fill();
    c.restore();
  }
}

function cracks(
  c: CanvasRenderingContext2D,
  rng: () => number,
  count: number,
  rMax: number,
  color: string,
  width = 2,
  alpha = 0.55,
): void {
  for (let i = 0; i < count; i++) {
    const a = (TAU * i) / count + (rng() - 0.5) * 0.4;
    const len = rMax * (0.45 + rng() * 0.55);
    c.save();
    c.globalAlpha = alpha * (0.6 + rng() * 0.4);
    c.strokeStyle = color;
    c.lineWidth = width * HAIRLINE * (0.6 + rng() * 0.7);
    c.beginPath();
    c.moveTo(0, 0);
    for (let s = 1; s <= 4; s++) {
      const t = s / 4;
      const wob = (rng() - 0.5) * 1.6;
      c.lineTo(Math.sin(a) * len * t + wob, Math.cos(a) * len * t + wob);
    }
    c.stroke();
    c.restore();
  }
}

function polygonWard(
  c: CanvasRenderingContext2D,
  r: number,
  sides: number,
  color: string,
  width: number,
  rotate = 0,
): void {
  c.save();
  c.strokeStyle = color;
  c.lineWidth = width * HAIRLINE;
  c.beginPath();
  for (let i = 0; i <= sides; i++) {
    const a = rotate + (TAU * i) / sides;
    const px0 = Math.sin(a) * r;
    const pz0 = Math.cos(a) * r;
    if (i === 0) c.moveTo(px0, pz0);
    else c.lineTo(px0, pz0);
  }
  c.stroke();
  c.restore();
}

function halfSplit(
  c: CanvasRenderingContext2D,
  r: number,
  angle: number,
  colorA: string,
  colorB: string,
  alpha = 0.3,
): void {
  c.save();
  c.globalAlpha = alpha;
  c.fillStyle = colorA;
  c.beginPath();
  c.arc(0, 0, r, angle, angle + Math.PI);
  c.lineTo(0, 0);
  c.fill();
  c.fillStyle = colorB;
  c.beginPath();
  c.arc(0, 0, r, angle + Math.PI, angle + TAU);
  c.lineTo(0, 0);
  c.fill();
  c.restore();
}

function starfield(c: CanvasRenderingContext2D, rng: () => number, count: number, rMax: number, color: string): void {
  for (let i = 0; i < count; i++) {
    const a = rng() * TAU;
    const r = rng() * rMax;
    const s = 0.8 + rng() * 1.6;
    c.save();
    c.globalAlpha = 0.5 + rng() * 0.5;
    c.fillStyle = color;
    c.beginPath();
    c.arc(Math.sin(a) * r, Math.cos(a) * r, s * HAIRLINE, 0, TAU);
    c.fill();
    c.restore();
  }
}

// --- encounters -------------------------------------------------------------------------------------------------

/** Bandalar: the Rootspire, a round stone landing right at the raid entrance, gate wards cracked by roots. */
function dressBandalar(kit: Scenery): void {
  const rng = kit.rng;
  kit.floor(0x2b2822, 0x55613f, 0x8a6a33, (c) => {
    polygonWard(c, 9, 6, "#9c7a3a", 3, Math.PI / 6);
    ringStroke(c, 11.5, "#6c7f49", 2, 0.65);
    cracks(c, rng, 10, 15, "#4f5c33", 2.4, 0.5);
    mottle(c, rng, 24, 4, 16, "#3e4a2a", [0.5, 1.4], 0.35);
  });
  grove(kit, northArc(rng, 9, 21, 2, Math.PI * 0.9), 0x3b2e20, 0x3f5c2a);
  arches(kit, ring(rng, 4, 20.5, 1.2), 0x5c4a2e, 3, 5.5);
  standingStones(kit, ring(rng, 2, 19.5, 0.3, Math.PI, 0.5), 0x4a463e, 4.5, 6);
  rockfield(kit, area(rng, 16, 19, 23), 0x443a2c);
}

/** Ancient of Decay: a rotted grove clearing in the Verdant Labyrinth; also the GLB-failure fallback. */
function dressAncientOfDecay(kit: Scenery): void {
  const rng = kit.rng;
  kit.floor(0x241f1a, 0x4a3d22, 0x6e5a2e, (c) => {
    ringStroke(c, 8, "#5a7a3a", 3, 0.55);
    mottle(c, rng, 30, 3, 15, "#6e5a2e", [0.6, 1.8], 0.4);
    mottle(c, rng, 18, 5, 13, "#3a6e40", [0.4, 1.1], 0.3);
    cracks(c, rng, 8, 14, "#4a3d22", 2, 0.45);
  });
  grove(kit, northArc(rng, 10, 21, 2.2), 0x3a2c1e, 0x58542a, 0x6e5a2e);
  grove(kit, area(rng, 6, 19, 24), 0x332a1f, 0x454a26);
  rockfield(kit, area(rng, 10, 19, 24), 0x3a3528, 0.5, 1.3);
}

/** Sylvestris Dusksong: a windswept hippogryph eyrie on a cliff ledge. */
function dressSylvestrisDusksong(kit: Scenery): void {
  const rng = kit.rng;
  kit.floor(0x24231f, 0x475c3e, 0x8fae6a, (c) => {
    for (let i = 0; i < 5; i++) {
      const r = 3 + i * 2.2;
      ringStroke(c, r, "#6a92b0", 1.4, 0.18 + i * 0.03);
    }
    mottle(c, rng, 16, 4, 14, "#8fae6a", [0.4, 1.1], 0.3);
    cracks(c, rng, 6, 12, "#3a4a33", 1.8, 0.3);
  });
  grove(kit, ring(rng, 8, 20, 2, 0, Math.PI * 1.1), 0x3a3022, 0x3f5c2a);
  standingStones(kit, northArc(rng, 4, 22, 1.5), 0x4a4c3e, 3.5, 6, 0x6a92b0);
  rockfield(kit, area(rng, 12, 19, 24), 0x3f3c30);
}

/** Old Gloomlurker: lakeshore shallows in thick Undergrove fog. */
function dressOldGloomlurker(kit: Scenery): void {
  const rng = kit.rng;
  kit.floor(0x1a2622, 0x2f4d44, 0x3f6b5c, (c) => {
    for (let i = 0; i < 6; i++) ringStroke(c, 3 + i * 2.6, "#3f6b5c", 1.6, 0.22);
    mottle(c, rng, 26, 2, 17, "#2f4d44", [0.6, 1.8], 0.4);
  });
  grove(kit, northArc(rng, 8, 21, 2), 0x2a2420, 0x2f4d44);
  arches(kit, ring(rng, 3, 20, 1), 0x27362e, 3, 5);
  rockfield(kit, area(rng, 14, 19, 24), 0x2a332c, 0.5, 1.4);
}

/** Gharalis the Abyssal: the Sunken Monolith - pearl pedestals ringing deep water. */
function dressGharalisAbyssal(kit: Scenery): void {
  const rng = kit.rng;
  kit.floor(0x101d28, 0x1f3a4e, 0x3fc2d9, (c) => {
    for (let i = 0; i < 5; i++) ringStroke(c, 3.5 + i * 2.4, "#3fc2d9", 1.3, 0.16 + i * 0.03);
    polygonWard(c, 10, 8, "#2a5d6e", 2.5, 0);
    mottle(c, rng, 18, 3, 16, "#1f3a4e", [0.6, 1.6], 0.4);
  });
  pedestals(kit, ring(rng, 6, 20.5, 1), 0x24333e, 0x7fe6f2);
  standingStones(kit, northArc(rng, 3, 22.5, 1), 0x1c2e38, 4, 6, 0x3fc2d9);
  rockfield(kit, area(rng, 10, 19, 24), 0x1c2a30);
}

/** Kathris the Haunted: the Burial Chamber, grave markers and restless soul-tether trails. */
function dressKathrisHaunted(kit: Scenery): void {
  const rng = kit.rng;
  kit.floor(0x1c1a22, 0x33283f, 0x7a5fae, (c) => {
    ringStroke(c, 9, "#7a5fae", 2.5, 0.4);
    cracks(c, rng, 12, 16, "#4a3f5e", 1.8, 0.4);
    mottle(c, rng, 16, 5, 15, "#5a4a7a", [0.4, 1.1], 0.3);
  });
  graveMarkers(kit, ring(rng, 10, 20.5, 1.3), 0x2e2a36, 0x9a7fd6);
  graveMarkers(kit, area(rng, 6, 19, 23), 0x27242e);
  rockfield(kit, area(rng, 8, 19, 24), 0x241f2a);
}

/** Anara Chillwind: Priestess of the Eclipse, lunar/umbral halves split across the dais. */
function dressAnaraChillwind(kit: Scenery): void {
  const rng = kit.rng;
  kit.floor(0x161327, 0x362a5e, 0xc9a6ff, (c) => {
    halfSplit(c, 15, 0, "#2a2050", "#c9a6ff", 0.22);
    ringStroke(c, 10, "#c9a6ff", 2, 0.4);
    starfield(c, rng, 40, 17, "#e4d6ff");
  });
  standingStones(kit, ring(rng, 6, 20.5, 1.2), 0x332a4a, 4, 6.5, 0x8a6fd6);
  grove(kit, northArc(rng, 6, 22, 1.6), 0x2a2238, 0x3a2f55);
  rockfield(kit, area(rng, 10, 19, 24), 0x2a2538);
}

/** Elder Minderel: a druid grove with Ala'ro's den worked into the thorn-ringed clearing. */
function dressElderMinderel(kit: Scenery): void {
  const rng = kit.rng;
  kit.floor(0x202a18, 0x3f5c2a, 0x8a6a33, (c) => {
    ringStroke(c, 8.5, "#8a6a33", 2.5, 0.4);
    mottle(c, rng, 22, 3, 16, "#3f5c2a", [0.5, 1.4], 0.35);
    cracks(c, rng, 8, 13, "#2e3a1e", 1.8, 0.35);
  });
  grove(kit, northArc(rng, 10, 21, 2.2), 0x3a2e1e, 0x3f5c2a);
  arches(kit, ring(rng, 5, 20, 1.3), 0x4a5c2e, 3, 6);
  const denGeo = new DodecahedronGeometry(3.2, 0);
  xform(denGeo, 0, 1.6, -22, 0);
  kit.add(denGeo, 0x3a3326);
  rockfield(kit, area(rng, 10, 19, 24), 0x3a3528);
}

/** Tracker Stillwind: an open plateau, snare-trap marks leading toward a broken, fallen-away edge. */
function dressTrackerStillwind(kit: Scenery): void {
  const rng = kit.rng;
  kit.floor(0x2e281f, 0x4a3f2e, 0x395a66, (c) => {
    for (let i = 0; i < 8; i++) {
      const a = rng() * TAU;
      const r = 3 + rng() * 13;
      c.save();
      c.globalAlpha = 0.35;
      c.fillStyle = "#1c1814";
      c.beginPath();
      c.ellipse(Math.sin(a) * r, Math.cos(a) * r, 0.9, 0.5, a, 0, TAU);
      c.fill();
      c.restore();
    }
    cracks(c, rng, 6, 15, "#395a66", 1.6, 0.3);
  });
  rockfield(kit, northArc(rng, 12, 21.5, 1.8), 0x362f24, 0.6, 2.1);
  rockfield(kit, area(rng, 19, 24, 24.5), 0x2a2620, 1, 2.4);
  standingStones(kit, ring(rng, 3, 20, 1, Math.PI / 2, 0.8), 0x3a352a, 3.5, 5.5);
}

/** Council of Thorns: four druidic ritual circles set around the final chamber. */
function dressCouncilOfThorns(kit: Scenery): void {
  const rng = kit.rng;
  kit.floor(0x1a2316, 0x3a5228, 0x6a4fae, (c) => {
    for (let i = 0; i < 4; i++) {
      const a = (TAU * i) / 4 + Math.PI / 4;
      c.save();
      c.strokeStyle = "#6a4fae";
      c.lineWidth = 2 * HAIRLINE;
      c.globalAlpha = 0.5;
      c.beginPath();
      c.moveTo(0, 0);
      c.lineTo(Math.sin(a) * 15, Math.cos(a) * 15);
      c.stroke();
      c.translate(Math.sin(a) * 11, Math.cos(a) * 11);
      polygonWard(c, 2.4, 5, "#9674e1", 2, a);
      c.restore();
    }
    ringStroke(c, 6, "#3a5228", 2, 0.4);
    mottle(c, rng, 18, 3, 16, "#3a5228", [0.4, 1.2], 0.3);
  });
  for (let i = 0; i < 4; i++) {
    const a = (TAU * i) / 4 + Math.PI / 4;
    standingStones(kit, ring(rng, 3, 21, 1, a - 0.3, 0.6), 0x3a3a2e, 3.5, 5.5, 0x6a4fae);
  }
  grove(kit, northArc(rng, 6, 23, 1.4), 0x2a2318, 0x2e4a24);
}

/** Nythus the Dreambound: a sanctum drifting with emerald dream motes. */
function dressNythusDreambound(kit: Scenery): void {
  const rng = kit.rng;
  kit.floor(0x14202a, 0x2a4a52, 0x7fd9c9, (c) => {
    for (let i = 0; i < 6; i++) {
      const a = rng() * TAU;
      const r = 4 + rng() * 12;
      c.save();
      c.globalAlpha = 0.3;
      c.strokeStyle = "#7fd9c9";
      c.lineWidth = 1.5 * HAIRLINE;
      c.beginPath();
      c.arc(Math.sin(a) * r, Math.cos(a) * r, 2 + rng() * 3, 0, Math.PI * 1.4);
      c.stroke();
      c.restore();
    }
    ringStroke(c, 10, "#7fd9c9", 2, 0.3);
  });
  for (const p of northArc(rng, 7, 21.5, 1.6)) {
    const h = 2.5 + rng() * 3.5;
    kit.add(xform(new CylinderGeometry(0.1, 0.18, h, 5), p.x, h / 2, p.z), 0x2a3a3e);
    kit.add(xform(new OctahedronGeometry(0.5 + rng() * 0.3, 0), p.x, h + 0.6, p.z), 0x7fd9c9, 0x7fd9c9);
  }
  rockfield(kit, area(rng, 10, 19, 24), 0x203038);
}

/** The Wild King: the summit itself, roots of Nordrassil breaking the ember-cracked peak. */
function dressWildKing(kit: Scenery): void {
  const rng = kit.rng;
  kit.floor(0x221c17, 0x4a3a28, 0xd98f3f, (c) => {
    polygonWard(c, 11, 3, "#d98f3f", 2.5, 0);
    polygonWard(c, 11, 4, "#d98f3f", 2, Math.PI / 4);
    polygonWard(c, 9, 7, "#7a4f9e", 2, Math.PI / 7);
    cracks(c, rng, 14, 16, "#8a5a28", 2.4, 0.5);
    mottle(c, rng, 20, 4, 16, "#d98f3f", [0.3, 0.9], 0.3);
  });
  arches(kit, northArc(rng, 5, 22, 1.5, Math.PI * 0.7), 0x4a3a24, 5, 8);
  for (const p of northArc(rng, 9, 23.5, 1, Math.PI * 0.6)) {
    const h = 4 + rng() * 5;
    kit.add(xform(new ConeGeometry(0.4, h, 5), p.x, h / 2, p.z), 0x3a2e1e, 0xd98f3f);
  }
  standingStones(kit, ring(rng, 4, 20, 1), 0x3a342a, 4, 6.5, 0xd98f3f);
  rockfield(kit, area(rng, 19, 24, 24.5), 0x362c20);
}

const DRESSERS: Record<string, (kit: Scenery) => void> = {
  Bandalar: dressBandalar,
  "Ancient of Decay": dressAncientOfDecay,
  "Time-Lost Battalion": battalion,
  "Sylvestris Dusksong": dressSylvestrisDusksong,
  "Old Gloomlurker": dressOldGloomlurker,
  "Gharalis the Abyssal": dressGharalisAbyssal,
  "Kathris the Haunted": dressKathrisHaunted,
  "Anara Chillwind": dressAnaraChillwind,
  "Elder Minderel": dressElderMinderel,
  "Tracker Stillwind": dressTrackerStillwind,
  "Council of Thorns": dressCouncilOfThorns,
  "Nythus the Dreambound": dressNythusDreambound,
  "The Wild King": dressWildKing,
};

/** Dresses the clearing for one Hyjal Summit encounter. Unrecognized names (and Ancient of Decay's GLB-failure
 * fallback) fall back to the rotted Verdant Labyrinth grove. */
export function summit(kit: Scenery, boss: string): void {
  (DRESSERS[boss] ?? dressAncientOfDecay)(kit);
}
