"""Soft reserves (SR) services: the raid/loot catalog, sheets, entries, identity, history and the `SQS1:` export.

See ``local://softres-contract.md`` for the full HTTP contract and identity rules.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import secrets
import string
import zlib
from collections import Counter
from csv import writer as csv_writer
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from io import StringIO
from pathlib import Path
from typing import TYPE_CHECKING, Any

from advanced_alchemy.repository import SQLAlchemyAsyncRepository
from advanced_alchemy.service import SQLAlchemyAsyncRepositoryService
from litestar.exceptions import HTTPException, NotFoundException, PermissionDeniedException, ValidationException
from litestar.status_codes import HTTP_409_CONFLICT
from pydantic import BaseModel
from pydantic import ValidationError as PydanticValidationError
from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import load_only

from sidequest_api.domain.items.worn import worn_items
from sidequest_api.domain.softres.suggestions import is_item_usable
from sidequest_api.lib.member_auth import is_officer
from sidequest_common.models import BattlenetCharacter, GroupSession, Member, WowCharacter
from sidequest_common.models import Pull as PullRow
from sidequest_common.models import SoftresChange as SoftresChangeRow
from sidequest_common.models import SoftresEntry as SoftresEntryRow
from sidequest_common.models import SoftresHelper as SoftresHelperRow
from sidequest_common.models import SoftresSheet as SoftresSheetRow
from sidequest_common.schemas import (
    MAX_ADDON_ITEMS_PER_ENTRY,
    MAX_ADDON_LOOT,
    MAX_ADDON_PAYLOAD_BYTES,
    MAX_EXTRA_ITEMS,
    MAX_SOFTRES_ENTRIES,
    QUALITY_LABELS,
    SOFTRES_ADDON_PREFIX,
    SOFTRES_ADDON_RETURN_PREFIX,
    SOFTRES_BONUS_PLAYER_MAX,
    SOFTRES_DELETED_RETENTION_DAYS,
    SOFTRES_DISCORD_STALE_MINUTES,
    SOFTRES_DISCORD_TIMEOUT_MESSAGE,
    SoftresAddonExport,
    SoftresAddonUpdate,
    SoftresBattlenetIdentity,
    SoftresBoss,
    SoftresBossPlan,
    SoftresChange,
    SoftresCharacter,
    SoftresDeletedSheet,
    SoftresDiscordAck,
    SoftresDiscordGroup,
    SoftresDiscordIdentity,
    SoftresDiscordRequest,
    SoftresDiscordSheetCreated,
    SoftresEntry,
    SoftresEntryIn,
    SoftresHelper,
    SoftresIdentity,
    SoftresItem,
    SoftresLimits,
    SoftresLoot,
    SoftresRaid,
    SoftresRecap,
    SoftresRecapBoss,
    SoftresRun,
    SoftresRunLoot,
    SoftresRunPage,
    SoftresSheet,
    SoftresSheetCreate,
    SoftresSheetDiscord,
    SoftresSheetFromDiscord,
    SoftresSheetSummary,
    SoftresSheetUpdate,
    WowClass,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable
    from uuid import UUID

    import httpx
    from sqlalchemy.ext.asyncio import AsyncSession
    from wow import AsyncClient

    from sidequest_api.domain.items.services import ItemsService
    from sidequest_api.domain.softres.softres_it import ImportedRaid
    from sidequest_common.schemas import SoftresAddonLoot

_RAID_LOOT_PATH = Path(__file__).parent / "raid_loot.json"
_CODE_ALPHABET = string.ascii_letters + string.digits
_CODE_LENGTH = 8
_CODE_ATTEMPTS = 20
_HELPER_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
"""No 0/O or 1/I: a helper code gets read out over voice."""
_TOKEN_BYTES = 24
_MAX_SHEET_LIST = 50
_UNKNOWN_QUALITY = "COMMON"
_NAME_DROPS_SECONDS = 3
"""How long a raid's loot waits for Wowhead. What it misses is asked again on the next visit."""
_QUALITY_INT_BY_LABEL: dict[str, int] = {label: value for value, label in QUALITY_LABELS.items()}
"""Inverse of ``QUALITY_LABELS``: a Battle.net-resolved extra item's quality string back to OneForAll's int."""


class SoftresBattlenetCharacter(BaseModel):
    """One character on the PUG soft-reserves Battle.net session, as stored in the cookie session."""

    name: str
    surname: str
    wow_class: str | None = None
    level: int


class SoftresBattlenetSession(BaseModel):
    """The PUG soft-reserves Battle.net session (``request.session[SOFTRES_BATTLENET_SESSION_KEY]``)."""

    account_id: int
    battletag: str
    characters: list[SoftresBattlenetCharacter] = []


@lru_cache(maxsize=1)
def _raid_catalog() -> dict[str, dict]:
    """The generated OneForAll catalog (``tools/softres_loot.py``), keyed by raid slug."""
    data = json.loads(_RAID_LOOT_PATH.read_text(encoding="utf-8"))
    return {raid["slug"]: raid for raid in data["raids"]}


def list_raids() -> list[SoftresRaid]:
    """Every raid soft reserves covers, from the OneForAll catalog, quality mapped to its label string."""
    raids = []
    for raid in _raid_catalog().values():
        bosses = [
            SoftresBoss(
                name=boss["name"],
                loot=[
                    SoftresItem(
                        id=item["id"],
                        name=item["name"],
                        slot=item["slot"],
                        quality=QUALITY_LABELS.get(item["quality"], _UNKNOWN_QUALITY),
                        boss=boss["name"],
                        icon=item.get("icon"),
                        added=item.get("added"),
                    )
                    for item in boss["loot"]
                ],
            )
            for boss in raid["bosses"]
        ]
        raids.append(
            SoftresRaid(slug=raid["slug"], name=raid["name"], size=raid["size"], bosses=bosses, source=raid["source"])
        )
    return raids


def raid_loot(slug: str) -> dict:
    """The catalog's raid ``slug`` with its bosses and loot. 404 if there is no such raid."""
    raid = _raid_catalog().get(slug)
    if raid is None:
        msg = f"No raid {slug}"
        raise NotFoundException(msg)
    return raid


def _raid_slug(name: str) -> str | None:
    """The slug of the raid with this display name, e.g. ``hyjal-summit`` for ``Hyjal Summit``."""
    return next((slug for slug, raid in _raid_catalog().items() if raid["name"] == name), None)


def raid_name_and_size(slug: str) -> tuple[str, int] | None:
    """``(name, size)`` for a known raid slug, or ``None`` if ``slug`` is unknown."""
    raid = _raid_catalog().get(slug)
    return (raid["name"], raid["size"]) if raid is not None else None


_PSEUDO_BOSS_NAMES = {"Trash", "Unassigned", "Added by the leader"}
"""Boss-group labels that are never real encounters: never valid in a boss plan or boss-kill status."""


def _encounter_names(slug: str) -> list[str]:
    """Every real encounter for raid ``slug``, in catalog order (excludes trash/unassigned/leader-added loot)."""
    raid = _raid_catalog().get(slug)
    if raid is None:
        return []
    return [boss["name"] for boss in raid["bosses"] if boss["name"] not in _PSEUDO_BOSS_NAMES]


ENCOUNTER_BOSSES = {
    3483: "Well of Sorrow",
    3484: "Amethrax",
    3485: "Ravus and Darlissa",
    3486: "Elder Tangleclaw",
    3487: "Del'lynar Songwood",
    3488: "Umbrinoth",
    3489: "Khalith the Dreadspinner",
    3490: "Sonya Darkhallow",
    3491: "Deepscar Matriarch",
    3337: "Bandalar",
    3338: "Old Gloomlurker",
    3339: "Time-Lost Battalion",
    3340: "Sylvestris Dusksong",
    3341: "Anara Chillwind",
    3342: "Elder Minderel",
    3343: "Tracker Stillwind",
    3344: "Ancient of Decay",
    3345: "Gharalis the Abyssal",
    3346: "Kathris the Haunted",
    3347: "Council of Thorns",
    3348: "Nythus the Dreambound",
    3349: "The Wild King",
}
"""Encounter id to its loot table's boss. The game often names the fight instead ("Priestess of the Eclipse")."""

_OTHER_DROPS = "Other drops"
_RECAP_MARGIN = timedelta(hours=6)
_RECAP_NIGHT = timedelta(hours=12)


def _sheet_state(sheet: SoftresSheetRow) -> dict[str, Any]:
    """The leader-editable parts of ``sheet``, detached from the row so an edit can be described afterwards."""
    plan = sheet.boss_plan or {}
    return {
        "title": sheet.title,
        "note": sheet.note,
        "starts_at": sheet.starts_at,
        "locks_at": sheet.locks_at,
        "reserves": sheet.reserves_per_player,
        "double": sheet.allow_double,
        "hidden": sheet.hide_reserves,
        "hard": set(sheet.hard_reserves),
        "extra": {item["id"]: item["name"] for item in sheet.extra_items},
        "downed": set(sheet.downed_bosses),
        "order": list(plan.get("order") or _encounter_names(sheet.raid)),
        "skipped": set(plan.get("skipped") or []),
        "extra_rule": plan.get("extra_rule", "ms_os"),
        "late_rule": plan.get("late_rule", "full"),
        "kinds": set(plan.get("hr_kinds") or []),
        "limits": sheet.limits,
        "require_sign_in": sheet.require_sign_in,
        "unlisted": sheet.unlisted,
    }


def _sheet_limits(sheet: SoftresSheetRow) -> SoftresLimits | None:
    """``sheet.limits`` as a validated schema, or ``None`` while nothing is set."""
    return SoftresLimits.model_validate(sheet.limits) if sheet.limits else None


_CLASS_SPECS: dict[str, tuple[str, ...]] = {
    "warrior": ("arms", "fury", "protection"),
    "paladin": ("holy", "protection", "retribution"),
    "hunter": ("beast mastery", "marksmanship", "survival"),
    "rogue": ("assassination", "combat", "subtlety"),
    "priest": ("discipline", "holy", "shadow"),
    "shaman": ("elemental", "enhancement", "restoration"),
    "mage": ("arcane", "fire", "frost"),
    "warlock": ("affliction", "demonology", "destruction"),
    "druid": ("balance", "feral (cat)", "feral (bear)", "restoration"),
}
"""Every class's talent trees, lowercased, as the Spec dropdown saves them (``softres-spec.ts``)."""
_TANK_SPECS = {"protection", "feral (bear)"}
_HEALER_SPECS = {"discipline", "restoration"}
_HOLY_HEALER_CLASSES = {"paladin", "priest"}


def _spec_role(wow_class: str | None, note: str) -> str | None:
    """The role a soft reserve's chosen spec (its ``note``) plays, for ``SoftresLimits.bonus`` role totals.

    ``None`` without a class, or when ``note`` isn't one of that class's known specs (free text, or no spec yet).
    """
    if not wow_class:
        return None
    spec = " ".join(note.split()).lower()
    if spec not in _CLASS_SPECS.get(wow_class.lower(), ()):
        return None
    if spec in _TANK_SPECS:
        return "tank"
    if spec in _HEALER_SPECS or (spec == "holy" and wow_class.lower() in _HOLY_HEALER_CLASSES):
        return "healer"
    return "dps"


def _bonus_total(limits: SoftresLimits | None, *, key: str, wow_class: str | None, role: str | None) -> int:
    """Added-up bonus reserves (player + class + role) for one soft reserve, from ``SoftresLimits.bonus``."""
    if limits is None or not limits.bonus:
        return 0
    total = 0
    for entry in limits.bonus:
        if (
            (entry.who == "player" and character_key(entry.name) == key)
            or (entry.who == "class" and wow_class is not None and entry.name == wow_class.upper())
            or (entry.who == "role" and role is not None and entry.name == role)
        ):
            total += entry.n
    return total


def _reserve_limit(
    sheet: SoftresSheetRow, limits: SoftresLimits | None, *, key: str, wow_class: str | None, note: str, late: bool
) -> int:
    """How many a save may pick: the sheet's (or late) limit plus bonus, capped at ``SOFTRES_BONUS_PLAYER_MAX``."""
    base = _late_limit(sheet) if late else sheet.reserves_per_player
    bonus = _bonus_total(limits, key=key, wow_class=wow_class, role=_spec_role(wow_class, note))
    return min(base + bonus, SOFTRES_BONUS_PLAYER_MAX)


def _class_words(classes: list[str]) -> str:
    """``["PALADIN", "WARRIOR"]`` as ``"paladins and warriors"``."""
    words = [f"{cls.lower()}s" for cls in classes]
    if len(words) == 1:
        return words[0]
    return ", ".join(words[:-1]) + f" and {words[-1]}"


def _item_name(sheet: SoftresSheetRow, item_id: int) -> str:
    raid = _raid_catalog().get(sheet.raid, {})
    for boss in raid.get("bosses", ()):
        for item in boss["loot"]:
            if item["id"] == item_id:
                return item["name"]
    for extra in sheet.extra_items:
        if extra["id"] == item_id:
            return extra["name"]
    return f"#{item_id}"


def _item_limit_row(limits: SoftresLimits | None, item_id: int) -> Any:
    if limits is None or not limits.items:
        return None
    return next((row for row in limits.items if row.id == item_id), None)


def _item_cap(limits: SoftresLimits | None, item_id: int) -> int | None:
    """The cap on how many players may reserve ``item_id``: its own, else the sheet's, else none."""
    if limits is None:
        return None
    row = _item_limit_row(limits, item_id)
    if row is not None and row.cap is not None:
        return row.cap
    return limits.cap


def _item_classes(limits: SoftresLimits | None, item_id: int) -> list[str] | None:
    row = _item_limit_row(limits, item_id)
    return row.classes if row is not None else None


_CHEAP_QUALITIES = {2, 3}
"""OneForAll's quality ints for uncommon (green) and rare (blue)."""
_CHEAP_LABELS = {"UNCOMMON", "RARE"}


def _cheap_item_ids(sheet: SoftresSheetRow) -> set[int]:
    """Every green/blue in ``sheet``'s raid loot table or extra items, for ``SoftresLimits.cheap``."""
    raid = _raid_catalog().get(sheet.raid, {})
    ids = {
        item["id"] for boss in raid.get("bosses", ()) for item in boss["loot"] if item["quality"] in _CHEAP_QUALITIES
    }
    ids |= {extra["id"] for extra in sheet.extra_items if extra.get("quality") in _CHEAP_LABELS}
    return ids


def _effective_hard_reserves(sheet: SoftresSheetRow, limits: SoftresLimits | None) -> set[int]:
    """``sheet.hard_reserves``, plus every green/blue when ``SoftresLimits.cheap`` hard-reserves them."""
    hard = set(sheet.hard_reserves)
    if limits is not None and limits.cheap is not None:
        hard |= _cheap_item_ids(sheet)
    return hard


def _hard_reserve_note(limits: SoftresLimits | None, item_id: int) -> str:
    """The Gargul export note for a hard-reserved item: its own note, else the matching ``why`` text."""
    if limits is None:
        return ""
    row = _item_limit_row(limits, item_id)
    if row is not None and row.note:
        return row.note
    if limits.why is None:
        return ""
    is_de = row.de if row is not None else False
    return (limits.why.de if is_de else limits.why.hr) or ""


