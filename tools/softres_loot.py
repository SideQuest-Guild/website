"""Build the raid loot catalog from OneForAll and the latest discoveries on wowtbc.gg.

OneForAll (GPLv3, by Smoergi, CurseForge project 1714201) ships ``Data/Dungeons/{BarrowDeeps,HyjalSummit,
OnyxiasLair}.lua``: each boss is ``{name = "...", loot = {{itemId, "Name", "Slot, Type", quality}, ...}}``; Barrow
Deeps also has a flat ``trashLoot`` table in the same row shape. OneForAll's own file comments name its sources
(wowtbc.gg loot tables, Wowhead Forever, QuestieDB); this script folds those into one ``source`` attribution line
per raid, together with the addon's own version/license/author.

Usage::

    uv run tools/softres_loot.py --addon-dir /tmp/ofa/OneForAll
    uv run tools/softres_loot.py  # downloads the newest release from CurseForge instead

Writes ``api/src/sidequest_api/domain/softres/raid_loot.json`` (``--output`` to change that).
``make softres-loot`` also refreshes the raid guides, keeping their encounter order and item notes.
"""

from __future__ import annotations

import argparse
import json
import re
import tempfile
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, NamedTuple

import httpx

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT = REPO_ROOT / "api/src/sidequest_api/domain/softres/raid_loot.json"
GUIDES = REPO_ROOT / "website/src/data/raids"
WOWTBC = "https://wowtbc.gg"
WOWHEAD_TOOLTIP = "https://nether.wowhead.com/forever/tooltip/item/{item_id}"
QUALITIES = {1: "common", 2: "uncommon", 3: "rare", 4: "epic"}
OTHER_DROPS = ("Unassigned", "Trash")
# Corrections from our own raids, where the sources are wrong.
SEEN_DROPS = {278408: "Nythus the Dreambound"}  # Chaps of Faded Reverie, from the Dreambound Cache
NOT_DROPS = {266152}  # Bough of the World Tree: the quest upgrade of Nythus's Twisted Bough
MISSED_DROPS = {
    "Hyjal Summit": (
        ("Ancient of Decay", {"id": 272403, "name": "Valiant's Waistguard", "slot": "Waist, Plate", "quality": 4}),
        (
            "Tracker Stillwind",
            {"id": 16665, "name": "Tome of Tranquilizing Shot", "slot": "Miscellaneous", "quality": 2},
        ),
        ("The Wild King", {"id": 280603, "name": "Mossmane Groverunner", "slot": "Miscellaneous", "quality": 4}),
    ),
}

CURSEFORGE_MOD_ID = 1714201
CURSEFORGE_FILES_URL = f"https://www.curseforge.com/api/v1/mods/{CURSEFORGE_MOD_ID}/files"
CURSEFORGE_DOWNLOAD_URL = f"https://www.curseforge.com/api/v1/mods/{CURSEFORGE_MOD_ID}/files/{{file_id}}/download"
# CurseForge's web API 403s requests that don't look like a browser.
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


class RaidSpec(NamedTuple):
    filename: str
    name: str
    slug: str
    size: int


RAID_SPECS = (
    RaidSpec("BarrowDeeps.lua", "Barrow Deeps", "barrow-deeps", 10),
    RaidSpec("HyjalSummit.lua", "Hyjal Summit", "hyjal-summit", 20),
    RaidSpec("OnyxiasLair.lua", "Onyxia's Lair", "onyxias-lair", 40),
)

_ROW_RE = re.compile(r'\{\s*(\d+)\s*,\s*"((?:[^"\\]|\\.)*)"\s*,\s*"((?:[^"\\]|\\.)*)"\s*,\s*(\d+)\s*\}')
_NAME_RE = re.compile(r'name\s*=\s*"((?:[^"\\]|\\.)*)"')
_KEY_BRACE_RE_CACHE: dict[str, re.Pattern[str]] = {}


def _unescape(value: str) -> str:
    """Undo Lua's ``\\"``/``\\\\`` escaping inside a double-quoted string (the only escapes these files use)."""
    return value.replace('\\"', '"').replace("\\\\", "\\") if "\\" in value else value


def _key_brace_re(key: str) -> re.Pattern[str]:
    pattern = _KEY_BRACE_RE_CACHE.get(key)
    if pattern is None:
        pattern = re.compile(rf"{re.escape(key)}\s*=\s*{{")
        _KEY_BRACE_RE_CACHE[key] = pattern
    return pattern


