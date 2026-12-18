// Original terrain in replay coordinates: Y up, north along -Z. Keep the logged positions on a flat floor;
// all changes in elevation and line of sight outside that area are illustrative.
import {
  BoxGeometry,
  BufferGeometry,
  CanvasTexture,
  SRGBColorSpace,
  Color,
  ConeGeometry,
  CylinderGeometry,
  DodecahedronGeometry,
  DoubleSide,
  Float32BufferAttribute,
  Group,
  IcosahedronGeometry,
  InstancedMesh,
  Mesh,
  MeshStandardMaterial,
  Object3D,
  RingGeometry,
  TorusGeometry,
} from "three";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";

import { normalizeGuideName } from "./pull-review-helpers";

/** Actors (players, pets, bosses) are drawn within this radius of the room's center; keep it clear of geometry. */
export const ACTOR_RADIUS = 17;
/** The room's own floor/wall edge; landmarks live between here and `ACTOR_RADIUS`, backdrop sits beyond it. */
export const ROOM_RADIUS = 24;

const TAU = Math.PI * 2;
/** A landmark closer than this to the camera's bearing starts fading; beyond it, full opacity. */
const FOREGROUND_FADE_ARC = Math.PI / 3;
/** A faded landmark never disappears outright - it dims enough to stop occluding without popping. */
const MIN_FOREGROUND_OPACITY = 0.12;

function clamp(value: number, lo: number, hi: number): number {
  return Math.min(hi, Math.max(lo, value));
}

/** The smallest signed difference between two angles, in [0, PI]. */
function angleDelta(a: number, b: number): number {
  const diff = Math.abs(a - b) % TAU;
  return diff > Math.PI ? TAU - diff : diff;
}

/** Deterministic FNV-1a hash, used to seed each room's PRNG from its raid + boss name. */
function hashSeed(text: string): number {
  let hash = 0x811c9dc5;
  for (let i = 0; i < text.length; i++) {
    hash ^= text.charCodeAt(i);
    hash = Math.imul(hash, 0x01000193);
  }
  return hash >>> 0;
}

