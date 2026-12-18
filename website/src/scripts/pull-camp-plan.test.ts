import assert from "node:assert/strict";
import { test } from "node:test";
import { campFrame } from "./pull-camp-plan.ts";

const bounds = { minX: 13, maxX: 75, minY: -45, maxY: 9 };
const starts = new Map([
  ["Basaltus", { x: 22.5, y: -45 }],
  ["Astraea", { x: 72.5, y: -43 }],
  ["Vaelorian", { x: 50.4, y: -17.8 }],
]);

test("the three commanders anchor the road independently of where the raid stacks", () => {
  const frame = campFrame(bounds, starts);
  assert.deepEqual(frame, { x: 50, y: -20, scale: 0.5 });
  assert.deepEqual(campFrame({ ...bounds, minX: 20, maxY: 0 }, starts), frame);
});

test("missing, stacked or already moving commanders cannot move the camp off the pull", () => {
  for (const positions of [
    new Map(),
    new Map(starts).set("Astraea", starts.get("Basaltus")!),
    new Map(starts).set("Vaelorian", { x: 32, y: 2 }),
  ]) {
    const frame = campFrame(bounds, positions);
    assert.deepEqual(frame, { x: 44, y: -18, scale: 30 / 54 });
  }
});

test("a distant track stays on the map even if all three commanders match", () => {
  const { x, scale } = campFrame({ ...bounds, maxX: 210 }, starts);
  assert.ok((210 - x) * scale <= 24 && (x - bounds.minX) * scale <= 24);
});
