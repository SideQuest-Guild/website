// Run with `node --test src/scripts/*.test.ts`. Pure matching logic plus characterMatches with a stubbed global
// fetch; no browser or real network needed.
import assert from "node:assert/strict";
import { type TestContext, test } from "node:test";

import { type CharacterMatch, characterMatches, damerauLevenshtein, rankCandidates } from "./softres-matches.ts";
import type { SoftresIdentity, SoftresSheet } from "./softres.ts";

function identity(characters: SoftresIdentity["characters"] = []): SoftresIdentity {
  return { discord: null, battlenet: null, characters };
}

function sheet(entries: SoftresSheet["entries"] = []): SoftresSheet {
  return {
    code: "abc123",
    title: "Test",
    raid: "aq40",
    raid_name: "Ahn'Qiraj",
    raid_size: 40,
    starts_at: null,
    locks_at: null,
    reserves_per_player: 2,
    allow_double: false,
    hide_reserves: false,
    locked: false,
    locked_at: null,
    note: "",
    hard_reserves: [],
    downed_bosses: [],
    boss_plan: null,
    extra_items: [],
    require_sign_in: false,
    leader_name: "Leader",
    can_manage: false,
    entry_count: entries.length,
    hidden: false,
    entries,
    mine: null,
    discord: null,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    ended_at: null,
  };
}

function entry(character: string): SoftresSheet["entries"][number] {
  return {
    id: character,
    character,
    class: null,
    items: [],
    note: "",
    discord: false,
    battlenet: false,
    discord_name: null,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
  };
}

test("damerauLevenshtein counts an adjacent swap as a single edit", () => {
  assert.equal(damerauLevenshtein("noxzul", "nozxul"), 1);
  assert.equal(damerauLevenshtein("noxzul", "noxzul"), 0);
  assert.equal(damerauLevenshtein("noxzul", "noxzu"), 1);
});

test("rankCandidates returns nothing for a 0- or 1-letter query", () => {
  const candidates: CharacterMatch[] = [{ name: "Nox Zul", wowClass: null }];
  assert.deepEqual(rankCandidates("", candidates), []);
  assert.deepEqual(rankCandidates("n", candidates), []);
});

test("rankCandidates matches case-insensitively and ranks an exact match above a near one", () => {
  const candidates: CharacterMatch[] = [
    { name: "Nox Zull", wowClass: "paladin" },
    { name: "nox zul", wowClass: "warrior" },
  ];
  const results = rankCandidates("Nox Zul", candidates);
  assert.deepEqual(
    results.map((r) => r.name),
    ["nox zul", "Nox Zull"],
  );
});

test("rankCandidates tolerates a transposed typo within the allowed distance", () => {
  const candidates: CharacterMatch[] = [{ name: "Nox Zul", wowClass: "hunter" }];
  const results = rankCandidates("Nozx Ul", candidates);
  assert.equal(results.length, 1);
  assert.equal(results[0].wowClass, "hunter");
});

test("rankCandidates drops a candidate too far from the query", () => {
  const candidates: CharacterMatch[] = [{ name: "Completely Different", wowClass: null }];
  assert.deepEqual(rankCandidates("Nox Zul", candidates), []);
});

test("rankCandidates matches on a first-name prefix of a full character name", () => {
  const candidates: CharacterMatch[] = [{ name: "Noxzul Dawnbreak", wowClass: null }];
  const results = rankCandidates("Noxz", candidates);
  assert.equal(results.length, 1);
});

test("rankCandidates dedupes case-insensitively, keeping the first occurrence, and caps to the limit", () => {
  const candidates: CharacterMatch[] = [
    { name: "Nox Zul", wowClass: "warrior" },
    { name: "nox zul", wowClass: "paladin" },
    { name: "Nox Zull", wowClass: null },
    { name: "Nox Zuul", wowClass: null },
  ];
  const results = rankCandidates("Nox Zul", candidates, 2);
  assert.equal(results.length, 2);
  assert.equal(results[0].name, "Nox Zul");
  assert.equal(results[0].wowClass, "warrior");
});

test("characterMatches offers local names before the server’s three-letter minimum", async (t: TestContext) => {
  let called = false;
  t.mock.method(globalThis, "fetch", () => {
    called = true;
    throw new Error("should not be called");
  });
  const results = await characterMatches("no", identity(), sheet([entry("Nox Zul")]), new AbortController().signal);
  assert.deepEqual(
    results.map((row) => row.name),
    ["Nox Zul"],
  );
  assert.equal(called, false);
});

test("characterMatches queries /api/softres/characters with the raw query", async (t: TestContext) => {
  let queried = "";
  t.mock.method(globalThis, "fetch", async (input: string | URL | Request) => {
    const url = typeof input === "string" ? input : input.toString();
    assert.match(url, /^\/api\/softres\/characters\?q=/);
    queried = decodeURIComponent(url.split("q=")[1]);
    return new Response("[]", { status: 200 });
  });

  await characterMatches("Noxzul Dawnbreak", identity(), sheet(), new AbortController().signal);
  assert.equal(queried, "Noxzul Dawnbreak");
});

test("characterMatches merges identity, sheet entries and the roster search, ranked by closeness", async (t: TestContext) => {
  t.mock.method(globalThis, "fetch", async () => {
    const rows = [{ name: "Noxzul", surname: "Dawnbreak", class: "mage", level: 60 }];
    return new Response(JSON.stringify(rows), { status: 200, headers: { "content-type": "application/json" } });
  });

  const viewerIdentity = identity([
    { name: "Healbot", surname: "Mctankface", class: "priest", level: 60, source: "battlenet" },
  ]);
  const currentSheet = sheet([entry("Tankadin Ironfist")]);

  const results = await characterMatches("Noxzul", viewerIdentity, currentSheet, new AbortController().signal);
  assert.deepEqual(
    results.map((r) => r.name),
    ["Noxzul Dawnbreak"],
  );
  assert.equal(results[0].wowClass, "mage");
});

test("characterMatches still finds a sheet entry or linked character for a typo'd query", async (t: TestContext) => {
  t.mock.method(globalThis, "fetch", async () => new Response("[]", { status: 200 }));

  const viewerIdentity = identity([
    { name: "Healbot", surname: "Mctankface", class: "priest", level: 60, source: "battlenet" },
  ]);
  const currentSheet = sheet([entry("Tankadin Ironfist")]);

  const results = await characterMatches(
    "Tankadin Ironfit",
    viewerIdentity,
    currentSheet,
    new AbortController().signal,
  );
  assert.deepEqual(
    results.map((r) => r.name),
    ["Tankadin Ironfist"],
  );
});

test("characterMatches falls back to visible results instead of rejecting when the search fails", async (t: TestContext) => {
  t.mock.method(globalThis, "fetch", async () => new Response("", { status: 500 }));

  const currentSheet = sheet([entry("Tankadin Ironfist")]);
  const results = await characterMatches("Tankadin", identity(), currentSheet, new AbortController().signal);
  assert.deepEqual(
    results.map((r) => r.name),
    ["Tankadin Ironfist"],
  );
});

test("characterMatches falls back to visible results instead of rejecting when the request is aborted", async (t: TestContext) => {
  t.mock.method(globalThis, "fetch", async () => {
    throw new DOMException("aborted", "AbortError");
  });

  const currentSheet = sheet([entry("Tankadin Ironfist")]);
  const controller = new AbortController();
  controller.abort();
  const results = await characterMatches("Tankadin", identity(), currentSheet, controller.signal);
  assert.deepEqual(
    results.map((r) => r.name),
    ["Tankadin Ironfist"],
  );
});
