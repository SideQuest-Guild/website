---
version: 1
slug: "src-pages-dungeons-index-astro"
primary_target: "src/pages/dungeons/index.astro"
related_targets: ["src/pages/dungeons/[wing].astro"]
---

# Dungeon guides

Scope: `/dungeons/` (index) and `/dungeons/<wing>/` guide pages. Mode: Read (a guide used mid-run on a second monitor or phone).
Audience: members running 5-player dungeons, any role. Job: find what their role does at the next pull or boss, fast.
Content: route on the in-game floor maps, every stop in kill order, each boss's abilities with who answers them, tank / healer / DPS / kicks-and-CC notes, notable loot. First set: Dire Maul East, West, North. Bot mirrors each instance as a post in `#dungeons-and-raids`.
Constraints: Rooms of the Citadel world, no new palette or type. Maps are the game's own parchment floor maps.

## Direction contract

SEED: 60064640 (surface, read), picked: bestiary.

THESIS: A dungeon is a bestiary: each boss gets a spread (where it stands, what it does, what each role does about it), read in kill order. Refuses the wiki wall of prose and the generic accordion FAQ.

OWN-WORLD: Night ground, chambers with stone and gold-deep double line, royal ribbon titles, tracked Libertinus caps, EB Garamond body. Parchment floor maps with a teal route and gold numbered stops. Role colour diamonds (tank tan, healer green, DPS red, kicks/CC violet) used only on role labels.

STORY: The reader picks a wing, sees the whole route once, then walks the rail stop by stop; each spread answers "what kills us here and what do I do". They can narrow the page to their role.

FIRST VIEWPORT: Room painting with the wing name and a one-line facts strip (zone, levels, size, time); wing tabs East / West / North; then the route chamber: floor map with route at left, the kill-order list at right.

FORM: Sticky kill-order rail beside a column of spreads; each spread is a chamber: map crop centred on the boss beside a stat block of abilities with answer marks, then three role columns and a kicks/CC line, then loot.

SIGNATURE: The map crop on every spread is the same floor map, zoomed and centred on that stop with the route running through it; clicking it opens the whole floor. The role switch in the rail (All / Tank / Healer / DPS) narrows every spread to that role and is remembered.
