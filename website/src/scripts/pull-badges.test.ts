import assert from "node:assert/strict";
import { test } from "node:test";
import { BadgeLayout, type Marker } from "./pull-badges.ts";

function stack(count: number, x = 300, y = 200) {
  return Array.from({ length: count }, (_, index) => ({ index, x, y }));
}

const distance = (a: Marker, b: Marker) => Math.hypot(a.x - b.x, a.y - b.y);

function checkTargets(markers: Marker[]) {
  for (const m of markers) {
    assert.ok(m.x >= 13 && m.x <= 587 && m.y >= 13 && m.y <= 387);
    for (const other of markers) {
      if (other !== m) assert.ok(distance(m, other) >= 22, `${m.index} overlaps ${other.index}`);
    }
  }
}

test("a packed raid stays clickable as a player moves back and forth across the collision threshold", () => {
  const layout = new BadgeLayout();
  let previous: Marker[] = [];
  for (let t = 0; t < 120; t++) {
    const markers = stack(41);
    markers[1]!.x += t % 2 ? 23.9 : 24.1;
    const redraw = structuredClone(markers);
    layout.place(markers, 600, 400, t * 16);
    checkTargets(markers);
    for (const last of previous) assert.ok(distance(last, markers[last.index]!) < 4, `jump by ${last.index}`);
    layout.place(redraw, 600, 400, t * 16);
    assert.deepEqual(redraw, markers, "hover must not move paused targets");
    previous = markers;
  }
});

test("a missing player doesn't reshuffle the stack and a returning player takes a free spot", () => {
  const layout = new BadgeLayout();
  const initial = stack(30, 5, 200);
  layout.place(initial, 600, 400, 0);
  checkTargets(initial);
  const remaining = stack(30, 5, 200).slice(1);
  layout.place(remaining, 600, 400, 16);
  for (const m of remaining) assert.ok(distance(m, initial[m.index]!) < 4);
  const restored = stack(30, 5, 200);
  layout.place(restored, 600, 400, 32);
  checkTargets(restored);
  for (const m of remaining) assert.ok(distance(m, restored[m.index]!) < 4);
  layout.reset();
  const reset = stack(30, 5, 200);
  layout.place(reset, 600, 400, 32);
  assert.deepEqual(reset, initial);
});

test("players crossing head-on separate and recover their own positions", () => {
  const layout = new BadgeLayout();
  let previous: Marker[] = [];
  for (let t = 0; t <= 160; t++) {
    const markers = stack(2);
    markers[0]!.x += Math.min(100, t * 2) - 50;
    markers[1]!.x -= Math.min(100, t * 2) - 50;
    layout.place(markers, 600, 400, t * 16);
    checkTargets(markers);
    for (const last of previous) assert.ok(distance(last, markers[last.index]!) < 6);
    previous = markers;
  }
  assert.deepEqual(
    previous.map(({ x, y }) => [x, y]),
    [
      [350, 200],
      [250, 200],
    ],
  );
});
