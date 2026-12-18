// Lazy WebGL layer. The replay owns the clock, track cursors and input; nothing here advances on wall time.
import {
  BufferAttribute,
  BufferGeometry,
  CanvasTexture,
  Color,
  DirectionalLight,
  FogExp2,
  HemisphereLight,
  Line,
  LineBasicMaterial,
  Mesh,
  MeshBasicMaterial,
  PerspectiveCamera,
  PlaneGeometry,
  SRGBColorSpace,
  Scene,
  Vector3,
  WebGLRenderer,
  type Group,
} from "three";
import { ACTOR_RADIUS, buildRoom } from "./pull-room";
import { loadArena, localBoss, release, type BossModel } from "./pull-models";
import { POOL_RADIUS, poolArt } from "./pull-effects";
import { projectPosition, sampleTrackAt, type ScreenPoint } from "./pull-review-helpers";
import type { Bounds } from "./pull-review-arena";
import type { CampPlan } from "./pull-camp-plan";
import type { PullSummary, PullTrack, PullUnit } from "./api";

const TRAIL_STEPS = 32;
type Actor = {
  index: number;
  unit: PullUnit;
  color: string;
  track: PullTrack[];
  cursor: number;
  position: ScreenPoint;
};

export class PullScene {
  readonly caption: string;
  private readonly models = new Map<number, BossModel>();
  private disposed = false;
  private readonly arena?: Group;
  private readonly key = new DirectionalLight(0xffebc4, 2.05);
  private readonly scene = new Scene();
  private readonly camera = new PerspectiveCamera(44, 1, 0.2, 240);
  private readonly renderer: WebGLRenderer;
  private readonly point = new Vector3();
  private readonly pools: Mesh<PlaneGeometry, MeshBasicMaterial>[] = [];
  private readonly trailPoints = new BufferAttribute(new Float32Array((TRAIL_STEPS + 1) * 3), 3);
  private readonly trail = new Line(
    new BufferGeometry(),
    new LineBasicMaterial({ transparent: true, vertexColors: true, depthWrite: false }),
  );
  private width = 0;
  private height = 0;
  private centerX = 0;
  private centerZ = 0;
  private scale = 1;
  private yaw = 0;
  private pitch = 0;
  private zoom = 1;
  private readonly fog: FogExp2;
  private readonly fadeLandmarks: (yaw: number, fade: number) => void;

  static async create(
    context: WebGL2RenderingContext,
    raid: string,
    boss: string,
    npc: number | null,
    summary: PullSummary,
    signal: AbortSignal,
    camp?: CampPlan,
  ) {
    const arena = await loadArena(npc, signal);
    if (signal.aborted) return null;
    return new PullScene(context, raid, boss, arena, summary, arena ? undefined : camp);
  }

