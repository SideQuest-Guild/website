// The Spec dropdowns on a reserve sheet. A spec is saved as the entry's note, so sheets, exports and the addon show it
// without a field of their own, and notes written before there was a dropdown still work.
import { normalizeClass, type CharClass } from "./api";

// Forever's talent trees. Druids say which feral they play, since a tank and a cat want different loot. Except for
// hunters, these match the builds that gear suggestions know (`SPECS` in the API's softres/suggestions.py).
const SPECS: Record<CharClass, string[]> = {
  warrior: ["Arms", "Fury", "Protection"],
  paladin: ["Holy", "Protection", "Retribution"],
  hunter: ["Beast Mastery", "Marksmanship", "Survival"],
  rogue: ["Assassination", "Combat", "Subtlety"],
  priest: ["Discipline", "Holy", "Shadow"],
  shaman: ["Elemental", "Enhancement", "Restoration"],
  mage: ["Arcane", "Fire", "Frost"],
  warlock: ["Affliction", "Demonology", "Destruction"],
  druid: ["Balance", "Feral (cat)", "Feral (bear)", "Restoration"],
};

/** Lists the chosen class's specs. `saved` picks one, and stays on the list if it is an older free-text note. Without
 * it, the current choice is kept while the class still has that spec. */
export function fillSpecs(classes: HTMLSelectElement, select: HTMLSelectElement, saved?: string): void {
  const wowClass = normalizeClass(classes.value);
  const specs = wowClass ? SPECS[wowClass] : [];
  const value = saved ?? select.value;
  const names = saved && !specs.includes(saved) ? [...specs, saved] : specs;
  select.replaceChildren(
    new Option(names.length ? "Not set" : "Choose a class first", ""),
    ...names.map((name) => new Option(name, name)),
  );
  select.value = names.includes(value) ? value : "";
  select.disabled = !names.length;
}

/** Our name for Battle.net's talent tree ("Shadow Magic" is Shadow), or "" when it doesn't settle the spec. */
export function specFromTree(wowClass: CharClass | null, tree: string | null): string {
  const name = tree?.toLowerCase() ?? "";
  return (wowClass && SPECS[wowClass].find((spec) => name.startsWith(spec.toLowerCase()))) || "";
}

/** The gear suggestions' key for a spec: "Feral (cat)" is `feral-cat`. */
export const specKey = (spec: string): string => spec.toLowerCase().replace(/[()]/g, "").replaceAll(" ", "-");
