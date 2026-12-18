// Builds a 3D miniature for one actor in the replay: a player (by class and role), a boss, an NPC add, or a pet.
// Every figure is a handful of merged primitives so the scene stays cheap to draw; nothing here runs per frame, so
// the replay can build figures once up front and just reposition/rotate the returned groups during playback.
import {
  BufferGeometry,
  CircleGeometry,
  Color,
  ConeGeometry,
  CylinderGeometry,
  DoubleSide,
  Group,
  IcosahedronGeometry,
  Mesh,
  MeshStandardMaterial,
  OctahedronGeometry,
  SphereGeometry,
  type Material,
} from "three";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";

export type FigureKind = "player" | "boss" | "npc" | "pet";
export type FigureRole = "tank" | "healer" | null;

export const FIGURE_HEIGHT: Record<FigureKind, number> = { player: 3, boss: 5, npc: 2, pet: 1.35 };

/** One primitive, already positioned/rotated/scaled in figure space, waiting to be merged by material. */
type Part = { geometry: BufferGeometry; material: Material };

/** Builds parts against a 1-unit-tall figure; `makeFigure` scales the finished mesh to the real height. */
type Builder = (color: Color, klass: string | null, role: FigureRole) => Part[];

function tone(color: Color, lightness: number, saturation = 1): Color {
  const hsl = { h: 0, s: 0, l: 0 };
  color.getHSL(hsl);
  return new Color().setHSL(hsl.h, Math.min(1, hsl.s * saturation), Math.min(1, Math.max(0, lightness)));
}

function material(color: Color, opts: { rough?: number; metal?: number; emissive?: Color; intensity?: number } = {}) {
  return new MeshStandardMaterial({
    color,
    roughness: opts.rough ?? 0.6,
    metalness: opts.metal ?? 0.1,
    emissive: opts.emissive ?? new Color(0, 0, 0),
    emissiveIntensity: opts.intensity ?? 1,
  });
}

/** A block, centered at `[x, y, z]` in figure space (y is the block's own center, not its base). */
function block(mat: Material, w: number, h: number, d: number, x: number, y: number, z: number): Part {
  const geometry = new CylinderGeometry(1, 1, 1, 4, 1).rotateY(Math.PI / 4);
  geometry.scale((w * Math.SQRT2) / 2, h, (d * Math.SQRT2) / 2);
  geometry.translate(x, y, z);
  return { geometry, material: mat };
}

function cylinder(
  mat: Material,
  radiusTop: number,
  radiusBottom: number,
  h: number,
  x: number,
  y: number,
  z: number,
  segments = 8,
): Part {
  const geometry = new CylinderGeometry(radiusTop, radiusBottom, h, segments);
  geometry.translate(x, y, z);
  return { geometry, material: mat };
}

function cone(mat: Material, radius: number, h: number, x: number, y: number, z: number, segments = 8): Part {
  const geometry = new ConeGeometry(radius, h, segments);
  geometry.translate(x, y, z);
  return { geometry, material: mat };
}

function sphere(mat: Material, radius: number, x: number, y: number, z: number, detail = 1): Part {
  const geometry = detail > 1 ? new IcosahedronGeometry(radius, detail) : new SphereGeometry(radius, 10, 7);
  geometry.translate(x, y, z);
  return { geometry, material: mat };
}

function disc(mat: Material, radius: number, x: number, y: number, z: number, segments = 16): Part {
  const geometry = new CircleGeometry(radius, segments).rotateX(-Math.PI / 2);
  geometry.translate(x, y, z);
  return { geometry, material: mat };
}

/** A tapered slab (sword blade, axe haft, staff shaft): width at the base, width at the tip. */
function taper(
  mat: Material,
  w0: number,
  w1: number,
  d: number,
  h: number,
  x: number,
  y: number,
  z: number,
  tiltZ = 0,
): Part {
  const geometry = new CylinderGeometry(w1 / 2, w0 / 2, h, 4, 1).rotateY(Math.PI / 4);
  geometry.scale(Math.SQRT2, 1, (d * Math.SQRT2) / Math.max(w0, w1));
  if (tiltZ) geometry.rotateZ(tiltZ);
  geometry.translate(x, y, z);
  return { geometry, material: mat };
}

