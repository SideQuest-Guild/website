// North is -Z. Landmark placement is illustrative, not part of the combat log.
import { ConeGeometry, CylinderGeometry, DodecahedronGeometry, Group, IcosahedronGeometry, TorusGeometry } from "three";
import { barrow } from "./pull-barrow";
import { battalion } from "./pull-camp";
import type { CampPlan } from "./pull-camp-plan";
import { cutaway, scenery, type Scenery } from "./pull-scenery";
import { summit } from "./pull-summit";

export const ACTOR_RADIUS = 17;
const TAU = Math.PI * 2;

function lair({ floor, add, rng }: Scenery) {
  floor(0x322429, 0x965335, 0x502521, (c) => {
    // Cracked lava tubes: a diffuse hot seam beneath a broken, narrow crust.
    for (let i = 0; i < 19; i++) {
      c.rotate(TAU / 19);
      const path = new Path2D();
      let x = 0;
      path.moveTo(0, 24);
      const end = 5 + rng() * 12;
      for (let z = 24; z > end; z -= 0.65) {
        x += (rng() - 0.5) * 1.55;
        path.lineTo(x, z);
        if (rng() < 0.25) {
          path.lineTo(x + 1, z - 1);
          path.lineTo(x + 0.8, z - 1.5);
          path.moveTo(x, z);
        }
      }
      for (const [width, color] of [
        [1.4, "#e53b0918"],
        [0.7, "#ff320c38"],
        [0.19, "#1c1015"],
        [0.08, "#ff772e"],
        [0.035, "#ffdd88"],
      ] as const) {
        c.lineWidth = width;
        c.strokeStyle = color;
        c.stroke(path);
      }
    }
  });
  // Twin clutches in the side caves, with a low lip and fluted ribs around each opening.
  for (const side of [-1, 1]) {
    for (let i = 0; i < 4; i++) {
      add(
        new TorusGeometry(5.4 - i * 0.4, 0.48, 7, 23, Math.PI).rotateY(Math.PI / 2).translate(side * (19.8 + i), 0, 0),
        i % 2 ? 0x453139 : 0x715147,
      );
    }
    for (let n = 0; n < 22; n++) {
      const x = side * (18.1 + rng() * 4),
        z = (rng() - 0.5) * 8;
      const h = 0.65 + 0.48 * rng();
      add(
        new IcosahedronGeometry(0.6, 1)
          .scale(1, h * 1.65, 1)
          .rotateZ(rng() * 0.6 - 0.3)
          .translate(x, h * 0.68, z),
        n % 3 ? 0xa87247 : 0x54323a,
      );
    }
  }
  for (let i = 0; i < 108; i++) {
    const a = (i * TAU) / 108,
      r = 21 + 2 * rng();
    if (Math.abs(Math.cos(a)) < 0.26 || Math.cos(a) > 0.95) continue;
    const x = Math.sin(a) * r,
      z = Math.cos(a) * r,
      h = 1.6 + (1 - Math.cos(a)) * rng() * 5.2;
    add(
      new CylinderGeometry(0.8, 1.65, h, 6).rotateZ(0.26 * rng()).translate(x, h / 2 - 0.35, z),
      i % 2 ? 0x452d32 : 0x29212a,
    );
    add(new DodecahedronGeometry(0.65 + rng()).scale(1, 0.65, 1).translate(x * 0.89, 0.25, z * 0.89), 0x4b3032);
    if (i % 3 === 0)
      add(new ConeGeometry(0.35, h * 0.8, 4).translate(x * 0.92, h * 0.33, z * 0.92), 0x632308, 0xfa410f);
  }
  for (let i = 0; i < 5; i++) {
    const arch = new TorusGeometry(5.5 - i * 0.36, 0.55, 7, 32, Math.PI);
    add(arch.translate(0, 0, 19.6 + i), 0x443337);
  }
}

function practice({ floor, add }: Scenery) {
  floor(0x253143, 0x6186ac, 0x172235, (c) => {
    c.lineWidth = 0.06;
    c.strokeStyle = "#c4ddff99";
    for (const r of [5, 10, 15, 20]) {
      c.beginPath();
      c.arc(0, 0, r, 0, TAU);
      c.stroke();
    }
  });
  for (let i = 0; i < 8; i++) {
    const a = (TAU * i) / 8;
    add(new CylinderGeometry(0.52, 0.86, 3, 6).translate(21 * Math.sin(a), 1.5, 21 * Math.cos(a)), 0x65748e);
  }
}

export function buildRoom(raid: string, boss: string, arena?: Group, camp?: CampPlan) {
  const group = arena ?? new Group();
  if (!arena) {
    let seed = 42;
    for (const char of `${raid}:${boss}`) seed = (Math.imul(seed, 31) + char.charCodeAt(0)) >>> 0;
    const rng = () => (seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0) / 4294967296;
    if (camp) {
      battalion(group, rng, camp);
      return { group, orient: cutaway(group) };
    }
    const grass =
      raid === "hyjal-summit" &&
      ["Ancient of Decay", "Sylvestris Dusksong", "Elder Minderel", "Council of Thorns"].includes(boss);
    scenery(group, rng, grass, (kit) => {
      switch (raid) {
        case "barrow-deeps":
          return barrow(kit, boss);
        case "hyjal-summit":
          return summit(kit, boss);
        case "onyxias-lair":
          return lair(kit);
        default:
          return practice(kit);
      }
    });
  }
  return { group, orient: cutaway(group) };
}