/** mulberry32: a tiny, fast, deterministic PRNG - plenty for scattering props, nothing cryptographic. */
function mulberry32(seed: number): () => number {
  let state = seed;
  return () => {
    state = (state + 0x6d2b79f5) | 0;
    let t = state;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

type Placement = { x: number; z: number; angle: number };

/** Evenly spaced around a ring (or an arc of one) with mild jitter, so scattered props read as natural, not gridded. */
function scatterRing(
  rng: () => number,
  count: number,
  radius: number,
  radiusJitter: number,
  angleOffset = 0,
  span = TAU,
): Placement[] {
  const placements: Placement[] = [];
  for (let i = 0; i < count; i++) {
    const angle = angleOffset + (span * (i + 0.5)) / count + (rng() - 0.5) * (span / count) * 0.7;
    const r = radius + (rng() - 0.5) * radiusJitter;
    placements.push({ x: r * Math.sin(angle), z: r * Math.cos(angle), angle });
  }
  return placements;
}

/** Scattered freely within an annulus, for floor clutter that doesn't need even rim spacing. */
function scatterArea(rng: () => number, count: number, radiusMin: number, radiusMax: number): Placement[] {
  const placements: Placement[] = [];
  for (let i = 0; i < count; i++) {
    const angle = rng() * TAU;
    const r = radiusMin + rng() * (radiusMax - radiusMin);
    placements.push({ x: r * Math.sin(angle), z: r * Math.cos(angle), angle });
  }
  return placements;
}

/** One draw call for many copies of the same low clutter (rubble, shards, embers) - never tall enough to occlude. */
function instanceCluster(
  geometry: BufferGeometry,
  material: MeshStandardMaterial,
  placements: Placement[],
  rng: () => number,
  scaleRange: [number, number] = [0.7, 1.3],
): InstancedMesh {
  const mesh = new InstancedMesh(geometry, material, placements.length);
  const dummy = new Object3D();
  for (let i = 0; i < placements.length; i++) {
    const p = placements[i]!;
    const scale = scaleRange[0] + rng() * (scaleRange[1] - scaleRange[0]);
    dummy.position.set(p.x, 0, p.z);
    dummy.rotation.y = rng() * TAU;
    dummy.scale.setScalar(scale);
    dummy.updateMatrix();
    mesh.setMatrixAt(i, dummy.matrix);
  }
  mesh.instanceMatrix.needsUpdate = true;
  return mesh;
}

type Palette = { base: Color; accent: Color; rim: Color };

type RoomContext = {
  group: Group;
  rng: () => number;
  foreground: { material: MeshStandardMaterial; azimuth: number }[];
  lowerRidge?: (yaw: number) => void;
};

function addProp(ctx: RoomContext, object: Object3D): void {
  ctx.group.add(object);
}

/** Fade independently even when several landmarks share one base material. */
function addLandmark(ctx: RoomContext, mesh: Mesh<BufferGeometry, MeshStandardMaterial>, azimuth: number): void {
  const material = mesh.material.clone();
  material.transparent = true;
  mesh.material = material;
  ctx.group.add(mesh);
  ctx.foreground.push({ material, azimuth });
}

// Bake the stonework, worn brass inlay and pools of light once. An irregular lattice shares corners
// between adjoining flagstones, including at close range when following one player.
function paving(rng: () => number, palette: Palette): CanvasTexture {
  const tile = document.createElement("canvas");
  tile.width = tile.height = 1024;
  const c = tile.getContext("2d")!;
  c.fillStyle = `#${palette.base.getHexString()}`;
  c.fillRect(0, 0, 1024, 1024);
  const row = (y: number) =>
    Array.from({ length: 25 }, (_, i) => ({
      x: (i - 1 + rng() * 0.55) * 48,
      y: y + rng() * 18,
    }));
  let prev = row(-32);
  for (let y = 2; y < 1070; y += 34) {
    const next = row(y);
    for (let i = 1; i < next.length; i++) {
      const a = prev[i - 1]!,
        b = prev[i]!,
        d = next[i - 1]!,
        e = next[i]!;
      c.beginPath();
      c.moveTo(a.x, a.y);
      c.lineTo(b.x, b.y);
      c.lineTo(e.x, e.y);
      c.lineTo(d.x, d.y);
      c.closePath();
      const tone = palette.base.clone().lerp(palette.accent, 0.07 + rng() * 0.25);
      c.fillStyle = `#${tone.getHexString()}`;
      c.fill();
      c.strokeStyle = "#08091866";
      c.lineWidth = 2;
      c.stroke();
      c.beginPath();
      c.moveTo(a.x + 2, a.y + 2);
      c.lineTo(b.x - 2, b.y + 2);
      c.lineWidth = 1;
      c.strokeStyle = "#fff5cf33";
      c.stroke();
    }
    prev = next;
  }
  for (let i = 0; i < 14000; i++) {
    c.fillStyle = i % 3 ? "#00000012" : "#fff4dd16";
    c.fillRect(rng() * 1024, rng() * 1024, 1 + rng() * 5, 1 + rng() * 2);
  }
  c.translate(512, 512);
  const shade = c.createRadialGradient(0, 0, 0, 0, 0, 512);
  shade.addColorStop(0, "#fffbe42a");
  shade.addColorStop(0.6, "#120d2208");
  shade.addColorStop(1, "#050719e8");
  c.fillStyle = shade;
  c.fillRect(-512, -512, 1024, 1024);
  c.strokeStyle = "#e9c68288";
  for (const r of [101, 109, 282, 286, 309, 444]) {
    c.beginPath();
    c.arc(0, 0, r, 0, TAU);
    c.lineWidth = r === 282 ? 3 : 1.5;
    c.stroke();
  }
  c.lineWidth = 2;
  for (let i = 0; i < 64; i++) {
    c.rotate(TAU / 64);
    c.beginPath();
    c.moveTo(-7, 297);
    c.lineTo(0, i % 8 === 0 ? 243 : 287);
    c.lineTo(7, 297);
    c.lineTo(0, i % 8 === 0 ? 335 : 305);
    c.closePath();
    c.stroke();
    if (i % 8) continue;
    const light = c.createRadialGradient(0, 400, 0, 0, 400, 136);
    light.addColorStop(0, `#${palette.accent.getHexString()}aa`);
    light.addColorStop(1, `#${palette.accent.getHexString()}00`);
    c.fillStyle = light;
    c.fillRect(-136, 264, 272, 272);
  }
  const map = new CanvasTexture(tile);
  map.colorSpace = SRGBColorSpace;
  map.anisotropy = 4;
  return map;
}

function buildFloor(ctx: RoomContext, seed: number, palette: Palette): Group {
  const rng = mulberry32(seed);
  const group = new Group();
  const floor = new Mesh(
    new BoxGeometry(48, 0.4, 48),
    new MeshStandardMaterial({ map: paving(rng, palette), roughness: 0.94 }),
  );
  floor.position.y = -0.2;
  group.add(floor);

  // Concentric ledges grow into a continuous faceted cliff beyond the playable surface. The outer ridges
  // drop into mist. Sparse peaks break the silhouette without obscuring the fight at low camera angles.
  const segments = 104;
  const positions: number[] = [],
    colors: number[] = [],
    indices: number[] = [];
  const ridges = [
    [18.7, -0.2],
    [21, 0.6],
    [23, 1.8],
    [25, 2.6],
    [27, 5.8],
    [31, 7.5],
    [35, 4],
    [41, 9],
    [49, 12],
    [62, 4],
    [90, -5],
  ] as const;
  const tint = new Color();
  for (const [row, [radius, height]] of ridges.entries()) {
    for (let i = 0; i < segments; i++) {
      const a = (TAU * (i + rng() * 0.45)) / segments;
      const r = radius + rng() * 1.6;
      const ridge = 0.96 + 0.27 * Math.sin(5 * a + seed) + 0.19 * Math.cos(9 * a) + (rng() - 0.5) * 0.55;
      positions.push(Math.sin(a) * r, height * ridge, Math.cos(a) * r);
      tint.copy(palette.rim).lerp(palette.accent, row === 3 || row === 6 ? 0.22 : 0.02 + rng() * 0.09);
      tint.multiplyScalar((0.55 + rng() * 0.7) * (row > 6 ? 0.55 : 1));
      colors.push(tint.r, tint.g, tint.b);
      if (!row) continue;
      const k = row * segments + i,
        next = row * segments + ((i + 1) % segments);
      indices.push(k - segments, k, next, k - segments, next, next - segments);
    }
  }
  const cliffs = new BufferGeometry();
  const vertices = new Float32BufferAttribute(positions, 3);
  cliffs.setAttribute("position", vertices);
  // Keep the near slope below the sightline instead of clipping a hole in the scenery.
  // Flat shading derives normals from the displaced triangles. This runs on orbit, not on playback.
  ctx.lowerRidge = (yaw) => {
    const dx = Math.sin(yaw),
      dz = Math.cos(yaw);
    for (let i = 0; i < vertices.count; i++) {
      const toward = vertices.getX(i) * dx + vertices.getZ(i) * dz;
      const height = positions[i * 3 + 1]!;
      vertices.setY(i, height > 0 ? height * clamp(1 - toward / 21, 0.07, 1) : height);
    }
    vertices.needsUpdate = true;
  };
  cliffs.setAttribute("color", new Float32BufferAttribute(colors, 3));
  cliffs.setIndex(indices);
  cliffs.computeVertexNormals();
  group.add(
    new Mesh(
      cliffs,
      new MeshStandardMaterial({ vertexColors: true, flatShading: true, roughness: 1, side: DoubleSide }),
    ),
  );
  return group;
}

/** A low, glowing fissure/moat ring - a flat "cutaway landmark" that reads as a hazard without ever blocking a
 * sightline (it sits at the floor, not standing up). */
function fissureRing(radius: number, tube: number, color: number, intensity = 1.4): Mesh {
  const geo = new TorusGeometry(radius, tube, 6, 64);
  geo.rotateX(Math.PI / 2);
  const mesh = new Mesh(
    geo,
    new MeshStandardMaterial({ color: 0x090909, emissive: color, emissiveIntensity: intensity, roughness: 1 }),
  );
  mesh.position.y = 0.06;
  return mesh;
}

/** A flat glowing ring decal (a rune circle, a summoning sigil) - a floor-level spatial cue, never an obstruction. */
function daisRing(innerRadius: number, outerRadius: number, color: number): Mesh {
  const geo = mergeGeometries([
    new RingGeometry(innerRadius, innerRadius + 0.09, 72),
    new RingGeometry(outerRadius - 0.08, outerRadius, 72),
  ]);
  geo.rotateX(-Math.PI / 2);
  const mesh = new Mesh(
    geo,
    new MeshStandardMaterial({
      color: 0x0c0c12,
      emissive: color,
      emissiveIntensity: 0.85,
      roughness: 1,
      side: DoubleSide,
    }),
  );
  mesh.position.y = 0.045;
  return mesh;
}

function rockGeometry(radius: number, height: number): BufferGeometry {
  const geo = new ConeGeometry(radius, height, 5, 1);
  geo.translate(0, height / 2, 0);
  return geo;
}

// ---------------------------------------------------------------------------------------------------------------
// Barrow Deeps: an earthen root cavern beneath Mount Hyjal, the Watchers' prison at the end of it.
// ---------------------------------------------------------------------------------------------------------------

const PRISON_BOSSES = new Set(
  ["Del'lynar Songwood", "Ravus and Darlissa", "Sonya Darkhallow", "Umbrinoth"].map(normalizeGuideName),
);
const ICE_BOSSES = new Set(["Chillhowl", "Deepscar Matriarch"].map(normalizeGuideName));

function rootArch(rng: () => number, height: number, color: number) {
  const geo = new TorusGeometry(height, height * 0.18, 6, 24, Math.PI);
  const mesh = new Mesh(geo, new MeshStandardMaterial({ color, roughness: 0.85, metalness: 0.05, flatShading: true }));
  mesh.rotation.z = (rng() - 0.5) * 0.15;
  mesh.position.y = height * 0.02;
  return mesh;
}

function dressBarrowDeeps(ctx: RoomContext, seed: number, boss: string): void {
  const palette: Palette = ICE_BOSSES.has(boss)
    ? { base: new Color(0x192941), accent: new Color(0x62b4d6), rim: new Color(0x223a56) }
    : PRISON_BOSSES.has(boss)
      ? { base: new Color(0x191731), accent: new Color(0x9762c1), rim: new Color(0x282341) }
      : { base: new Color(0x1d2124), accent: new Color(0x639c89), rim: new Color(0x293739) };
  addProp(ctx, buildFloor(ctx, seed, palette));

  const rockGeo = rockGeometry(1, 2.4);
  const rockMat = new MeshStandardMaterial({ color: 0x4a3c2d, roughness: 0.95, flatShading: true });
  addProp(ctx, instanceCluster(rockGeo, rockMat, scatterArea(ctx.rng, 24, 19, 24), ctx.rng, [0.45, 1.1]));

  const rootCount = 3 + Math.floor(ctx.rng() * 2);
  for (const p of scatterRing(ctx.rng, rootCount, 21, 1.5)) {
    const height = 6 + ctx.rng() * 3.5;
    const arch = rootArch(ctx.rng, height, palette.rim.getHex());
    arch.position.set(p.x, 0, p.z);
    arch.rotation.y = p.angle;
    addLandmark(ctx, arch, p.angle);
  }

  if (ICE_BOSSES.has(boss)) {
    dressChillhowl(ctx);
  } else if (PRISON_BOSSES.has(boss)) {
    dressVordanaarPrison(ctx);
  } else {
    addProp(ctx, fissureRing(ROOM_RADIUS - 6, 0.25, 0x6b8a4a, 0.8));
  }
}

/** Chillhowl's Shimmering Cavern: a frost-cave accent layered over the Barrow biome. */
function dressChillhowl(ctx: RoomContext): void {
  const iceGeo = new DodecahedronGeometry(1.4, 0);
  const iceMat = new MeshStandardMaterial({
    color: 0xcfeaf5,
    emissive: 0x3a6a82,
    emissiveIntensity: 0.25,
    roughness: 0.25,
    metalness: 0.1,
    flatShading: true,
  });
  addProp(ctx, instanceCluster(iceGeo, iceMat, scatterArea(ctx.rng, 32, 19, 24), ctx.rng, [0.35, 1.1]));

  for (const p of scatterRing(ctx.rng, 14, 22, 3, ctx.rng() * TAU)) {
    const height = 3 + ctx.rng() * 9;
    const geo = new ConeGeometry(1.6, height, 6, 1);
    geo.translate(0, height / 2, 0);
    const mesh = new Mesh(geo, new MeshStandardMaterial({ color: 0xe8f6ff, roughness: 0.2, flatShading: true }));
    mesh.position.set(p.x, 0, p.z);
    addLandmark(ctx, mesh, p.angle);
  }
  addProp(ctx, daisRing(5, 8, 0x8fd3ea));
}

/** Vord'anaar Prison: a ring of iron bars and arcane dressing for the locked wing's four bosses. */
function dressVordanaarPrison(ctx: RoomContext): void {
  const barGeo = new CylinderGeometry(0.22, 0.26, 9, 6);
  barGeo.translate(0, 4.5, 0);
  const barMat = new MeshStandardMaterial({ color: 0x23201c, roughness: 0.5, metalness: 0.7 });
  for (const p of scatterRing(ctx.rng, 10, 21.5, 0.3)) {
    const mesh = new Mesh(barGeo, barMat);
    mesh.position.set(p.x, 0, p.z);
    addLandmark(ctx, mesh, p.angle);
  }

  const portalGeo = new TorusGeometry(5, 0.4, 8, 32, Math.PI);
  const portalMat = new MeshStandardMaterial({
    color: 0x1b1420,
    emissive: 0x8a4bd6,
    emissiveIntensity: 0.9,
    roughness: 0.4,
  });
  const portal = new Mesh(portalGeo, portalMat);
  portal.position.set(0, 3, -21);
  addLandmark(ctx, portal, Math.PI);
  const masonry = new MeshStandardMaterial({ color: 0x413659, roughness: 0.68, metalness: 0.24 });
  const lintel = new BoxGeometry(2.1, 1, 2.1);
  const spire = new ConeGeometry(1.28, 3.6, 4);
  const crest = new IcosahedronGeometry(0.57);
  for (const side of [-1, 1]) {
    for (let j = 0; j < 5; j++) {
      const x = side * (5.4 + j * 2.9),
        z = -Math.sqrt(22 * 22 - x * x);
      const angle = Math.atan2(x, z);
      const h = 9.5 - j * 1.1;
      const tower = new Mesh(barGeo, masonry);
      tower.scale.set(3, h / 9, 3);
      tower.position.set(x, 0, z);
      addLandmark(ctx, tower, angle);
      for (const y of [1.25, h - 1.4, h]) {
        const cap = new Mesh(lintel, masonry);
        cap.rotation.y = angle;
        cap.position.set(x, y, z);
        addLandmark(ctx, cap, angle);
      }
      const tip = new Mesh(spire, masonry);
      tip.position.set(x, h + 2, z);
      addLandmark(ctx, tip, angle);
      const jewel = new Mesh(crest, portalMat);
      jewel.position.set(x * 0.95, h - 0.65, z * 0.95);
      addLandmark(ctx, jewel, angle);
    }
  }
  for (let i = -5; i <= 5; i++) {
    const grille = new Mesh(barGeo, barMat);
    grille.position.set(i * 0.85, 0, -21);
    grille.scale.set(0.6, (3 + Math.sqrt(25 - (i * 0.85) ** 2)) / 9, 0.6);
    addLandmark(ctx, grille, Math.PI);
  }

  addProp(ctx, daisRing(6, 10, 0x8a4bd6));
}

// ---------------------------------------------------------------------------------------------------------------
// Hyjal Summit: the scorched, ember-cracked ridge above the Barrow Deeps, roots of the World Tree breaking through.
// ---------------------------------------------------------------------------------------------------------------

const WILD_KING_BOSSES = new Set(["The Wild King"].map(normalizeGuideName));

function dressHyjalSummit(ctx: RoomContext, seed: number, boss: string): void {
  const palette: Palette = { base: new Color(0x222927), accent: new Color(0x85a355), rim: new Color(0x183635) };
  addProp(ctx, buildFloor(ctx, seed, palette));
  addProp(ctx, fissureRing(ROOM_RADIUS - 5, 0.15, 0xff6a2b, 1.25));
  const tree = mergeGeometries(
    [0, 1, 2].map((i) => new ConeGeometry(2.8 - i * 0.62, 5.6, 7).translate(0, 4.5 + i * 2.3, 0)),
  );
  const needle = new MeshStandardMaterial({ color: 0x205044, flatShading: true });
  for (const p of scatterRing(ctx.rng, 36, 26, 6)) {
    const pine = new Mesh(tree, needle);
    pine.position.set(p.x, 0, p.z);
    pine.scale.setScalar(0.65 + ctx.rng() * 1.1);
    addLandmark(ctx, pine, p.angle);
  }

  const emberGeo = new IcosahedronGeometry(0.5, 0);
  const emberMat = new MeshStandardMaterial({
    color: 0x2a1c14,
    emissive: 0xff7a33,
    emissiveIntensity: 1.1,
    roughness: 0.6,
  });
  addProp(ctx, instanceCluster(emberGeo, emberMat, scatterArea(ctx.rng, 16, 18, 23), ctx.rng, [0.6, 1.2]));

  const trunkCount = 3 + Math.floor(ctx.rng() * 2);
  for (const p of scatterRing(ctx.rng, trunkCount, 20.5, 1.2)) {
    const height = 7 + ctx.rng() * 4;
    const geo = new CylinderGeometry(0.5, 0.9, height, 7);
    geo.translate(0, height / 2, 0);
    const mesh = new Mesh(
      geo,
      new MeshStandardMaterial({ color: 0x241a12, emissive: 0xaa3f14, emissiveIntensity: 0.3, flatShading: true }),
    );
    mesh.position.set(p.x, 0, p.z);
    addLandmark(ctx, mesh, p.angle);
  }

  const obeliskGeo = new CylinderGeometry(0.1, 0.9, 5, 6);
  obeliskGeo.translate(0, 2.5, 0);
  for (const p of scatterRing(ctx.rng, 6, 22.5, 0.5, Math.PI / 6)) {
    const mesh = new Mesh(obeliskGeo, new MeshStandardMaterial({ color: 0x4a3f36, roughness: 0.9, flatShading: true }));
    mesh.position.set(p.x, 0, p.z);
    mesh.rotation.y = p.angle;
    addLandmark(ctx, mesh, p.angle);
  }

  if (WILD_KING_BOSSES.has(boss)) {
    const archGeo = new TorusGeometry(9, 0.9, 8, 32, Math.PI);
    const arch = new Mesh(
      archGeo,
      new MeshStandardMaterial({ color: 0x3a2e22, emissive: 0x7fae5c, emissiveIntensity: 0.4, flatShading: true }),
    );
    arch.position.set(0, 0, -19);
    addLandmark(ctx, arch, Math.PI);
    addProp(ctx, daisRing(6, 9, 0x7fae5c));
  }
}

// ---------------------------------------------------------------------------------------------------------------
// Onyxia's Lair: a volcanic dragon's den - obsidian floor, lava-lit cracks, a bone-strewn rim.
// ---------------------------------------------------------------------------------------------------------------

function dressOnyxiasLair(ctx: RoomContext, seed: number): void {
  const palette: Palette = { base: new Color(0x1c171e), accent: new Color(0xab4222), rim: new Color(0x2a1720) };
  addProp(ctx, buildFloor(ctx, seed, palette));
  addProp(ctx, fissureRing(ROOM_RADIUS - 5, 0.4, 0xff4b1f, 2));

  const boneGeo = new TorusGeometry(1.1, 0.14, 6, 12, Math.PI * 0.8);
  const boneMat = new MeshStandardMaterial({ color: 0xd8cdb8, roughness: 0.7, flatShading: true });
  addProp(ctx, instanceCluster(boneGeo, boneMat, scatterArea(ctx.rng, 18, 19, 22), ctx.rng, [0.6, 1.3]));

  const gemGeo = new DodecahedronGeometry(0.35, 0);
  const gemMat = new MeshStandardMaterial({
    color: 0x1a1210,
    emissive: 0xd8a23a,
    emissiveIntensity: 0.9,
    roughness: 0.3,
  });
  addProp(ctx, instanceCluster(gemGeo, gemMat, scatterArea(ctx.rng, 10, 18, 20), ctx.rng, [0.5, 1]));

  const rockGeo = rockGeometry(1.2, 3);
  const rockMat = new MeshStandardMaterial({ color: 0x241a16, roughness: 1, flatShading: true });
  for (const p of scatterRing(ctx.rng, 4, 21, 1.2)) {
    const mesh = new Mesh(rockGeo, rockMat);
    mesh.position.set(p.x, 0, p.z);
    mesh.scale.setScalar(1.8 + ctx.rng());
    addLandmark(ctx, mesh, p.angle);
  }

  // A dragon's ribcage arch: two large curved ribs meeting at an apex, evoking a skeleton without a creature model.
  const ribGeo = new TorusGeometry(7, 0.5, 8, 24, Math.PI * 0.55);
  const ribMat = new MeshStandardMaterial({ color: 0xcabe9d, roughness: 0.75, flatShading: true });
  const left = new Mesh(ribGeo, ribMat);
  left.rotation.z = Math.PI * 0.45;
  left.position.set(0, 0, -20);
  const right = new Mesh(ribGeo, ribMat);
  right.rotation.set(0, Math.PI, Math.PI * 0.45);
  right.position.set(0, 0, -20);
  addLandmark(ctx, left, Math.PI - 0.3);
  addLandmark(ctx, right, Math.PI + 0.3);
}

// ---------------------------------------------------------------------------------------------------------------
// Fallback: a generic tactical arena for any raid/boss this module doesn't recognize.
// ---------------------------------------------------------------------------------------------------------------

function dressGenericArena(ctx: RoomContext, seed: number): void {
  const palette: Palette = { base: new Color(0x2e3844), accent: new Color(0x44525f), rim: new Color(0x1f262d) };
  addProp(ctx, buildFloor(ctx, seed, palette));
  addProp(ctx, daisRing(5, 7, 0x6fa0c2));

  const pylonGeo = new CylinderGeometry(0.75, 0.95, 4.4, 6);
  pylonGeo.translate(0, 2.2, 0);
  const pylonMat = new MeshStandardMaterial({ color: 0x59697a, roughness: 0.6, metalness: 0.2, flatShading: true });
  for (const p of scatterRing(ctx.rng, 4, 20, 0.6, Math.PI / 4)) {
    const mesh = new Mesh(pylonGeo, pylonMat);
    mesh.position.set(p.x, 0, p.z);
    addLandmark(ctx, mesh, p.angle);
  }

  const markerGeo = new ConeGeometry(0.5, 1.2, 4);
  markerGeo.translate(0, 0.6, 0);
  const markerMat = new MeshStandardMaterial({ color: 0x8fa3b5, roughness: 0.7, flatShading: true });
  addProp(ctx, instanceCluster(markerGeo, markerMat, scatterRing(ctx.rng, 8, 18, 0.8), ctx.rng, [0.8, 1.1]));
}

/** Landmarks on the camera side fade as the viewer orbits. */
export function buildRoom(raid: string, boss: string) {
  const group = new Group();
  group.name = `pull-room:${raid}`;
  const seed = hashSeed(`${raid}:${boss}`);
  const rng = mulberry32(seed);
  const normalizedBoss = normalizeGuideName(boss);
  const ctx: RoomContext = { group, rng, foreground: [] };

  switch (raid) {
    case "barrow-deeps":
      dressBarrowDeeps(ctx, seed, normalizedBoss);
      break;
    case "hyjal-summit":
      dressHyjalSummit(ctx, seed, normalizedBoss);
      break;
    case "onyxias-lair":
      dressOnyxiasLair(ctx, seed);
      break;
    default:
      dressGenericArena(ctx, seed);
  }

  let lastYaw: number | undefined;
  function orient(azimuth: number) {
    if (azimuth === lastYaw) return;
    lastYaw = azimuth;
    ctx.lowerRidge?.(azimuth);
    for (const entry of ctx.foreground) {
      const closeness = 1 - clamp(angleDelta(entry.azimuth, azimuth) / FOREGROUND_FADE_ARC, 0, 1);
      entry.material.opacity = 1 + (MIN_FOREGROUND_OPACITY - 1) * Math.min(1, closeness * 1.7);
      entry.material.depthWrite = !closeness;
    }
  }
  return { group, orient };
}