const contactShadow = material(new Color(0x000000), { rough: 1, metal: 0 });
contactShadow.transparent = true;
contactShadow.opacity = 0.38;
contactShadow.side = DoubleSide;
contactShadow.depthWrite = false;

/** Collapses parts into one mesh per figure: geometries sharing a material merge into one group/draw call. */
function buildMesh(parts: Part[]): Mesh {
  const byMaterial = new Map<Material, BufferGeometry[]>();
  for (const part of parts) {
    // Polyhedra use triangle soup, cylinders use indices. The merger needs one layout throughout.
    const geometry = part.geometry.index ? part.geometry.toNonIndexed() : part.geometry;
    const bucket = byMaterial.get(part.material);
    if (bucket) bucket.push(geometry);
    else byMaterial.set(part.material, [geometry]);
  }
  const materials = [...byMaterial.keys()];
  const geometry = mergeGeometries([...byMaterial.values()].flat())!;
  let offset = 0;
  for (const [index, mat] of materials.entries()) {
    const count = byMaterial.get(mat)!.reduce((n, g) => n + g.getAttribute("position").count, 0);
    geometry.addGroup(offset, count, index);
    offset += count;
  }
  return new Mesh(geometry, materials);
}

/** Four short legs and a low-slung body, used for the pet and any beastly npc add. */
function quadruped(color: Color): Part[] {
  const hide = material(color, { rough: 0.75 });
  const belly = material(tone(color, 0.22, 0.6), { rough: 0.8 });
  const dark = material(new Color(0x1c1710), { rough: 0.9 });
  const parts: Part[] = [];
  const legY = 0.19;
  const legPlacements = [
    [0.18, 0.4],
    [-0.2, 0.42],
  ] as const;
  for (const side of [-1, 1])
    for (const [z, h] of legPlacements) parts.push(cylinder(dark, 0.045, 0.06, h, side * 0.16, h / 2, z, 6));
  parts.push(block(hide, 0.34, 0.3, 0.62, 0, legY + 0.33, 0));
  parts.push(block(belly, 0.3, 0.14, 0.58, 0, legY + 0.19, 0));
  parts.push(cone(hide, 0.16, 0.34, 0, legY + 0.42, -0.4, 10));
  parts.push(sphere(hide, 0.15, 0, legY + 0.44, -0.62));
  for (const side of [-1, 1]) parts.push(cone(dark, 0.045, 0.14, side * 0.07, legY + 0.58, -0.68, 4));
  parts.push(cylinder(dark, 0.03, 0.05, 0.32, 0, legY + 0.28, 0.46, 5));
  return parts;
}

/** A hooded, cloaked sentinel used for trash adds: no class readable at 25px, so the silhouette carries it. */
function cultist(color: Color): Part[] {
  const cloth = material(color, { rough: 0.85 });
  const trim = material(tone(color, 0.78, 0.5), { rough: 0.5, metal: 0.2 });
  const dark = material(new Color(0x15110d), { rough: 0.9 });
  const parts: Part[] = [];
  parts.push(cone(cloth, 0.36, 0.78, 0, 0.39, 0, 10));
  parts.push(cylinder(dark, 0.015, 0.015, 0.8, 0, 0.4, 0.361, 10));
  parts.push(cone(dark, 0.17, 0.32, 0, 0.88, -0.03, 8));
  parts.push(sphere(dark, 0.1, 0, 0.84, 0.08));
  for (const side of [-1, 1]) {
    parts.push(cone(trim, 0.03, 0.14, side * 0.07, 1.0, 0.03, 4));
    parts.push(taper(dark, 0.05, 0.02, 0.05, 0.42, side * 0.26, 0.5, 0.04));
  }
  parts.push(taper(dark, 0.03, 0.015, 0.03, 0.56, 0.3, 0.3, -0.1));
  parts.push(cone(trim, 0.07, 0.16, 0.3, 0.6, -0.1, 4));
  return parts;
}

