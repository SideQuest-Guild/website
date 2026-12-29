"""Regenerate ``website/src/data/pull-buffs.json`` for a new game build.

A pull upload lists the spell ids of everyone's buffs as the fight started. Most of them say little by themselves:
every food is "Well Fed", and a Flask of Supreme Power is just "Supreme Power". This script pulls wago.tools' client
data tables for a build and writes which ids are flasks, elixirs, food and other drinks, and which are class buffs.

Usage: ``python tools/generate_pull_buffs.py <build>``, e.g. ``1.60.1.71619``. Run from anywhere; the output path is
resolved relative to this script.
"""

from __future__ import annotations

import csv
import io
import json
import re
import sys
import urllib.request
from collections import defaultdict
from pathlib import Path

WAGO_BASE = "https://wago.tools/db2"
# A browser User-Agent: wago.tools 403s urllib's default ("Python-urllib/...").
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)
OUTPUT_PATH = Path(__file__).resolve().parents[1] / "website" / "src" / "data" / "pull-buffs.json"

CONSUMABLE = "0"
ELIXIR, FLASK, SCROLL, FOOD, OTHER = "2", "3", "4", "5", "8"
MIN_ELIXIR_MS = 30 * 60_000
MIN_FOOD_MS = 10 * 60_000
STATS = ("Strength", "Agility", "Stamina", "Intellect", "Spirit")
# What an aura type is for, where it isn't one of the five stats (aura 29).
AURAS = {
    "13": "Spell damage",
    "34": "Health",
    "79": "Damage",
    "85": "Mana regeneration",
    "99": "Attack power",
    "124": "Attack power",
    "110": "Mana regeneration",
    "135": "Healing",
    "136": "Healing",
    "161": "Health regeneration",
    "193": "Haste",
    "290": "Critical strike",
    "674": "Armor",
}
STAT_AURA = "29"
# Drinks and foods worth having beside a flask, that the game files under "food" or "other".
EXTRAS = re.compile(
    r"^(rumsey rum|gordok green grog|kreeg's stout|spirit of zanza|r\.o\.i\.d\.s|ground scorpok|lung juice|"
    r"cerebral cortex|gizzard gum)",
    re.IGNORECASE,
)
FOOD_NAMES = re.compile(
    r"^(increased (stamina|spell damage|healing power)|blessed sunfruit|dragonbreath chili)", re.IGNORECASE
)
CLASS_BUFFS = {
    "Fortitude": ("Power Word: Fortitude", "Prayer of Fortitude"),
    "Spirit": ("Divine Spirit", "Prayer of Spirit"),
    "Mark of the Wild": ("Mark of the Wild", "Gift of the Wild"),
    "Intellect": ("Arcane Intellect", "Arcane Brilliance"),
    "Kings": ("Blessing of Kings", "Greater Blessing of Kings"),
    "Might": ("Blessing of Might", "Greater Blessing of Might"),
    "Wisdom": ("Blessing of Wisdom", "Greater Blessing of Wisdom"),
    "Salvation": ("Blessing of Salvation", "Greater Blessing of Salvation"),
    "Light": ("Blessing of Light", "Greater Blessing of Light"),
    "Sanctuary": ("Blessing of Sanctuary", "Greater Blessing of Sanctuary"),
}


def _fetch_csv(table: str, build: str) -> csv.DictReader:
    request = urllib.request.Request(f"{WAGO_BASE}/{table}/csv?build={build}", headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request) as response:
        return csv.DictReader(io.StringIO(response.read().decode("utf-8")))


def _grants(effects: list[dict[str, str]]) -> list[str]:
    """The stats a buff gives, by name, in the order the game lists them."""
    found: list[str] = []
    for effect in effects:
        aura, kind = effect["EffectAura"], effect["EffectMiscValue_0"]
        if aura == STAT_AURA and kind.isdigit() and int(kind) < len(STATS):
            found.append(STATS[int(kind)])
        elif aura in AURAS:
            found.append(AURAS[aura])
    return list(dict.fromkeys(found))


