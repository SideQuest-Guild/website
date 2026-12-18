import {
  BufferGeometry,
  CanvasTexture,
  CircleGeometry,
  Color,
  CylinderGeometry,
  DoubleSide,
  Float32BufferAttribute,
  Group,
  Mesh,
  MeshBasicMaterial,
  MeshStandardMaterial,
  SRGBColorSpace,
  Vector3,
  type Material,
} from "three";

const TAU = Math.PI * 2;
const SECTORS = 16;
const RADIUS = 24;
type Paint = (c: CanvasRenderingContext2D) => void;
export type Scenery = {
  rng: () => number;
  floor: (base: number, accent: number, rim: number, paint?: Paint) => void;
  add: (geometry: BufferGeometry, color: number, glow?: number) => void;
};

// The top of the cutaway maps one-to-one to the room. Paint in world X/Z, with north at the top.
function ground(rng: () => number, base: number, accent: number, grass: boolean, paint?: Paint) {
  const tile = document.createElement("canvas");
  tile.width = tile.height = 1024;
  const c = tile.getContext("2d")!;
  const stone = new Color(base),
    tint = new Color(accent),
    tone = new Color();
  c.fillStyle = `#${stone.getHexString()}`;
  c.fillRect(0, 0, 1024, 1024);
  if (!grass) {
    const row = (y: number) =>
      Array.from({ length: 37 }, (_, i) => ({ x: (i - 1 + rng() * 0.58) * 31, y: y + rng() * 12 }));
    let prev = row(-20);
    for (let y = 2; y < 1050; y += 23) {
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
        tone.copy(stone).lerp(tint, 0.025 + rng() * 0.13);
        c.fillStyle = `#${tone.getHexString()}`;
        c.fill();
        c.strokeStyle = "#08091870";
        c.lineWidth = 1.8;
        c.stroke();
        c.beginPath();
        c.moveTo(a.x + 1, a.y + 1);
        c.lineTo(b.x - 1, b.y + 1);
        c.lineWidth = 1;
        c.strokeStyle = "#fff5cf33";
        c.stroke();
      }
      prev = next;
    }
  }
  // Layer differently scaled patches of leaf litter, grass or mineral deposits before the road/inlay.
  const mineral = `#${tint.getHexString()}`;
  const patches = ["#1e301a", "#b39955", "#70944a", "#344526"];
  for (const size of [160, 64, 21]) {
    for (let n = 0; n < 2200000 / (size * size); n++) {
      const x = rng() * 1024,
        y = rng() * 1024;
      const color = grass ? patches[n % 4]! : n % 2 ? "#17121d" : mineral;
      const wash = c.createRadialGradient(x, y, 0, x, y, size);
      wash.addColorStop(0, color + (grass ? "50" : "17"));
      wash.addColorStop(1, color + "00");
      c.fillStyle = wash;
      c.fillRect(x - size, y - size, size * 2, size * 2);
    }
  }
  if (grass) {
    for (const color of ["#b8b86148", "#13270c6b", "#aac77259"]) {
      c.strokeStyle = color;
      c.beginPath();
      for (let i = 0; i < 17000; i++) {
        const x = rng() * 1024,
          y = rng() * 1024;
        c.moveTo(x, y);
        c.lineTo(x + rng() * 5 - 2.5, y - rng() * 5);
      }
      c.stroke();
    }
  }
  c.save();
  c.translate(512, 512);
  c.scale(512 / RADIUS, 512 / RADIUS);
  paint?.(c);
  c.restore();
  const shade = c.createRadialGradient(512, 512, 150, 512, 512, 512);
  shade.addColorStop(0, "#fff5d508");
  shade.addColorStop(0.6, "#0d091609");
  shade.addColorStop(1, "#080710aa");
  c.fillStyle = shade;
  c.fillRect(0, 0, 1024, 1024);
  const image = c.getImageData(0, 0, 1024, 1024);
  const pixels = image.data;
  for (let i = 0; i < pixels.length; i += 4) {
    const grain = (rng() - 0.5) * (grass ? 44 : 23);
    pixels[i] = pixels[i]! + grain;
    pixels[i + 1] = pixels[i + 1]! + grain;
    pixels[i + 2] = pixels[i + 2]! + grain;
  }
  c.putImageData(image, 0, 0);
  const map = new CanvasTexture(tile);
  map.colorSpace = SRGBColorSpace;
  return map;
}

