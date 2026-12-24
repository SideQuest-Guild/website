"""Refresh the loot in the dungeon guides from the sites that track Forever's drops.

    uv run tools/dungeon_loot.py [guide ...] [--dry-run] [--cache DIR]

No single site is right about every item, so an item needs evidence before it goes on a stop:

- Wowhead's item tooltip names that boss as the one who drops it, or
- both wowtbc.gg and ForG list it for that boss, and Wowhead doesn't name another boss in the same guide.

An item already in a guide stays unless Wowhead has no such item (it was never added to Forever), or Wowhead names
another boss and neither loot site backs the guide. Chests, quest rewards and rare drops nobody has recorded are kept
that way. Trash drops both sites agree on go under "Other drops". Names, qualities and slots come from the tooltip;
notes and order are never touched. Read the printed changes before committing: the sites do make mistakes.

Nothing is written unless every page loads.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, NamedTuple

import httpx

GUIDES = Path(__file__).resolve().parent.parent / "website/src/data/dungeons"
WOWTBC = "https://wowtbc.gg"
WOWTBC_TABLE = "/warcraftforever/loot-tables/dungeons/{slug}/"
FORG = "https://forg.gg/en/forever/dungeons/{slug}"
TOOLTIP = "https://nether.wowhead.com/forever/tooltip/item/{item_id}"
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
# Tooltips are tiny but there are close to 2,000 of them: a few at a time, each followed by a pause.
WORKERS = 4
PAUSE = 0.1
QUALITIES = {1: "common", 2: "uncommon", 3: "rare", 4: "epic"}
ARMOR = {"Cloth", "Leather", "Mail", "Plate"}
# Both sites have to agree on at least this many trash drops before a guide gets a list of them.
MIN_TRASH = 3
# Under this many percent, "dropped by" is only the last mob someone happened to loot a world drop from.
MIN_CHANCE = 1.0

WOWTBC_SLUGS = {
    "deadmines": "the-deadmines",
    "drowned-city": "the-drowned-city",
    "kroldok-stronghold": "krol-dok-stronghold",
    "lower-blackrock-spire": "blackrock-spire-lower",
    "shapers-terrace": "shaper-s-terrace",
    "stockade": "the-stockade",
    "sunken-temple": "the-temple-of-atal-hakkar",
    "upper-blackrock-spire": "blackrock-spire-upper",
}
FORG_SLUGS = {
    "excavation-site-wetlands": ("whelgar-excavation",),
    "scarlet-monastery-armory": ("sm-armory",),
    "scarlet-monastery-cathedral": ("sm-cathedral",),
    "scarlet-monastery-graveyard": ("sm-graveyard",),
    "scarlet-monastery-library": ("sm-library",),
    "stratholme": ("stratholme-live", "stratholme-dead"),
    "sunken-temple": ("temple-of-atal-hakkar",),
}
# Stops the sites file under other names, or that cover several bosses. An empty tuple keeps a stop's loot as it is.
BOSSES: dict[str, tuple[str, ...]] = {
    "Stable (Fel Steeds)": ("Fel Steed",),
    "Avatar of Hakkar": ("Avatar of Hakkar", "Shade of Hakkar"),
    "Chest of the Seven": ("Doom'rel", "Anger'rel"),
    "Clawbert and Blackmaw Behemoth": ("Blackmaw Behemoth",),
    "Deviate Faerie Dragon (rare)": ("Deviate Faerie Dragon",),
    "Emperor Dagran Thaurissan": ("Emperor Dagran Thaurissan", "Princess Moira Bronzebeard"),
    "Fire of Aku'mai braziers": (),
    "Footman's & Crusader's Armory trash": (),
    "Gordok Tribute": ("Gordok Tribute", "Mizzle the Crafty"),
    "Grand Crusader Dathrohan / Balnazzar": ("Grand Crusader Dathrohan / Balnazzar", "Balnazzar"),
    "Guzzler (Hurley Blackbreath)": ("Hurley Blackbreath", "Plugger Spazzring"),
    "Gyth & Warchief Rend Blackhand": ("Gyth", "Warchief Rend Blackhand"),
    "Jammal'an the Prophet": ("Jammal'an the Prophet", "Ogom the Wretched"),
    "Jarien and Sothos": ("Jarien", "Sothos", "Jarien and Sothos", "Sothon and Jarien's Heirlooms"),
    "Lordaeron Captain": ("Lordaeron Captain", "Deathsworn Captain"),
    "Main Unit and Overseer Wrex's three cells": (),
    "Overlord Mugg": ("Overlord Mugg", "Overseer Mugg"),
    "Pusillin chase": ("Pusillin", "Pimgib"),
    "Reliquary trash": (),
    "Sneed's Shredder / Sneed": ("Sneed's Shredder", "Sneed"),
    "Spirestone rare (Butcher / Battle Lord / Lord Magus)": (
        "Spirestone Butcher",
        "Spirestone Battle Lord",
        "Spirestone Lord Magus",
    ),
    "Stairs of the Altar of Zul (Nekrum Gutchewer)": ("Nekrum Gutchewer",),
    "Strashaz corridor": (),
    'The Lost Dwarves (Eric "The Swift", Olaf, Baelog)': ('Eric "The Swift"', "Olaf", "Baelog"),
    "The Ring of the Law": (
        "Anub'shiah",
        "Eviscerator",
        "Gorosh the Dervish",
        "Grizzle",
        "Hedrum the Creeper",
        "Ok'thor the Breaker",
    ),
    "The bat cave and Blind Hunter": ("Blind Hunter",),
    "Theldren & Company": ("Theldren",),
    "Tor'Rel and Izha'Rel": ("Tor'Rel", "Ravasaur Hunters"),
    "Training Grounds trash": (),
    "Troll cages and the Sandfury Executioner": ("Sandfury Executioner",),
    "War Handler Ashka": ("War Handler Ashka", "Handler Ashka"),
    "Warder Stilgiss and Verek": ("Warder Stilgiss", "Verek"),
    "Weaver & Dreamscythe": ("Weaver", "Dreamscythe"),
    "Zarla Ober / Blazeroar": ("Blazeroar",),
}


class Item(NamedTuple):
    name: str
    quality: str
    slot: str
    dropped_by: str


class Drops(NamedTuple):
    """What each site lists in one dungeon, by boss, and every item either of them mentions."""

    wowtbc: dict[str, list[int]]
    forg: dict[str, list[int]]
    items: dict[int, Item]


class Client:
    """Reads pages politely, keeping every answer in ``cache`` if there is one."""

    def __init__(self, cache: Path | None) -> None:
        self.http = httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=30.0, follow_redirects=True)
        self.cache = cache
        self.items: dict[int, Item | None] = {}

    def get(self, url: str, *, missing_ok: bool = False) -> str:
        saved = self.cache / re.sub(r"[^\w.-]+", "_", url.partition("//")[2]) if self.cache else None
        if saved and saved.exists():
            return saved.read_text(encoding="utf-8")
        response = self.http.get(url)
        time.sleep(PAUSE)
        if missing_ok and response.status_code == httpx.codes.NOT_FOUND:
            text = ""
        else:
            response.raise_for_status()
            text = response.text
        if saved:
            saved.parent.mkdir(parents=True, exist_ok=True)
            saved.write_text(text, encoding="utf-8")
        return text

    def read_items(self, item_ids: set[int]) -> dict[int, Item]:
        """The items from Wowhead, leaving out any Forever doesn't have."""
        new = sorted(item_ids - self.items.keys())
        with ThreadPoolExecutor(WORKERS) as pool:
            pages = pool.map(lambda item_id: self.get(TOOLTIP.format(item_id=item_id), missing_ok=True), new)
            self.items.update(
                {item_id: parse_item(page) if page else None for item_id, page in zip(new, pages, strict=True)}
            )
        return {item_id: item for item_id in item_ids if (item := self.items[item_id])}