def _describe_limits_change(before: dict | None, after: dict | None) -> str:
    """What changed between two sheets' ``limits`` columns, in words, for the change log."""
    old = SoftresLimits.model_validate(before) if before else SoftresLimits()
    new = SoftresLimits.model_validate(after) if after else SoftresLimits()
    lines: list[str] = []
    if old.cap != new.cap:
        lines.append(f"Players per item: {new.cap if new.cap is not None else 'no limit'}")
    if old.copies != new.copies:
        lines.append(f"Copies per item: {new.copies if new.copies is not None else 'up to their limit'}")
    if old.usable != new.usable:
        lines.append("Usable items only" if new.usable else "Any item")
    if old.cheap != new.cheap:
        cheap_labels = {"hr": "Greens/blues hard reserved", "de": "Greens/blues for disenchant"}
        lines.append(cheap_labels.get(new.cheap, "Greens/blues allowed") if new.cheap else "Greens/blues allowed")
    if (old.items or []) != (new.items or []):
        lines.append("Item rules changed")
    if (old.bonus or []) != (new.bonus or []):
        lines.append("Bonus reserves changed")
    if old.why != new.why:
        lines.append("Why text changed")
    if (old.de_kinds or []) != (new.de_kinds or []):
        lines.append("Disenchant types changed")
    return ". ".join(lines) or "Reserve limits changed"


_LATE_LABELS = {"full": "full SRs", "half": "half the SRs", "one": "1 SR", "none": "no SR"}
_KIND_LABELS = {
    "patterns": "patterns & recipes",
    "crystals": "crystals & mats",
    "mounts": "mounts & pets",
    "boe": "BoE epics",
}


_LOOT_RANK = {"award": 0, "de": 0, "traded": 0, "looted": 1, "dropped": 2}
_SAME_DROP_SECONDS = 600


def _merge_loot(first: list[dict], second: list[dict]) -> list[dict]:
    """Two people's loot logs of one raid as one, newest first.

    Both addons usually see each drop, so a row matches one for the same item and winner a few minutes apart. The one
    that says more wins, then ``first``'s.
    """
    merged, open_rows = list(first), list(range(len(first)))
    for row in second:
        match = next(
            (
                i
                for i in open_rows
                if merged[i]["id"] == row["id"]
                and abs(merged[i]["at"] - row["at"]) <= _SAME_DROP_SECONDS
                and (merged[i].get("to") == row.get("to") or not merged[i].get("to") or not row.get("to"))
            ),
            None,
        )
        if match is None:
            merged.append(row)
            continue
        open_rows.remove(match)
        if _LOOT_RANK[row["kind"]] < _LOOT_RANK[merged[match]["kind"]]:
            merged[match] = row
    return sorted(merged, key=lambda row: -row["at"])[:MAX_ADDON_LOOT]


def _describe_loot(before: list[dict], after: list[dict]) -> str | None:
    """The drops ``after`` adds or changes, one sentence each. ``None`` when it only repeats or removes rows."""
    known = {(row["id"], row["at"], row["kind"], row.get("to")) for row in before}
    lines = []
    for row in after:
        if (row["id"], row["at"], row["kind"], row.get("to")) in known:
            continue
        name = (row.get("name") or f"Item {row['id']}").replace(". ", " ")
        winner = (row.get("to") or "").replace("-", " ", 1)
        outcome = winner or ("Disenchant" if row["kind"] == "de" else "Unclaimed")
        lines.append(f"{name}: {outcome}" + (f" ({row['how']})" if row.get("how") else ""))
    shown = 10
    if len(lines) > shown:
        lines = [*lines[:shown], f"And {len(lines) - shown} more"]
    return ". ".join(lines) or None