  private constructor(
    context: WebGL2RenderingContext,
    raid: string,
    boss: string,
    arena: Group | undefined,
    private readonly summary: PullSummary,
    private readonly camp?: CampPlan,
  ) {
    this.arena = arena;
    this.caption = camp
      ? "Battalion camp · Approximate placement"
      : arena
        ? arena.userData.worldOrigin
          ? "Mapped terrain"
          : "Illustrative terrain"
        : raid
          ? "Illustrative room"
          : "Practice arena";
    this.renderer = new WebGLRenderer({ canvas: context.canvas, context });
    this.renderer.setPixelRatio(Math.min(devicePixelRatio, 1.75));
    const ember = raid === "onyxias-lair";
    const sky = new Color(ember ? 0x180f14 : 0x09131e);
    this.scene.background = sky;
    this.fog = new FogExp2(sky, 0.007);
    this.scene.fog = this.fog;
    const key = this.key;
    key.position.set(-20, 35, 16);
    const { group, orient } = buildRoom(raid, boss, arena, camp);
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.autoUpdate = false;
    this.renderer.shadowMap.needsUpdate = true;
    key.castShadow = true;
    key.shadow.mapSize.set(1024, 1024);
    Object.assign(key.shadow.camera, { left: -26, right: 26, top: 26, bottom: -26, near: 1, far: 80 });
    key.shadow.camera.updateProjectionMatrix();
    key.shadow.normalBias = 0.04;
    group.traverse((child) => {
      if (!(child instanceof Mesh)) return;
      child.receiveShadow = true;
      child.castShadow = child.name.startsWith("Rim") || !!child.parent?.name.startsWith("Rim");
      if (child.material.map)
        child.material.map.anisotropy = Math.min(4, this.renderer.capabilities.getMaxAnisotropy());
    });
    const rim = new DirectionalLight(ember ? 0xff7539 : 0x8bdcff, 1.7);
    rim.position.set(10, 12, -28);
    this.fadeLandmarks = orient;
    this.scene.add(new HemisphereLight(0xd3e8ff, ember ? 0xb64932 : 0x725575, 1.8), key, rim, group);
    const colors = new BufferAttribute(new Float32Array((TRAIL_STEPS + 1) * 4), 4);
    for (let i = 0; i <= TRAIL_STEPS; i++) colors.setXYZW(i, 1, 1, 1, 1 - i / TRAIL_STEPS);
    this.trail.geometry.setAttribute("position", this.trailPoints);
    this.trail.geometry.setAttribute("color", colors);
    this.trail.frustumCulled = false;
    this.scene.add(this.trail);
  }

  async useModel(file: File, index: number) {
    const model = await localBoss(file, index, this.summary);
    if (this.disposed) {
      release(model.group);
      return;
    }
    model.group.traverse((node) => {
      if (node instanceof Mesh) node.castShadow = true;
    });
    this.clearModel(index);
    this.models.set(index, model);
    this.scene.add(model.group);
  }

  clearModel(index: number) {
    const model = this.models.get(index);
    if (!model) return;
    this.scene.remove(model.group);
    release(model.group);
    this.models.delete(index);
    this.renderer.shadowMap.needsUpdate = true;
  }

  hasModel(index: number) {
    return this.models.has(index);
  }

  frame(
    bounds: Bounds,
    width: number,
    height: number,
    yaw: number,
    pitch: number,
    zoom: number,
    panX: number,
    panY: number,
  ) {
    if (width !== this.width || height !== this.height) {
      this.width = width;
      this.height = height;
      this.renderer.setSize(width, height, false);
    }
    // Fit the bounding circle, not the current actors. A seek or death must never change the yard scale.
    this.centerX = this.camp?.x ?? (bounds.minX + bounds.maxX) / 2;
    this.centerZ = this.camp?.y ?? (bounds.minY + bounds.maxY) / 2;
    this.scale =
      this.camp?.scale ??
      Math.min(1, (2 * ACTOR_RADIUS) / Math.hypot(bounds.maxX - bounds.minX, bounds.maxY - bounds.minY));
    // Surveyed GLBs use a level, north-up yard grid and a combat-log origin in scene extras.
    // Illustrative rooms omit it and fit the entire pull within the clearing instead.
    const origin = this.arena?.userData.worldOrigin;
    if (this.arena && origin) {
      const p = projectPosition(origin[0], origin[1]);
      this.arena.scale.setScalar(this.scale);
      this.arena.position.set((p.x - this.centerX) * this.scale, 0, (p.y - this.centerZ) * this.scale);
    }
    // Keep the southern tents and gate visible from above; cut away at shallow angles.
    this.fadeLandmarks(yaw, this.camp ? Math.max(0, Math.min(1, (1.16 - pitch) / 0.45)) : 1);
    this.yaw = yaw;
    this.pitch = pitch;
    this.zoom = zoom;
    this.camera.setViewOffset(width, height, -panX, -panY, width, height);
  }

  private trace(actor: Actor, time: number) {
    let cursor = actor.cursor;
    let count = 0;
    for (let i = 0; i <= TRAIL_STEPS; i++) {
      const sample = sampleTrackAt(actor.track, cursor, time - i * 125);
      if (!sample.sample) break;
      cursor = sample.cursor;
      const p = projectPosition(sample.sample.x, sample.sample.y);
      this.trailPoints.setXYZ(count++, (p.x - this.centerX) * this.scale, 0.09, (p.y - this.centerZ) * this.scale);
    }
    this.trailPoints.needsUpdate = true;
    this.trail.geometry.setDrawRange(0, count);
    this.trail.material.color.set(actor.color);
  }

