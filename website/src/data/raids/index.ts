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
    if (stop.kind === "boss" && (!stop.arena || !stop.positions?.length)) {
      throw new Error(`${guide.slug}: missing positioning for ${stop.name}`);
    }
    const halfWidth = (stop.arenaWidth ?? 640) / 2;
    for (const phase of stop.positions ?? []) {
      const where = `${guide.slug}: ${stop.name}, ${phase.name}`;
      for (const [role, [x, y]] of Object.entries(phase.spots)) {
        if (Math.abs(x - 320) > halfWidth - 14 || y < 14 || y > 346) {
          throw new Error(`${where}: ${role} outside arena view`);
        }
      }
      for (const [x, y, x2, y2] of phase.moves ?? []) {
        if (x === x2 && y === y2) throw new Error(`${where}: empty movement arrow`);
      }
    }
  }
}
