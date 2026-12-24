// The raid shares the dungeon guide's route schema. Encounter overheads use a separate coordinate space.
import { type Guide, validateGuide } from "../dungeons";

const files = import.meta.glob<Guide>("./*.json", { eager: true, import: "default" });

/** Every raid guide, smallest raid size first (Barrow Deeps, then Hyjal Summit, then Onyxia's Lair). */
export const RAID_GUIDES: Guide[] = Object.values(files).toSorted(
  (a, b) => a.players - b.players || a.name.localeCompare(b.name),
);

for (const guide of RAID_GUIDES) {
  validateGuide(guide);
  for (const stop of guide.stops) {
    if (stop.kind === "boss" && !stop.arena) {
      throw new Error(`${guide.slug}: missing raid arena for ${stop.name}`);
    }
  }
}