  // Reuse the largest simultaneous set. Depth testing keeps the stain beneath the figures and trail.
  private placePools(sites: ScreenPoint[]) {
    for (let i = sites.length; i < this.pools.length; i++) this.pools[i]!.visible = false;
    for (const [i, site] of sites.entries()) {
      let pool = this.pools[i];
      if (!pool) {
        if (this.pools[0]) pool = this.pools[0].clone();
        else {
          const map = new CanvasTexture(poolArt());
          map.colorSpace = SRGBColorSpace;
          pool = new Mesh(new PlaneGeometry(), new MeshBasicMaterial({ map, transparent: true, depthWrite: false }));
          pool.rotation.x = -Math.PI / 2;
          pool.renderOrder = -1;
        }
        this.scene.add(pool);
        this.pools.push(pool);
      }
      pool.visible = true;
      pool.scale.setScalar(2 * POOL_RADIUS * this.scale);
      pool.position.set((site.x - this.centerX) * this.scale, 0.035, (site.y - this.centerZ) * this.scale);
    }
  }

  render(
    visible: Actor[],
    time: number,
    focus: number | null,
    follow: boolean,
    pools: ScreenPoint[],
    reducedMotion: boolean,
    lastDeath?: ScreenPoint,
  ) {
    if (pools.length || this.pools.length) this.placePools(pools);
    const subject = visible.find((u) => u.index === focus);
    const target = follow ? (subject?.position ?? lastDeath) : null;
    const x = target ? (target.x - this.centerX) * this.scale : 0;
    const z = target ? (target.y - this.centerZ) * this.scale : 0;
    const overview = this.camp ? Math.max(53, 68 / this.camera.aspect) : Math.max(54, 62 / this.camera.aspect);
    const distance = Math.max(7, (target ? 16 : overview) / this.zoom);
    const arm = distance * Math.cos(this.pitch);
    this.camera.position.set(
      x + Math.sin(this.yaw) * arm,
      Math.sin(this.pitch) * distance,
      z + Math.cos(this.yaw) * arm,
    );
    const targetHeight = subject && subject.unit.kind === "boss" ? this.figureHeight(subject) / 2 : 1.5;
    this.camera.lookAt(x, target ? targetHeight : 0.7, z);
    this.camera.updateMatrixWorld();
    this.fog.density = 0.42 / Math.max(32, distance);
    this.trail.visible = !!subject;
    if (subject) this.trace(subject, time);
    if (this.models.size) {
      this.renderer.shadowMap.needsUpdate = true;
      for (const { group } of this.models.values()) group.visible = false;
      for (const actor of visible) {
        const model = this.models.get(actor.index);
        if (!model) continue;
        model.pose(time, actor.track, actor.cursor, reducedMotion);
        model.group.visible = true;
        model.group.position.set(
          (actor.position.x - this.centerX) * this.scale,
          0,
          (actor.position.y - this.centerZ) * this.scale,
        );
      }
    }
    this.renderer.render(this.scene, this.camera);
  }

  private figureHeight(actor: Actor) {
    return this.models.get(actor.index)?.height ?? 0;
  }

  project(p: ScreenPoint, actor?: Actor): ScreenPoint {
    const v = this.point
      .set((p.x - this.centerX) * this.scale, actor ? this.figureHeight(actor) : 0, (p.y - this.centerZ) * this.scale)
      .project(this.camera);
    if (v.z < -1 || v.z > 1) return { x: -10000, y: -10000 };
    return { x: ((v.x + 1) * this.width) / 2, y: ((1 - v.y) * this.height) / 2 };
  }

  destroy() {
    this.disposed = true;
    release(this.scene);
    this.key.shadow.dispose();
    this.renderer.dispose();
  }
}
