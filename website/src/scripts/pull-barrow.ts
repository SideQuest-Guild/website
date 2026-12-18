// Keep standing props outside the playable floor. The four prison rooms share a vaulted perimeter.
import type { Scenery } from "./pull-scenery";
import {
  BoxGeometry,
  type BufferGeometry,
  ConeGeometry,
  CylinderGeometry,
  IcosahedronGeometry,
  OctahedronGeometry,
  RingGeometry,
  TorusGeometry,
} from "three";

const TAU = Math.PI * 2;

type Placement = { x: number; z: number; angle: number };

/** Evenly spaced around a ring (or an arc of one), with mild jitter so scattered props read as natural. */
function ringPlacements(
  rng: () => number,
  count: number,
  radius: number,
  jitter: number,
  offset = 0,
  span = TAU,
): Placement[] {
  const out: Placement[] = [];
  for (let i = 0; i < count; i++) {
    const angle = offset + (span * (i + 0.5)) / count + (rng() - 0.5) * (span / count) * 0.6;
    const r = radius + (rng() - 0.5) * jitter;
    out.push({ x: r * Math.sin(angle), z: r * Math.cos(angle), angle });
  }
  return out;
}

/** Places one generated geometry per placement, translated and yaw-rotated into position. */
function scatter(
  kit: Scenery,
  placements: Placement[],
  make: (rng: () => number) => BufferGeometry,
  color: number,
  glowColor?: number,
) {
  for (const p of placements) {
    const geo = make(kit.rng).rotateY(p.angle).translate(p.x, 0, p.z);
    kit.add(geo, color, glowColor);
  }
}

// --- floor paint primitives (world units, pixel canvas) ------------------------------------------------------

function ring(c: CanvasRenderingContext2D, r: number, width: number, color: string, alpha = 1): void {
  c.globalAlpha = alpha;
  c.strokeStyle = color;
  c.lineWidth = width;
  c.beginPath();
  c.arc(0, 0, r, 0, TAU);
  c.stroke();
  c.globalAlpha = 1;
}

function disc(c: CanvasRenderingContext2D, r: number, color: string, alpha = 1): void {
  c.globalAlpha = alpha;
  c.fillStyle = color;
  c.beginPath();
  c.arc(0, 0, r, 0, TAU);
  c.fill();
  c.globalAlpha = 1;
}

function glow(c: CanvasRenderingContext2D, r: number, inner: string, outer: string): void {
  const g = c.createRadialGradient(0, 0, 0, 0, 0, r);
  g.addColorStop(0, inner);
  g.addColorStop(1, outer);
  c.fillStyle = g;
  c.beginPath();
  c.arc(0, 0, r, 0, TAU);
  c.fill();
}

function spokes(
  c: CanvasRenderingContext2D,
  count: number,
  rInner: number,
  rOuter: number,
  color: string,
  width = 0.06,
  offset = 0,
): void {
  c.strokeStyle = color;
  c.lineWidth = width;
  for (let i = 0; i < count; i++) {
    const a = offset + (TAU * i) / count;
    c.beginPath();
    c.moveTo(rInner * Math.sin(a), rInner * Math.cos(a));
    c.lineTo(rOuter * Math.sin(a), rOuter * Math.cos(a));
    c.stroke();
  }
}

function speckle(
  c: CanvasRenderingContext2D,
  rng: () => number,
  count: number,
  rMin: number,
  rMax: number,
  size: number,
  color: string,
  alpha = 0.5,
): void {
  c.fillStyle = color;
  c.globalAlpha = alpha;
  for (let i = 0; i < count; i++) {
    const a = rng() * TAU;
    const r = rMin + rng() * (rMax - rMin);
    c.beginPath();
    c.arc(r * Math.sin(a), r * Math.cos(a), size * (0.4 + rng()), 0, TAU);
    c.fill();
  }
  c.globalAlpha = 1;
}