// Batch by direction rather than by prop. A sector can fade out of the camera's way without
// redrawing hundreds of separate stones, leaves or columns on every frame.
export function scenery(group: Group, rng: () => number, grass: boolean, dress: (kit: Scenery) => void) {
  type Batch = { positions: number[]; colors: number[]; indices: number[] };
  const batches = new Map<number, Batch>();
  const center = new Vector3(),
    color = new Color(),
    light = new Color();
  dress({
    rng,
    floor(base, accent, rim, paint) {
      const map = ground(rng, base, accent, grass, paint);
      const top = new Mesh(
        new CircleGeometry(RADIUS, 128).rotateX(-Math.PI / 2),
        new MeshStandardMaterial({ map, roughness: 0.95 }),
      );
      const wall = new CylinderGeometry(RADIUS, RADIUS - 0.8, 3, 128, 1, true).translate(0, -1.5, 0);
      const colors = [];
      for (let i = 0; i < wall.attributes.position!.count; i++) {
        color.setHex(rim).multiplyScalar(i < 129 ? 0.8 : 0.07);
        colors.push(color.r, color.g, color.b);
      }
      wall.setAttribute("color", new Float32BufferAttribute(colors, 3));
      group.add(top, new Mesh(wall, new MeshStandardMaterial({ vertexColors: true })));
    },
    add(geometry, hex, glow) {
      geometry.computeBoundingBox();
      geometry.boundingBox!.getCenter(center);
      const sector = (Math.round((Math.atan2(center.x, center.z) * SECTORS) / TAU) + SECTORS) % SECTORS;
      const key = glow ? sector + SECTORS : sector;
      let batch = batches.get(key);
      if (!batch) {
        batch = { positions: [], colors: [], indices: [] };
        batches.set(key, batch);
      }
      const pos = geometry.getAttribute("position"),
        index = geometry.index;
      const offset = batch.positions.length / 3;
      color.setHex(hex);
      if (glow) color.add(light.setHex(glow).multiplyScalar(0.8));
      for (let i = 0; i < pos.count; i++) {
        batch.positions.push(pos.getX(i), pos.getY(i), pos.getZ(i));
        batch.colors.push(color.r, color.g, color.b);
      }
      for (let i = 0; i < (index?.count ?? pos.count); i++) batch.indices.push(offset + (index ? index.getX(i) : i));
    },
  });
  for (const [key, batch] of batches) {
    const geometry = new BufferGeometry();
    geometry.setAttribute("position", new Float32BufferAttribute(batch.positions, 3));
    geometry.setAttribute("color", new Float32BufferAttribute(batch.colors, 3));
    geometry.setIndex(batch.indices);
    const options = { vertexColors: true, side: DoubleSide };
    const material =
      key >= SECTORS ? new MeshBasicMaterial(options) : new MeshStandardMaterial({ ...options, flatShading: true });
    material.forceSinglePass = true;
    const mesh = new Mesh(geometry, material);
    mesh.name = `Rim${key}`;
    mesh.userData.bearing = ((key % SECTORS) * TAU) / SECTORS;
    group.add(mesh);
  }
}

// Imported groups pivot at their landmark. A material shared between several glTF groups
// must fade independently, while generated sectors already own their materials.
export function cutaway(group: Group) {
  const foreground: { material: Material; bearing: number }[] = [];
  group.updateMatrixWorld();
  group.traverse((node) => {
    if (!node.name.startsWith("Rim")) return;
    const { elements } = node.matrixWorld;
    const bearing = node.userData.bearing ?? Math.atan2(elements[12]!, elements[14]!);
    const materials = new Map<Material, Material>();
    function fade(source: Material) {
      let material = materials.get(source);
      if (!material) {
        material = node.userData.bearing == null ? source.clone() : source;
        material.transparent = true;
        materials.set(source, material);
        foreground.push({ material, bearing });
      }
      return material;
    }
    node.traverse((child) => {
      if (child instanceof Mesh)
        child.material = Array.isArray(child.material) ? child.material.map(fade) : fade(child.material);
    });
  });
  let lastYaw: number | undefined, lastFade: number | undefined;
  return (yaw: number, fade = 1) => {
    if (yaw === lastYaw && fade === lastFade) return;
    lastYaw = yaw;
    lastFade = fade;
    for (const { material, bearing } of foreground) {
      const near = fade * Math.min(1, Math.max(0, (Math.cos(bearing - yaw) - 0.36) / 0.4));
      material.opacity = 1 - near * 0.95;
      material.depthWrite = !near;
    }
  };
}