def find_matching_brace(text: str, open_idx: int) -> int:
    """Index of the ``}`` matching the ``{`` at ``open_idx``, skipping braces inside quoted strings."""
    if text[open_idx] != "{":
        msg = f"Expected '{{' at index {open_idx}"
        raise ValueError(msg)
    depth = 0
    i = open_idx
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == '"':
            i += 1
            while i < n:
                if text[i] == "\\":
                    i += 2
                    continue
                if text[i] == '"':
                    i += 1
                    break
                i += 1
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    msg = "Unbalanced braces"
    raise ValueError(msg)


def extract_block(text: str, key: str) -> str | None:
    """The ``{...}`` body (braces included) following ``key = {`` in ``text``, or ``None`` if ``key`` is absent."""
    match = _key_brace_re(key).search(text)
    if match is None:
        return None
    open_idx = match.end() - 1
    end_idx = find_matching_brace(text, open_idx)
    return text[open_idx : end_idx + 1]


def split_top_level_entries(body: str) -> list[str]:
    """Each top-level ``{...}`` entry of a Lua array ``body`` (braces included), skipping quoted strings."""
    entries = []
    i = 0
    n = len(body)
    while i < n:
        ch = body[i]
        if ch == '"':
            i += 1
            while i < n:
                if body[i] == "\\":
                    i += 2
                    continue
                if body[i] == '"':
                    i += 1
                    break
                i += 1
            continue
        if ch == "{":
            end = find_matching_brace(body, i)
            entries.append(body[i : end + 1])
            i = end + 1
            continue
        i += 1
    return entries


def parse_loot_rows(body: str) -> list[dict[str, object]]:
    """Every ``{id, "Name", "Slot, Type", quality}`` row in ``body``."""
    rows = []
    for match in _ROW_RE.finditer(body):
        item_id, name, slot, quality = match.groups()
        rows.append({"id": int(item_id), "name": _unescape(name), "slot": _unescape(slot), "quality": int(quality)})
    return rows


def parse_bosses(text: str) -> list[dict[str, object]]:
    """``[{"name": ..., "loot": [...]}, ...]`` in kill order, from the file's ``bosses = { ... }`` table."""
    bosses_block = extract_block(text, "bosses")
    if bosses_block is None:
        return []
    bosses = []
    for entry in split_top_level_entries(bosses_block[1:-1]):
        name_match = _NAME_RE.search(entry)
        if name_match is None:
            continue
        loot_block = extract_block(entry, "loot")
        loot = parse_loot_rows(loot_block) if loot_block else []
        bosses.append({"name": _unescape(name_match.group(1)), "loot": loot})
    return bosses


def parse_trash(text: str) -> list[dict[str, object]] | None:
    """The flat ``trashLoot = { ... }`` rows, or ``None`` if the file has none (only Barrow Deeps does)."""
    block = extract_block(text, "trashLoot")
    if block is None:
        return None
    return parse_loot_rows(block)


def parse_source_comment(text: str) -> str:
    """The ``--`` comment lines between the ``local ADDON, FLT = ...`` line and the registry assignment, joined."""
    header_match = re.search(r"local ADDON.*?\n(.*?)FLT\.DUNGEON_REGISTRY", text, re.DOTALL)
    if header_match is None:
        return ""
    lines = [line.strip() for line in header_match.group(1).splitlines()]
    parts = [line[2:].strip() for line in lines if line.startswith("--")]
    return " ".join(part for part in parts if part)


def read_addon_version(addon_dir: Path) -> tuple[str, str, str]:
    """``(version, license, author)`` from the addon's ``.toc`` file."""
    toc_files = list(addon_dir.glob("*.toc"))
    if not toc_files:
        return "unknown", "GPL-3.0-or-later", "Smoergi"
    toc_text = toc_files[0].read_text(encoding="utf-8")
    version = _toc_field(toc_text, "Version") or "unknown"
    license_id = _toc_field(toc_text, "X-License") or "GPL-3.0-or-later"
    author = _toc_field(toc_text, "Author") or "Smoergi"
    return version, license_id, author


def _toc_field(toc_text: str, field: str) -> str | None:
    match = re.search(rf"^##\s*{re.escape(field)}:\s*(.+)$", toc_text, re.MULTILINE)
    return match.group(1).strip() if match else None