def key(name: str) -> str:
    """A boss's name as both sites and their page anchors can be compared by."""
    return re.sub(r"[^a-z0-9]", "", re.sub(r"^the[ -]", "", name.lower()))


def slot_label(slot: str, kind: str) -> str:
    """The slot as the guides write it: "Mail waist", "One-hand dagger", "Trinket"."""
    if slot in {"Back", "Ammo"}:
        return slot
    if slot == "Held In Off-hand":
        return "Off-hand"
    if kind == "Shield" or (kind and slot in {"Ranged", "Thrown", "Relic"}):
        return kind
    if kind in ARMOR:
        return f"{kind} {slot.lower()}"
    return f"{slot.replace(' ', '-').capitalize()} {kind.lower()}".strip()


def parse_item(page: str) -> Item:
    data = json.loads(page)
    # The first row of the item's table: slot on the left, armor or weapon type on the right. Absent if it isn't worn.
    worn = re.search(r'<table width="100%"><tr><td>([^<]+)</td>(?:<th>(.*?)</th>)?', data["tooltip"])
    if worn:
        slot = slot_label(worn[1].strip(), re.sub(r"<[^>]+>", "", worn[2] or "").strip())
    else:
        slot = "Blueprint" if data["name"].startswith("Blueprint") else ""
    dropped_by = re.search(r"Dropped by: ?([^<]+)", data["tooltip"])
    chance = re.search(r"Drop Chance: ?([\d.]+)", data["tooltip"])
    if chance and float(chance[1]) < MIN_CHANCE:
        dropped_by = None
    return Item(
        data["name"],
        QUALITIES.get(data["quality"], "common"),
        slot,
        key(html.unescape(dropped_by[1])) if dropped_by else "",
    )