/** Jagged crack veins radiating out from an inner radius, breaking stride at random angles. */
function cracks(
  c: CanvasRenderingContext2D,
  rng: () => number,
  count: number,
  rMin: number,
  rMax: number,
  color: string,
  width = 0.05,
): void {
  c.strokeStyle = color;
  c.lineWidth = width;
  for (let i = 0; i < count; i++) {
    let a = rng() * TAU;
    let x = rMin * Math.sin(a);
    let z = rMin * Math.cos(a);
    c.beginPath();
    c.moveTo(x, z);
    const steps = 3 + Math.floor(rng() * 3);
    const seg = (rMax - rMin) / steps;
    for (let s = 0; s < steps; s++) {
      a += (rng() - 0.5) * 0.7;
      x += Math.sin(a) * seg;
      z += Math.cos(a) * seg;
      c.lineTo(x, z);
    }
    c.stroke();
  }
}

/** Irregular concentric web rings plus radial strands, pulled slightly off-circle for a spun look. */
function webPattern(
  c: CanvasRenderingContext2D,
  rng: () => number,
  rings: number,
  rMax: number,
  strands: number,
  color: string,
): void {
  spokes(c, strands, 1.2, rMax, color, 0.045, rng() * TAU);
  for (let i = 1; i <= rings; i++) {
    const r = (rMax * i) / rings;
    c.strokeStyle = color;
    c.lineWidth = 0.04;
    c.globalAlpha = 0.5 + 0.08 * i;
    c.beginPath();
    for (let j = 0; j <= strands; j++) {
      const a = (TAU * j) / strands;
      const rr = r + (rng() - 0.5) * r * 0.08;
      const x = rr * Math.sin(a),
        z = rr * Math.cos(a);
      if (j) c.lineTo(x, z);
      else c.moveTo(x, z);
    }
    c.stroke();
  }
  c.globalAlpha = 1;
}

// --- geometry factories ----------------------------------------------------------------------------------

function crystalSpike(r: number, h: number, sides = 6): BufferGeometry {
  return new ConeGeometry(r, h, sides, 1).translate(0, h / 2, 0);
}
function pillarGeo(r: number, h: number, sides = 8): BufferGeometry {
  return new CylinderGeometry(r * 0.82, r, h, sides).translate(0, h / 2, 0);
}
function gem(r: number): BufferGeometry {
  return new OctahedronGeometry(r, 0);
}
function boulder(r: number): BufferGeometry {
  return new IcosahedronGeometry(r, 0);
}

// ---------------------------------------------------------------------------------------------------------------
// 1. Deepscar Matriarch (Chillhowl) - the Shimmering Cavern, a frost-yeti den just inside Winterspring.
// ---------------------------------------------------------------------------------------------------------------
function dressShimmeringCavern(kit: Scenery): void {
  kit.floor(0x16242f, 0x9fd9ec, 0x203346, (c) => {
    glow(c, 16, "#bdeeff55", "#16242f00");
    ring(c, 11, 0.12, "#eaf9ff99");
    ring(c, 14.5, 0.07, "#8fd6ec66");
    cracks(c, kit.rng, 9, 6, 16, "#d8f4ff77", 0.045);
    speckle(c, kit.rng, 420, 2, 17, 0.045, "#ffffffaa", 0.35);
    speckle(c, kit.rng, 60, 3, 15, 0.09, "#cdeaff66", 0.4);
  });
  scatter(
    kit,
    ringPlacements(kit.rng, 10, 20, 2.2),
    (r) => crystalSpike(0.9 + r() * 0.6, 3 + r() * 5, 5),
    0xdcf3ff,
    0x6fb6d6,
  );
  scatter(kit, ringPlacements(kit.rng, 14, 22.5, 1.6), (r) => boulder(0.6 + r() * 0.9), 0xaed8e8);
  const gate = [-1, 1].map((side) => pillarGeo(1.1, 8.5, 6).translate(side * 6.2, 0, -21.5));
  gate.forEach((g) => kit.add(g, 0xcfeef7, 0x4d8fac));
  kit.add(crystalSpike(2.1, 9, 6).translate(0, 0, -22.5), 0xe7f8ff, 0x7cc3e0);
  scatter(
    kit,
    ringPlacements(kit.rng, 6, 20, 1, Math.PI, Math.PI * 1.4),
    (r) => crystalSpike(0.6 + r() * 0.5, 2 + r() * 2.5),
    0xcdeafc,
    0x5aa0c2,
  );
}

