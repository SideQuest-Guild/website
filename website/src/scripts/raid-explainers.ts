import { normalizeGuideName } from "./pull-review-helpers";

// Use published destinations only. A raid tab on the homepage doesn't guarantee a matching URL.
const home = "https://wowfguides.com/";
const barrow: Record<string, string> = {
  "deepscar matriarch": "chillhowl",
  chillhowl: "chillhowl",
  "elder tangleclaw": "tangleclaw",
  "khalith the dreadspinner": "khalith",
  "well of sorrow": "well",
  amethrax: "amethrax",
  "dellynar songwood": "dellynar-step-pos",
};

export function explainerUrl(slug: string, boss?: string): string | null {
  if (slug === "onyxias-lair" || slug === "hyjal-summit") return home;
  if (slug !== "barrow-deeps") return null;
  const name = boss && normalizeGuideName(boss);
  const fragment = name && Object.hasOwn(barrow, name) && barrow[name];
  return `${home}barrow-deeps/${fragment ? `#${fragment}` : ""}`;
}
