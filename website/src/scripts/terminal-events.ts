import { LAUNCH } from "../config.ts";
import { DAY } from "./terminal-data.ts";

export type GameEvent = {
  at: number;
  title: string;
  detail: string;
  source: string;
  kind: "launch" | "holiday" | "reset";
};

const raids = "https://news.blizzard.com/en-us/article/24320506/world-of-warcraft-forever-raids-now-live";
const winter = "https://news.blizzard.com/en-us/article/24315750/the-festive-feast-of-winter-veil-fun-has-begun";
// Holiday hours vary by realm. Mark the date, not a made-up global opening time.
const calendar: GameEvent[] = [
  {
    at: Date.UTC(LAUNCH.year, LAUNCH.month - 1, LAUNCH.day, 23) / 1000,
    title: "Forever launch",
    detail: "World of Warcraft: Forever went live worldwide.",
    source: "https://news.blizzard.com/en-us/article/24315820/world-of-warcraft-forever-now-live",
    kind: "launch",
  },
  {
    at: Date.parse("2026-12-09T23:00Z") / 1000,
    title: "Raids open",
    detail: "Barrow Deeps, Hyjal Summit and Onyxia’s Lair opened to level 60 players.",
    source: raids,
    kind: "launch",
  },
  {
    at: Date.parse("2026-12-15") / 1000,
    title: "Winter Veil begins",
    detail: "Holiday quests, winter clothing patterns and the Gingerbread Cookie and Egg Nog recipes became available.",
    source: winter,
    kind: "holiday",
  },
  {
    at: Date.parse("2026-12-25") / 1000,
    title: "Winter Veil gifts",
    detail: "Players could open Greatfather Winter’s presents under the tree.",
    source: winter,
    kind: "holiday",
  },
  {
    at: Date.parse("2027-01-02") / 1000,
    title: "Winter Veil ends",
    detail: "The Feast of Winter Veil ended.",
    source: winter,
    kind: "holiday",
  },
  {
    at: Date.parse("2027-02-04T23:00Z") / 1000,
    title: "Hardcore launch",
    detail: "The Hardcore ruleset opened on separate realms.",
    source:
      "https://news.blizzard.com/en-us/article/24319210/the-world-of-warcraft-forever-hardcore-ruleset-goes-live-february-4",
    kind: "launch",
  },
];

// Blizzard lists the Americas reset as Tuesday 07:00 PST. The first lockout started on a Wednesday.
const firstReset = Date.parse("2026-12-15T15:00Z") / 1000;
const week = 7 * DAY;

export function gameEvents(start: number, end: number, daily: boolean, asOf: number) {
  // The last UTC day may be incomplete. Don't show an unlock before the house snapshot reaches it.
  const through = Math.min(asOf, daily ? end + DAY - 1 : end);
  const events = calendar.filter((e) => e.at <= through && (e.kind === "holiday" ? e.at + DAY > start : e.at >= start));
  const weeks = Math.max(0, Math.ceil((start - firstReset) / week));
  for (let at = firstReset + weeks * week; at <= through; at += week) {
    events.push({
      at,
      title: "US raid reset",
      detail: "A new weekly raid lockout began.",
      source: raids,
      kind: "reset",
    });
  }
  events.sort((a, b) => a.at - b.at);
  return events;
}