def read_wowtbc(client: Client, guide: str) -> dict[str, list[int]]:
    path = WOWTBC_TABLE.format(slug=WOWTBC_SLUGS.get(guide, guide))
    context = json.loads(client.get(f"{WOWTBC}/page-data{path}page-data.json"))["result"]["pageContext"]
    return {key(boss["name"]): boss["items"] for table in context["loot"] for boss in table["bosses"]}


def read_forg(client: Client, guide: str) -> dict[str, list[int]]:
    drops: dict[str, list[int]] = {}
    for slug in FORG_SLUGS.get(guide, (guide,)):
        page = client.get(FORG.format(slug=slug)).partition("self.__next_f")[0]
        boss = None
        for boss_id, item_id in re.findall(r'id="boss-([a-z0-9-]+)"|id="drop-(\d+)"', page):
            if boss_id:
                boss = drops.setdefault(key(boss_id), [])
            elif boss is not None:
                boss.append(int(item_id))
    if not any(drops.values()):
        msg = f"ForG's page for {guide} lists no drops; it was probably redesigned"
        raise ValueError(msg)
    return drops


def boss_keys(stop: dict[str, Any]) -> set[str]:
    return {key(name) for name in BOSSES.get(stop["name"], (stop["name"], *stop.get("aliases", ())))}


def loot_row(item_id: int, item: Item, old: dict[str, Any] | None) -> dict[str, Any]:
    return {
        "name": item.name,
        "item_id": item_id,
        "quality": item.quality,
        "slot": item.slot or (old["slot"] if old else ""),
        "note": old["note"] if old else "",
    }


def refresh_stop(stop: dict[str, Any], drops: Drops, guide_bosses: set[str]) -> None:
    bosses = boss_keys(stop)
    listed = [{item_id for boss in bosses for item_id in site.get(boss, ())} for site in (drops.wowtbc, drops.forg)]
    current = {item["item_id"]: item for item in stop["loot"]}

    def belongs(item_id: int, item: Item) -> bool:
        if item_id in current:
            return (
                not bosses
                or not item.dropped_by
                or item.dropped_by in bosses
                or any(item_id in site for site in listed)
            )
        if not item.slot or item.quality == "common":
            return False
        elsewhere = item.dropped_by in guide_bosses - bosses
        return item.dropped_by in bosses or (all(item_id in site for site in listed) and not elsewhere)

    stop["loot"] = [
        loot_row(item_id, item, current.get(item_id))
        for item_id in [*current, *sorted(drops.items.keys() - current.keys())]
        if (item := drops.items.get(item_id)) and belongs(item_id, item)
    ]


