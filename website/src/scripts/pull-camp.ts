import {
  BoxGeometry,
  CatmullRomCurve3,
  ConeGeometry,
  CylinderGeometry,
  IcosahedronGeometry,
  TorusGeometry,
  Vector3,
  type BufferGeometry,
} from "three";
import type { Scenery } from "./pull-scenery";

// Lay each course across the tangent, so the cobbles turn with the road. Distances are in room units.
function road(c: CanvasRenderingContext2D, rng: () => number, points: [number, number][], loop = false) {
  const path = new CatmullRomCurve3(
    points.map(([x, z]) => new Vector3(x, 0, z)),
    loop,
  );
  const samples = path.getSpacedPoints(Math.ceil(path.getLength() / 0.38));
  c.beginPath();
  for (const p of samples) c.lineTo(p.x, p.z);
  for (const [width, color] of [
    [8, "#49391c29"],
    [6.8, "#49391c4a"],
    [5.8, "#4b39165c"],
    [4.8, "#4a391fad"],
    [4.1, "#61502d"],
  ] as const) {
    c.lineWidth = width;
    c.strokeStyle = color;
    c.stroke();
  }
  const stones = ["#ad9360", "#927944", "#ad995f", "#867141", "#b39d71", "#c5af72"];
  for (let i = 1; i < samples.length; i++) {
    const a = samples[i - 1]!,
      b = samples[i]!;
    c.save();
    c.translate((a.x + b.x) / 2, (a.z + b.z) / 2);
    c.rotate(Math.atan2(b.z - a.z, b.x - a.x));
    for (let z = -2.6 + rng() * 0.5; z < 2.5;) {
      const size = 0.36 + rng() * 0.34;
      z += size;
      if (Math.abs(z) > 1.9 && rng() < 0.43) continue;
      c.globalAlpha = Math.min(1, (2.85 - Math.abs(z)) * 0.85);
      const x = (rng() - 0.5) * 0.1;
      c.beginPath();
      c.roundRect(x - 0.17, z - size, 0.28 + rng() * 0.09, size - 0.04, 0.09);
      c.fillStyle = stones[Math.floor(rng() * stones.length)]!;
      c.fill();
      c.fillStyle = "#ffeeb146";
      c.fillRect(x - 0.13, z - size + 0.025, 0.21, 0.047);
    }
    c.restore();
  }
}

function tent({ add }: Scenery, angle: number) {
  const part = (geo: BufferGeometry, color: number) => add(geo.translate(0, 0, 20.3).rotateY(angle), color);
  const span = Math.PI * 1.74,
    start = Math.PI - span / 2;
  part(new CylinderGeometry(1.41, 2.12, 3.4, 12, 1, true, start + Math.PI, span).translate(0, 1.7, 0), 0x553660);
  part(new ConeGeometry(1.54, 1.65, 12).translate(0, 4.2, 0), 0x72437a);
  for (const [y, r] of [
    [0.16, 2.12],
    [3.28, 1.5],
  ] as const) {
    part(
      new CylinderGeometry(r - 0.02, r + 0.02, 0.19, 12, 1, true, start + Math.PI, span).translate(0, y, 0),
      0x9d5843,
    );
  }
  for (let i = 0; i <= 12; i += 2) {
    const a = start + Math.PI + (span * i) / 12;
    part(new CylinderGeometry(0.055, 0.085, 3.5, 5).rotateX(-0.205).translate(0, 1.7, 1.78).rotateY(a), 0x442131);
  }
  part(new CylinderGeometry(0.045, 0.095, 5.6, 6).translate(0, 2.8, 0), 0xbd8750);
  part(new TorusGeometry(0.37, 0.085, 5, 12, 1.55 * Math.PI).rotateZ(0.725 * Math.PI).translate(0, 5.75, 0), 0xe2c78c);
}