def build_raid(addon_dir: Path, spec: RaidSpec, attribution: str) -> dict[str, object]:
    path = addon_dir / "Data" / "Dungeons" / spec.filename
    text = path.read_text(encoding="utf-8")
    bosses = parse_bosses(text)
    trash = parse_trash(text)
    if trash:
        bosses.append({"name": "Trash", "loot": trash})
    comment = parse_source_comment(text)
    source = f"{attribution}. {comment}" if comment else attribution
    return {"slug": spec.slug, "name": spec.name, "size": spec.size, "source": source, "bosses": bosses}


def build_catalog(addon_dir: Path) -> dict[str, object]:
    version, license_id, author = read_addon_version(addon_dir)
    attribution = f"OneForAll v{version} ({license_id}, {author}, CurseForge project {CURSEFORGE_MOD_ID})"
    raids = [build_raid(addon_dir, spec, attribution) for spec in RAID_SPECS]
    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "attribution": attribution,
        "raids": raids,
    }


def _gear_item(item: dict[str, Any]) -> dict[str, Any]:
    slot = item["slot"].title()
    if slot == "Token":
        slot = "Miscellaneous"
    elif item.get("type") and slot != "Back":
        slot += ", " + item["type"].title()
    quality = next(key for key, label in QUALITIES.items() if label == item["rarity"])
    return {"id": item["id"], "name": item["name"], "slot": slot, "quality": quality}


def _merge_drops(raid: dict[str, Any], context: dict[str, Any]) -> None:
    """Keep addon-only drops (bags, quest items), but prefer current boss assignments over older ones."""
    table = next(table for table in context["loot"] if table["raid"] == raid["name"])
    gear = {item["id"]: item for item in context["gearData"]}
    drops = {
        boss["name"]: {item["id"]: item for item in boss["loot"] if item["id"] not in NOT_DROPS}
        for boss in raid["bosses"]
    }
    owners = {item_id: name for name, items in drops.items() for item_id in items}
    seen = set()
    for boss in table["bosses"]:
        listed = boss["name"]
        if listed == "Unknown":
            listed = "Unassigned"
        elif listed == "Chillhowl" and "Deepscar Matriarch" in drops:
            listed = "Deepscar Matriarch"
        for item_id in boss["items"]:
            # Older items lack the discovery flag. Never import undiscovered placeholders.
            if item_id in NOT_DROPS or gear[item_id].get("discovered") is False:
                continue
            name = SEEN_DROPS.get(item_id, listed)
            if item_id in seen:
                msg = f"Ambiguous drop source for {item_id} in {raid['name']}"
                raise ValueError(msg)
            seen.add(item_id)
            previous = owners.get(item_id)
            if previous == name or (previous and name == "Unassigned"):
                continue
            item = drops[previous].pop(item_id) if previous else _gear_item(gear[item_id])
            if name not in drops:
                drops[name] = {}
            drops[name][item_id] = item
    for name, item in MISSED_DROPS.get(raid["name"], ()):
        if item["id"] not in owners and item["id"] not in seen:
            drops[name][item["id"]] = dict(item)
    names = [name for name in drops if name not in OTHER_DROPS]
    names.extend(name for name in OTHER_DROPS if name in drops)
    raid["bosses"] = [{"name": name, "loot": list(drops[name].values())} for name in names]


def _refresh_drops(raids: list[dict[str, Any]]) -> None:
    with httpx.Client(base_url=WOWTBC, timeout=30.0, follow_redirects=True) as client:
        for raid in raids:
            slug = raid["slug"] if raid["slug"] != "onyxias-lair" else "onyxia-s-lair"
            path = f"/warcraftforever/loot-tables/raids/{slug}/"
            response = client.get(f"/page-data{path}page-data.json")
            response.raise_for_status()
            _merge_drops(raid, response.json()["result"]["pageContext"])
            raid["source"] += f" Updated with discovered drops from {WOWTBC}{path}"


def add_icons(raids: list[dict[str, Any]], known: dict[int, str]) -> None:
    """Set each item's Wowhead icon name, asking only for items not in ``known``. Battle.net has none of these."""
    with httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=30.0) as client:
        for item in (item for raid in raids for boss in raid["bosses"] for item in boss["loot"]):
            icon = known.get(item["id"])
            if icon is None:
                response = client.get(WOWHEAD_TOOLTIP.format(item_id=item["id"]))
                icon = response.json().get("icon") if response.is_success else None
            if icon and re.fullmatch(r"[\w-]+", icon):
                item["icon"] = known[item["id"]] = icon.lower()