// ---------------------------------------------------------------------------------------------------------------
// 2. Elder Tangleclaw - the Lair of the Seer, a furbolg shaman's totem cave with four elemental totems.
// ---------------------------------------------------------------------------------------------------------------
function dressLairOfSeer(kit: Scenery): void {
  kit.floor(0x241c14, 0x8a6a3c, 0x2e2416, (c) => {
    const elem = [
      { a: 0, color: "#ff8a4455" }, // fire, north
      { a: Math.PI / 2, color: "#d7c88855" }, // wind, east
      { a: Math.PI, color: "#4fa7d655" }, // water, south
      { a: -Math.PI / 2, color: "#5c8c4e55" }, // earth, west
    ];
    for (const { a, color } of elem) {
      c.fillStyle = color;
      c.beginPath();
      c.moveTo(0, 0);
      c.arc(0, 0, 17, a - Math.PI / 2 - Math.PI / 4.3, a - Math.PI / 2 + Math.PI / 4.3);
      c.closePath();
      c.fill();
    }
    ring(c, 4.5, 0.18, "#e8d9a9aa");
    ring(c, 9, 0.1, "#caa96088");
    spokes(c, 16, 2, 16.5, "#caa96055", 0.035);
    speckle(c, kit.rng, 70, 3, 16, 0.14, "#f1e2b388", 0.4);
  });
  const totemColors: [number, number][] = [
    [0xd1552a, 0xff7a33],
    [0xc9bd84, 0xe3d9a8],
    [0x3f7fae, 0x5cb6e0],
    [0x4f7a3c, 0x7bb35a],
  ];
  const bearings = [0, Math.PI / 2, Math.PI, -Math.PI / 2];
  totemColors.forEach(([color, emissive], i) => {
    const a = bearings[i]!;
    const x = 21 * Math.sin(a),
      z = -21 * Math.cos(a);
    kit.add(pillarGeo(0.9, 5.5, 6).translate(x, 0, z), color, emissive);
    kit.add(gem(0.9).translate(x, 5.8, z), color, emissive);
  });
  scatter(kit, ringPlacements(kit.rng, 9, 23, 1.4), (r) => pillarGeo(0.55, 2.4 + r() * 2.4, 5), 0x6b5133);
  kit.add(new BoxGeometry(3.4, 1.4, 1.1).translate(0, 0.7, -22.5), 0x5b4126);
}

// ---------------------------------------------------------------------------------------------------------------
// 3. Khalith the Dreadspinner (with Broodweaver Arrax) - Silken Hollow, a nest of web, egg sacs and cocoons.
// ---------------------------------------------------------------------------------------------------------------
function dressSilkenHollow(kit: Scenery): void {
  kit.floor(0x1c2016, 0x9bc77a, 0x262c1c, (c) => {
    webPattern(c, kit.rng, 6, 16.5, 14, "#d7e9c288");
    disc(c, 3.2, "#cdeec555", 1);
    speckle(c, kit.rng, 160, 1, 16, 0.05, "#e7f6d3aa", 0.35);
    speckle(c, kit.rng, 50, 4, 16, 0.1, "#9ad17a66", 0.4);
  });
  scatter(kit, ringPlacements(kit.rng, 11, 21, 1.6), (r) => boulder(0.9 + r() * 0.7), 0xd9e8bf, 0x7fae55);
  scatter(kit, ringPlacements(kit.rng, 8, 23, 1), (r) => pillarGeo(0.35, 4 + r() * 4, 5), 0xcdd9b0);
  const web = [-1, 1].map((side) => pillarGeo(0.4, 7.5, 5).translate(side * 5.5, 0, -22));
  web.forEach((g) => kit.add(g, 0xe3ecc8, 0x8fbb5f));
  kit.add(new RingGeometry(4.4, 5.2, 48).rotateX(-Math.PI / 2).translate(0, 0.04, -21), 0xb7c98f, 0x6a9247);
  scatter(kit, ringPlacements(kit.rng, 18, 19.5, 2.4), (r) => boulder(0.25 + r() * 0.25), 0xe9f3cf);
}

