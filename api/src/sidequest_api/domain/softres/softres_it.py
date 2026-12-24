"""Softres.it raid import: a one-time public snapshot, rebuilt as SideQuest's own soft-reserves shape.

``fetch_raid`` fetches a public Softres.it raid's Inertia page (no auth, nothing forwarded to Softres.it, no
ongoing sync afterwards) and parses its embedded ``data-page`` JSON into an :class:`ImportedRaid`, which
``SoftresService.import_raid`` then saves as a new, independently managed sheet. Softres.it is treated as
untrusted: every field is validated and the import is rejected with an actionable message rather than silently
dropping, truncating or guessing at data SideQuest can't represent faithfully.
"""

from __future__ import annotations

import html
import json
import re
from typing import TYPE_CHECKING, Any

import httpx
from litestar.exceptions import HTTPException, ValidationException
from litestar.status_codes import HTTP_502_BAD_GATEWAY
from pydantic import BaseModel, Field, ValidationError

from sidequest_api.domain.softres.services import character_key
from sidequest_common.schemas import (
    MAX_RESERVES_PER_PLAYER,
    MAX_SOFTRES_ENTRIES,
    MIN_RESERVES_PER_PLAYER,
    SoftresEntryIn,
    SoftresItem,
    WowClass,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

ORIGIN = "https://softres.it"
"""The only origin a request is ever sent to; the link only ever selects the raid id, never the host or scheme."""

_TIMEOUT = 10.0
_MAX_BODY_BYTES = 4 * 1024 * 1024
_USER_AGENT = "SideQuest guild site (+https://sidequest-guild.com)"
_UNREADABLE = "Softres.it did not return a readable raid"

# ``https://softres.it/raid/<id>``, also bare, ``www.``, a trailing slash or a query string; the scheme, when
# given, must be ``https``. The id's case is preserved by the capture group regardless of ``IGNORECASE``.
_LINK_RE = re.compile(
    r"^(?:https://)?(?:www\.)?softres\.it/raid/(?P<id>[a-z0-9]{8})/?(?:[?#]\S*)?$", re.IGNORECASE | re.ASCII
)
_DATA_PAGE_RE = re.compile(r'data-page="(.*?)"\s*>', re.DOTALL)

# Instance name on Softres.it (casefolded, curly apostrophe normalized) -> SideQuest's native raid slug. Matched
# by name rather than Softres.it's own instance slug, which doesn't need to agree with ours.
_NATIVE_RAIDS: Mapping[str, str] = {
    "barrow deeps": "barrow-deeps",
    "hyjal summit": "hyjal-summit",
    "onyxia's lair": "onyxias-lair",
}
_SUPPORTED_RAID_NAMES = "Barrow Deeps, Hyjal Summit, Onyxia's Lair"

# Standard WoW specialization ids (Blizzard's own, the same ones the armory and simulation tools use), for the
# classic classes Forever supports. Used only when an entry has no linked Battle.net character (no ``armory_class``).
_SPEC_CLASSES: Mapping[int, WowClass] = {
    71: WowClass.WARRIOR,
    72: WowClass.WARRIOR,
    73: WowClass.WARRIOR,
    65: WowClass.PALADIN,
    66: WowClass.PALADIN,
    70: WowClass.PALADIN,
    253: WowClass.HUNTER,
    254: WowClass.HUNTER,
    255: WowClass.HUNTER,
    259: WowClass.ROGUE,
    260: WowClass.ROGUE,
    261: WowClass.ROGUE,
    256: WowClass.PRIEST,
    257: WowClass.PRIEST,
    258: WowClass.PRIEST,
    262: WowClass.SHAMAN,
    263: WowClass.SHAMAN,
    264: WowClass.SHAMAN,
    62: WowClass.MAGE,
    63: WowClass.MAGE,
    64: WowClass.MAGE,
    265: WowClass.WARLOCK,
    266: WowClass.WARLOCK,
    267: WowClass.WARLOCK,
    102: WowClass.DRUID,
    103: WowClass.DRUID,
    104: WowClass.DRUID,
    105: WowClass.DRUID,
}

_QUALITY_LABELS: Mapping[str, str] = {"uncommon": "UNCOMMON", "rare": "RARE", "epic": "EPIC", "legendary": "LEGENDARY"}
_UNKNOWN_QUALITY = "COMMON"


class ImportedRaid(BaseModel):
    """A Softres.it public raid, rebuilt as SideQuest's own soft-reserves shape. See :func:`fetch_raid`."""

    code: str
    raid: str = Field(description="SideQuest's native raid slug, matched by the raid's instance name.")
    locked: bool
    reserves_per_player: int
    allow_double: bool
    hard_reserves: list[int]
    entries: list[SoftresEntryIn]
    items: dict[int, SoftresItem] = Field(
        description="Every reserved or hard-reserved item id, with the metadata Softres.it's own catalog gives it."
    )


async def fetch_raid(link: str, *, transport: httpx.AsyncBaseTransport | None = None) -> ImportedRaid:
    """Fetches a public Softres.it raid and rebuilds it as an :class:`ImportedRaid` snapshot.

    ``link`` must be a Softres.it raid URL (``https://softres.it/raid/<id>``; also bare, ``www.``, with a
    trailing slash or a query string). The page is always fetched from Softres.it's own origin over HTTPS,
    following no redirects, with a bounded body size and timeout: the link only ever selects which raid to read.

    Raises :class:`ValidationException` (400) for an unparseable link, or a raid SideQuest can't import
    faithfully: not a Forever raid, not exactly one of the three supported single-instance raids, reserves hidden
    from the public, more entries or a longer name/note than SideQuest allows, or an ambiguous duplicate
    character. Raises :class:`HTTPException` (502) if Softres.it could not be reached, or answered with
    something that doesn't parse as a raid page.
    """
    raid_id = _parse_link(link)
    raw = await _fetch_raid_json(raid_id, transport=transport)
    return _build_imported_raid(raid_id, raw)


def _parse_link(link: str) -> str:
    match = _LINK_RE.match(link.strip())
    if match is None:
        msg = "Not a Softres.it raid link. Paste a link like https://softres.it/raid/AbCdEfGh."
        raise ValidationException(msg)
    return match.group("id")


async def _fetch_raid_json(raid_id: str, *, transport: httpx.AsyncBaseTransport | None) -> dict[str, Any]:
    url = f"{ORIGIN}/raid/{raid_id}"
    try:
        async with (
            httpx.AsyncClient(
                transport=transport, follow_redirects=False, timeout=_TIMEOUT, headers={"User-Agent": _USER_AGENT}
            ) as client,
            client.stream("GET", url) as response,
        ):
            if response.status_code != httpx.codes.OK:
                msg = f"Softres.it returned {response.status_code} for this raid"
                raise HTTPException(status_code=HTTP_502_BAD_GATEWAY, detail=msg)
            body = await _read_bounded(response)
    except httpx.HTTPError as exc:
        msg = "Could not reach Softres.it"
        raise HTTPException(status_code=HTTP_502_BAD_GATEWAY, detail=msg) from exc
    match = _DATA_PAGE_RE.search(body)
    if match is None:
        raise HTTPException(status_code=HTTP_502_BAD_GATEWAY, detail=_UNREADABLE)
    try:
        page = json.loads(html.unescape(match.group(1)))
        raid = page["props"]["raid"]
    except (json.JSONDecodeError, KeyError, TypeError) as exc:
        raise HTTPException(status_code=HTTP_502_BAD_GATEWAY, detail=_UNREADABLE) from exc
    if not isinstance(raid, dict) or raid.get("id") != raid_id:
        raise HTTPException(status_code=HTTP_502_BAD_GATEWAY, detail=_UNREADABLE)
    return raid


async def _read_bounded(response: httpx.Response) -> str:
    body = bytearray()
    async for chunk in response.aiter_bytes():
        body += chunk
        if len(body) > _MAX_BODY_BYTES:
            msg = "Softres.it's raid page was too large to import"
            raise HTTPException(status_code=HTTP_502_BAD_GATEWAY, detail=msg)
    return body.decode("utf-8", errors="replace")


def _build_imported_raid(raid_id: str, raid: dict[str, Any]) -> ImportedRaid:
    if raid.get("edition") != "forever":
        msg = "Only WoW Forever raids can be imported."
        raise ValidationException(msg)
    if raid.get("hide_reserves"):
        msg = "This raid hides its soft reserves from the public; SideQuest can't see the roster to import."
        raise ValidationException(msg)
    instances = raid.get("instances")
    if not isinstance(instances, list) or len(instances) != 1 or not isinstance(instances[0], dict):
        msg = "Only a single-instance raid can be imported."
        raise ValidationException(msg)
    instance = instances[0]
    native_slug = _match_native_raid(instance.get("name"))

    reserve_limit = raid.get("reserve_limit")
    if not isinstance(reserve_limit, int) or isinstance(reserve_limit, bool):
        raise HTTPException(status_code=HTTP_502_BAD_GATEWAY, detail=_UNREADABLE)
    if not MIN_RESERVES_PER_PLAYER <= reserve_limit <= MAX_RESERVES_PER_PLAYER:
        msg = (
            f"This raid reserves {reserve_limit} items per player; SideQuest only supports "
            f"{MIN_RESERVES_PER_PLAYER} to {MAX_RESERVES_PER_PLAYER}."
        )
        raise ValidationException(msg)

    raw_entries = raid.get("reserves")
    if not isinstance(raw_entries, list):
        raise HTTPException(status_code=HTTP_502_BAD_GATEWAY, detail=_UNREADABLE)
    if len(raw_entries) > MAX_SOFTRES_ENTRIES:
        msg = f"This raid has more than {MAX_SOFTRES_ENTRIES} soft reserves; SideQuest can't import that many."
        raise ValidationException(msg)

    catalog = _item_catalog(instance)
    entries: list[SoftresEntryIn] = []
    seen: dict[str, str] = {}
    referenced: set[int] = set()
    for raw_entry in raw_entries:
        entry = _build_entry(raw_entry, reserve_limit)
        key = _dedupe_key(entry.character)
        if key in seen:
            msg = f"Softres.it has two reserves for the same character ('{seen[key]}' and '{entry.character}')."
            raise ValidationException(msg)
        seen[key] = entry.character
        entries.append(entry)
        referenced.update(entry.items)

    hard_reserves = _hard_reserves(raid)
    referenced.update(hard_reserves)

    items = {item_id: _build_item(item_id, catalog) for item_id in sorted(referenced)}
    allow_double = any(len(entry.items) != len(set(entry.items)) for entry in entries)

    return ImportedRaid(
        code=raid_id,
        raid=native_slug,
        locked=bool(raid.get("locked")),
        reserves_per_player=reserve_limit,
        allow_double=allow_double,
        hard_reserves=hard_reserves,
        entries=entries,
        items=items,
    )


def _hard_reserves(raid: dict[str, Any]) -> list[int]:
    if raid.get("reserved_hard_items"):
        msg = "This raid assigns hard reserves to players. SideQuest only supports raid-wide hard reserves."
        raise ValidationException(msg)
    ids = raid.get("hard_reserves")
    if ids is None:
        return []
    if not isinstance(ids, list) or not all(isinstance(i, int) and not isinstance(i, bool) and i > 0 for i in ids):
        raise HTTPException(status_code=HTTP_502_BAD_GATEWAY, detail=_UNREADABLE)
    return list(dict.fromkeys(ids))


def _item_catalog(instance: dict[str, Any]) -> dict[int, dict[str, Any]]:
    raw_items = instance.get("items")
    if not isinstance(raw_items, list):
        raise HTTPException(status_code=HTTP_502_BAD_GATEWAY, detail=_UNREADABLE)
    catalog: dict[int, dict[str, Any]] = {}
    for raw_item in raw_items:
        if not isinstance(raw_item, dict) or not isinstance(raw_item.get("id"), int):
            raise HTTPException(status_code=HTTP_502_BAD_GATEWAY, detail=_UNREADABLE)
        catalog[raw_item["id"]] = raw_item
    return catalog


def _match_native_raid(name: object) -> str:
    key = name.replace("\u2019", "'").strip().casefold() if isinstance(name, str) else ""
    slug = _NATIVE_RAIDS.get(key)
    if slug is None:
        msg = f"'{name}' isn't one of the Forever raids SideQuest supports ({_SUPPORTED_RAID_NAMES})."
        raise ValidationException(msg)
    return slug


def _build_entry(raw: object, reserve_limit: int) -> SoftresEntryIn:
    if not isinstance(raw, dict):
        raise HTTPException(status_code=HTTP_502_BAD_GATEWAY, detail=_UNREADABLE)
    if raw.get("hidden"):
        msg = "This raid hides some reserves from the public; SideQuest can't see the full roster to import."
        raise ValidationException(msg)
    name = raw.get("name")
    items = raw.get("items")
    if (
        not isinstance(name, str)
        or not name.strip()
        or not isinstance(items, list)
        or not all(isinstance(item_id, int) and not isinstance(item_id, bool) and item_id > 0 for item_id in items)
    ):
        raise HTTPException(status_code=HTTP_502_BAD_GATEWAY, detail=_UNREADABLE)
    if raw.get("hard_items") or not 1 <= len(items) <= reserve_limit:
        msg = "A player has assigned hard reserves or a pick count outside the raid's limit. No sheet was created."
        raise ValidationException(msg)
    if "|" in name or not name.isprintable():
        msg = "A character name contains formatting or control characters. Correct the name on Softres.it first."
        raise ValidationException(msg)
    note = raw.get("note") or ""
    if not isinstance(note, str):
        raise HTTPException(status_code=HTTP_502_BAD_GATEWAY, detail=_UNREADABLE)
    try:
        return SoftresEntryIn(character=" ".join(name.split()), wow_class=_entry_class(raw), items=items, note=note)
    except ValidationError as exc:
        msg = f"'{name.strip()}' has a reserve SideQuest can't import: {exc.errors()[0].get('msg', 'invalid value')}"
        raise ValidationException(msg) from exc


def _entry_class(raw: dict[str, Any]) -> WowClass | None:
    armory_class = raw.get("armory_class")
    if isinstance(armory_class, str):
        try:
            return WowClass(armory_class.strip().lower())
        except ValueError:
            return None
    spec = raw.get("spec")
    return _SPEC_CLASSES.get(spec) if isinstance(spec, int) and not isinstance(spec, bool) else None


def _dedupe_key(character: str) -> str:
    """Like ``character_key``, but also treats a hyphen as a space (the addon's own separator)."""
    return character_key(character.replace("-", " "))


def _build_item(item_id: int, catalog: dict[int, dict[str, Any]]) -> SoftresItem:
    raw = catalog.get(item_id)
    if raw is None:
        msg = (
            f"Softres.it has a reserve or hard reserve for item {item_id}, which isn't in this raid's own loot "
            "list; the raid page looks corrupt, so no sheet was created."
        )
        raise ValidationException(msg)
    name, slot, quality = raw.get("name"), raw.get("slot"), raw.get("quality")
    if not isinstance(name, str) or not isinstance(slot, str) or not isinstance(quality, str):
        raise HTTPException(status_code=HTTP_502_BAD_GATEWAY, detail=_UNREADABLE)
    boss = raw.get("from")
    boss = boss if isinstance(boss, str) and boss not in {"", "Shared"} else None
    return SoftresItem(
        id=item_id,
        name=name,
        slot=slot,
        quality=_QUALITY_LABELS.get(quality.strip().casefold(), _UNKNOWN_QUALITY),
        boss=boss,
    )
