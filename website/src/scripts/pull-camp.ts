import {
  BoxGeometry,
  CanvasTexture,
  ConeGeometry,
  CylinderGeometry,
  IcosahedronGeometry,
  Mesh,
  MeshStandardMaterial,
  PlaneGeometry,
  SRGBColorSpace,
  TorusGeometry,
  type BufferGeometry,
  type Group,
} from "three";
import { CAMP_DEPTH, CAMP_WIDTH, groves, tents, type CampPlan } from "./pull-camp-plan";
import { scenery, type Scenery } from "./pull-scenery";

function tent({ add }: Scenery, x: number, z: number, angle: number, radius: number) {
  const part = (geo: BufferGeometry, color: number) =>
    add(geo.scale(radius, radius, radius).rotateY(angle).translate(x, 0, z), color);
  const start = 0.44,
    span = 2 * Math.PI - 2 * start;
  part(new CylinderGeometry(0.7, 1, 1.25, 12, 1, true, start, span).translate(0, 0.625, 0), 0x392041);
  part(new ConeGeometry(0.8, 1.1, 12).translate(0, 1.8, 0), 0x613666);
  for (const [y, r] of [
    [0.1, 1],
    [1.23, 0.73],
  ] as const) {
    part(new CylinderGeometry(r - 0.015, r, 0.105, 12, 1, true, start, span).translate(0, y, 0), 0xa46e45);
  }
  for (let i = 0; i <= 12; i += 2) {
    const a = start + (span * i) / 12;
    part(new CylinderGeometry(0.027, 0.045, 1.31, 5).rotateX(-0.235).translate(0, 0.63, 0.855).rotateY(a), 0x916042);
    part(new CylinderGeometry(0.018, 0.037, 1.36, 5).rotateX(-0.62).translate(0, 1.8, 0.39).rotateY(a), 0x946373);
  }
  part(new CylinderGeometry(0.025, 0.06, 2.6, 6).translate(0, 1.3, 0), 0xbd8750);
  part(new TorusGeometry(0.18, 0.04, 5, 12, 1.55 * Math.PI).rotateZ(0.725 * Math.PI).translate(0, 2.62, 0), 0xe2c78c);
}

function monument({ add }: Scenery) {
  const stone = (geo: BufferGeometry, color = 0xb4b09b) => add(geo.translate(0.35, 0, -5.3), color);
  for (let i = 0; i < 3; i++)
    stone(
      new BoxGeometry(3.3 - i * 0.37, 0.24, 4.1 - i * 0.37).translate(0, 0.12 + i * 0.24, 0),
      i === 1 ? 0x817f6d : 0xbcbba7,
    );
  // The carved figure faces the small tent and the south gate.
  stone(new CylinderGeometry(0.6, 1.15, 2.1, 10).translate(0, 1.73, 0), 0x959580);
  stone(new IcosahedronGeometry(1, 1).scale(0.98, 1.16, 0.62).translate(0, 3, 0));
  stone(new IcosahedronGeometry(0.53, 1).scale(0.9, 1.3, 1).translate(0, 4.19, 0.16), 0xd4d0bc);
  for (const side of [-1, 1]) {
    stone(new IcosahedronGeometry(0.66, 1).scale(1, 0.85, 1.1).translate(side * 0.89, 3.32, 0), 0x9a9984);
    stone(
      new CylinderGeometry(0.32, 0.25, 1.45, 8)
        .rotateZ(-side * 0.45)
        .rotateX(-0.54)
        .translate(side * 0.78, 2.73, 0.55),
    );
    for (let i = 0; i < 4; i++)
      stone(
        new ConeGeometry(0.28, 2.3, 6)
          .rotateZ(-side * (0.23 + i * 0.11))
          .translate(side * (0.42 + i * 0.21), 3.57 - i * 0.23, -0.56),
        0x838573,
      );
  }
  stone(new CylinderGeometry(0.09, 0.12, 2.75, 6).translate(0, 2.07, 1.05), 0x827458);
  stone(new BoxGeometry(1.46, 0.15, 0.23).translate(0, 2.49, 1.05), 0xaf9866);
}