def _food(grants: list[str], duration: int) -> list[str] | None:
    return ["food", f"{' and '.join(grants[:2])} food".capitalize()] if grants and duration >= MIN_FOOD_MS else None


def _classify(kind: str, item: str, spell: str, grants: list[str], duration: int) -> list[str] | None:
    """What a consumable's buff counts as. ``kind`` is the item's subclass and ``spell`` the buff's own name."""
    if kind == FLASK:
        return ["flask", item] if duration >= MIN_ELIXIR_MS else None
    if not grants:
        return None
    if kind in (ELIXIR, SCROLL):
        if duration < MIN_ELIXIR_MS:
            return None
        return ["elixir", item] if kind == ELIXIR else ["extra", re.sub(r" [IVX]+$", "", item)]
    if kind in (FOOD, OTHER) and EXTRAS.match(item):
        return ["extra", item]
    return _food(grants, duration) if kind in (FOOD, OTHER) and FOOD_NAMES.match(spell) else None


def _reached(spell: str, effects: dict[str, list[dict[str, str]]], seen: set[str]) -> set[str]:
    """The spell and everything it triggers: food starts a meal, and the meal gives the buff."""
    if spell in effects and spell not in seen:
        seen.add(spell)
        for effect in effects[spell]:
            _reached(effect["EffectTriggerSpell"], effects, seen)
    return seen


def build_buffs(build: str) -> dict[str, list[str]]:
    """Spell id -> ``[kind, name]``; kind is flask, elixir, food, extra or class."""
    names = {row["ID"]: row["Name_lang"] for row in _fetch_csv("SpellName", build)}
    items = {
        row["ID"]: row["Display_lang"]
        for row in _fetch_csv("ItemSparse", build)
        if not re.search(r"deprecated|unused|\[ph\]", row["Display_lang"], re.IGNORECASE)
    }
    kinds = {row["ID"]: row["SubclassID"] for row in _fetch_csv("Item", build) if row["ClassID"] == CONSUMABLE}
    durations = {row["ID"]: int(row["Duration"]) for row in _fetch_csv("SpellDuration", build)}
    lasts = {row["SpellID"]: durations.get(row["DurationIndex"], 0) for row in _fetch_csv("SpellMisc", build)}
    on_use = {row["ID"]: row["SpellID"] for row in _fetch_csv("ItemEffect", build) if row["TriggerType"] == "0"}
    effects: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in _fetch_csv("SpellEffect", build):
        effects[row["SpellID"]].append(row)

    buffs: dict[str, list[str]] = {}
    for row in _fetch_csv("ItemXItemEffect", build):
        item, kind = items.get(row["ItemID"]), kinds.get(row["ItemID"])
        if not item or not kind:
            continue
        for spell in _reached(on_use.get(row["ItemEffectID"], ""), effects, set()):
            grants = _grants(effects[spell])
            found = _classify(kind, item, names.get(spell, ""), grants, lasts.get(spell, 0))
            if found:
                buffs.setdefault(spell, found)
    labels = {name: label for label, spells in CLASS_BUFFS.items() for name in spells}
    for spell, name in names.items():
        meal = _food(_grants(effects[spell]), lasts.get(spell, 0)) if name == "Well Fed" else None
        if meal:
            buffs[spell] = meal
        elif name in labels and lasts.get(spell, 0) > 0:
            buffs[spell] = ["class", labels[name]]
    return dict(sorted(buffs.items(), key=lambda row: int(row[0])))


def main() -> None:
    if len(sys.argv) != 2:
        print(f"Usage: {sys.argv[0]} <build>, e.g. 1.60.1.71619", file=sys.stderr)
        raise SystemExit(2)
    buffs = build_buffs(sys.argv[1])
    rows = ",\n".join(f"    {json.dumps(spell)}: {json.dumps(row)}" for spell, row in buffs.items())
    OUTPUT_PATH.write_text(f'{{\n  "build": {json.dumps(sys.argv[1])},\n  "buffs": {{\n{rows}\n  }}\n}}\n')
    print(f"Wrote {len(buffs)} buffs to {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