def _known_icons(path: Path) -> dict[int, str]:
    """Item id to icon name from the last catalog written to ``path``."""
    if not path.exists():
        return {}
    raids = json.loads(path.read_text(encoding="utf-8"))["raids"]
    items = (item for raid in raids for boss in raid["bosses"] for item in boss["loot"])
    return {item["id"]: item["icon"] for item in items if "icon" in item}


def _date_new_items(raids: list[dict[str, Any]], path: Path) -> None:
    """Date what the last catalog at ``path`` didn't have, so an open sheet can tell returning players about it."""
    if not path.exists():
        return
    before = {
        (raid["slug"], item["id"]): item.get("added")
        for raid in json.loads(path.read_text(encoding="utf-8"))["raids"]
        for boss in raid["bosses"]
        for item in boss["loot"]
    }
    now = datetime.now(UTC).isoformat(timespec="seconds")
    for raid in raids:
        for item in (item for boss in raid["bosses"] for item in boss["loot"]):
            added = before.get((raid["slug"], item["id"]), now)
            if added:
                item["added"] = added


def _guide_data(raid: dict[str, Any]) -> dict[str, Any]:
    guide = json.loads((GUIDES / f"{raid['slug']}.json").read_text(encoding="utf-8"))
    stops = {
        name.casefold(): stop
        for stop in guide["stops"]
        if stop["kind"] == "boss"
        for name in (stop["name"], *stop.get("aliases", []))
    }
    notes = {item["item_id"]: item["note"] for stop in guide["stops"] for item in stop["loot"] if item["note"]}
    other = {}
    for boss in raid["bosses"]:
        loot = [
            {
                "item_id": item["id"],
                "name": item["name"],
                "quality": QUALITIES[item["quality"]],
                "slot": item["slot"],
                "note": notes.get(item["id"], ""),
            }
            for item in boss["loot"]
        ]
        if boss["name"] in OTHER_DROPS:
            other[boss["name"]] = loot
        else:
            stops[boss["name"].casefold()]["loot"] = loot
    if other:
        guide["other_loot"] = other
    else:
        guide.pop("other_loot", None)
    return guide


def download_addon(dest: Path) -> Path:
    """Downloads the newest OneForAll release from CurseForge and extracts it under ``dest``; returns its root dir."""
    with httpx.Client(headers={"User-Agent": USER_AGENT}, follow_redirects=True, timeout=30.0) as client:
        files_response = client.get(
            CURSEFORGE_FILES_URL,
            params={"pageIndex": 0, "pageSize": 1, "sort": "dateCreated", "sortDescending": "true"},
        )
        files_response.raise_for_status()
        files = files_response.json()["data"]
        if not files:
            msg = "CurseForge reported no OneForAll files"
            raise RuntimeError(msg)
        file_id = files[0]["id"]
        download_response = client.get(CURSEFORGE_DOWNLOAD_URL.format(file_id=file_id))
        download_response.raise_for_status()
        zip_path = dest / "oneforall.zip"
        zip_path.write_bytes(download_response.content)
    extract_dir = dest / "extracted"
    with zipfile.ZipFile(zip_path) as archive:
        archive.extractall(extract_dir)
    for child in extract_dir.iterdir():
        if child.is_dir() and child.name.startswith("OneForAll"):
            return child
    return extract_dir


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--addon-dir", type=Path, default=None, help="A local OneForAll checkout, skips the download")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Where to write the JSON catalog")
    parser.add_argument("--sync-guides", action="store_true", help="Also update the website's raid guides")
    args = parser.parse_args()

    if args.addon_dir is not None:
        catalog = build_catalog(args.addon_dir)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            addon_dir = download_addon(Path(tmp))
            catalog = build_catalog(addon_dir)

    raids = catalog["raids"]
    if args.addon_dir is None:
        _refresh_drops(raids)
    add_icons(raids, _known_icons(args.output))
    _date_new_items(raids, args.output)
    guides = [_guide_data(raid) for raid in raids] if args.sync_guides else []
    for guide in guides:
        path = GUIDES / f"{guide['slug']}.json"
        path.write_text(json.dumps(guide, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(catalog, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    boss_count = sum(len(raid["bosses"]) for raid in catalog["raids"])
    item_count = sum(len(boss["loot"]) for raid in catalog["raids"] for boss in raid["bosses"])
    print(f"Wrote {args.output}: {len(catalog['raids'])} raids, {boss_count} bosses, {item_count} loot rows")


if __name__ == "__main__":
    main()