/** Legs, torso, head and arm stubs shared by every humanoid player/boss build, in 1-unit-tall figure space. */
function torsoBase(primary: Material, accent: Material, skin: Material) {
  const parts: Part[] = [];
  const hipY = 0.44;
  for (const side of [-1, 1]) {
    parts.push(cylinder(accent, 0.075, 0.09, hipY, side * 0.1, hipY / 2, 0, 8));
    parts.push(sphere(accent, 0.085, side * 0.1, 0.07, 0, 2));
  }
  parts.push(block(primary, 0.3, 0.38, 0.19, 0, hipY + 0.19, 0));
  parts.push(block(accent, 0.33, 0.07, 0.21, 0, hipY + 0.35, 0));
  parts.push(sphere(skin, 0.075, 0, hipY + 0.5, 0.01, 2));
  return { parts, shoulderY: hipY + 0.42, headY: hipY + 0.58 };
}

/** Builds one arm, hanging at rest unless `raise` lifts the hand up to shoulder height (a raised staff). */
function arm(mat: Material, skin: Material, side: number, shoulderY: number, raise: number) {
  const parts: Part[] = [];
  const shoulderX = side * 0.19;
  const elbowY = shoulderY - 0.16 * (1 - raise * 0.6);
  const handY = shoulderY - 0.33 + raise * 0.5;
  parts.push(sphere(mat, 0.065, shoulderX, shoulderY, 0, 2));
  parts.push(cylinder(mat, 0.045, 0.05, 0.17, shoulderX, (shoulderY + elbowY) / 2, 0, 6));
  parts.push(cylinder(mat, 0.038, 0.045, 0.17, shoulderX, (elbowY + handY) / 2, raise * 0.08, 6));
  parts.push(sphere(skin, 0.045, shoulderX, handY, raise * 0.12, 1));
  return { parts, hand: { x: shoulderX, y: handY, z: raise * 0.12 } };
}