function arcade({ add, rng }: Scenery) {
  const stone = () => (rng() < 0.38 ? 0x877f71 : 0xafa993);
  const step = 0.316;
  for (let i = 0; i < 6; i++) {
    const a = 2.98 + i * step;
    const pier = (geo: BufferGeometry, y: number) => add(geo.translate(0, y, 22).rotateY(a), stone());
    for (let n = 0; n < (i === 5 ? 3 : 8); n++) pier(new CylinderGeometry(0.77, 0.8, 0.59, 8), 0.3 + n * 0.61);
    for (const y of i === 5 ? [0.28] : [0.28, 4.9]) pier(new BoxGeometry(2, 0.55, 2), y);
    if (i === 5) break;
    for (let j = i === 4 ? 11 : 0; j < 15; j++) {
      const arch = new BoxGeometry(0.72, 1 + (j === 7 ? 0.38 : 0), 1.42);
      arch
        .translate(0, 3.42, 0)
        .rotateZ(((j - 7) * Math.PI) / 15)
        .translate(0, 5.1, 21.73)
        .rotateY(a + step / 2);
      add(arch, stone());
    }
  }
}

function pine({ add, rng }: Scenery, angle: number, radius: number) {
  const h = 7 + rng() * 5,
    x = radius * Math.sin(angle),
    z = radius * Math.cos(angle);
  add(new CylinderGeometry(0.08, 0.43, h, 7).translate(x, h / 2, z), 0x563b26);
  for (let i = 0; i < 6; i++) {
    const r = 2.3 - i * 0.3,
      y = h * (0.31 + i * 0.12);
    for (let j = 0; j < 8; j++) {
      const a = ((j + i * 0.45) * Math.PI) / 4;
      const branch = new IcosahedronGeometry(1).scale(r * 0.38, 0.57, r * 0.68).rotateX(0.38 + rng() * 0.34);
      add(
        branch
          .translate(0, y + rng() * 0.5, r * 0.47)
          .rotateY(a)
          .translate(x, 0, z),
        rng() < 0.45 ? 0x475a22 : 0x2d451b,
      );
    }
  }
  add(new ConeGeometry(0.76, 2.6, 7).translate(x, h - 0.1, z), 0x5d7529);
}

export function battalion(kit: Scenery) {
  const { floor, rng, add } = kit;
  floor(0x38552a, 0x537036, 0x543627, (c) => {
    road(
      c,
      rng,
      [
        [-8, -6],
        [1, -9],
        [13, -8],
        [19, 1],
        [15, 12],
        [3, 17],
        [-8, 12],
        [-11, 4],
      ],
      true,
    );
    road(c, rng, [
      [-25, -2],
      [-17, -2],
      [-11, -3],
      [-7, -7],
    ]);
    road(c, rng, [
      [-5, 14],
      [-4, 20],
      [-6, 26],
    ]);
  });
  arcade(kit);
  for (const a of [1.99, 2.28, 4.97]) tent(kit, a);
  for (const a of [2.6, 2.8, 3.12, 3.43, 4.26, 5.34, 5.6, 0.43, 0.61]) pine(kit, a, 19 + rng() * 1.8);
  for (let i = 0; i < 60; i++) {
    const a = rng() * Math.PI * 2,
      r = 18.7 + rng() * 4.3;
    const rock = new IcosahedronGeometry(0.42 + rng() * 0.67)
      .scale(1, 0.58 + rng(), 1)
      .translate(0, 0.33, r)
      .rotateY(a);
    add(rock, i % 4 ? 0x66684d : 0xa77e28);
  }
  for (let i = 0; i < 4; i++)
    add(
      new BoxGeometry(4.5 - i * 0.64, 0.43, 4.5 - i * 0.64).translate(20, i * 0.43 + 0.22, 1),
      i % 2 ? 0x938a78 : 0xc0b799,
    );
  add(new CylinderGeometry(0.48, 1.2, 5.1, 6).translate(20, 4.25, 1), 0xbeb79c);
  add(new TorusGeometry(1.04, 0.18, 7, 16).translate(20, 7.52, 1), 0xb89957);
}
