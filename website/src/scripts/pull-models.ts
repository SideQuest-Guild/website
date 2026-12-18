// Vite hashes the arena URLs. Boss models come from the visitor's local file, never the guide viewer.
import {
  AnimationMixer,
  Box3,
  InstancedMesh,
  Line,
  Mesh,
  SkinnedMesh,
  Texture,
  type BufferGeometry,
  Group,
  LoadingManager,
  type Material,
  type Scene,
} from "three";
import { GLTFLoader, type GLTF } from "three/examples/jsm/loaders/GLTFLoader.js";
import type { PullSummary, PullTrack } from "./api";
import { GLIDE_MS } from "./pull-review-helpers";

const urls = import.meta.glob<string>("../assets/replay/*/arena.glb", {
  eager: true,
  query: "?url",
  import: "default",
});

export function release(root: Group | Scene) {
  const materials = new Set<Material>();
  const geometries = new Set<BufferGeometry>();
  const textures = new Set<Texture>();
  root.traverse((child) => {
    if (!(child instanceof Mesh || child instanceof Line)) return;
    if (child instanceof InstancedMesh) child.dispose();
    if (child instanceof SkinnedMesh) child.skeleton.dispose();
    geometries.add(child.geometry);
    if (Array.isArray(child.material)) for (const m of child.material) materials.add(m);
    else materials.add(child.material);
  });
  for (const g of geometries) g.dispose();
  for (const m of materials) {
    for (const value of Object.values(m)) if (value instanceof Texture) textures.add(value);
    m.dispose();
  }
  for (const texture of textures) {
    texture.dispose();
    if (typeof ImageBitmap !== "undefined" && texture.image instanceof ImageBitmap) texture.image.close();
  }
}

export async function loadArena(npc: number | null, signal: AbortSignal) {
  const url = urls[`../assets/replay/${npc}/arena.glb`];
  if (!url) return;
  try {
    const response = await fetch(url, { signal });
    if (!response.ok) return;
    const { scene } = await new GLTFLoader().parseAsync(await response.arrayBuffer(), "");
    if (!signal.aborted) return scene;
    release(scene);
  } catch {
    // A missing or damaged arena doesn't invalidate the combat tracks.
    return;
  }
}

export async function localBoss(file: File, index: number, summary: PullSummary) {
  if (file.size > 32 * 1024 * 1024) throw new Error("Model exceeds 32 MB");
  const data = await file.arrayBuffer();
  if (new DataView(data).getUint32(0, true) !== 0x46546c67) throw new Error("Expected GLB");
  const manager = new LoadingManager();
  manager.setURLModifier((url) => {
    if (!url.startsWith("blob:") && !url.startsWith("data:")) throw new Error("External resource");
    return url;
  });
  const loader = new GLTFLoader(manager);
  loader.register(({ json }) => {
    for (const rows of [json.buffers, json.images]) {
      if (rows?.some((row: { uri?: string }) => row.uri != null)) throw new Error("Embed all resources");
    }
    return { name: "embedded-only" };
  });
  const model = await loader.parseAsync(data, "");
  try {
    return new BossModel(model, index, summary);
  } catch (error) {
    release(model.scene);
    throw error;
  }
}

// Pair a wind-up with its completion, not two independent swings. Instant spells have only a success.
function castWindows(summary: PullSummary, index: number, duration: number) {
  const windows: { start: number; end: number; spell: number }[] = [];
  const events = [
    ...summary.enemy_casts.filter((c) => c.source === index),
    ...summary.interrupts.filter((i) => i.target === index),
  ].toSorted((a, b) => a.t - b.t);
  let pending: (typeof windows)[number] | undefined;
  for (const e of events) {
    if ("extra_spell_id" in e) {
      if (pending?.spell === e.extra_spell_id) {
        pending.end = e.t;
        pending = undefined;
      }
    } else if (e.event === "success" && pending?.spell === e.spell_id) {
      if (pending.start < e.t) pending.end = e.t;
      pending = undefined;
    } else {
      const span = { start: e.t, end: e.t + duration, spell: e.spell_id };
      windows.push(span);
      pending = e.event === "start" ? span : undefined;
    }
  }
  return windows;
}

export class BossModel {
  readonly group: Group;
  readonly index: number;
  readonly height: number;
  private readonly mixer: AnimationMixer;
  private readonly idle;
  private readonly walk;
  private readonly cast;
  private readonly windows;
  private cursor = 0;

  constructor(model: GLTF, index: number, summary: PullSummary) {
    // Keep the tracking transform outside the animated skeleton. Fit wide wings as well as tall models.
    const box = new Box3().setFromObject(model.scene, true);
    const h = box.max.y - box.min.y;
    const scale = Math.min(6.5 / h, 11 / (box.max.x - box.min.x), 11 / (box.max.z - box.min.z));
    if (!(h > 0 && scale > 0 && Number.isFinite(h * scale))) throw new Error("Empty model");
    this.group = new Group();
    const pivot = new Group();
    pivot.position.set(-(box.min.x + box.max.x) / 2, -box.min.y, -(box.min.z + box.max.z) / 2);
    pivot.add(model.scene);
    this.group.add(pivot);
    this.group.scale.setScalar(scale);
    this.index = index;
    this.height = h * scale;
    this.mixer = new AnimationMixer(model.scene);
    const action = (name: string) => {
      const clip = model.animations.find((a) => a.name.toLowerCase() === name && a.duration > 0);
      return clip && this.mixer.clipAction(clip).play();
    };
    this.idle = action("idle") ?? action("stand");
    this.walk = action("walk") ?? action("run");
    this.cast = action("cast") ?? action("spellcast");
    this.windows = this.cast ? castWindows(summary, index, this.cast.getClip().duration * 1000) : [];
  }

  // Set absolute clip time and evaluate once. No wall clock, accumulated deltas or stateful cross-fades.
  pose(time: number, track: PullTrack[], cursor: number, reducedMotion: boolean) {
    while (this.cursor < this.windows.length && this.windows[this.cursor]!.start <= time) this.cursor++;
    while (this.cursor && this.windows[this.cursor - 1]!.start > time) this.cursor--;
    const span = this.windows[this.cursor - 1];
    const current = track[cursor]!,
      next = track[cursor + 1];
    const moving =
      next &&
      time >= Math.max(current[0], next[0] - GLIDE_MS) &&
      Math.hypot(next[1] - current[1], next[2] - current[2]) > 0.05;
    const casting = !reducedMotion && span && time < span.end;
    const action = casting ? this.cast : !reducedMotion && moving && this.walk ? this.walk : this.idle;
    if (this.idle) this.idle.enabled = action === this.idle;
    if (this.walk) this.walk.enabled = action === this.walk;
    if (this.cast) this.cast.enabled = action === this.cast;
    if (action) {
      const duration = action.getClip().duration;
      action.time = casting
        ? (duration * (time - span.start)) / (span.end - span.start)
        : reducedMotion
          ? 0
          : (time / 1000) % duration;
    }
    this.mixer.update(0);
  }
}