function walls({ add, rng }: Scenery) {
  function span(x: number, z: number, length: number, rotation: number) {
    const part = (geo: BufferGeometry, color: number) => add(geo.rotateY(rotation).translate(x, 0, z), color);
    const count = Math.round(length / 2.4),
      width = length / count;
    for (let i = 0; i < count; i++) {
      const cx = (i + 0.5) * width - length / 2;
      const h = 1.5 + rng() * 0.24;
      part(new BoxGeometry(width - 0.025, h, 0.85).translate(cx, h / 2, 0), i % 2 ? 0x838575 : 0x757867);
      part(new BoxGeometry(width - 0.035, 0.27, 1.08).translate(cx, h, 0), 0xb9b7a2);
    }
    for (let i = 0; i <= 4; i++) {
      const cx = length * (i / 4 - 0.5);
      part(new BoxGeometry(1.33, 2.25, 1.4).translate(cx, 1.125, 0), 0x979682);
      part(new BoxGeometry(1.53, 0.29, 1.59).translate(cx, 2.26, 0), 0xcac5ad);
    }
  }
  // The south road ends at a broad stone threshold between two gateposts.
  span(-12.8, 16.3, 16.4, 0);
  span(13.2, 16.3, 17.2, 0);
  for (let i = 0; i < 3; i++) {
    add(new BoxGeometry(9.2, 0.22, 1.55 - i * 0.34).translate(0, 0.11 + i * 0.22, 16.5 + i * 0.17), 0x989886);
  }
  // Broken timber fence at the end of the eastern spur.
  for (const z of [-7.3, -5.7, -4.1]) {
    add(new CylinderGeometry(0.11, 0.16, 1.55, 6).translate(20 + (z + 5.7) * 0.56, 0.76, z), 0x54412d);
  }
  for (const y of [0.55, 1.08]) {
    add(new BoxGeometry(0.15, 0.19, 4.8).rotateX(0.14).rotateY(0.51).translate(20, y, -5.7), 0x866545);
  }
  for (const x of [-21, 21.8]) {
    span(x, -0.85, 34.3, Math.PI / 2);
    for (const [r, y, h] of [
      [3, 1.5, 3],
      [3.24, 3, 0.38],
      [2.86, 3.34, 0.38],
      [2.58, 3.61, 0.2],
    ] as const)
      add(new CylinderGeometry(r, r, h, 16).translate(x, y, 16.3), y === 3 ? 0xc8c4ac : 0x92937f);
    for (let i = 0; i < 5; i++)
      add(new BoxGeometry(0.13, 0.11, 4.8).rotateY((i * Math.PI) / 5).translate(x, 3.74, 16.3), 0xcac5ad);
    add(new CylinderGeometry(0.75, 1.1, 0.3, 10).translate(x, 3.9, 16.3), 0x737862);
  }
}

function trees({ add, rng }: Scenery) {
  for (const [x, z] of groves) {
    const h = 4.3 + rng() * 3.6;
    add(new CylinderGeometry(0.09, 0.34, h, 7).translate(x, h / 2, z), 0x543720);
    const autumn = (x < -9 && z > 0) || z < -12;
    for (let i = 0; i < 5; i++) {
      const r = 2.36 - i * 0.36,
        y = h * (0.35 + i * 0.14);
      for (let j = 0; j < 7; j++) {
        const a = ((j + i * 0.45) * Math.PI * 2) / 7;
        const branch = new IcosahedronGeometry(1).scale(r * 0.4, 0.54, r * 0.72).rotateX(0.26 + rng() * 0.4);
        add(
          branch
            .translate(0, y + rng() * 0.42, r * 0.47)
            .rotateY(a)
            .translate(x, 0, z),
          autumn ? (rng() < 0.5 ? 0x927321 : 0x696127) : rng() < 0.5 ? 0x305926 : 0x1a4626,
        );
      }
    }
    add(new ConeGeometry(0.78, 2.26, 7).translate(x, h, z), autumn ? 0xaa882b : 0x54782b);
  }
}

export function battalion(group: Group, rng: () => number, plan: CampPlan) {
  const map = new CanvasTexture(plan.image);
  map.colorSpace = SRGBColorSpace;
  group.add(
    new Mesh(
      new PlaneGeometry(CAMP_WIDTH, CAMP_DEPTH).rotateX(-Math.PI / 2),
      new MeshStandardMaterial({ map, roughness: 1 }),
    ),
    new Mesh(
      new BoxGeometry(CAMP_WIDTH, 1.8, CAMP_DEPTH).translate(0, -0.92, 0),
      new MeshStandardMaterial({ color: 0x463622 }),
    ),
  );
  scenery(group, rng, true, (kit) => {
    walls(kit);
    monument(kit);
    for (const [x, z, angle, r] of tents) tent(kit, x, z, angle, r);
    trees(kit);
  });
}