def _late_limit(sheet: SoftresSheetRow) -> int:
    """Soft reserves for someone who joins after the first kill."""
    full = sheet.reserves_per_player
    return {"half": (full + 1) // 2, "one": 1, "none": 0}.get((sheet.boss_plan or {}).get("late_rule", "full"), full)


def _describe_sheet_change(sheet: SoftresSheetRow, before: dict[str, Any]) -> str | None:
    """What changed on ``sheet`` since ``before`` (a ``_sheet_state``), one sentence per change."""
    after = _sheet_state(sheet)
    names = {item["id"]: item["name"] for boss in _raid_catalog()[sheet.raid]["bosses"] for item in boss["loot"]}
    names |= before["extra"] | after["extra"]
    lines: list[str] = []

    def compare(key: str, added: str, removed: str, label: Callable[[Any], str] = str) -> None:
        lines.extend(added.format(name) for name in sorted(label(x) for x in after[key] - before[key]))
        lines.extend(removed.format(name) for name in sorted(label(x) for x in before[key] - after[key]))

    def item_name(item_id: int) -> str:
        return names.get(item_id, f"#{item_id}")

    compare("hard", "HR added: {}", "HR removed: {}", item_name)
    compare("downed", "{} down", "{} kill undone")
    compare("skipped", "{} skipped", "{} included")
    if after["extra_rule"] != before["extra_rule"]:
        lines.append("Extra bosses: 1 SR" if after["extra_rule"] == "one_sr" else "Extra bosses: MS > OS")
    if after["late_rule"] != before["late_rule"]:
        lines.append(f"Late players: {_LATE_LABELS[after['late_rule']]}")
    compare("kinds", "HR added: all {}", "HR removed: all {}", _KIND_LABELS.__getitem__)
    if after["limits"] != before["limits"]:
        lines.append(_describe_limits_change(before["limits"], after["limits"]))
    if after["require_sign_in"] != before["require_sign_in"]:
        lines.append("Sign-in required" if after["require_sign_in"] else "Sign-in not required")
    lines.extend(f"Item added: {name}" for item, name in after["extra"].items() if item not in before["extra"])
    lines.extend(f"Item removed: {name}" for item, name in before["extra"].items() if item not in after["extra"])
    if after["order"] != before["order"]:
        lines.append("Boss order changed")
    if after["title"] != before["title"]:
        lines.append(f"Title changed from “{before['title']}” to “{after['title']}”")
    if after["reserves"] != before["reserves"]:
        lines.append(f"SR limit changed from {before['reserves']} to {after['reserves']}")
    for key, on, off in (
        ("double", "Double reserves on", "Double reserves off"),
        ("hidden", "Reserves hidden", "Reserves visible"),
        ("unlisted", "Hidden from past raids", "Shown in past raids"),
    ):
        if after[key] != before[key]:
            lines.append(on if after[key] else off)
    lines.extend(
        text
        for key, text in (
            ("note", "Note changed"),
            ("starts_at", "Start time changed"),
            ("locks_at", "Lock time changed"),
        )
        if after[key] != before[key]
    )
    return ". ".join(lines) or None


_RECAP_PULL_COLUMNS = (
    PullRow.public_id,
    PullRow.encounter_id,
    PullRow.encounter_name,
    PullRow.success,
    PullRow.boss_hp_pct_end,
    PullRow.fight_ms,
    PullRow.started_at,
)


_PLAIN_SETTINGS = (
    "title",
    "reserves_per_player",
    "allow_double",
    "hide_reserves",
    "note",
    "require_sign_in",
    "unlisted",
)
_RUNS_PAGE_SIZE = 20
_RUN_COLUMNS = (
    SoftresSheetRow.code,
    SoftresSheetRow.title,
    SoftresSheetRow.raid,
    SoftresSheetRow.starts_at,
    SoftresSheetRow.created_at,
    SoftresSheetRow.ended_at,
    SoftresSheetRow.reserves_per_player,
    SoftresSheetRow.downed_bosses,
    SoftresSheetRow.loot,
    SoftresSheetRow.created_by,
    SoftresSheetRow.unlisted,
)
_MAX_RUN_LOOT = 3000
_WON = {"award", "looted", "traded"}


def _run_bosses_down(sheet: SoftresSheetRow) -> int:
    looted = {boss["name"] for boss in _loot_bosses(sheet.raid, {row["id"] for row in sheet.loot}).values()}
    return len((looted | set(sheet.downed_bosses)) & set(_encounter_names(sheet.raid)))


def _run_happened(sheet: SoftresSheetRow) -> bool:
    """Whether ``sheet`` was a raid worth listing: something died or someone won something."""
    return bool(sheet.loot or sheet.ended_at) and (
        any(row["kind"] in _WON for row in sheet.loot) or _run_bosses_down(sheet) > 0
    )


def _drop_boss(sources: dict[int, dict], item_id: int) -> str:
    source = sources.get(item_id)
    return source["name"] if source is not None and source["name"] != "Unassigned" else _OTHER_DROPS


def _drop(row: dict, catalog: dict[int, dict], entries: dict[str, SoftresEntryRow]) -> SoftresLoot:
    """One row of a sheet's loot log, for display."""
    item = catalog.get(row["id"], {})
    character = " ".join(row["to"].replace("-", " ", 1).split()) if row.get("to") else None
    entry = entries.get(character_key(character)) if character else None
    return SoftresLoot(
        item_id=row["id"],
        name=item.get("name") or row.get("name") or f"Item {row['id']}",
        slot=item.get("slot", ""),
        quality=QUALITY_LABELS.get(item.get("quality", 4), _UNKNOWN_QUALITY),
        icon=item.get("icon"),
        kind=row["kind"],
        character=character,
        wow_class=_safe_wow_class(entry.wow_class) if entry is not None else None,
        from_character=row["from"].replace("-", " ", 1) if row.get("from") else None,
        detail=row.get("how"),
        reserved=entry is not None and row["id"] in entry.items,
        at=datetime.fromtimestamp(row["at"], tz=UTC),
    )


def _run_started(sheet: SoftresSheetRow) -> datetime:
    """When ``sheet``'s raid started: its first drop, or else the time on the sheet."""
    if sheet.loot:
        return datetime.fromtimestamp(min(row["at"] for row in sheet.loot), tz=UTC)
    return sheet.starts_at or sheet.created_at


@lru_cache
def _catalog_names(slug: str) -> dict[int, str]:
    return {item_id: item["name"] for item_id, item in _catalog_items(slug).items()}


@lru_cache
def _catalog_items(slug: str) -> dict[int, dict]:
    return {item["id"]: item for boss in _raid_catalog()[slug]["bosses"] for item in boss["loot"]}


def _run_mentions(sheet: SoftresSheetRow, needle: str) -> bool:
    """Whether ``needle`` (casefolded) is in the name of an item that dropped or of someone who got one."""
    names = _catalog_names(sheet.raid)
    return any(
        needle in (names.get(row["id"]) or row.get("name") or "").casefold()
        or needle in (row.get("to") or "").replace("-", " ").casefold()
        for row in sheet.loot
    )


def _pull_boss(pull: PullRow) -> str:
    """The loot table's name for ``pull``'s boss."""
    return ENCOUNTER_BOSSES.get(pull.encounter_id, pull.encounter_name)


def _loot_bosses(slug: str, item_ids: set[int], *, encounters_only: bool = True) -> dict[int, dict]:
    """The one boss each item drops from. An item several bosses share is left out: it proves no kill."""
    sources: dict[int, dict | None] = {}
    for boss in _raid_catalog()[slug]["bosses"]:
        if encounters_only and boss["name"] in _PSEUDO_BOSS_NAMES:
            continue
        for item in boss["loot"]:
            if item["id"] in item_ids:
                sources[item["id"]] = None if item["id"] in sources else boss
    return {item_id: boss for item_id, boss in sources.items() if boss is not None}


def _raid_item_ids(slug: str) -> set[int]:
    raid = _raid_catalog().get(slug)
    if raid is None:
        return set()
    return {item["id"] for boss in raid["bosses"] for item in boss["loot"]}


def character_key(character: str) -> str:
    """The casefolded, whitespace-collapsed key a sheet's entries are keyed by (one entry per name)."""
    return " ".join(character.split()).casefold()


def _battlenet_match(battlenet: SoftresBattlenetSession | None, character: str) -> SoftresBattlenetCharacter | None:
    if battlenet is None:
        return None
    key = character_key(character)
    for candidate in battlenet.characters:
        if character_key(f"{candidate.name} {candidate.surname}") == key:
            return candidate
    return None


def _actor_label(*, member: Member | None, battlenet: SoftresBattlenetSession | None, is_battlenet: bool) -> str:
    if is_battlenet and battlenet is not None:
        return f"Battle.net: {battlenet.battletag}"
    if member is not None:
        return f"Discord: {member.display_name}"
    return "Name only"


def _safe_wow_class(value: str | None) -> WowClass | None:
    try:
        return WowClass(value) if value else None
    except ValueError:
        return None


def _quality_int(label: str) -> int:
    """A Battle.net-resolved extra item's quality label back to the SQS1 export's OneForAll int."""
    return _QUALITY_INT_BY_LABEL.get(label, 1)


_UNHASHED_ADDON_FIELDS = {"loot", "ended_at", "loot_only", "create", "items"}
"""Not part of an addon update's identity: saved separately, or only describe the picks that are."""

_ADDON_SHEET_AGE = timedelta(days=14)
_ADDON_SHEET_LIMIT = 3

_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _csv_safe(value: str) -> str:
    """Neutralises spreadsheet formula injection in a cell sourced from anonymous typed input."""
    return f"'{value}" if value.startswith(_CSV_FORMULA_PREFIXES) else value


def _sheet_fingerprint(sheet: SoftresSheetRow, entries: list[SoftresEntryRow]) -> str:
    """A hash of everything a SideQuest addon `SQR1:` apply could race with.

    Entries, hard reserves, boss plan, kills, and the settings that gate what an entry may reserve. Two
    fingerprints for the same sheet match if and only if none of that data changed between them; used to detect
    a site edit that raced a later addon apply in the same `generated_at` generation.
    """
    state = {
        "entries": sorted([entry.character_key, list(entry.items), entry.wow_class, entry.note] for entry in entries),
        "hard_reserves": sorted(sheet.hard_reserves),
        "boss_plan": sheet.boss_plan,
        "downed_bosses": sorted(sheet.downed_bosses),
        "reserves_per_player": sheet.reserves_per_player,
        "allow_double": sheet.allow_double,
    }
    if sheet.limits:  # Only affects the fingerprint once set, so it stays valid for sheets from before this existed.
        state["limits"] = sheet.limits
    return hashlib.sha256(json.dumps(state, sort_keys=True, default=str).encode()).hexdigest()


async def purge_deleted_sheets(session: AsyncSession) -> None:
    """Erases sheets deleted more than ``SOFTRES_DELETED_RETENTION_DAYS`` ago, with their entries and history."""
    cutoff = datetime.now(UTC) - timedelta(days=SOFTRES_DELETED_RETENTION_DAYS)
    await session.execute(delete(SoftresSheetRow).where(SoftresSheetRow.deleted_at <= cutoff))
    await session.commit()


class SoftresSheetRepository(SQLAlchemyAsyncRepository[SoftresSheetRow]):
    """``SoftresSheet`` persistence."""

    model_type = SoftresSheetRow


class SoftresService(SQLAlchemyAsyncRepositoryService[SoftresSheetRow]):
    """Soft-reserves sheets, entries, identity resolution, history and the addon/CSV exports."""

    repository_type = SoftresSheetRepository

    # --- Sheets --------------------------------------------------------------------------------------------------

    async def _unique_code(self) -> str:
        session = self.repository.session
        for _ in range(_CODE_ATTEMPTS):
            candidate = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(_CODE_LENGTH))
            exists = (
                await session.execute(select(SoftresSheetRow.id).where(SoftresSheetRow.code == candidate))
            ).scalar_one_or_none()
            if exists is None:
                return candidate
        msg = "Could not generate a unique sheet code"
        raise HTTPException(status_code=500, detail=msg)

    async def _resolve_extra_items(
        self, item_ids: list[int], *, items_service: ItemsService, game_data: AsyncClient | None
    ) -> list[dict]:
        if not item_ids:
            return []
        if len(item_ids) > MAX_EXTRA_ITEMS:
            msg = f"At most {MAX_EXTRA_ITEMS} extra items"
            raise ValidationException(msg)
        if game_data is None:
            msg = "Battle.net is not configured"
            raise HTTPException(status_code=503, detail=msg)
        resolved = []
        for item_id in item_ids:
            try:
                item = await items_service.get_item(item_id, game_data)
            except NotFoundException as exc:
                msg = f"Unknown item {item_id}"
                raise ValidationException(msg) from exc
            resolved.append(
                {"id": item.item_id, "name": item.name, "slot": item.inventory_type_name, "quality": item.quality}
            )
        return resolved

    async def create_sheet(
        self, creator: Member, data: SoftresSheetCreate, *, items_service: ItemsService, game_data: AsyncClient | None
    ) -> SoftresSheetRow:
        """Creates a new sheet for ``creator``, resolving ``extra_items`` through Battle.net."""
        extra_items = await self._resolve_extra_items(
            data.extra_items, items_service=items_service, game_data=game_data
        )
        code = await self._unique_code()
        sheet = SoftresSheetRow(
            code=code,
            raid=data.raid,
            title=data.title,
            starts_at=data.starts_at,
            locks_at=data.locks_at,
            reserves_per_player=data.reserves_per_player,
            allow_double=data.allow_double,
            hide_reserves=data.hide_reserves,
            note=data.note,
            hard_reserves=list(dict.fromkeys(data.hard_reserves)),
            extra_items=extra_items,
            limits=None if data.limits is None or data.limits.is_empty() else data.limits.model_dump(exclude_none=True),
            require_sign_in=data.require_sign_in,
            created_by=creator.id,
        )
        sheet = await self.create(sheet, auto_commit=True)
        await self._log(sheet.id, action="created", character=None, before=[], after=[], actor=creator.display_name)
        return sheet

    async def copy_for_next_raid(
        self, sheet: SoftresSheetRow, *, moved_by: timedelta, starts_at: datetime
    ) -> SoftresSheetRow:
        """An empty sheet with ``sheet``'s rules for the next raid of a repeating signup. The caller commits."""
        copied = ("raid", "title", "reserves_per_player", "allow_double", "hide_reserves", "note", "hard_reserves")
        copied += ("extra_items", "limits", "boss_plan", "require_sign_in", "unlisted", "created_by")
        copy = SoftresSheetRow(
            code=await self._unique_code(),
            starts_at=starts_at,
            locks_at=sheet.locks_at + moved_by if sheet.locks_at is not None else None,
            **{field: getattr(sheet, field) for field in copied},
        )
        self.repository.session.add(copy)
        await self.repository.session.flush()
        await self._log(
            copy.id, action="created", character=None, before=[], after=[], actor="Repeating raid", commit=False
        )
        return copy

    async def import_raid(
        self, creator: Member, raid: ImportedRaid, *, target: SoftresSheetRow | None = None
    ) -> SoftresSheetRow:
        """Copy public picks atomically. Never replace players or claim their account identities."""
        if not raid.entries and not raid.hard_reserves:
            msg = "Softres.it returned no public reserves. Check the raid link and visibility. Nothing was imported."
            raise ValidationException(msg)
        session = self.repository.session
        if target is not None:
            # Recheck after the remote fetch, under the sheet lock, before changing any rules.
            await session.refresh(target, with_for_update=True)
            if target.raid != raid.raid:
                msg = "That Softres.it link is for a different raid. Nothing was imported."
                raise ValidationException(msg)
            if await self._entry_count(target.id):
                msg = "This sheet already has player picks. Import into a new sheet instead."
                raise HTTPException(status_code=HTTP_409_CONFLICT, detail=msg)
            sheet = target
        else:
            sheet = SoftresSheetRow(
                code=await self._unique_code(),
                raid=raid.raid,
                title=f"{_raid_catalog()[raid.raid]['name']} · Softres.it {raid.code}",
                note=f"Copied from https://softres.it/raid/{raid.code}. Changes do not sync.",
                reserves_per_player=raid.reserves_per_player,
                allow_double=raid.allow_double,
                hard_reserves=[],
                extra_items=[],
                created_by=creator.id,
            )
        hard = list(dict.fromkeys([*sheet.hard_reserves, *raid.hard_reserves]))
        wanted = {item for pick in raid.entries for item in pick.items}
        if not wanted.isdisjoint(hard):
            msg = "A player picked a hard-reserved item. Resolve the conflict before importing."
            raise ValidationException(msg)
        wanted.update(raid.hard_reserves)
        extra_ids = wanted - self._all_item_ids(sheet)
        if len(extra_ids) + len(sheet.extra_items) > MAX_EXTRA_ITEMS or not extra_ids.issubset(raid.items):
            msg = "This raid has too many extra items or missing loot data. Nothing was imported."
            raise ValidationException(msg)
        now = datetime.now(UTC)
        sheet.reserves_per_player = max(sheet.reserves_per_player, raid.reserves_per_player)
        sheet.allow_double = sheet.allow_double or raid.allow_double
        if raid.locked and not sheet.locked_at:
            sheet.locked_at = now
        before = _sheet_state(sheet) if target is not None else None
        sheet.hard_reserves = hard
        if extra_ids:
            extras = [raid.items[i].model_dump(exclude={"boss"}) for i in sorted(extra_ids)]
            sheet.extra_items = [*sheet.extra_items, *extras]
        session.add(sheet)
        await session.flush()
        await self._log(
            sheet.id,
            action="created" if before is None else "settings",
            character=None,
            before=[],
            after=[],
            detail=". ".join(
                filter(None, ("Imported from Softres.it", _describe_sheet_change(sheet, before) if before else None))
            ),
            actor=creator.display_name,
            at=now,
            commit=False,
        )
        for pick in raid.entries:
            session.add(self._manager_entry(sheet, pick))
            await self._log(
                sheet.id,
                action="leader_added",
                character=pick.character,
                before=[],
                after=pick.items,
                actor=creator.display_name,
                at=now,
                commit=False,
            )
        await session.commit()
        await session.refresh(sheet)
        return sheet

    async def list_sheets(self, member: Member, *, officer_role_ids: list[int]) -> list[SoftresSheetSummary]:
        """Sheets ``member`` created or helps run; every sheet if they are an officer. Newest first, 50 max."""
        session = self.repository.session
        statement = (
            select(SoftresSheetRow)
            .where(SoftresSheetRow.deleted_at.is_(None))
            .order_by(SoftresSheetRow.created_at.desc())
            .limit(_MAX_SHEET_LIST)
        )
        if not is_officer(member, officer_role_ids):
            statement = statement.where(or_(SoftresSheetRow.created_by == member.id, self._helped_by(member)))
        sheets = (await session.execute(statement)).scalars().all()
        return [await self._summary_schema(sheet) for sheet in sheets]

    async def list_deleted(self, member: Member, *, officer_role_ids: list[int]) -> list[SoftresDeletedSheet]:
        """Deleted sheets ``member`` can still restore, latest first: their own, or everyone's for an officer."""
        retention = timedelta(days=SOFTRES_DELETED_RETENTION_DAYS)
        statement = (
            select(SoftresSheetRow)
            .where(SoftresSheetRow.deleted_at > datetime.now(UTC) - retention)
            .order_by(SoftresSheetRow.deleted_at.desc())
            .limit(_MAX_SHEET_LIST)
        )
        if not is_officer(member, officer_role_ids):
            statement = statement.where(SoftresSheetRow.created_by == member.id)
        sheets = (await self.repository.session.execute(statement)).scalars().all()
        return [
            SoftresDeletedSheet(
                **(await self._summary_schema(sheet)).model_dump(),
                deleted_at=sheet.deleted_at,
                deleted_by=sheet.deleted_by or "Unknown",
                erased_at=sheet.deleted_at + retention,
            )
            for sheet in sheets
            if sheet.deleted_at is not None
        ]

    async def get_deleted_sheet(self, code: str) -> SoftresSheetRow:
        """The restorable deleted sheet ``code``. 404 if it is live, unknown or past its retention."""
        cutoff = datetime.now(UTC) - timedelta(days=SOFTRES_DELETED_RETENTION_DAYS)
        sheet = await self.get_one_or_none(code=code)
        if sheet is None or sheet.deleted_at is None or sheet.deleted_at <= cutoff:
            msg = f"No deleted soft-reserves sheet {code}"
            raise NotFoundException(msg)
        return sheet

    async def get_sheet(self, code: str) -> SoftresSheetRow:
        """The sheet with public id ``code``. 404 if unknown or deleted."""
        sheet = await self.get_one_or_none(code=code)
        if sheet is None or sheet.deleted_at is not None:
            msg = f"No soft-reserves sheet {code}"
            raise NotFoundException(msg)
        return sheet

    @staticmethod
    def is_locked(sheet: SoftresSheetRow, *, now: datetime | None = None) -> bool:
        """Whether ``sheet`` is locked: ``locked_at`` set, or ``locks_at`` already passed."""
        if sheet.locked_at is not None:
            return True
        now = now or datetime.now(UTC)
        return sheet.locks_at is not None and sheet.locks_at <= now

    @staticmethod
    def owns(sheet: SoftresSheetRow, member: Member | None, officer_role_ids: list[int]) -> bool:
        """Whether ``member`` is in charge of ``sheet``: its creator or an officer, still in the guild."""
        if member is None or not member.is_guild_member:
            return False
        return sheet.created_by == member.id or is_officer(member, officer_role_ids)

    async def can_manage(self, sheet: SoftresSheetRow, member: Member | None, officer_role_ids: list[int]) -> bool:
        """Whether ``member`` may run ``sheet``: its owner, or someone who entered its helper code."""
        if self.owns(sheet, member, officer_role_ids):
            return True
        return member is not None and await self._find_helper(sheet.id, member.id) is not None

    # --- Helpers ---------------------------------------------------------------------------------------------

    async def _find_helper(self, sheet_id: UUID, member_id: int) -> SoftresHelperRow | None:
        statement = select(SoftresHelperRow).where(
            SoftresHelperRow.sheet_id == sheet_id, SoftresHelperRow.member_id == member_id
        )
        return await self.repository.session.scalar(statement)

    async def _helper_ids(self, sheet: SoftresSheetRow) -> list[int]:
        statement = select(SoftresHelperRow.member_id).where(SoftresHelperRow.sheet_id == sheet.id)
        return list(await self.repository.session.scalars(statement))

    @staticmethod
    def _helped_by(member: Member) -> Any:
        return SoftresSheetRow.id.in_(select(SoftresHelperRow.sheet_id).where(SoftresHelperRow.member_id == member.id))

    async def set_helper_code(self, sheet: SoftresSheetRow, *, on: bool, actor: Member) -> None:
        """Gives ``sheet`` a new helper code, or takes it away.

        Either way the old one stops working. People who already joined stay.
        """
        had = sheet.helper_code is not None
        if not on and not had:
            return
        code = "".join(secrets.choice(_HELPER_ALPHABET) for _ in range(_CODE_LENGTH))
        sheet.helper_code = code if on else None
        await self.update(sheet, auto_commit=True)
        detail = ("Replaced the old code" if had else "New code") if on else "Code turned off"
        await self._log(
            sheet.id, action="helper_code", character=None, before=[], after=[], detail=detail, actor=actor.display_name
        )

    async def join_as_helper(
        self, sheet: SoftresSheetRow, typed: str, *, actor: Member, officer_role_ids: list[int]
    ) -> None:
        """Lets ``actor`` help run ``sheet``. 403 on a wrong or withdrawn code."""
        typed = "".join(char for char in typed.upper() if char.isalnum())
        if sheet.helper_code is None or not secrets.compare_digest(typed.encode(), sheet.helper_code.encode()):
            msg = "That helper code doesn't work. Ask the raid leader for a new one."
            raise PermissionDeniedException(msg)
        if await self.can_manage(sheet, actor, officer_role_ids):
            return
        session = self.repository.session
        session.add(SoftresHelperRow(sheet_id=sheet.id, member_id=actor.id))
        try:
            await session.commit()
        except IntegrityError:  # A double click: they joined a moment ago.
            await session.rollback()
            await session.refresh(sheet)
            return
        await self._log(sheet.id, action="helper_joined", character=None, before=[], after=[], actor=actor.display_name)

    async def remove_helper(self, sheet: SoftresSheetRow, helper_id: UUID, *, actor: Member, owner: bool) -> None:
        """Removes a helper: themselves, or anyone if ``owner``. 404 unknown, 403 for another helper.

        Removing someone else also replaces the code they know.
        """
        session = self.repository.session
        helper = await session.get(SoftresHelperRow, helper_id)
        if helper is None or helper.sheet_id != sheet.id:
            msg = f"No helper {helper_id} on this sheet"
            raise NotFoundException(msg)
        leaving = helper.member_id == actor.id
        if not leaving and not owner:
            msg = "Only the sheet's leader can remove a helper"
            raise PermissionDeniedException(msg)
        member = await session.get(Member, helper.member_id)
        await session.delete(helper)
        await session.commit()
        await session.refresh(sheet)
        await self._log(
            sheet.id,
            action="helper_left" if leaving else "helper_removed",
            character=None,
            before=[],
            after=[],
            detail=None if leaving or member is None else member.display_name,
            actor=actor.display_name,
        )
        if not leaving and sheet.helper_code is not None:
            await self.set_helper_code(sheet, on=True, actor=actor)

    async def _helpers(self, sheet: SoftresSheetRow, viewer: Member | None) -> list[SoftresHelper]:
        statement = (
            select(SoftresHelperRow, Member)
            .join(Member, Member.id == SoftresHelperRow.member_id)
            .where(SoftresHelperRow.sheet_id == sheet.id)
            .order_by(SoftresHelperRow.created_at)
        )
        return [
            SoftresHelper(
                id=helper.id,
                name=member.display_name,
                joined_at=helper.created_at,
                is_me=viewer is not None and viewer.id == member.id,
            )
            for helper, member in await self.repository.session.execute(statement)
        ]

    @staticmethod
    def _set_boss_status(sheet: SoftresSheetRow, name: str, *, down: bool) -> None:
        bosses = _raid_catalog()[sheet.raid]["bosses"]
        if name in _PSEUDO_BOSS_NAMES or not any(boss["name"] == name for boss in bosses):
            msg = "Choose a boss from this raid."
            raise ValidationException(msg)
        marked = set(sheet.downed_bosses)
        if down:
            marked.add(name)
        else:
            marked.discard(name)
        sheet.downed_bosses = [boss["name"] for boss in bosses if boss["name"] in marked]

    @staticmethod
    def _validate_boss_plan(sheet: SoftresSheetRow, plan: SoftresBossPlan) -> dict:
        """Validates ``plan`` against the sheet's raid.

        ``order`` must be exactly its real encounters, once each; ``skipped`` may only name encounters already in
        ``order``. Never touches picks or kills.
        """
        encounters = set(_encounter_names(sheet.raid))
        if len(set(plan.order)) != len(plan.order) or set(plan.order) != encounters:
            msg = "The boss plan must list each of this raid's bosses exactly once."
            raise ValidationException(msg)
        if len(set(plan.skipped)) != len(plan.skipped) or not set(plan.skipped) <= set(plan.order):
            msg = "Skipped bosses must be drawn from the boss plan's order, without duplicates."
            raise ValidationException(msg)
        # Older clients and the addon only edit the route. Keep the leader's other rules.
        saved = sheet.boss_plan or {}
        rules = {key: saved[key] for key in ("extra_rule", "late_rule", "hr_kinds") if key in saved}
        rules |= plan.model_dump(include={"extra_rule", "late_rule", "hr_kinds"} & plan.model_fields_set)
        return {"order": list(plan.order), "skipped": list(plan.skipped), **rules}

    @staticmethod
    def _apply_lock(sheet: SoftresSheetRow, data: SoftresSheetUpdate, now: datetime) -> str:
        if data.locked is None:
            if "locks_at" in data.model_fields_set:
                sheet.locks_at = data.locks_at
            return "settings"
        if data.locked:
            sheet.locked_at = now
            return "locked"
        sheet.locked_at = None
        sheet.locks_at = None
        return "unlocked"

    async def update_sheet(
        self,
        sheet: SoftresSheetRow,
        data: SoftresSheetUpdate,
        *,
        items_service: ItemsService,
        game_data: AsyncClient | None,
        actor: Member,
    ) -> SoftresSheetRow:
        """Applies the present fields of ``data`` to ``sheet``, logging a `settings`/`locked`/`unlocked` change."""
        now = datetime.now(UTC)
        if data.boss_status is not None:
            # Two officers can mark different kills from stale copies of the same sheet.
            await self.repository.session.refresh(sheet, attribute_names=["downed_bosses"], with_for_update=True)
        before = _sheet_state(sheet)
        if data.boss_status is not None:
            self._set_boss_status(sheet, data.boss_status.name, down=data.boss_status.down)
        if data.boss_plan is not None:
            sheet.boss_plan = self._validate_boss_plan(sheet, data.boss_plan)
        if "starts_at" in data.model_fields_set:
            sheet.starts_at = data.starts_at
        for field in _PLAIN_SETTINGS:
            value = getattr(data, field)
            if value is not None:
                setattr(sheet, field, value)
        if data.hard_reserves is not None:
            sheet.hard_reserves = list(dict.fromkeys(data.hard_reserves))
        if data.extra_items is not None:
            sheet.extra_items = await self._resolve_extra_items(
                data.extra_items, items_service=items_service, game_data=game_data
            )
        if "limits" in data.model_fields_set:
            sheet.limits = (
                None if data.limits is None or data.limits.is_empty() else data.limits.model_dump(exclude_none=True)
            )
        action = self._apply_lock(sheet, data, now)
        if data.ended is not None and data.ended != (sheet.ended_at is not None):
            action = "ended" if data.ended else "reopened"
            await self._set_ended(sheet, now if data.ended else None)
        detail = _describe_sheet_change(sheet, before)
        await self.update(sheet, auto_commit=True)
        await self._log(
            sheet.id,
            action=action,
            character=None,
            before=[],
            after=[],
            detail=detail,
            actor=actor.display_name,
            at=now,
        )
        return sheet

    async def delete_sheet(self, sheet: SoftresSheetRow, *, actor: Member) -> None:
        """Hides ``sheet`` everywhere, keeping it restorable until ``purge_deleted_sheets`` erases it."""
        now = datetime.now(UTC)
        sheet.deleted_at, sheet.deleted_by = now, actor.display_name
        await self._log(
            sheet.id, action="deleted", character=None, before=[], after=[], actor=actor.display_name, at=now
        )

    async def restore_sheet(self, sheet: SoftresSheetRow, *, actor: Member) -> None:
        """Brings back a deleted ``sheet`` under the same link, with its picks, kills and history."""
        if sheet.discord_channel_id is not None:
            # The Discord group may have started another sheet while this one was gone. A channel has one sheet.
            taken = select(SoftresSheetRow.id).where(
                SoftresSheetRow.discord_channel_id == sheet.discord_channel_id,
                SoftresSheetRow.deleted_at.is_(None),
            )
            if (await self.repository.session.execute(taken.limit(1))).scalar_one_or_none() is not None:
                sheet.discord_status = sheet.discord_invite_url = sheet.discord_error = None
                sheet.discord_channel_id = sheet.discord_session_id = None
        sheet.deleted_at = sheet.deleted_by = None
        await self._log(sheet.id, action="restored", character=None, before=[], after=[], actor=actor.display_name)

    # --- Discord one-click PUG group ----------------------------------------------------------------------------

    async def _discord_status(self, sheet: SoftresSheetRow, *, now: datetime) -> str | None:
        """``sheet.discord_status``, derived: ``ready`` with an ended ``GroupSession`` reads as ``ended``.

        A ``requested`` older than ``SOFTRES_DISCORD_STALE_MINUTES`` reads as ``failed``.
        """
        status = sheet.discord_status
        if status is None:
            return None
        if status == "ready" and sheet.discord_session_id is not None:
            group_session = await self.repository.session.get(GroupSession, sheet.discord_session_id)
            if group_session is not None and group_session.ended_at is not None:
                return "ended"
            return "ready"
        if status == "requested" and sheet.discord_requested_at is not None:
            stale_at = sheet.discord_requested_at + timedelta(minutes=SOFTRES_DISCORD_STALE_MINUTES)
            if now >= stale_at:
                return "failed"
        return status

    async def discord_schema(
        self, sheet: SoftresSheetRow, *, guild_id: int, now: datetime | None = None
    ) -> SoftresSheetDiscord | None:
        """``sheet``'s Discord group, as every viewer sees it. ``None`` until a manager first requests one."""
        if sheet.discord_status is None:
            return None
        now = now or datetime.now(UTC)
        status = await self._discord_status(sheet, now=now)
        went_stale = sheet.discord_status == "requested" and status == "failed"
        error = SOFTRES_DISCORD_TIMEOUT_MESSAGE if went_stale else sheet.discord_error
        channel_url = (
            f"https://discord.com/channels/{guild_id}/{sheet.discord_channel_id}"
            if status == "ready" and sheet.discord_channel_id is not None
            else None
        )
        assert sheet.discord_requested_at is not None  # noqa: S101 - set together with discord_status
        return SoftresSheetDiscord(
            status=status,  # type: ignore[arg-type]
            invite_url=sheet.discord_invite_url if status == "ready" else None,
            channel_url=channel_url,
            requested_at=sheet.discord_requested_at,
            error=error if status == "failed" else None,
        )

    async def request_discord(self, sheet: SoftresSheetRow, *, actor: Member) -> SoftresSheetRow:
        """Requests a one-click PUG Discord group for ``sheet``. 409 ``discord_busy`` if one is already live."""
        now = datetime.now(UTC)
        status = await self._discord_status(sheet, now=now)
        if status in ("requested", "ready"):
            msg = "discord_busy"
            raise HTTPException(status_code=HTTP_409_CONFLICT, detail=msg)
        sheet.discord_status = "requested"
        sheet.discord_requested_at = now
        sheet.discord_requested_by = actor.id
        sheet.discord_invite_url = None
        sheet.discord_channel_id = None
        sheet.discord_session_id = None
        sheet.discord_error = None
        await self.update(sheet, auto_commit=True)
        await self._log(
            sheet.id, action="discord_requested", character=None, before=[], after=[], actor=actor.display_name, at=now
        )
        return sheet

    async def list_discord_requests(self, *, base_url: str) -> list[SoftresDiscordRequest]:
        """Sheets awaiting the bot's Discord group ack, oldest first.

        Only those requested within the last ``SOFTRES_DISCORD_STALE_MINUTES`` minutes: a stale request reads as
        ``failed`` on the sheet and is not listed here again.
        """
        session = self.repository.session
        now = datetime.now(UTC)
        stale_before = now - timedelta(minutes=SOFTRES_DISCORD_STALE_MINUTES)
        statement = (
            select(SoftresSheetRow)
            .where(
                SoftresSheetRow.deleted_at.is_(None),
                SoftresSheetRow.discord_status == "requested",
                SoftresSheetRow.discord_requested_at >= stale_before,
            )
            .order_by(SoftresSheetRow.discord_requested_at)
        )
        sheets = (await session.execute(statement)).scalars().all()
        requests = []
        for sheet in sheets:
            if sheet.discord_requested_by is None:
                continue
            requester = await session.get(Member, sheet.discord_requested_by)
            if requester is None:
                continue
            name_size = raid_name_and_size(sheet.raid)
            requests.append(
                SoftresDiscordRequest(
                    code=sheet.code,
                    title=sheet.title,
                    raid_name=name_size[0] if name_size else sheet.raid,
                    raid_size=name_size[1] if name_size else 0,
                    reserves_per_player=sheet.reserves_per_player,
                    starts_at=sheet.starts_at,
                    sheet_url=f"{base_url}/softres/sheet/?id={sheet.code}",
                    requester_discord_id=str(requester.discord_id),
                    requested_at=sheet.discord_requested_at,  # type: ignore[arg-type]
                )
            )
        return requests

    async def ack_discord_request(self, code: str, data: SoftresDiscordAck) -> None:
        """Records the bot's Discord group creation result. 404 unknown code; 409 if not awaiting an ack."""
        sheet = await self.get_sheet(code)
        if sheet.discord_status != "requested":
            msg = "Already acknowledged"
            raise HTTPException(status_code=HTTP_409_CONFLICT, detail=msg)
        now = datetime.now(UTC)
        if data.ok:
            sheet.discord_status = "ready"
            sheet.discord_invite_url = data.invite_url
            sheet.discord_channel_id = int(data.channel_id) if data.channel_id is not None else None
            sheet.discord_session_id = data.session_id
            sheet.discord_error = None
            action = "discord_ready"
        else:
            sheet.discord_status = "failed"
            sheet.discord_invite_url = None
            sheet.discord_channel_id = None
            sheet.discord_session_id = None
            sheet.discord_error = data.error
            action = "discord_failed"
        await self.update(sheet, auto_commit=True)
        await self._log(sheet.id, action=action, character=None, before=[], after=[], actor="Discord bot", at=now)

    async def get_discord_group(self, channel_id: int, *, base_url: str) -> SoftresDiscordGroup:
        """The listen-in speaker list for the sheet-opened PUG group on ``channel_id``. 404 if none.

        Speakers: the sheet's creator and Discord group requester, entries saved by a signed-in Discord member,
        and members whose linked ``WowCharacter`` (name + surname) matches an entry's character, case-insensitively.
        """
        session = self.repository.session
        statement = select(SoftresSheetRow).where(
            SoftresSheetRow.discord_channel_id == channel_id, SoftresSheetRow.deleted_at.is_(None)
        )
        sheet = (await session.execute(statement)).scalar_one_or_none()
        if sheet is None:
            msg = f"No soft-reserves Discord group on channel {channel_id}"
            raise NotFoundException(msg)
        entries = await self._entries(sheet.id)
        member_ids: list[int] = [sheet.created_by, *await self._helper_ids(sheet)]
        if sheet.discord_requested_by is not None:
            member_ids.append(sheet.discord_requested_by)
        member_ids.extend(entry.member_id for entry in entries if entry.member_id is not None)
        entry_keys = {entry.character_key for entry in entries}
        if entry_keys:
            characters_statement = select(WowCharacter).where(
                WowCharacter.member_id.is_not(None), WowCharacter.surname.is_not(None)
            )
            characters = (await session.execute(characters_statement)).scalars()
            member_ids.extend(
                character.member_id  # type: ignore[misc]
                for character in characters
                if character_key(f"{character.name} {character.surname}") in entry_keys
            )
        unique_ids = list(dict.fromkeys(member_ids))
        members_statement = select(Member).where(Member.id.in_(unique_ids))
        discord_id_by_member_id = {
            member.id: str(member.discord_id) for member in (await session.execute(members_statement)).scalars()
        }
        speaker_discord_ids = [discord_id_by_member_id[mid] for mid in unique_ids if mid in discord_id_by_member_id]
        return SoftresDiscordGroup(
            code=sheet.code,
            title=sheet.title,
            sheet_url=f"{base_url}/softres/sheet/?id={sheet.code}",
            speaker_discord_ids=speaker_discord_ids,
        )

    async def create_sheet_from_discord(
        self, data: SoftresSheetFromDiscord, *, creator: Member, base_url: str
    ) -> SoftresDiscordSheetCreated:
        """Starts a sheet for an already-open PUG Discord raid group, linked ready.

        409 ``already_linked`` (with the existing sheet's ``code`` in ``extra``) if the group's channel already
        has a non-ended linked sheet.
        """
        channel_id = int(data.channel_id)
        session = self.repository.session
        now = datetime.now(UTC)
        existing = (
            await session.execute(
                select(SoftresSheetRow).where(
                    SoftresSheetRow.discord_channel_id == channel_id, SoftresSheetRow.deleted_at.is_(None)
                )
            )
        ).scalar_one_or_none()
        if existing is not None and await self._discord_status(existing, now=now) != "ended":
            msg = "already_linked"
            raise HTTPException(status_code=HTTP_409_CONFLICT, detail=msg, extra={"code": existing.code})
        code = await self._unique_code()
        sheet = SoftresSheetRow(
            code=code,
            raid=data.raid,
            title=data.title,
            starts_at=data.starts_at,
            reserves_per_player=data.reserves_per_player,
            created_by=creator.id,
            discord_status="ready",
            discord_requested_at=now,
            discord_requested_by=creator.id,
            discord_invite_url=data.invite_url,
            discord_channel_id=channel_id,
            discord_session_id=data.session_id,
        )
        sheet = await self.create(sheet, auto_commit=True)
        await self._log(
            sheet.id,
            action="created",
            character=None,
            before=[],
            after=[],
            actor=f"Discord: {creator.display_name}",
            at=now,
        )
        await self._log(
            sheet.id, action="discord_ready", character=None, before=[], after=[], actor="Discord bot", at=now
        )
        return SoftresDiscordSheetCreated(code=sheet.code, sheet_url=f"{base_url}/softres/sheet/?id={sheet.code}")

    # --- Item validation -------------------------------------------------------------------------------------

    def _all_item_ids(self, sheet: SoftresSheetRow) -> set[int]:
        return _raid_item_ids(sheet.raid) | {item["id"] for item in sheet.extra_items}

    def _validate_entry_items(
        self,
        sheet: SoftresSheetRow,
        items: list[int],
        *,
        hard_reserves: set[int] | None = None,
        limit: int | None = None,
    ) -> None:
        if not items:
            msg = "items must not be empty"
            raise ValidationException(msg)
        limit = limit or sheet.reserves_per_player
        if len(items) > limit:
            msg = f"At most {limit} items on this sheet"
            raise ValidationException(msg)
        if not sheet.allow_double and len(items) != len(set(items)):
            msg = "Repeats are not allowed on this sheet"
            raise ValidationException(msg)
        allowed = self._all_item_ids(sheet)
        if hard_reserves is None:
            hard_reserves = set(sheet.hard_reserves)
        for item_id in items:
            if item_id not in allowed:
                msg = f"Unknown item {item_id}"
                raise ValidationException(msg)
            if item_id in hard_reserves:
                msg = f"Item {item_id} is hard-reserved"
                raise ValidationException(msg)

    # --- Entries: lookups --------------------------------------------------------------------------------------

    async def _entries(self, sheet_id: UUID, *, lock: bool = False) -> list[SoftresEntryRow]:
        session = self.repository.session
        statement = (
            select(SoftresEntryRow).where(SoftresEntryRow.sheet_id == sheet_id).order_by(SoftresEntryRow.created_at)
        )
        if lock:
            statement = statement.with_for_update()
        return list((await session.execute(statement)).scalars())

    async def _entry_count(self, sheet_id: UUID) -> int:
        session = self.repository.session
        statement = select(SoftresEntryRow.id).where(SoftresEntryRow.sheet_id == sheet_id)
        return len((await session.execute(statement)).scalars().all())

    async def _find_by_member(self, sheet_id: UUID, member_id: int) -> SoftresEntryRow | None:
        session = self.repository.session
        statement = select(SoftresEntryRow).where(
            SoftresEntryRow.sheet_id == sheet_id, SoftresEntryRow.member_id == member_id
        )
        return (await session.execute(statement)).scalar_one_or_none()

    async def _find_by_battlenet(self, sheet_id: UUID, account_id: int) -> SoftresEntryRow | None:
        session = self.repository.session
        statement = select(SoftresEntryRow).where(
            SoftresEntryRow.sheet_id == sheet_id, SoftresEntryRow.battlenet_account_id == account_id
        )
        return (await session.execute(statement)).scalar_one_or_none()

    async def _find_by_token(self, sheet_id: UUID, token: str) -> SoftresEntryRow | None:
        session = self.repository.session
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        statement = select(SoftresEntryRow).where(
            SoftresEntryRow.sheet_id == sheet_id, SoftresEntryRow.token_hash == token_hash
        )
        return (await session.execute(statement)).scalar_one_or_none()

    async def _find_by_name(self, sheet_id: UUID, key: str) -> SoftresEntryRow | None:
        session = self.repository.session
        statement = select(SoftresEntryRow).where(
            SoftresEntryRow.sheet_id == sheet_id, SoftresEntryRow.character_key == key
        )
        return (await session.execute(statement)).scalar_one_or_none()

    async def resolve_viewer_entry(
        self,
        sheet: SoftresSheetRow,
        *,
        member: Member | None,
        battlenet: SoftresBattlenetSession | None,
        token: str | None,
    ) -> SoftresEntryRow | None:
        """The viewer's own entry on ``sheet``: by session member, else softres Battle.net account, else token."""
        if member is not None:
            found = await self._find_by_member(sheet.id, member.id)
            if found is not None:
                return found
        account_id = battlenet.account_id if battlenet else member.battlenet_id if member else None
        if account_id is not None:
            found = await self._find_by_battlenet(sheet.id, account_id)
            if found is not None:
                return found
        if token:
            return await self._find_by_token(sheet.id, token)
        return None

    # --- Entries: mutations ------------------------------------------------------------------------------------

    @staticmethod
    def _resolve_put_identity(
        data: SoftresEntryIn, *, member: Member | None, battlenet: SoftresBattlenetSession | None
    ) -> tuple[int | None, int | None, str | None, bool]:
        """``(member_id, battlenet_account_id, wow_class, is_battlenet)`` for a ``PUT /entry`` save."""
        battlenet_character = _battlenet_match(battlenet, data.character)
        if battlenet_character is not None:
            member_id = member.id if member is not None else None
            return member_id, battlenet.account_id, battlenet_character.wow_class, True  # type: ignore[union-attr]
        if member is not None:
            return member.id, None, (data.wow_class.value if data.wow_class else None), False
        return None, None, (data.wow_class.value if data.wow_class else None), False

    @staticmethod
    def _entry_detail(entry: SoftresEntryRow, *, character: str, wow_class: str | None, note: str) -> str | None:
        """What an edit changes on ``entry`` besides its picks, for the history. Call before applying the edit."""
        lines = []
        if entry.character != character:
            lines.append(f"Renamed from {entry.character}")
        if entry.wow_class != wow_class:
            lines.append(f"Class: {(wow_class or 'unknown').title()}")
        if entry.note != note:
            lines.append(f"Spec: {note}" if note else "Spec cleared")
        return ". ".join(lines) or None

    @staticmethod
    def _apply_entry_fields(entry: SoftresEntryRow, data: SoftresEntryIn, *, key: str, wow_class: str | None) -> None:
        entry.character = data.character
        entry.character_key = key
        entry.wow_class = wow_class
        entry.items = data.items
        entry.note = data.note

    async def _find_by_identity(
        self, sheet_id: UUID, *, member_id: int | None, battlenet_account_id: int | None, token: str | None
    ) -> SoftresEntryRow | None:
        """Same member → Battle.net → token fallthrough as ``resolve_viewer_entry``, for a ``PUT /entry`` save."""
        if member_id is not None:
            found = await self._find_by_member(sheet_id, member_id)
            if found is not None:
                return found
        if battlenet_account_id is not None:
            found = await self._find_by_battlenet(sheet_id, battlenet_account_id)
            if found is not None:
                return found
        if token:
            return await self._find_by_token(sheet_id, token)
        return None

    async def _update_or_taken(self, entry: SoftresEntryRow) -> None:
        """Commits already-mutated, session-attached ``entry``; turns a racing unique-name commit into 409 ``taken``.

        ``SoftresEntryRow`` lives in a different table than this service's bound model (``SoftresSheetRow``), so
        the generic ``self.update()`` would look ``entry.id`` up there instead; a plain commit persists the
        attribute changes the caller already made.
        """
        session = self.repository.session
        try:
            await session.commit()
        except IntegrityError as exc:
            await session.rollback()
            msg = "taken"
            raise HTTPException(status_code=HTTP_409_CONFLICT, detail=msg) from exc
        await session.refresh(entry)

    async def _delete_entry(self, entry: SoftresEntryRow) -> None:
        """Deletes a session-attached ``entry`` directly: ``self.delete()`` is bound to ``SoftresSheetRow``."""
        session = self.repository.session
        await session.delete(entry)
        await session.commit()

    @staticmethod
    def _check_late_picks(
        sheet: SoftresSheetRow, items: list[int], existing: SoftresEntryRow | None, *, limit: int
    ) -> None:
        """What the late rule, plus bonus, allows.

        After the first kill a player keeps what they have and adds no more than ``limit``.
        """
        if sheet.downed_bosses and len(items) > max(limit, len(existing.items) if existing else 0):
            allowance = f"{limit} soft reserve{'' if limit == 1 else 's'}" if limit else "no soft reserves"
            msg = f"The raid has started. Late players get {allowance} on this sheet."
            raise ValidationException(msg)

    def _enforce_item_limits(
        self,
        sheet: SoftresSheetRow,
        items: list[int],
        *,
        limits: SoftresLimits | None,
        wow_class: str | None,
        viewer_key: str,
        existing_id: UUID | None,
        entries: list[SoftresEntryRow],
        wowsims_dir: Path,
    ) -> None:
        """Checks ``items`` against `SoftresLimits` copies/cap/classes/usable.

        The viewer's own save only: a manager or the addon bypasses all of this.
        """
        if limits is None:
            return
        if sheet.allow_double and limits.copies is not None:
            for item_id, n in Counter(items).items():
                if n > limits.copies:
                    msg = f"At most {limits.copies} copies of {_item_name(sheet, item_id)} each"
                    raise ValidationException(msg)
        safe_class = _safe_wow_class(wow_class)
        kept = next((entry.items for entry in entries if entry.id == existing_id), [])
        for item_id in dict.fromkeys(items):
            row = _item_limit_row(limits, item_id)
            if row is not None and row.open and item_id not in kept:
                msg = f"Nobody can reserve {_item_name(sheet, item_id)}. Everyone rolls for it."
                raise ValidationException(msg)
            cap = _item_cap(limits, item_id)
            if cap is not None:
                holders = {
                    entry.character_key for entry in entries if item_id in entry.items and entry.id != existing_id
                }
                if viewer_key not in holders and len(holders) >= cap:
                    plural = "" if cap == 1 else "s"
                    msg = f"{_item_name(sheet, item_id)} already has its {cap} player{plural}"
                    raise ValidationException(msg)
            classes = _item_classes(limits, item_id)
            if classes is not None and (wow_class is None or wow_class.upper() not in classes):
                msg = f"Only {_class_words(classes)} can reserve {_item_name(sheet, item_id)}"
                raise ValidationException(msg)
            if limits.usable and safe_class is not None:
                name = _item_name(sheet, item_id)
                if not is_item_usable(item_id, name, safe_class, wowsims_dir):
                    msg = f"{safe_class.value.title()}s can't use {name}"
                    raise ValidationException(msg)

    async def _prepare_put_entry(
        self,
        sheet: SoftresSheetRow,
        data: SoftresEntryIn,
        *,
        member: Member | None,
        battlenet: SoftresBattlenetSession | None,
        token: str | None,
        wowsims_dir: Path,
    ) -> tuple[int | None, int | None, str | None, bool, SoftresEntryRow | None, SoftresEntryRow | None, str]:
        """Resolves identity, enforces sign-in/limit/cap/classes/usable, and returns what ``put_entry`` saves with.

        Locks the sheet (and its entries) first, so a cap can't be beaten by a concurrent save, like the addon path.
        """
        key = character_key(data.character)
        battlenet = battlenet or await self._guild_battlenet(member)
        member_id, battlenet_account_id, wow_class, is_battlenet = self._resolve_put_identity(
            data, member=member, battlenet=battlenet
        )
        if sheet.require_sign_in and member_id is None and not is_battlenet:
            msg = (
                "Sign in with Discord, or pick a character from your linked Battle.net account, "
                "to save a soft reserve on this sheet."
            )
            raise PermissionDeniedException(msg)
        await self.repository.session.refresh(sheet, with_for_update=True)
        entries = await self._entries(sheet.id, lock=True)
        limits = _sheet_limits(sheet)
        existing_by_identity = await self._find_by_identity(
            sheet.id, member_id=member_id, battlenet_account_id=battlenet_account_id, token=token
        )
        existing_by_name = await self._find_by_name(sheet.id, key)
        actor_label = _actor_label(member=member, battlenet=battlenet, is_battlenet=is_battlenet)
        existing = existing_by_identity or existing_by_name
        late_limit = _reserve_limit(sheet, limits, key=key, wow_class=wow_class, note=data.note, late=True)
        self._check_late_picks(sheet, data.items, existing, limit=late_limit)
        full_limit = _reserve_limit(sheet, limits, key=key, wow_class=wow_class, note=data.note, late=False)
        self._validate_entry_items(
            sheet, data.items, hard_reserves=_effective_hard_reserves(sheet, limits), limit=full_limit
        )
        self._enforce_item_limits(
            sheet,
            data.items,
            limits=limits,
            wow_class=wow_class,
            viewer_key=key,
            existing_id=existing.id if existing else None,
            entries=entries,
            wowsims_dir=wowsims_dir,
        )
        identity = (member_id, battlenet_account_id, wow_class, is_battlenet)
        return (*identity, existing_by_identity, existing_by_name, actor_label)

    async def put_entry(
        self,
        sheet: SoftresSheetRow,
        data: SoftresEntryIn,
        *,
        member: Member | None,
        battlenet: SoftresBattlenetSession | None,
        token: str | None,
        wowsims_dir: Path,
    ) -> tuple[SoftresEntryRow, str | None]:
        """Creates or replaces the viewer's own entry.

        409 ``locked``/``taken``/``full``; 400 on bad items, over the limit (sheet, item cap/copies incl. bonus),
        restricted classes, unusable items, or a required sign-in.
        """
        if self.is_locked(sheet):
            msg = "locked"
            raise HTTPException(status_code=HTTP_409_CONFLICT, detail=msg)
        key = character_key(data.character)
        prepared = await self._prepare_put_entry(
            sheet, data, member=member, battlenet=battlenet, token=token, wowsims_dir=wowsims_dir
        )
        member_id, battlenet_account_id, wow_class, is_battlenet = prepared[:4]
        existing_by_identity, existing_by_name, actor_label = prepared[4:]

        if existing_by_name is not None and (
            existing_by_identity is None or existing_by_name.id != existing_by_identity.id
        ):
            if not (is_battlenet and not existing_by_name.battlenet_account_id):
                msg = "taken"
                raise HTTPException(status_code=HTTP_409_CONFLICT, detail=msg)
            before = list(existing_by_name.items)
            self._apply_entry_fields(existing_by_name, data, key=key, wow_class=wow_class)
            existing_by_name.member_id = member_id
            existing_by_name.battlenet_account_id = battlenet_account_id
            existing_by_name.token_hash = None
            await self._update_or_taken(existing_by_name)
            await self._log(
                sheet.id,
                action="claimed",
                character=data.character,
                before=before,
                after=data.items,
                actor=actor_label,
            )
            return existing_by_name, None

        if existing_by_identity is not None:
            before = list(existing_by_identity.items)
            detail = self._entry_detail(
                existing_by_identity, character=data.character, wow_class=wow_class, note=data.note
            )
            if member_id is not None:
                existing_by_identity.member_id = member_id
            if battlenet_account_id is not None or existing_by_identity.character_key != key:
                existing_by_identity.battlenet_account_id = battlenet_account_id
            self._apply_entry_fields(existing_by_identity, data, key=key, wow_class=wow_class)
            await self._update_or_taken(existing_by_identity)
            await self._log(
                sheet.id,
                action="changed",
                character=data.character,
                before=before,
                after=data.items,
                detail=detail,
                actor=actor_label,
            )
            return existing_by_identity, None

        if await self._entry_count(sheet.id) >= MAX_SOFTRES_ENTRIES:
            msg = "full"
            raise HTTPException(status_code=HTTP_409_CONFLICT, detail=msg)
        typed_only = member_id is None and battlenet_account_id is None
        new_token = secrets.token_urlsafe(_TOKEN_BYTES) if typed_only else None
        entry = SoftresEntryRow(
            sheet_id=sheet.id,
            character=data.character,
            character_key=key,
            wow_class=wow_class,
            items=data.items,
            note=data.note,
            member_id=member_id,
            battlenet_account_id=battlenet_account_id,
            token_hash=hashlib.sha256(new_token.encode()).hexdigest() if new_token else None,
        )
        session = self.repository.session
        session.add(entry)
        try:
            await session.commit()
        except IntegrityError as exc:
            await session.rollback()
            msg = "taken"
            raise HTTPException(status_code=HTTP_409_CONFLICT, detail=msg) from exc
        await session.refresh(entry)
        await self._log(
            sheet.id,
            action="reserved",
            character=data.character,
            before=[],
            after=data.items,
            actor=actor_label,
        )
        return entry, new_token

    async def delete_own_entry(
        self,
        sheet: SoftresSheetRow,
        *,
        member: Member | None,
        battlenet: SoftresBattlenetSession | None,
        token: str | None,
    ) -> None:
        """Deletes the viewer's own entry. 404 if they have none."""
        entry = await self.resolve_viewer_entry(sheet, member=member, battlenet=battlenet, token=token)
        if entry is None:
            msg = "No soft reserve to remove"
            raise NotFoundException(msg)
        actor_label = _actor_label(
            member=member, battlenet=battlenet, is_battlenet=entry.battlenet_account_id is not None
        )
        before = list(entry.items)
        character = entry.character
        await self._delete_entry(entry)
        await self._log(sheet.id, action="removed", character=character, before=before, after=[], actor=actor_label)

    @staticmethod
    def _manager_entry(sheet: SoftresSheetRow, data: SoftresEntryIn) -> SoftresEntryRow:
        return SoftresEntryRow(
            sheet_id=sheet.id,
            character=data.character,
            character_key=character_key(data.character),
            wow_class=data.wow_class.value if data.wow_class else None,
            items=data.items,
            note=data.note,
        )

    async def add_entry_as_manager(
        self, sheet: SoftresSheetRow, data: SoftresEntryIn, *, actor: Member
    ) -> SoftresEntryRow:
        """Adds an entry for someone else (e.g. a whispered SR).

        Ignores locks, caps, classes, usability and sign-in, but keeps the count limit, including bonus reserves.
        409 ``taken``.
        """
        limits = _sheet_limits(sheet)
        wow_class = data.wow_class.value if data.wow_class else None
        limit = _reserve_limit(
            sheet, limits, key=character_key(data.character), wow_class=wow_class, note=data.note, late=False
        )
        self._validate_entry_items(
            sheet, data.items, hard_reserves=_effective_hard_reserves(sheet, limits), limit=limit
        )
        entry = self._manager_entry(sheet, data)
        if await self._find_by_name(sheet.id, entry.character_key) is not None:
            msg = "taken"
            raise HTTPException(status_code=HTTP_409_CONFLICT, detail=msg)
        session = self.repository.session
        session.add(entry)
        try:
            await session.commit()
        except IntegrityError as exc:
            await session.rollback()
            msg = "taken"
            raise HTTPException(status_code=HTTP_409_CONFLICT, detail=msg) from exc
        await session.refresh(entry)
        await self._log(
            sheet.id,
            action="leader_added",
            character=data.character,
            before=[],
            after=data.items,
            actor=actor.display_name,
        )
        return entry

    async def _get_entry(self, sheet_id: UUID, entry_id: UUID) -> SoftresEntryRow:
        entry = await self.repository.session.get(SoftresEntryRow, entry_id)
        if entry is None or entry.sheet_id != sheet_id:
            msg = f"No soft-reserves entry {entry_id}"
            raise NotFoundException(msg)
        return entry

    async def update_entry_as_manager(
        self, sheet: SoftresSheetRow, entry_id: UUID, data: SoftresEntryIn, *, actor: Member
    ) -> SoftresEntryRow:
        """Fixes a typo'd name/class/items on an existing entry.

        Ignores locks, caps, classes, usability and sign-in, but keeps the count limit, including bonus reserves.
        404 unknown, 409 ``taken``.
        """
        entry = await self._get_entry(sheet.id, entry_id)
        limits = _sheet_limits(sheet)
        wow_class_for_limit = data.wow_class.value if data.wow_class else None
        limit = _reserve_limit(
            sheet, limits, key=character_key(data.character), wow_class=wow_class_for_limit, note=data.note, late=False
        )
        self._validate_entry_items(
            sheet, data.items, hard_reserves=_effective_hard_reserves(sheet, limits), limit=limit
        )
        key = character_key(data.character)
        other = await self._find_by_name(sheet.id, key)
        if other is not None and other.id != entry.id:
            msg = "taken"
            raise HTTPException(status_code=HTTP_409_CONFLICT, detail=msg)
        before = list(entry.items)
        wow_class = data.wow_class.value if data.wow_class else None
        detail = self._entry_detail(entry, character=data.character, wow_class=wow_class, note=data.note)
        self._apply_entry_fields(entry, data, key=key, wow_class=wow_class)
        await self._update_or_taken(entry)
        await self._log(
            sheet.id,
            action="leader_changed",
            character=data.character,
            before=before,
            after=data.items,
            detail=detail,
            actor=actor.display_name,
        )
        return entry

    async def delete_entry_as_manager(self, sheet: SoftresSheetRow, entry_id: UUID, *, actor: Member) -> None:
        """Removes an entry. Ignores locks. 404 unknown."""
        entry = await self._get_entry(sheet.id, entry_id)
        before = list(entry.items)
        character = entry.character
        await self._delete_entry(entry)
        await self._log(
            sheet.id, action="leader_removed", character=character, before=before, after=[], actor=actor.display_name
        )

    # --- History -------------------------------------------------------------------------------------------------

    async def _log(
        self,
        sheet_id: UUID,
        *,
        action: str,
        character: str | None,
        before: list[int],
        after: list[int],
        actor: str,
        detail: str | None = None,
        at: datetime | None = None,
        commit: bool = True,
    ) -> None:
        session = self.repository.session
        session.add(
            SoftresChangeRow(
                sheet_id=sheet_id,
                action=action,
                character=character,
                items_before=before,
                items_after=after,
                detail=detail,
                actor=actor,
                at=at or datetime.now(UTC),
            )
        )
        if commit:
            await session.commit()

    async def history(self, sheet: SoftresSheetRow) -> list[SoftresChange]:
        """``sheet``'s logged changes, newest first."""
        session = self.repository.session
        statement = (
            select(SoftresChangeRow).where(SoftresChangeRow.sheet_id == sheet.id).order_by(SoftresChangeRow.at.desc())
        )
        rows = (await session.execute(statement)).scalars()
        return [SoftresChange.model_validate(row) for row in rows]

    # --- Schema building -------------------------------------------------------------------------------------

    async def entry_schema(self, entry: SoftresEntryRow, *, reveal: bool) -> SoftresEntry:
        """``entry`` as a response schema; ``discord_name`` only filled when ``reveal`` (the viewer can manage)."""
        discord_name = None
        if reveal and entry.member_id is not None:
            member = await self.repository.session.get(Member, entry.member_id)
            discord_name = member.display_name if member is not None else None
        return SoftresEntry(
            id=entry.id,
            character=entry.character,
            wow_class=_safe_wow_class(entry.wow_class),
            items=list(entry.items),
            note=entry.note,
            discord=entry.member_id is not None,
            battlenet=entry.battlenet_account_id is not None,
            discord_name=discord_name,
            created_at=entry.created_at,
            updated_at=entry.updated_at,
        )

    async def _summary_schema(self, sheet: SoftresSheetRow) -> SoftresSheetSummary:
        leader = await self.repository.session.get(Member, sheet.created_by)
        name_size = raid_name_and_size(sheet.raid)
        count = await self._entry_count(sheet.id)
        return SoftresSheetSummary(
            code=sheet.code,
            title=sheet.title,
            raid=sheet.raid,
            raid_name=name_size[0] if name_size else sheet.raid,
            starts_at=sheet.starts_at,
            locked=self.is_locked(sheet),
            entry_count=count,
            leader_name=leader.display_name if leader is not None else "Unknown",
            created_at=sheet.created_at,
            ended_at=sheet.ended_at,
        )

    async def sheet_schema(
        self,
        sheet: SoftresSheetRow,
        *,
        member: Member | None,
        officer_role_ids: list[int],
        battlenet: SoftresBattlenetSession | None,
        token: str | None,
        guild_id: int,
    ) -> SoftresSheet:
        """The full response for a sheet, scoped to one viewer (what they may see, and their own entry)."""
        owner = self.owns(sheet, member, officer_role_ids)
        manager = owner or await self.can_manage(sheet, member, officer_role_ids)
        mine_row = await self.resolve_viewer_entry(sheet, member=member, battlenet=battlenet, token=token)
        entries = await self._entries(sheet.id)
        locked = self.is_locked(sheet)
        hidden = sheet.hide_reserves and not locked and not manager
        leader = await self.repository.session.get(Member, sheet.created_by)
        name_size = raid_name_and_size(sheet.raid)
        return SoftresSheet(
            code=sheet.code,
            title=sheet.title,
            raid=sheet.raid,
            raid_name=name_size[0] if name_size else sheet.raid,
            raid_size=name_size[1] if name_size else 0,
            starts_at=sheet.starts_at,
            locks_at=sheet.locks_at,
            reserves_per_player=sheet.reserves_per_player,
            allow_double=sheet.allow_double,
            hide_reserves=sheet.hide_reserves,
            locked=locked,
            locked_at=sheet.locked_at,
            note=sheet.note,
            hard_reserves=list(sheet.hard_reserves),
            downed_bosses=sheet.downed_bosses,
            boss_plan=SoftresBossPlan(**sheet.boss_plan) if sheet.boss_plan else None,
            extra_items=[
                SoftresItem(id=item["id"], name=item["name"], slot=item["slot"], quality=item["quality"], boss=None)
                for item in sheet.extra_items
            ],
            limits=_sheet_limits(sheet),
            require_sign_in=sheet.require_sign_in,
            leader_name=leader.display_name if leader is not None else "Unknown",
            can_manage=manager,
            is_owner=owner,
            helper_code=sheet.helper_code if owner else None,
            helpers=await self._helpers(sheet, member) if manager else [],
            entry_count=len(entries),
            hidden=hidden,
            entries=[] if hidden else [await self.entry_schema(entry, reveal=manager) for entry in entries],
            mine=await self.entry_schema(mine_row, reveal=manager) if mine_row is not None else None,
            created_at=sheet.created_at,
            updated_at=sheet.updated_at,
            ended_at=sheet.ended_at,
            discord=await self.discord_schema(sheet, guild_id=guild_id),
        )

    # --- Raid recap ------------------------------------------------------------------------------------------

    async def _raid_pulls(self, sheet: SoftresSheetRow) -> list[PullRow]:
        """The recorded pulls of ``sheet``'s raid, oldest first.

        A pull is only linked to a sheet with a start time, so an unlinked one also counts when the sheet's
        creator or a helper uploaded it during the raid.
        """
        runners = [sheet.created_by, *await self._helper_ids(sheet)]
        if sheet.loot:
            times = [datetime.fromtimestamp(row["at"], tz=UTC) for row in sheet.loot]
            start, end = min(times) - _RECAP_MARGIN, max(times) + _RECAP_MARGIN
        else:
            start = sheet.starts_at - _RECAP_MARGIN if sheet.starts_at else sheet.created_at
            end = (sheet.starts_at or sheet.created_at) + _RECAP_NIGHT
        unlinked = (
            PullRow.softres_sheet_id.is_(None)
            & PullRow.uploaded_by.in_(runners)
            & PullRow.started_at.between(start, end)
        )
        statement = (
            select(PullRow)
            .where(or_(PullRow.softres_sheet_id == sheet.id, unlinked))
            .order_by(PullRow.started_at)
            .options(load_only(*_RECAP_PULL_COLUMNS))
        )
        pulls = (await self.repository.session.execute(statement)).scalars()
        encounters = set(_encounter_names(sheet.raid))
        return [pull for pull in pulls if _pull_boss(pull) in encounters]

    async def _set_ended(self, sheet: SoftresSheetRow, at: datetime | None) -> None:
        """Ends (and locks) or reopens ``sheet``'s raid. Ending marks every boss with a kill or loot as down."""
        sheet.ended_at = at
        if at is None:
            return
        sheet.locked_at = sheet.locked_at or at
        killed = {_pull_boss(pull) for pull in await self._raid_pulls(sheet) if pull.success}
        looted = {boss["name"] for boss in _loot_bosses(sheet.raid, {row["id"] for row in sheet.loot}).values()}
        down = set(sheet.downed_bosses) | killed | looted
        sheet.downed_bosses = [name for name in _encounter_names(sheet.raid) if name in down]

    async def _guild_runs(self) -> list[tuple[datetime, SoftresSheetRow, Member]]:
        """Every raid a guild member ran on soft reserves with its start, newest first, hidden ones included."""
        statement = (
            select(SoftresSheetRow, Member)
            .join(Member, Member.id == SoftresSheetRow.created_by)
            .where(SoftresSheetRow.deleted_at.is_(None), Member.is_guild_member.is_(True))
            .options(load_only(*_RUN_COLUMNS))
        )
        runs = [
            (_run_started(sheet), sheet, leader)
            for sheet, leader in (await self.repository.session.execute(statement)).tuples()
            if _run_happened(sheet)
        ]
        return sorted(runs, key=lambda run: run[0], reverse=True)

    async def list_runs(
        self,
        viewer: Member,
        *,
        officer_role_ids: list[int],
        raid: str | None = None,
        query: str | None = None,
        page: int = 1,
        hidden: bool = False,
    ) -> SoftresRunPage:
        """The guild's past raids. With ``hidden``, only those kept off the list that ``viewer`` could show again."""
        session = self.repository.session
        helping = set(
            (
                await session.scalars(select(SoftresHelperRow.sheet_id).where(SoftresHelperRow.member_id == viewer.id))
            ).all()
        )

        def manages(sheet: SoftresSheetRow) -> bool:
            return self.owns(sheet, viewer, officer_role_ids) or sheet.id in helping

        everything = await self._guild_runs()
        put_away = [run for run in everything if run[1].unlisted and manages(run[1])]
        needle = " ".join((query or "").casefold().split())
        runs = [
            run
            for run in (put_away if hidden else [run for run in everything if not run[1].unlisted])
            if (raid is None or run[1].raid == raid) and (not needle or _run_mentions(run[1], needle))
        ]
        shown = runs[(page - 1) * _RUNS_PAGE_SIZE : page * _RUNS_PAGE_SIZE]
        counts: dict[UUID, int] = {}
        if shown:
            entries = (
                select(SoftresEntryRow.sheet_id, func.count())
                .where(SoftresEntryRow.sheet_id.in_([sheet.id for _, sheet, _ in shown]))
                .group_by(SoftresEntryRow.sheet_id)
            )
            counts = dict((await session.execute(entries)).tuples().all())
        items = []
        for at, sheet, leader in shown:
            kinds = Counter(row["kind"] for row in sheet.loot)
            items.append(
                SoftresRun(
                    code=sheet.code,
                    title=sheet.title,
                    raid=sheet.raid,
                    raid_name=_raid_catalog()[sheet.raid]["name"],
                    leader_name=leader.display_name,
                    at=at,
                    ended=sheet.ended_at is not None,
                    reserves_per_player=sheet.reserves_per_player,
                    entry_count=counts.get(sheet.id, 0),
                    bosses_down=_run_bosses_down(sheet),
                    boss_count=len(_encounter_names(sheet.raid)),
                    awarded=sum(kinds[kind] for kind in _WON),
                    disenchanted=kinds["de"],
                    can_manage=manages(sheet),
                )
            )
        return SoftresRunPage(
            items=items,
            hidden=len(put_away),
            page=page,
            page_count=max(1, -(-len(runs) // _RUNS_PAGE_SIZE)),
            total=len(runs),
        )

    async def _name_drops(self, drops: Iterable[SoftresLoot], wowhead: httpx.AsyncClient) -> None:
        """Fills in drops that aren't in their raid's loot table, such as patterns and quest items."""
        unknown = [drop for drop in drops if drop.icon is None]
        if not unknown:
            return
        items, _ = await worn_items(
            self.repository.session, wowhead, {drop.item_id for drop in unknown}, seconds=_NAME_DROPS_SECONDS
        )
        for drop in unknown:
            if item := items.get(drop.item_id):
                drop.name, drop.quality, drop.icon = item

    async def list_run_loot(self, wowhead: httpx.AsyncClient) -> list[SoftresRunLoot]:
        """Everything won or disenchanted in the guild's listed raids, newest first."""
        runs = [sheet for _, sheet, _ in await self._guild_runs() if not sheet.unlisted]
        entries: dict[UUID, dict[str, SoftresEntryRow]] = {}
        statement = select(SoftresEntryRow).where(SoftresEntryRow.sheet_id.in_([sheet.id for sheet in runs]))
        for entry in (await self.repository.session.scalars(statement)).all() if runs else ():
            entries.setdefault(entry.sheet_id, {})[entry.character_key] = entry
        drops = []
        for sheet in runs:
            sources = _loot_bosses(sheet.raid, {row["id"] for row in sheet.loot}, encounters_only=False)
            raid = _raid_catalog()[sheet.raid]["name"]
            drops.extend(
                SoftresRunLoot(
                    **_drop(row, _catalog_items(sheet.raid), entries.get(sheet.id, {})).model_dump(),
                    boss=_drop_boss(sources, row["id"]),
                    code=sheet.code,
                    raid_name=raid,
                )
                for row in sheet.loot
                if row["kind"] != "dropped"
            )
        drops = sorted(drops, key=lambda drop: drop.at, reverse=True)[:_MAX_RUN_LOOT]
        await self._name_drops(drops, wowhead)
        return drops

    async def recap(
        self,
        sheet: SoftresSheetRow,
        *,
        member: Member | None,
        wowhead: httpx.AsyncClient,
    ) -> SoftresRecap:
        """The raid in the order it happened: each boss with its kill and who got what from it."""
        pulls = await self._raid_pulls(sheet)
        entries = {entry.character_key: entry for entry in await self._entries(sheet.id)}
        raid, ended_at, downed, rows = sheet.raid, sheet.ended_at, set(sheet.downed_bosses), list(sheet.loot)
        catalog = _catalog_items(raid)
        sources = _loot_bosses(raid, {row["id"] for row in rows}, encounters_only=False)

        groups: dict[str, SoftresRecapBoss] = {}

        def group(name: str) -> SoftresRecapBoss:
            if name not in groups:
                encounter = name not in (*_PSEUDO_BOSS_NAMES, _OTHER_DROPS)
                groups[name] = SoftresRecapBoss(
                    name=name, encounter=encounter, down=name in downed, killed_at=None, pulls=0, loot=[]
                )
            return groups[name]

        in_guild = member is not None and member.is_guild_member
        # The newest kill, else the newest pull: the raid report covers the whole night from any of them.
        report = next((pull for pull in reversed(pulls) if pull.success), pulls[-1] if pulls else None)
        first_seen: dict[str, datetime] = {}
        for pull in pulls:
            boss = group(_pull_boss(pull))
            first_seen.setdefault(boss.name, pull.started_at)
            if boss.killed_at is not None:
                continue
            boss.pulls += 1
            if pull.success:
                boss.down, boss.best_pct, boss.fight_ms = True, None, pull.fight_ms
                boss.killed_at = pull.started_at + timedelta(milliseconds=pull.fight_ms)
                boss.pull_id = pull.public_id if in_guild else None
            elif pull.boss_hp_pct_end is not None and (boss.best_pct is None or pull.boss_hp_pct_end < boss.best_pct):
                boss.best_pct = pull.boss_hp_pct_end
                boss.pull_id = pull.public_id if in_guild else None

        for row in sorted(rows, key=lambda row: row["at"]):
            boss = group(_drop_boss(sources, row["id"]))
            boss.down = boss.down or boss.encounter
            drop = _drop(row, catalog, entries)
            first_seen.setdefault(boss.name, drop.at)
            boss.loot.append(drop)
        for name in _encounter_names(raid):
            if name in downed:
                group(name)

        def position(boss: SoftresRecapBoss) -> tuple[int, float]:
            when = boss.killed_at or first_seen.get(boss.name)
            return (0 if boss.encounter else 1, when.timestamp() if when else float("inf"))

        result = SoftresRecap(
            started_at=min(first_seen.values(), default=None),
            ended_at=ended_at,
            bosses=sorted(groups.values(), key=position),
            report_id=report.public_id if report is not None and in_guild else None,
        )
        await self._name_drops((drop for boss in result.bosses for drop in boss.loot), wowhead)
        return result

    # --- Identity ----------------------------------------------------------------------------------------------

    async def _guild_battlenet(self, member: Member | None) -> SoftresBattlenetSession | None:
        if member is None or member.battlenet_id is None or not member.battletag:
            return None
        account = SoftresBattlenetSession(account_id=member.battlenet_id, battletag=member.battletag)
        if member.battlenet_character_ids:
            statement = select(
                BattlenetCharacter.name,
                BattlenetCharacter.surname,
                BattlenetCharacter.wow_class,
                BattlenetCharacter.level,
            ).where(BattlenetCharacter.blizzard_id.in_(member.battlenet_character_ids))
            rows = await self.repository.session.execute(statement)
            account.characters = [SoftresBattlenetCharacter.model_validate(row, from_attributes=True) for row in rows]
        return account

    async def identity(self, member: Member | None, battlenet: SoftresBattlenetSession | None) -> SoftresIdentity:
        """How the viewer may identify a soft reserve: their Discord/Battle.net identity, and pickable characters."""
        discord = (
            SoftresDiscordIdentity(name=member.display_name, is_guild_member=member.is_guild_member) if member else None
        )
        guild_linked = battlenet is None
        battlenet = battlenet or await self._guild_battlenet(member)
        bnet = SoftresBattlenetIdentity(battletag=battlenet.battletag, guild_linked=guild_linked) if battlenet else None
        characters: dict[str, SoftresCharacter] = {}
        if member is not None:
            session = self.repository.session
            statement = select(WowCharacter).where(WowCharacter.member_id == member.id)
            rows = (await session.execute(statement)).scalars()
            for row in rows:
                if not row.surname:
                    continue
                characters[character_key(f"{row.name} {row.surname}")] = SoftresCharacter(
                    name=row.name,
                    surname=row.surname,
                    wow_class=_safe_wow_class(row.wow_class),
                    level=None,
                    source="guild",
                )
        if battlenet is not None:
            for char in battlenet.characters:
                characters[character_key(f"{char.name} {char.surname}")] = SoftresCharacter(
                    name=char.name,
                    surname=char.surname,
                    wow_class=_safe_wow_class(char.wow_class),
                    level=char.level,
                    source="battlenet",
                )
        return SoftresIdentity(discord=discord, battlenet=bnet, characters=list(characters.values()))

    # --- Addon/CSV exports ---------------------------------------------------------------------------------------

    async def build_addon_export(self, sheet: SoftresSheetRow, *, base_url: str) -> SoftresAddonExport:
        """Builds the ``SQS1:`` string the leader pastes into the SideQuest addon."""
        now = datetime.now(UTC)
        payload = await self._addon_payload(sheet, base_url=base_url, now=now)
        encoded = base64.b64encode(json.dumps(payload).encode()).decode()
        return SoftresAddonExport(payload=f"{SOFTRES_ADDON_PREFIX}{encoded}", generated_at=now)

    async def member_addon_sheets(self, member: Member, *, base_url: str) -> list[dict[str, object]]:
        """``member``'s newest open sheets for their addon, each saying what the site last took from it.

        ``addon.changed`` is true when someone changed the sheet on the site since that update, so the addon knows
        whether its own copy is still the newest.
        """
        now = datetime.now(UTC)
        sheets = await self.repository.session.scalars(
            select(SoftresSheetRow)
            .where(
                or_(SoftresSheetRow.created_by == member.id, self._helped_by(member)),
                SoftresSheetRow.deleted_at.is_(None),
                SoftresSheetRow.ended_at.is_(None),
                SoftresSheetRow.created_at > now - _ADDON_SHEET_AGE,
            )
            .order_by(SoftresSheetRow.created_at.desc())
            .limit(_ADDON_SHEET_LIMIT)
        )
        payloads = []
        for sheet in sheets.all():
            payload = await self._addon_payload(sheet, base_url=base_url, now=now)
            if sheet.addon_generated_at is not None:
                payload["addon"] = {
                    "generated_at": sheet.addon_generated_at.astimezone(UTC).isoformat().replace("+00:00", "Z"),
                    "seq": sheet.addon_seq,
                    "changed": _sheet_fingerprint(sheet, await self._entries(sheet.id)) != sheet.addon_fingerprint,
                }
            payloads.append(payload)
        return payloads

    async def _addon_payload(self, sheet: SoftresSheetRow, *, base_url: str, now: datetime) -> dict[str, object]:
        """``url`` is absolute: the addon whispers it to players, who are never on the site."""
        entries = await self._entries(sheet.id)
        item_by_id: dict[int, dict] = {}
        raid = _raid_catalog().get(sheet.raid, {})
        for boss in raid.get("bosses", ()):
            for item in boss["loot"]:
                item_by_id.setdefault(item["id"], {**item, "boss": boss["name"]})
        for extra in sheet.extra_items:
            item_by_id.setdefault(extra["id"], {**extra, "boss": "", "quality": _quality_int(extra["quality"])})
        wanted_ids: set[int] = set(sheet.hard_reserves)
        for entry in entries:
            wanted_ids.update(entry.items)
        items = [
            {
                "id": item_id,
                "name": item_by_id[item_id]["name"] if item_id in item_by_id else str(item_id),
                "quality": item_by_id[item_id]["quality"] if item_id in item_by_id else 1,
                "boss": item_by_id[item_id].get("boss", "") if item_id in item_by_id else "",
            }
            for item_id in sorted(wanted_ids)
        ]
        name_size = raid_name_and_size(sheet.raid)
        payload: dict[str, object] = {
            "v": 1,
            "code": sheet.code,
            "url": f"{base_url}/softres/sheet/?id={sheet.code}",
            "title": sheet.title,
            "raid": name_size[0] if name_size else sheet.raid,
            "size": name_size[1] if name_size else 0,
            "reserves": sheet.reserves_per_player,
            "allow_double": sheet.allow_double,
            "locked": self.is_locked(sheet, now=now),
            "generated_at": now.isoformat().replace("+00:00", "Z"),
            "downed_bosses": list(sheet.downed_bosses),
            "items": items,
            "hard_reserves": list(sheet.hard_reserves),
            "limits": sheet.limits or {"v": 1},
            "entries": [
                {
                    "name": entry.character.replace(" ", "-", 1) if " " in entry.character else entry.character,
                    **({"class": entry.wow_class.upper()} if entry.wow_class else {}),
                    "items": list(entry.items),
                    "verified": entry.battlenet_account_id is not None,
                    **({"role": role} if (role := _spec_role(entry.wow_class, entry.note)) else {}),
                }
                for entry in entries
            ],
        }
        if sheet.boss_plan:
            payload["boss_plan"] = {key: sheet.boss_plan[key] for key in ("order", "skipped")}
            late, kinds = sheet.boss_plan.get("late_rule", "full"), sheet.boss_plan.get("hr_kinds") or []
            if late != "full" or kinds:
                payload["rules"] = {"late": late, "hr_kinds": kinds}
        discord_status = await self._discord_status(sheet, now=now)
        if discord_status == "ready" and sheet.discord_invite_url:
            payload["discord"] = sheet.discord_invite_url
        return payload

    async def build_gargul_export(self, sheet: SoftresSheetRow, *, base_url: str) -> SoftresAddonExport:
        """Builds the string Gargul imports: base64 of zlib-compressed JSON, as softres.it's own Gargul export.

        Gargul reads any import with a comma in it as CSV, errors on an entry without a class or a sheet without
        ``hardreserves``, and prints a missing ``discordUrl`` as "nil", so all of them are always sent.
        """
        payload = {
            "metadata": {
                "id": sheet.code,
                "url": f"{base_url}/softres/sheet/?id={sheet.code}",
                "createdAt": int(sheet.created_at.timestamp()),
                "updatedAt": int(sheet.updated_at.timestamp()),
                "raidStartsAt": int(sheet.starts_at.timestamp()) if sheet.starts_at else 0,
                "discordUrl": "",
                "hidden": sheet.hide_reserves,  # Gargul then doesn't share the reserves with the raid.
            },
            "softreserves": [
                {
                    "name": entry.character,
                    "class": entry.wow_class or "",
                    "note": entry.note or "",
                    "plusOnes": 0,
                    "items": [{"id": item_id} for item_id in entry.items],
                }
                for entry in await self._entries(sheet.id)
            ],
            "hardreserves": [
                {"id": item_id, "for": "", "note": _hard_reserve_note(_sheet_limits(sheet), item_id)}
                for item_id in sheet.hard_reserves
            ],
        }
        encoded = base64.b64encode(zlib.compress(json.dumps(payload).encode())).decode()
        return SoftresAddonExport(payload=encoded, generated_at=datetime.now(UTC))

    async def build_csv(self, sheet: SoftresSheetRow) -> str:
        """``character,class,item_id,item,boss,note,updated_at`` rows, one per soft reserve."""
        entries = await self._entries(sheet.id)
        raid = _raid_catalog().get(sheet.raid, {})
        item_by_id: dict[int, dict] = {}
        for boss in raid.get("bosses", ()):
            for item in boss["loot"]:
                item_by_id.setdefault(item["id"], {**item, "boss": boss["name"]})
        for extra in sheet.extra_items:
            item_by_id.setdefault(extra["id"], {**extra, "boss": ""})
        buffer = StringIO()
        writer = csv_writer(buffer)
        writer.writerow(["character", "class", "item_id", "item", "boss", "note", "updated_at"])
        for entry in entries:
            for item_id in entry.items:
                item = item_by_id.get(item_id, {})
                writer.writerow(
                    [
                        _csv_safe(entry.character),
                        entry.wow_class or "",
                        item_id,
                        item.get("name", ""),
                        item.get("boss", ""),
                        _csv_safe(entry.note),
                        entry.updated_at.isoformat(),
                    ]
                )
        return buffer.getvalue()

    # --- Addon return (SQR1:) --------------------------------------------------------------------------------

    @staticmethod
    def _parse_addon_payload(payload: str) -> SoftresAddonUpdate:
        """Decodes and validates a `SQR1:` string into a bounded DTO. 400 on anything malformed."""
        if not payload.startswith(SOFTRES_ADDON_RETURN_PREFIX):
            msg = "Not a SideQuest addon return payload"
            raise ValidationException(msg)
        encoded = payload[len(SOFTRES_ADDON_RETURN_PREFIX) :]
        try:
            decoded = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError) as exc:
            msg = "Malformed addon payload"
            raise ValidationException(msg) from exc
        if len(decoded) > MAX_ADDON_PAYLOAD_BYTES:
            msg = "Addon payload too large"
            raise ValidationException(msg)
        try:
            return SoftresAddonUpdate.model_validate_json(decoded)
        except PydanticValidationError as exc:
            msg = "Malformed addon payload"
            raise ValidationException(msg) from exc

    async def _addon_update_base(
        self, sheet: SoftresSheetRow, update: SoftresAddonUpdate, payload_hash: str
    ) -> list[SoftresEntryRow] | None:
        """Protect the first upload using the export time, then compare against the accepted sheet."""
        generation = sheet.addon_generated_at
        if update.generated_at > datetime.now(UTC):
            msg = "The export date is in the future"
            raise ValidationException(msg)
        if generation == update.generated_at and update.seq == sheet.addon_seq:
            if sheet.addon_payload_hash == payload_hash:
                return None
            raise HTTPException(status_code=HTTP_409_CONFLICT, detail="conflict")
        if generation is not None and (
            update.generated_at < generation or (generation == update.generated_at and update.seq < sheet.addon_seq)
        ):
            raise HTTPException(status_code=HTTP_409_CONFLICT, detail="stale")

        entries = await self._entries(sheet.id, lock=True)
        if generation == update.generated_at:
            changed = _sheet_fingerprint(sheet, entries) != sheet.addon_fingerprint
        else:
            # The history also covers a player who removed their entry after the export.
            changes = (
                select(SoftresChangeRow.id)
                .where(
                    SoftresChangeRow.sheet_id == sheet.id,
                    SoftresChangeRow.at > update.generated_at,
                    (SoftresChangeRow.character.is_not(None)) | (SoftresChangeRow.action == "settings"),
                )
                .limit(1)
            )
            changed = any(row.updated_at > update.generated_at for row in entries) or (
                await self.repository.session.scalar(changes) is not None
            )
        if changed:
            raise HTTPException(status_code=HTTP_409_CONFLICT, detail="conflict")
        return entries

    def _validate_addon_update(self, sheet: SoftresSheetRow, update: SoftresAddonUpdate) -> dict | None:
        """Validate against the incoming HR list: a leader may lift an HR and assign that item in one edit."""
        names: set[str] = set()
        hard = set(update.hard_reserves)
        for incoming in update.entries:
            key = character_key(incoming.name.replace("-", " ", 1))
            if not key or key in names or "\x00" in key:
                msg = "Each player must have a distinct, non-empty name"
                raise ValidationException(msg)
            names.add(key)
            try:
                # The leader can give a player extra reserves in game, so only the payload's own bound applies.
                self._validate_entry_items(sheet, incoming.items, hard_reserves=hard, limit=MAX_ADDON_ITEMS_PER_ENTRY)
            except ValidationException as exc:
                msg = f"{incoming.name}: {exc.detail}"
                raise ValidationException(msg) from exc
        allowed_items = self._all_item_ids(sheet)
        for item_id in update.hard_reserves:
            if item_id not in allowed_items:
                msg = f"Unknown hard-reserved item {item_id}"
                raise ValidationException(msg)
        validated_plan = self._validate_boss_plan(sheet, update.boss_plan) if update.boss_plan is not None else None
        encounters = set(_encounter_names(sheet.raid))
        for name in (*update.downed_bosses, *update.revived_bosses):
            if name not in encounters:
                msg = f"Unknown boss {name}"
                raise ValidationException(msg)
        return validated_plan

    async def _merge_addon_entries(
        self,
        sheet: SoftresSheetRow,
        update: SoftresAddonUpdate,
        entries: list[SoftresEntryRow],
        *,
        actor_label: str,
        at: datetime,
    ) -> tuple[int, int, int]:
        """Upserts/removes ``sheet``'s entries to match ``update.entries`` exactly, logging each diff.

        Preserves id, note, and verification (member/Battle.net/token) on an existing match; the addon payload
        carries neither, so it can only ever touch ``items`` and ``class``. Matched by `character_key`, so a
        rename shows as a remove plus an add (the contract carries no stable entry id).
        """
        session = self.repository.session
        by_key = {entry.character_key: entry for entry in entries}
        incoming_keys: set[str] = set()
        added = updated = 0

        for incoming in update.entries:
            character = incoming.name.replace("-", " ", 1) if "-" in incoming.name else incoming.name
            key = character_key(character)
            incoming_keys.add(key)
            wow_class = _safe_wow_class(incoming.wow_class.lower()) if incoming.wow_class else None
            wow_class_value = wow_class.value if wow_class is not None else None
            existing = by_key.get(key)
            if existing is None:
                session.add(
                    SoftresEntryRow(
                        sheet_id=sheet.id,
                        character=character,
                        character_key=key,
                        wow_class=wow_class_value,
                        items=list(incoming.items),
                        note="",
                    )
                )
                await self._log(
                    sheet.id,
                    action="leader_added",
                    character=character,
                    before=[],
                    after=incoming.items,
                    actor=actor_label,
                    at=at,
                    commit=False,
                )
                added += 1
                continue
            class_changed = wow_class_value is not None and existing.wow_class != wow_class_value
            if list(existing.items) == list(incoming.items) and not class_changed:
                continue
            before = list(existing.items)
            existing.items = list(incoming.items)
            if class_changed:
                existing.wow_class = wow_class_value
            await self._log(
                sheet.id,
                action="leader_changed",
                character=existing.character,
                before=before,
                after=incoming.items,
                detail=f"Class: {(wow_class_value or 'unknown').title()}" if class_changed else None,
                actor=actor_label,
                at=at,
                commit=False,
            )
            updated += 1

        removed = 0
        for key, existing in by_key.items():
            if key in incoming_keys:
                continue
            await self._log(
                sheet.id,
                action="leader_removed",
                character=existing.character,
                before=list(existing.items),
                after=[],
                actor=actor_label,
                at=at,
                commit=False,
            )
            await session.delete(existing)
            removed += 1
        return added, updated, removed

    def _merge_addon_sheet_fields(
        self, sheet: SoftresSheetRow, update: SoftresAddonUpdate, validated_plan: dict | None
    ) -> bool:
        """Applies ``update``'s hard reserves, limits, boss plan and kill merge onto ``sheet``.

        Returns whether anything changed. Kills merge as a union minus ``revived_bosses``, so a stale client can
        never undo a kill. ``limits`` absent (an older client) leaves the sheet's alone; present replaces it (an
        object with only ``v`` set clears it).
        """
        changed = False
        new_hard = list(dict.fromkeys(update.hard_reserves))
        if new_hard != list(sheet.hard_reserves):
            sheet.hard_reserves = new_hard
            changed = True
        if "limits" in update.model_fields_set:
            new_limits = (
                None
                if update.limits is None or update.limits.is_empty()
                else update.limits.model_dump(exclude_none=True)
            )
            if new_limits != sheet.limits:
                sheet.limits = new_limits
                changed = True
        if update.rules is not None:
            base = validated_plan or sheet.boss_plan or {"order": _encounter_names(sheet.raid), "skipped": []}
            rules = {"late_rule": update.rules.late, "hr_kinds": sorted(set(update.rules.hr_kinds))}
            current = {"late_rule": base.get("late_rule", "full"), "hr_kinds": sorted(base.get("hr_kinds") or [])}
            if rules != current:
                validated_plan = {**base, **rules}
        if validated_plan is not None and validated_plan != sheet.boss_plan:
            sheet.boss_plan = validated_plan
            changed = True
        merged_downed = (set(sheet.downed_bosses) | set(update.downed_bosses)) - set(update.revived_bosses)
        ordered_downed = [name for name in _encounter_names(sheet.raid) if name in merged_downed]
        if ordered_downed != list(sheet.downed_bosses):
            sheet.downed_bosses = ordered_downed
            changed = True
        return changed

    @staticmethod
    def _addon_unchanged(kept: str | None, message: str) -> dict[str, str]:
        """The result when no reserve or kill changed: ``kept`` if the loot log or raid end did, else ``message``."""
        return {"status": "applied" if kept else "unchanged", "message": kept or message}

    @staticmethod
    def _addon_result_message(added: int, updated: int, removed: int, *, sheet_changed: bool) -> dict[str, str]:
        parts = [f"{n} {label}" for n, label in ((added, "added"), (updated, "updated"), (removed, "removed")) if n]
        if sheet_changed:
            parts.append("settings/kills updated")
        return {"status": "applied", "message": "Applied: " + ", ".join(parts) + "."}

    async def _runs(self, sheet: SoftresSheetRow, actor: Member) -> bool:
        """Whether ``actor`` made ``sheet`` or helps run it. Being an officer isn't enough to change its loot log."""
        return sheet.created_by == actor.id or await self._find_helper(sheet.id, actor.id) is not None

    async def _save_loot(self, sheet: SoftresSheetRow, sent: list[SoftresAddonLoot], *, actor: Member) -> bool:
        """Replaces the loot ``actor``'s addon sent before and keeps what the others running the raid sent."""
        mine = [row.model_dump(by_alias=True, exclude_none=True) for row in sent]
        others = [row for row in sheet.loot if row.get("by", sheet.loot_by) != actor.id]
        first_log = sheet.loot_by in {None, actor.id}
        if not first_log:
            mine = [{**row, "by": actor.id} for row in mine]
        leads = sheet.created_by == actor.id
        loot = (_merge_loot(mine, others) if leads else _merge_loot(others, mine)) if others else mine
        if loot == sheet.loot:
            return False
        detail = _describe_loot(sheet.loot, loot)
        sheet.loot = loot
        if first_log:
            sheet.loot_by = actor.id
        if detail is not None:
            await self._log(
                sheet.id,
                action="loot",
                character=None,
                before=[],
                after=[],
                detail=detail,
                actor=f"Addon: {actor.display_name}",
                commit=False,
            )
        return True

    async def _save_addon_recap(
        self, sheet: SoftresSheetRow, update: SoftresAddonUpdate, *, actor: Member, actor_label: str
    ) -> bool:
        """Stores the addon's loot log and raid end on ``sheet``. Returns whether anything changed."""
        changed = False
        if update.loot is not None and (sheet.loot_by in {None, actor.id} or await self._runs(sheet, actor)):
            changed = await self._save_loot(sheet, update.loot, actor=actor)
        sent = datetime.fromtimestamp(update.ended_at, tz=UTC) if update.ended_at is not None else None
        # Act on a new end or reopen only. Repeating the last one must not undo a change made on the site.
        if sent != sheet.addon_ended_at:
            sheet.addon_ended_at = sent
            changed = True
            if (sent is None) != (sheet.ended_at is None):
                before = _sheet_state(sheet)
                await self._set_ended(sheet, sent)
                if sent is not None:
                    down = set(sheet.downed_bosses) | set(update.downed_bosses)
                    sheet.downed_bosses = [name for name in _encounter_names(sheet.raid) if name in down]
                await self._log(
                    sheet.id,
                    action="ended" if sent is not None else "reopened",
                    character=None,
                    before=[],
                    after=[],
                    detail=_describe_sheet_change(sheet, before),
                    actor=actor_label,
                    commit=False,
                )
        if changed:
            await self.repository.session.flush()
        return changed

    async def _create_from_addon(self, update: SoftresAddonUpdate, actor: Member) -> SoftresSheetRow:
        """Adds the sheet ``actor`` started in game under the code their addon already shared with the raid."""
        slug = _raid_slug(update.raid)
        if update.create is None or slug is None:
            msg = f"No soft-reserves sheet {update.code}"
            raise NotFoundException(msg)
        session = self.repository.session
        sheet = SoftresSheetRow(
            code=update.code,
            raid=slug,
            title=update.create.title,
            reserves_per_player=update.create.reserves,
            allow_double=update.create.allow_double,
            created_by=actor.id,
        )
        session.add(sheet)
        try:
            await session.flush()
        except IntegrityError as exc:  # The code belongs to a deleted sheet, or to one made this instant.
            await session.rollback()
            msg = f"The website can't use the code {update.code}. Start a new sheet."
            raise HTTPException(status_code=HTTP_409_CONFLICT, detail=msg) from exc
        await session.refresh(sheet)
        await self._log(
            sheet.id,
            action="created",
            character=None,
            before=[],
            after=[],
            actor=f"Addon: {actor.display_name}",
            commit=False,
        )
        return sheet

    async def _save_loot_only(self, update: SoftresAddonUpdate, actor: Member) -> dict[str, str]:
        """Keeps the loot log of a sheet ``actor`` runs. Raiders with the same sheet send theirs too; ignore those."""
        sheet = await self.repository.session.scalar(
            select(SoftresSheetRow)
            .where(SoftresSheetRow.code == update.code, SoftresSheetRow.deleted_at.is_(None))
            .with_for_update()
        )
        if sheet is None or update.loot is None or not await self._runs(sheet, actor):
            return self._addon_unchanged(None, "No sheet of yours to add this loot to.")
        if not await self._save_loot(sheet, update.loot, actor=actor):
            return self._addon_unchanged(None, "This loot was already saved.")
        await self.repository.session.flush()
        return {"status": "applied", "message": "Loot saved."}

    def _add_addon_items(self, sheet: SoftresSheetRow, update: SoftresAddonUpdate) -> None:
        """Lists items reserved in game that aren't raid drops, so their reserves are valid here too."""
        known = self._all_item_ids(sheet)
        extra = [
            {"id": item.id, "name": item.name, "slot": "", "quality": QUALITY_LABELS.get(item.quality, "COMMON")}
            for item in {item.id: item for item in update.items}.values()
            if item.id not in known
        ]
        if len(sheet.extra_items) + len(extra) > MAX_EXTRA_ITEMS:
            msg = f"At most {MAX_EXTRA_ITEMS} extra items"
            raise ValidationException(msg)
        if extra:
            sheet.extra_items = [*sheet.extra_items, *extra]

    async def apply_addon_update(
        self,
        payload: str,
        actor: Member,
        *,
        acting_as_officer: bool,
        expected_code: str | None = None,
    ) -> dict[str, str]:
        """Merges a SideQuest addon's offline SR/kill edits (a decoded `SQR1:` payload) back into its sheet.

        Authority is strictly the sheet's creator, a helper or ``acting_as_officer`` -- the caller computes the last
        from the real guild roles, never the payload. Everything is validated (raid match, item catalog, hard reserves,
        boss plan, boss names) before any reserve or kill is written, so a reject never applies part of them. The loot
        log and raid end can't conflict with a site edit, so they are committed first and kept either way
        (``_save_addon_recap``). Does not commit the rest; the manual endpoint commits once it returns, and a caller
        with its own session (Companion) commits on its own terms. See ``_addon_update_base`` for the ordering/conflict
        rules and ``_merge_addon_entries``/``_merge_addon_sheet_fields`` for the merge itself.
        """
        update = self._parse_addon_payload(payload)
        if expected_code is not None and update.code != expected_code:
            msg = "This payload is for a different sheet"
            raise ValidationException(msg)
        if update.loot_only:
            return await self._save_loot_only(update, actor)

        session = self.repository.session
        statement = (
            select(SoftresSheetRow)
            .where(SoftresSheetRow.code == update.code, SoftresSheetRow.deleted_at.is_(None))
            .with_for_update()
        )
        sheet = (await session.execute(statement)).scalar_one_or_none()
        if sheet is None:
            sheet = await self._create_from_addon(update, actor)
        if not acting_as_officer and not await self._runs(sheet, actor):
            msg = "Not this sheet's leader, a helper or an officer"
            raise PermissionDeniedException(msg)

        name_size = raid_name_and_size(sheet.raid)
        if name_size is None or update.raid != name_size[0]:
            msg = "This payload is for a different raid"
            raise ValidationException(msg)

        actor_label = f"Addon: {actor.display_name}"
        saved = await self._save_addon_recap(sheet, update, actor=actor, actor_label=actor_label)
        if saved:
            # Loot can't clash with anyone's picks, so keep it even if the picks below are refused.
            await session.commit()
            sheet = (await session.execute(statement.execution_options(populate_existing=True))).scalar_one()

        payload_hash = hashlib.sha256(update.model_dump_json(exclude=_UNHASHED_ADDON_FIELDS).encode()).hexdigest()
        kept = "Loot saved." if saved else None
        try:
            entries = await self._addon_update_base(sheet, update, payload_hash)
        except HTTPException as exc:
            if exc.status_code != HTTP_409_CONFLICT or sheet.ended_at is None:
                raise
            # The raid is over: the site's picks stand, and there is nothing left for the leader to reconcile.
            return self._addon_unchanged(kept, "This raid has ended. The website kept its own reserves.")
        if entries is None:
            return self._addon_unchanged(kept, "This update was already applied.")
        self._add_addon_items(sheet, update)
        validated_plan = self._validate_addon_update(sheet, update)

        now = datetime.now(UTC)
        added, updated, removed = await self._merge_addon_entries(
            sheet, update, entries, actor_label=actor_label, at=now
        )
        before = _sheet_state(sheet)
        sheet_changed = self._merge_addon_sheet_fields(sheet, update, validated_plan)
        if sheet_changed:
            await self._log(
                sheet.id,
                action="settings",
                character=None,
                before=[],
                after=[],
                detail=_describe_sheet_change(sheet, before),
                actor=actor_label,
                at=now,
                commit=False,
            )

        sheet.addon_seq = update.seq
        sheet.addon_payload_hash = payload_hash
        sheet.addon_generated_at = update.generated_at
        await session.flush()
        fresh_entries = await self._entries(sheet.id)
        sheet.addon_fingerprint = _sheet_fingerprint(sheet, fresh_entries)
        await session.flush()

        if not (added or updated or removed or sheet_changed):
            return self._addon_unchanged(kept, "No changes to apply.")
        return self._addon_result_message(added, updated, removed, sheet_changed=sheet_changed)
