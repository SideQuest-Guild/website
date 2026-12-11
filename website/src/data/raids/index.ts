// The guild's raid guides: hand-written JSON, one file per raid, checked here at build time with the same
// `validateGuide` the dungeon guides use (see data/dungeons/index.ts), since a raid guide reuses that same `Guide`
// shape unchanged. None of the three Forever raids have a credited floor map yet, so every guide here has
// `floors: []`; if one gains a map later, its images live under assets/dungeons/<slug>/ like a dungeon's (the glob
// `floorImage` reads from is keyed by `Guide.dungeon`, not by "is this a dungeon").
import { type Guide, validateGuide } from "../dungeons";

const files = import.meta.glob<Guide>("./*.json", { eager: true, import: "default" });

/** Every raid guide, smallest raid size first (Barrow Deeps, then Hyjal Summit, then Onyxia's Lair). */
export const RAID_GUIDES: Guide[] = Object.values(files).toSorted(
  (a, b) => a.players - b.players || a.name.localeCompare(b.name),
);

for (const guide of RAID_GUIDES) {
  validateGuide(guide);
}
