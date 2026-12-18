import assert from "node:assert/strict";
import test from "node:test";
import { DAY } from "./terminal-data.ts";
import { gameEvents } from "./terminal-events.ts";

const opening = Date.parse("2026-12-09T23:00Z") / 1000;
const reset = Date.parse("2026-12-15T15:00Z") / 1000;

test("daily buckets show the raid opening only once the snapshot reaches the unlock", () => {
  const day = Math.floor(opening / DAY) * DAY;
  assert.deepEqual(gameEvents(day - DAY, day, true, opening - 1), []);
  assert.equal(gameEvents(day, day, true, opening)[0]?.title, "Raids open");
  assert.deepEqual(gameEvents(day - DAY, day - DAY, true, opening), []);
  assert.deepEqual(gameEvents(opening + 1, opening + DAY, false, opening + DAY), []);
  assert.equal(gameEvents(opening - DAY, opening, false, opening)[0]?.at, opening);
});

const titles = (start: number, end: number) => gameEvents(start, end, false, end).map((e) => e.title);

test("the holiday date spans hourly windows and can share a day with a timed reset", () => {
  const midnight = reset - 15 * 3600;
  assert.deepEqual(titles(midnight + 3600, reset - 1), ["Winter Veil begins"]);
  assert.deepEqual(titles(reset, reset + 3600), ["Winter Veil begins", "US raid reset"]);
  assert.deepEqual(titles(midnight + DAY, midnight + 2 * DAY), []);
});

test("no raid resets before release; later ranges start with the first reset inside the window", () => {
  const end = reset + 21 * DAY;
  const resets = (start: number) =>
    gameEvents(start, end, false, end)
      .filter((e) => e.kind === "reset")
      .map((e) => e.at);
  assert.deepEqual(resets(opening - 28 * DAY), [reset, reset + 7 * DAY, reset + 14 * DAY, end]);
  assert.deepEqual(resets(reset + 7 * DAY + 1), [reset + 14 * DAY, end]);
});