function player(color: Color, cls: string | null, role: FigureRole): Part[] {
  const caster = cls === "priest" || cls === "mage" || cls === "warlock";
  const primary = material(color, { rough: caster ? 0.8 : 0.45, metal: caster ? 0 : 0.5 });
  const accent = material(tone(color, 0.24, 0.7), { rough: 0.7, metal: caster ? 0 : 0.35 });
  const steel = material(new Color(0xaab1bd), { rough: 0.35, metal: 0.85 });
  const dark = material(new Color(0x1b1712), { rough: 0.8 });
  const skin = material(new Color(0xd9a876), { rough: 0.9 });
  const glow = material(tone(color, 0.82, 0.9), {
    rough: 0.3,
    emissive: tone(color, 0.6, 1),
    intensity: 1.6,
  });

  const { parts, shoulderY, headY } = torsoBase(primary, accent, skin);
  const raiseStaff = role === "healer" || caster;

  // Head: a hood for cloth casters, an open helm otherwise, both read as a class-colored silhouette, not a face.
  if (caster) {
    parts.push(cone(accent, 0.1, 0.22, 0, headY + 0.07, -0.01, 8));
    parts.push(sphere(skin, 0.075, 0, headY, 0.04, 1));
  } else {
    parts.push(sphere(steel, 0.08, 0, headY, 0, 2));
    parts.push(block(primary, 0.17, 0.05, 0.17, 0, headY + 0.06, 0));
  }

  // Shoulders: broad pauldrons for armored classes, a modest cloth yoke for casters.
  for (const side of [-1, 1]) {
    if (caster) parts.push(sphere(accent, 0.07, side * 0.19, shoulderY, 0, 1));
    else {
      parts.push(sphere(primary, side === -1 ? 0.1 : 0.085, side * 0.2, shoulderY + 0.02, 0, 1));
      parts.push(cone(steel, 0.02, 0.09, side * 0.2, shoulderY + 0.1, 0.02, 5));
    }
  }

  const left = arm(caster ? accent : primary, skin, -1, shoulderY, raiseStaff ? 0 : role === "tank" ? 0.1 : 0);
  const right = arm(caster ? accent : primary, skin, 1, shoulderY, raiseStaff ? 1 : 0);
  parts.push(...left.parts, ...right.parts);

  // Role/class readout held in the raised (or weapon) hand: shield, two-hander, staff-and-orb, bow or daggers.
  if (role === "tank" && !caster) {
    const hand = left.hand;
    parts.push(block(steel, 0.02, 0.32, 0.26, hand.x - 0.07, hand.y + 0.02, hand.z));
    parts.push(block(primary, 0.025, 0.2, 0.17, hand.x - 0.08, hand.y + 0.02, hand.z));
    parts.push(taper(steel, 0.05, 0.02, 0.05, 0.4, right.hand.x, right.hand.y + 0.18, right.hand.z + 0.02));
  } else if (raiseStaff) {
    const hand = right.hand;
    parts.push(cylinder(dark, 0.018, 0.022, 1.15, hand.x, hand.y - 0.31, hand.z, 6));
    parts.push(sphere(glow, 0.065, hand.x, hand.y + 0.3, hand.z, 2));
  } else if (cls === "hunter") {
    // A bow slung across the back, slanted, plus a short quiver.
    parts.push(taper(steel, 0.03, 0.03, 0.4, 0.5, -0.12, shoulderY + 0.12, -0.08, 0.3));
    parts.push(cylinder(dark, 0.012, 0.012, 0.56, -0.12, shoulderY + 0.12, -0.08, 4));
  } else if (cls === "rogue") {
    for (const hand of [left.hand, right.hand])
      parts.push(taper(steel, 0.015, 0.05, 0.015, 0.26, hand.x, hand.y + 0.12, hand.z + 0.03));
  } else {
    const hand = right.hand;
    parts.push(taper(dark, 0.035, 0.035, 0.08, 0.5, hand.x, hand.y + 0.24, hand.z));
    parts.push(taper(steel, 0.09, 0.02, 0.03, 0.22, hand.x, hand.y + 0.5, hand.z));
  }

  if (caster) parts.push(cylinder(primary, 0.15, 0.235, 0.5, 0, 0.31, 0));

  if (cls === "druid") {
    for (const side of [-1, 1]) parts.push(cone(accent, 0.02, 0.14, side * 0.03, headY + 0.17, 0, 4));
  }

  return parts;
}

