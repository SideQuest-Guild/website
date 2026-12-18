// Lazy WebGL layer. The replay owns the clock, track cursors and input; nothing here advances on wall time.
import {
  BufferAttribute,
  BufferGeometry,
  Color,
  DirectionalLight,
  FogExp2,
  HemisphereLight,
  InstancedMesh,
  Line,
  LineBasicMaterial,
  Mesh,
  PerspectiveCamera,
  Scene,
  Texture,
  Vector3,
  WebGLRenderer,
  type Group,
  type Material,
} from "three";
import { ACTOR_RADIUS, buildRoom } from "./pull-room";
import { FIGURE_HEIGHT, makeFigure } from "./pull-figures";
import { projectPosition, sampleTrackAt, specClass, type ScreenPoint } from "./pull-review-helpers";
import type { Bounds } from "./pull-review-arena";
import type { PullTrack, PullUnit } from "./api";

const TRAIL_STEPS = 32;
type Role = "tank" | "healer";
type Actor = {
  index: number;
  unit: PullUnit;
  color: string;
  role?: Role;
  track: PullTrack[];
  cursor: number;
  position: ScreenPoint;
};

function release(root: Group | Scene) {
  const materials = new Set<Material>();
  const geometries = new Set<BufferGeometry>();
  root.traverse((child) => {
    if (!(child instanceof Mesh || child instanceof Line)) return;
    if (child instanceof InstancedMesh) child.dispose();
    geometries.add(child.geometry);
    if (Array.isArray(child.material)) for (const m of child.material) materials.add(m);
    else materials.add(child.material);
  });
  for (const g of geometries) g.dispose();
  for (const m of materials) {
    for (const value of Object.values(m)) if (value instanceof Texture) value.dispose();
    m.dispose();
  }
}

export class PullScene {
  private readonly scene = new Scene();
  private readonly camera = new PerspectiveCamera(44, 1, 0.2, 240);
  private readonly renderer: WebGLRenderer;
  private readonly figures = new Map<number, { group: Group; role?: Role }>();
  private readonly point = new Vector3();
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
  private readonly fadeLandmarks: (yaw: number) => void;

  constructor(context: WebGL2RenderingContext, raid: string, boss: string) {
    this.renderer = new WebGLRenderer({ canvas: context.canvas, context });
    this.renderer.setPixelRatio(Math.min(devicePixelRatio, 1.75));
    const ember = raid === "onyxias-lair";
    const sky = new Color(ember ? 0x311818 : raid === "hyjal-summit" ? 0x19363e : 0x101b32);
    this.scene.background = sky;
    this.fog = new FogExp2(sky, 0.007);
    this.scene.fog = this.fog;
    const key = new DirectionalLight(0xffebc4, 2.05);
    key.position.set(-20, 35, 16);
    const rim = new DirectionalLight(ember ? 0xff7539 : 0x8bdcff, 1.7);
    rim.position.set(10, 12, -28);
    const { group, orient } = buildRoom(raid, boss);
    this.fadeLandmarks = orient;
    this.scene.add(new HemisphereLight(0xd3e8ff, ember ? 0xb64932 : 0x725575, 1.8), key, rim, group);
    const colors = new BufferAttribute(new Float32Array((TRAIL_STEPS + 1) * 4), 4);
    for (let i = 0; i <= TRAIL_STEPS; i++) colors.setXYZW(i, 1, 1, 1, 1 - i / TRAIL_STEPS);
    this.trail.geometry.setAttribute("position", this.trailPoints);
    this.trail.geometry.setAttribute("color", colors);
    this.trail.frustumCulled = false;
    this.scene.add(this.trail);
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
    this.centerX = (bounds.minX + bounds.maxX) / 2;
    this.centerZ = (bounds.minY + bounds.maxY) / 2;
    this.scale = Math.min(1, (2 * ACTOR_RADIUS) / Math.hypot(bounds.maxX - bounds.minX, bounds.maxY - bounds.minY));
    this.fadeLandmarks(yaw);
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

  render(visible: Actor[], time: number, focus: number | null, follow: boolean, lastDeath?: ScreenPoint) {
    const subject = visible.find((u) => u.index === focus);
    const target = follow ? (subject?.position ?? lastDeath) : null;
    const x = target ? (target.x - this.centerX) * this.scale : 0;
    const z = target ? (target.y - this.centerZ) * this.scale : 0;
    const distance = Math.max(7, (target ? 16 : Math.max(49, 49 / this.camera.aspect)) / this.zoom);
    const arm = distance * Math.cos(this.pitch);
    this.camera.position.set(
      x + Math.sin(this.yaw) * arm,
      Math.sin(this.pitch) * distance,
      z + Math.cos(this.yaw) * arm,
    );
    this.camera.lookAt(x, target ? 1.5 : 0.7, z);
    this.camera.updateMatrixWorld();
    this.fog.density = 0.42 / Math.max(32, distance);
    this.trail.visible = !!subject;
    if (subject) this.trace(subject, time);
    for (const { group } of this.figures.values()) group.visible = false;
    const boss = visible.find((a) => a.unit.kind === "boss");
    for (const actor of visible) {
      const { index, unit, color, position, role } = actor;
      let figure = this.figures.get(index);
      if (!figure || figure.role !== role) {
        if (figure) {
          this.scene.remove(figure.group);
          release(figure.group);
        }
        figure = { group: makeFigure(unit.kind, color, specClass(unit.spec_id), role ?? null), role };
        this.figures.set(index, figure);
        this.scene.add(figure.group);
      }
      const group = figure.group;
      group.visible = true;
      group.position.set((position.x - this.centerX) * this.scale, 0, (position.y - this.centerZ) * this.scale);
      // Logs have no facing. Point the miniatures toward the boss, never infer a frontal attack from this.
      group.rotation.y =
        boss && boss !== actor ? Math.atan2(boss.position.x - position.x, boss.position.y - position.y) : 0;
    }
    this.renderer.render(this.scene, this.camera);
  }

  project(p: ScreenPoint, kind?: PullUnit["kind"]): ScreenPoint {
    const v = this.point
      .set((p.x - this.centerX) * this.scale, kind ? FIGURE_HEIGHT[kind] : 0, (p.y - this.centerZ) * this.scale)
      .project(this.camera);
    if (v.z < -1 || v.z > 1) return { x: -10000, y: -10000 };
    return { x: ((v.x + 1) * this.width) / 2, y: ((1 - v.y) * this.height) / 2 };
  }

  destroy() {
    release(this.scene);
    this.renderer.dispose();
  }
}