// ---------------------------------------------------------------------------------------------------------------
// 4. Well of Sorrow - a chamber built around a drained, corrupted moonwell; dead elven ruin around the rim.
// ---------------------------------------------------------------------------------------------------------------
function dressWellOfSorrow(kit: Scenery): void {
  kit.floor(0x151d26, 0x5a87a6, 0x24303c, (c) => {
    glow(c, 9, "#7fd6c877", "#151d2600");
    ring(c, 8.6, 0.16, "#bfe8ddaa");
    ring(c, 12, 0.07, "#6fb3a877");
    spokes(c, 12, 8.8, 15.5, "#7fb9ab55", 0.04);
    speckle(c, kit.rng, 70, 9, 16.5, 0.08, "#d9f2ea88", 0.4); // fallen petals/tears
    cracks(c, kit.rng, 7, 12, 17, "#38506177", 0.045);
  });
  scatter(kit, ringPlacements(kit.rng, 7, 22, 1.4), (r) => pillarGeo(0.95, 8 + r() * 3, 8), 0x4a6373, 0x6fd8c0);
  const archH = 9;
  [-1, 1].forEach((side) => {
    const x = side * 7.4,
      z = -21.5;
    kit.add(pillarGeo(0.8, archH, 8).translate(x, 0, z), 0x415869);
  });
  kit.add(new TorusGeometry(7.4, 0.7, 6, 20, Math.PI).translate(0, archH, -21.5), 0x4d6d77, 0x6fd8c0);
  scatter(kit, ringPlacements(kit.rng, 10, 20.5, 2), (r) => boulder(0.4 + r() * 0.4), 0x3c5361);
}

// ---------------------------------------------------------------------------------------------------------------
// 5. Amethrax - the Lucent Grotto, an amethyst crystal cave near the reputation door.
// ---------------------------------------------------------------------------------------------------------------
function dressLucentGrotto(kit: Scenery): void {
  kit.floor(0x1c1526, 0xa775d6, 0x2a1f3a, (c) => {
    glow(c, 10, "#c79bef66", "#1c152600");
    for (let i = 0; i < 9; i++) {
      const a = (TAU * i) / 9;
      spokes(c, 1, 2, 17, "#b07fe055", 0.05, a);
    }
    ring(c, 6, 0.1, "#caa0ef88");
    ring(c, 13, 0.08, "#8a5fc066");
    speckle(c, kit.rng, 260, 2, 17, 0.05, "#e6cdffaa", 0.35);
  });
  scatter(
    kit,
    ringPlacements(kit.rng, 13, 21, 1.8),
    (r) => crystalSpike(0.8 + r() * 1.1, 3.5 + r() * 6, 6),
    0xcfa6ec,
    0x8a4bd6,
  );
  scatter(kit, ringPlacements(kit.rng, 16, 23.5, 1.2), (r) => gem(0.5 + r() * 0.6), 0xdcc2f2, 0xa26be0);
  kit.add(crystalSpike(2.6, 11, 7).translate(0, 0, -22.2), 0xdcc2f2, 0xa26be0);
  scatter(kit, ringPlacements(kit.rng, 20, 19.5, 2.5), (r) => gem(0.22 + r() * 0.2), 0xe7d4f7);
}

