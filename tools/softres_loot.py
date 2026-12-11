"""Builds the soft-reserves raid/loot catalog from the OneForAll addon's dungeon data.

OneForAll (GPLv3, by Smoergi, CurseForge project 1714201) ships ``Data/Dungeons/{BarrowDeeps,HyjalSummit,
OnyxiasLair}.lua``: each boss is ``{name = "...", loot = {{itemId, "Name", "Slot, Type", quality}, ...}}``; Barrow
Deeps also has a flat ``trashLoot`` table in the same row shape. OneForAll's own file comments name its sources
(wowtbc.gg loot tables, Wowhead Forever, QuestieDB); this script folds those into one ``source`` attribution line
per raid, together with the addon's own version/license/author.

Usage::

    uv run tools/softres_loot.py --addon-dir /tmp/ofa/OneForAll
    uv run tools/softres_loot.py  # downloads the newest release from CurseForge instead

Writes ``api/src/sidequest_api/domain/softres/raid_loot.json`` (``--output`` to change that). Run via
``make softres-loot``.
"""

from __future__ import annotations

import argparse
import json
import re
import tempfile
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple

import httpx

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT = REPO_ROOT / "api/src/sidequest_api/domain/softres/raid_loot.json"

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
    args = parser.parse_args()

    if args.addon_dir is not None:
        catalog = build_catalog(args.addon_dir)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            addon_dir = download_addon(Path(tmp))
            catalog = build_catalog(addon_dir)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(catalog, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    boss_count = sum(len(raid["bosses"]) for raid in catalog["raids"])
    item_count = sum(len(boss["loot"]) for raid in catalog["raids"] for boss in raid["bosses"])
    print(f"Wrote {args.output}: {len(catalog['raids'])} raids, {boss_count} bosses, {item_count} loot rows")


if __name__ == "__main__":
    main()