/** The raid boss: a much larger crowned, horned sentinel — original silhouette, no recognizable character. */
function boss(color: Color): Part[] {
  const primary = material(color, { rough: 0.4, metal: 0.55 });
  const accent = material(tone(color, 0.16, 0.8), { rough: 0.5, metal: 0.5 });
  const steel = material(new Color(0x8c93a0), { rough: 0.3, metal: 0.9 });
  const gold = material(new Color(0xc9a23c), { rough: 0.3, metal: 0.8 });
  const dark = material(new Color(0x100d0b), { rough: 0.85 });
  const glow = material(new Color(0xffe9b0), {
    rough: 0.2,
    emissive: new Color(0xffb13c),
    intensity: 2.4,
  });

  const parts: Part[] = [];
  const hipY = 0.4;
  // Taloned, digitigrade legs.
  for (const side of [-1, 1]) {
    parts.push(cylinder(accent, 0.1, 0.12, hipY * 0.95, side * 0.15, (hipY * 0.95) / 2 + 0.05, 0.02, 8));
    parts.push(cone(dark, 0.06, 0.12, side * 0.15, 0.03, 0.12, 6));
    for (const t of [-1, 0, 1]) parts.push(cone(dark, 0.025, 0.09, side * 0.15 + t * 0.04, 0.02, 0.2, 4));
  }
  // Broad armored torso.
  parts.push(block(primary, 0.46, 0.52, 0.28, 0, hipY + 0.28, 0));
  parts.push(block(accent, 0.5, 0.1, 0.3, 0, hipY + 0.52, 0));
  parts.push(block(gold, 0.08, 0.5, 0.04, 0, hipY + 0.28, 0.15));
  parts.push(cylinder(accent, 0.14, 0.17, 0.18, 0, hipY + 0.63, 0, 8));
  const headY = hipY + 0.78;

  // Crowned, horned head: an octahedral helm, a banded crown, and two sweeping horns.
  parts.push({ geometry: new OctahedronGeometry(0.16, 0).translate(0, headY, 0.02), material: primary });
  parts.push(sphere(glow, 0.028, -0.06, headY + 0.02, 0.14));
  parts.push(sphere(glow, 0.028, 0.06, headY + 0.02, 0.14));
  parts.push(cylinder(gold, 0.17, 0.17, 0.05, 0, headY + 0.13, 0, 10));
  for (const t of [-2, -1, 0, 1, 2])
    parts.push(cone(gold, 0.02, 0.06, t * 0.065, headY + 0.18, 0.02 - Math.abs(t) * 0.01, 4));
  for (const side of [-1, 1]) {
    parts.push(taper(accent, 0.05, 0.015, 0.05, 0.4, side * 0.1, headY + 0.3, -0.02));
    parts.push(cone(accent, 0.015, 0.1, side * (0.1 + 0.18), headY + 0.42, -0.1, 5));
  }

  // Pauldrons and arms.
  const shoulderY = hipY + 0.5;
  for (const side of [-1, 1]) {
    parts.push({
      geometry: new IcosahedronGeometry(0.18, 1).scale(1, 0.8, 1).translate(side * 0.32, shoulderY, 0),
      material: accent,
    });
    for (const t of [-1, 0, 1]) parts.push(cone(gold, 0.03, 0.12, side * 0.32 + t * 0.06, shoulderY + 0.12, 0, 5));
    parts.push(cylinder(primary, 0.07, 0.08, 0.34, side * 0.32, shoulderY - 0.24, 0, 8));
    parts.push(cylinder(steel, 0.065, 0.07, 0.3, side * 0.32, shoulderY - 0.52, 0.03, 8));
    for (const t of [-1, 0, 1]) parts.push(cone(dark, 0.02, 0.08, side * 0.32 + t * 0.03, shoulderY - 0.7, 0.1, 4));
  }

  // A tail, sweeping behind.
  for (let i = 0; i < 4; i++)
    parts.push(cylinder(accent, 0.06 - i * 0.012, 0.07 - i * 0.012, 0.22, 0, hipY + 0.1 - i * 0.05, -0.2 - i * 0.2, 6));

  parts.push(disc(contactShadow, 0.52, 0, 0.004, 0.04, 20));
  return parts;
}

function npc(color: Color): Part[] {
  return [...cultist(color), disc(contactShadow, 0.3, 0, 0.004, 0, 16)];
}

function pet(color: Color): Part[] {
  return [...quadruped(color), disc(contactShadow, 0.34, 0, 0.004, -0.05, 16)];
}

const BUILDERS: Record<FigureKind, Builder> = {
  player: (color, klass, role) => [...player(color, klass, role), disc(contactShadow, 0.24, 0, 0.004, 0, 14)],
  boss,
  npc: (color) => npc(color),
  pet: (color) => pet(color),
};

/**
 * Builds one static miniature: a `player` reads its class and role from `klass`/`role`, the `boss` is a single
 * much larger original sentinel, `npc` and `pet` are smaller generic adds. `color` is a resolved CSS color (a hex
 * string); geometry carries the silhouette, color reinforces it. The group is centered at its own feet, faces +Z,
 * and is pre-scaled to the kind's real height — callers only need to position and rotate it.
 */
export function makeFigure(kind: FigureKind, color: string, klass: string | null, role: FigureRole): Group {
  const tint = new Color(color);
  const parts = BUILDERS[kind](tint, klass, role);
  const mesh = buildMesh(parts);
  const group = new Group();
  group.add(mesh);
  mesh.geometry.computeBoundingBox();
  group.scale.setScalar(FIGURE_HEIGHT[kind] / mesh.geometry.boundingBox!.max.y);
  return group;
}