def refresh_trash(guide: dict[str, Any], drops: Drops) -> None:
    on_stops = {item["item_id"] for stop in guide["stops"] for item in stop["loot"]}
    in_forg = {item_id for items in drops.forg.values() for item_id in items}
    current = {item["item_id"]: item for item in guide.get("other_loot", {}).get("Trash", ())}
    agreed = [item_id for item_id in drops.wowtbc.get("trash", ()) if item_id in in_forg]
    trash = [
        loot_row(item_id, item, current.get(item_id))
        for item_id in dict.fromkeys([*current, *agreed])
        if item_id not in on_stops and (item := drops.items.get(item_id))
    ]
    if len(trash) >= MIN_TRASH:
        guide["other_loot"] = {"Trash": trash}


def refresh(client: Client, guide: dict[str, Any]) -> None:
    wowtbc, forg = read_wowtbc(client, guide["slug"]), read_forg(client, guide["slug"])
    rows = [item for stop in guide["stops"] for item in stop["loot"]] + guide.get("other_loot", {}).get("Trash", [])
    item_ids = {item["item_id"] for item in rows}
    item_ids.update(item_id for site in (wowtbc, forg) for items in site.values() for item_id in items)
    drops = Drops(wowtbc, forg, client.read_items(item_ids))
    guide_bosses = {boss for stop in guide["stops"] for boss in boss_keys(stop)}
    for stop in guide["stops"]:
        refresh_stop(stop, drops, guide_bosses)
    refresh_trash(guide, drops)


def names(rows: list[dict[str, Any]]) -> dict[int, str]:
    return {item["item_id"]: f"{item['name']} ({item['quality']}, {item['slot']})" for item in rows}


def changes(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    lists = [
        (f"{old['n']}. {old['name']}", old["loot"], new["loot"])
        for old, new in zip(before["stops"], after["stops"], strict=True)
    ]
    lists.append(("Trash", *(guide.get("other_loot", {}).get("Trash", []) for guide in (before, after))))
    lines = []
    for title, old_rows, new_rows in lists:
        old, new = names(old_rows), names(new_rows)
        lines += [f"  {title}: - {old[item_id]}" for item_id in old if item_id not in new]
        lines += [f"  {title}: + {new[item_id]}" for item_id in new if item_id not in old]
        lines += [f"  {title}: {old[i]} -> {new[i]}" for i in old if i in new and old[i] != new[i]]
    return lines


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("guides", nargs="*", help="Guide slugs to refresh; all of them by default")
    parser.add_argument("--dry-run", action="store_true", help="Print what would change and write nothing")
    parser.add_argument("--cache", type=Path, help="Keep downloaded pages here and reuse them")
    args = parser.parse_args()
    paths = [GUIDES / f"{slug}.json" for slug in args.guides] or sorted(GUIDES.glob("*.json"))
    unknown = [path.stem for path in paths if not path.exists()]
    if unknown:
        parser.error(f"no such guide: {', '.join(unknown)}")

    client = Client(args.cache)
    refreshed = []
    for path in paths:
        before = json.loads(path.read_text(encoding="utf-8"))
        guide = json.loads(json.dumps(before))
        refresh(client, guide)
        found = changes(before, guide)
        print(f"{path.stem}: {len(found)} changes" if found else f"{path.stem}: up to date", *found, sep="\n")
        if found:
            refreshed.append((path, guide))
    if args.dry_run:
        return
    for path, guide in refreshed:
        path.write_text(json.dumps(guide, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