// ---------------------------------------------------------------------------------------------------------------
// Vord'anaar Prison: behind the Watchers' reputation door, four locked cells for the final four bosses.
// A shared bar-and-sconce frame reads as one cellblock; each cell's floor and dressing stay distinct.
// ---------------------------------------------------------------------------------------------------------------
function prisonBars(kit: Scenery, glowColor: number): void {
  const count = 16,
    step = TAU / count;
  for (let i = 0; i < count; i++) {
    const a = i * step;
    const post = (geometry: BufferGeometry, y: number, color: number, emissive?: number) =>
      kit.add(geometry.translate(0, y, 22).rotateY(a), color, emissive);
    post(new CylinderGeometry(0.72, 0.94, 6.8, 8), 3.4, 0x50465c);
    for (const h of [0.4, 5.9, 6.6]) post(new BoxGeometry(2, 0.5, 2), h, 0x867590);
    post(new OctahedronGeometry(0.58).translate(0, 0, -1.05), 4.8, 0x362c39, glowColor);
    const arch = new TorusGeometry(22 * Math.sin(step / 2), 0.54, 6, 18, Math.PI);
    kit.add(arch.translate(0, 6.6, 22 * Math.cos(step / 2)).rotateY(a + step / 2), 0x665978);
    for (let j = 1; j < 8; j++) {
      const h = 6.6 + Math.sqrt(16 - (j - 4) ** 2);
      kit.add(new CylinderGeometry(0.09, 0.12, h, 5).translate(j - 4, h / 2, 21.6).rotateY(a + step / 2), 0x24212b);
    }
  }
}

/** 6. Del'lynar Songwood - the Prison of Desire: standing mirror-crystals for his duplicated arcane images. */
function dressPrisonOfDesire(kit: Scenery): void {
  prisonBars(kit, 0x8a4bd6);
  kit.floor(0x191331, 0x9a6fd0, 0x251c40, (c) => {
    for (const rOff of [0, 0.9, -0.9]) {
      ring(c, 7 + rOff, 0.09, "#b48bec99");
    }
    spokes(c, 8, 2, 16, "#9f74d655", 0.04);
    glow(c, 7.5, "#c7a2f566", "#19133100");
    speckle(c, kit.rng, 120, 2, 16, 0.05, "#e4ccffaa", 0.3);
  });
  scatter(
    kit,
    ringPlacements(kit.rng, 6, 21.5, 1),
    (r) => new OctahedronGeometry(0.9 + r() * 0.5, 0).scale(0.4, 1.6, 0.14),
    0xcbb3ec,
    0x9a63cf,
  );
  for (const side of [-1, 1]) kit.add(pillarGeo(0.52, 3.1).translate(side * 5, 0, -19.8), 0x827b9a);
  kit.add(new TorusGeometry(5, 0.4, 8, 32, Math.PI).translate(0, 3, -19.8), 0x1b1420, 0x8a4bd6);
}

/** 7. Ravus and Darlissa - the Betrayer's Cell: twin demons bound by a shared, charm-driven sigil. */
function dressBetrayersCell(kit: Scenery): void {
  prisonBars(kit, 0xd6475f);
  kit.floor(0x270f16, 0xd0516c, 0x361522, (c) => {
    // two overlapping circles, one per demon, meeting at the center like a charmed figure-eight.
    for (const side of [-1, 1]) {
      c.strokeStyle = "#f0809a99";
      c.lineWidth = 0.1;
      c.beginPath();
      c.arc(side * 4.2, 0, 6.2, 0, TAU);
      c.stroke();
    }
    glow(c, 5, "#ff6f8a55", "#270f1600");
    spokes(c, 14, 2, 16, "#c23a5a55", 0.035);
    cracks(c, kit.rng, 8, 6, 17, "#c23a5a77", 0.05);
  });
  scatter(kit, ringPlacements(kit.rng, 8, 22, 1), (r) => pillarGeo(0.3, 3 + r() * 2.5, 6), 0x3a1d22);
  [-1, 1].forEach((side) => kit.add(new ConeGeometry(0.7, 2.2, 5).translate(side * 6, 1.1, -21.5), 0x8a2a3c, 0xff5a6e));
  kit.add(new TorusGeometry(2.6, 0.22, 6, 24).rotateX(Math.PI / 2).translate(0, 0.3, -21.5), 0x55202c, 0xd6475f);
}

/** 8. Sonya Darkhallow - the Enfeeblement Chamber: a rogue's cell of thrown knives and shadow pools. */
function dressEnfeeblementChamber(kit: Scenery): void {
  prisonBars(kit, 0x5c4fae);
  kit.floor(0x121019, 0x5d50a8, 0x1c1828, (c) => {
    speckle(c, kit.rng, 7, 4, 16, 0.9, "#05040ae0", 0.8); // shadow pools
    for (let i = 0; i < 10; i++) {
      const a = (TAU * i) / 10;
      c.save();
      c.rotate(a);
      c.fillStyle = "#8b7fe088";
      c.beginPath();
      c.moveTo(0, -6);
      c.lineTo(0.35, -14);
      c.lineTo(-0.35, -14);
      c.closePath();
      c.fill();
      c.restore();
    }
    ring(c, 10, 0.06, "#6a5bc466");
  });
  scatter(
    kit,
    ringPlacements(kit.rng, 9, 21.5, 1.2),
    (r) => crystalSpike(0.22, 2.8 + r() * 1.6, 4),
    0x2b2640,
    0x4f43a0,
  );
  scatter(kit, ringPlacements(kit.rng, 10, 23.5, 1.4), (r) => boulder(0.3 + r() * 0.3), 0x241f36);
  kit.add(new BoxGeometry(2.6, 3.6, 0.3).translate(0, 1.8, -22), 0x1d1930, 0x4f43a0);
}

/** 9. Umbrinoth - summoned over Sonya's grave; the cell burns infernal, chained to a greater demon's altar. */
function dressUmbrinothCell(kit: Scenery): void {
  prisonBars(kit, 0xd65a2a);
  kit.floor(0x1c0f0a, 0xd6612a, 0x2b1510, (c) => {
    glow(c, 8, "#ff8a3f66", "#1c0f0a00");
    cracks(c, kit.rng, 12, 3, 17, "#ff7a3399", 0.06);
    ring(c, 9.5, 0.1, "#ffb06688");
    for (let i = 0; i < 6; i++) {
      ring(c, 13 + i * 0.4, 0.03, "#ff6a2a33");
    }
    speckle(c, kit.rng, 90, 4, 16, 0.08, "#ffd8a366", 0.35);
  });
  scatter(kit, ringPlacements(kit.rng, 9, 22, 1), (r) => pillarGeo(0.4, 3.5 + r() * 2, 6), 0x2c1812);
  [-1, 1].forEach((side) => kit.add(new ConeGeometry(0.9, 3, 4).translate(side * 6.4, 1.5, -21.5), 0x3a1b12, 0xff6a2a));
  kit.add(new BoxGeometry(4.2, 1.2, 2.4).translate(0, 0.6, -22.5), 0x2c1712, 0xd65a2a);
  scatter(
    kit,
    ringPlacements(kit.rng, 14, 19.5, 2),
    (r) => new OctahedronGeometry(0.3 + r() * 0.3, 0),
    0xffb066,
    0xff6a2a,
  );
}

// ---------------------------------------------------------------------------------------------------------------
// Dispatch, keyed by the boss name exactly as it appears in the Barrow Deeps guide data.
// ---------------------------------------------------------------------------------------------------------------

/** Dresses one Barrow Deeps encounter room. `boss` is the canonical name from the raid's guide data. */
export function barrow(kit: Scenery, boss: string): void {
  switch (boss) {
    case "Deepscar Matriarch":
    case "Chillhowl":
      return dressShimmeringCavern(kit);
    case "Elder Tangleclaw":
      return dressLairOfSeer(kit);
    case "Khalith the Dreadspinner":
    case "Broodweaver Arrax":
      return dressSilkenHollow(kit);
    case "Well of Sorrow":
      return dressWellOfSorrow(kit);
    case "Amethrax":
      return dressLucentGrotto(kit);
    case "Del'lynar Songwood":
      return dressPrisonOfDesire(kit);
    case "Ravus and Darlissa":
      return dressBetrayersCell(kit);
    case "Sonya Darkhallow":
      return dressEnfeeblementChamber(kit);
    case "Umbrinoth":
      return dressUmbrinothCell(kit);
    default:
      return dressLairOfSeer(kit);
  }
}
