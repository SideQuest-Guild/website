"""Which of a raid's drops suit a class and spec, and close matches for a mistyped character name.

Items are scored with stat weights: each stat is worth so many points of the spec's main stat (healing power for a
holy paladin, attack power for a rogue). Item stats come from the wowsims checkout the sims already use, so there is
nothing to fetch. Trinket procs, on-use effects and set bonuses aren't scored.

A drop's ``score`` is its lead over the best rare anyone can wear in that slot, which puts a chest and a ring on the
same scale. ``gain`` is its lead over what the character wears, when their Battle.net gear has something to compare.
"""

from __future__ import annotations

import functools
from collections import defaultdict
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import TYPE_CHECKING, Literal

from sqlalchemy import func, select

from sidequest_api.domain.sims.engine import ItemDB, item_db
from sidequest_common.models import BattlenetCharacter
from sidequest_common.schemas import SoftresNameMatch, SoftresSpec, SoftresSuggestedItem, SoftresSuggestions, WowClass

if TYPE_CHECKING:
    from pathlib import Path

    from sqlalchemy.ext.asyncio import AsyncSession

    from sidequest_common.schemas import CharacterGear, CharacterPage

# wowsims' Stat enum (proto/common.proto), the keys of an item's ``stats``.
STR, AGI, STA, INT, HEAL, SP, ARCANE, FIRE, FROST, HOLY, NATURE, SHADOW, PIERCE, SPI = range(14)
AP, RAP = 14, 15
HIT, CRIT, HASTE, ARP, EXPERTISE, DEFENSE, BLOCK, BLOCK_VALUE, DODGE, PARRY, ARMOR, BONUS_ARMOR = range(17, 29)
MP5, PHYSICAL = 31, 37

# ItemType, WeaponType, HandType and RangedWeaponType.
_BACK, _FINGER, _TRINKET, _WEAPON, _RANGED = 4, 11, 12, 13, 14
_AXE, _DAGGER, _FIST, _MACE, _HELD, _POLEARM, _SHIELD, _STAFF, _SWORD = range(1, 10)
_OFF_HAND, _TWO_HAND = 3, 4
_BOW, _CROSSBOW, _GUN, _THROWN, _WAND, _IDOL, _LIBRAM, _TOTEM = range(1, 9)
_RARE = 3

_GEAR_SLOTS = {
    1: ("HEAD",), 2: ("NECK",), 3: ("SHOULDER",), 4: ("BACK",), 5: ("CHEST",), 6: ("WRIST",), 7: ("HANDS",),
    8: ("WAIST",), 9: ("LEGS",), 10: ("FEET",), 11: ("FINGER_1", "FINGER_2"), 12: ("TRINKET_1", "TRINKET_2"),
    14: ("RANGED",),
}  # fmt: skip
_TOKEN_SLOTS = {"Helm": 1, "Pauldrons": 3, "Chestguard": 5, "Gloves": 7, "Leggings": 9, "Boots": 10}
_TOKEN_CLASSES = {
    "Harbinger": {WowClass.WARRIOR, WowClass.SHAMAN, WowClass.WARLOCK},
    "Sentinel": {WowClass.PALADIN, WowClass.ROGUE, WowClass.PRIEST},
    "Warden": {WowClass.HUNTER, WowClass.MAGE, WowClass.DRUID},
}
"""Tier 1 turn-ins, ``Corrupted <piece> of the <group>``: each group serves three classes."""
_FIRST_TIER_ITEM = 280_000
"""Forever's tier 1 item ids start here. Older class sets in the database are from raids that aren't out."""


@dataclass(frozen=True)
class _Class:
    wowsims_id: int
    armor: int
    weapons: frozenset[int]
    ranged: frozenset[int]


CLASSES: dict[WowClass, _Class] = {
    WowClass.WARRIOR: _Class(1, 4, frozenset(range(1, 10)) - {_HELD}, frozenset({_BOW, _CROSSBOW, _GUN, _THROWN})),
    WowClass.PALADIN: _Class(2, 4, frozenset({_AXE, _MACE, _HELD, _POLEARM, _SHIELD, _SWORD}), frozenset({_LIBRAM})),
    WowClass.HUNTER: _Class(
        3, 3, frozenset({_AXE, _DAGGER, _FIST, _POLEARM, _STAFF, _SWORD}), frozenset({_BOW, _CROSSBOW, _GUN})
    ),
    WowClass.ROGUE: _Class(
        4, 2, frozenset({_AXE, _DAGGER, _FIST, _MACE, _HELD, _SWORD}), frozenset({_BOW, _CROSSBOW, _GUN, _THROWN})
    ),
    WowClass.PRIEST: _Class(5, 1, frozenset({_DAGGER, _MACE, _HELD, _STAFF}), frozenset({_WAND})),
    WowClass.SHAMAN: _Class(
        7, 3, frozenset({_AXE, _DAGGER, _FIST, _MACE, _HELD, _SHIELD, _STAFF}), frozenset({_TOTEM})
    ),
    WowClass.MAGE: _Class(8, 1, frozenset({_DAGGER, _HELD, _STAFF, _SWORD}), frozenset({_WAND})),
    WowClass.WARLOCK: _Class(9, 1, frozenset({_DAGGER, _HELD, _STAFF, _SWORD}), frozenset({_WAND})),
    WowClass.DRUID: _Class(11, 2, frozenset({_DAGGER, _FIST, _MACE, _HELD, _POLEARM, _STAFF}), frozenset({_IDOL})),
}


@dataclass(frozen=True)
class _Spec:
    key: str
    label: str
    weights: dict[int, float]
    trees: tuple[str, ...] = ()
    """Battle.net's lowercased talent tree names for this spec."""
    weapon_dps: float = 0
    ranged_dps: float = 0
    hands: Literal["any", "one", "two"] = "any"
    """Which main-hand weapons this spec fights with."""


# Holy priest raid healing (wowsims). Resto druids and shamans have no published weights, so they use it too.
_RAID_HEALER = {HEAL: 1, CRIT: 0.23, HASTE: 0.48, INT: 0.3, SPI: 0.25, MP5: 0.6}

# From wowsims/forever's preset stat weights (ui/specs/*/*/presets.ts and druid/feral_ep.ts), except: holy paladin, mage
# and warlock, measured with the same sim on its preset builds; and protection paladin, measured on a raid boss, with
# Stamina set by hand because the sim's tank never dies.
SPECS: dict[WowClass, tuple[_Spec, ...]] = {
    WowClass.WARRIOR: (
        _Spec("arms", "Arms", {STR: 2.2, AGI: 1.76, AP: 1, ARP: 0.46, HIT: 5.03, HASTE: 1.29, CRIT: 2.32,
              EXPERTISE: 1.57}, ("arms",), 16.71, hands="two"),
        _Spec("fury", "Fury", {STR: 2.2, AGI: 1.7, AP: 1, ARP: 0.39, HIT: 1.69, HASTE: 1.76, CRIT: 2.26,
              EXPERTISE: 2.35}, ("fury",), 12.59),
        _Spec("protection", "Protection", {STA: 1.15, STR: 0.62, AGI: 0.56, AP: 0.27, CRIT: 0.44, HASTE: 0.27,
              EXPERTISE: 2.16, ARP: 0.11, DEFENSE: 0.32, BLOCK_VALUE: 0.74, DODGE: 0.09, PARRY: 0.11, ARMOR: 0.07,
              BONUS_ARMOR: 0.07}, ("protection",), 1.39, hands="one"),
    ),
    WowClass.PALADIN: (
        _Spec("holy", "Holy", {HEAL: 1, INT: 1.8, SPI: 0.65, MP5: 2.9, CRIT: 1.3, HASTE: 0.35}, ("holy",), hands="one"),
        _Spec("protection", "Protection", {SP: 1, HOLY: 1, INT: 0.84, MP5: 0.99, STR: 0.44, AGI: 1.39, STA: 0.5,
              AP: 0.18, HIT: 1.61, CRIT: 0.42, HASTE: 0.45, EXPERTISE: 2, DEFENSE: 2.4, DODGE: 1.54, PARRY: 1.25,
              BLOCK: 2.24, BLOCK_VALUE: 0.69, ARMOR: 0.09, BONUS_ARMOR: 0.09}, ("protection",), 2.4, hands="one"),
        _Spec("retribution", "Retribution", {STR: 2.4, AGI: 1.91, INT: 1.48, SP: 1.95, HOLY: 1.59, PIERCE: 0.66, AP: 1,
              HIT: 7.76, CRIT: 2.74, HASTE: 3.53, ARP: 0.23, EXPERTISE: 5.45}, ("retribution",), 14.14, hands="two"),
    ),
    WowClass.HUNTER: (
        _Spec("ranged", "Ranged", {AGI: 1, INT: 0.81, SPI: 0.21, AP: 0, RAP: 0.34, ARP: 0.12, HIT: 1.32, CRIT: 0.87,
              HASTE: 0.71, MP5: 0.66}, ("beast mastery", "marksmanship", "survival"), ranged_dps=3.2),
        _Spec("melee", "Melee", {AGI: 1, STR: 0.38, INT: 0.69, AP: 0.34, RAP: 0.14, ARP: 0.15, HIT: 2.32, CRIT: 1.13,
              HASTE: 0.83, EXPERTISE: 1.84, MP5: 0.22}, weapon_dps=4.7),
    ),
    WowClass.ROGUE: (
        _Spec("assassination", "Assassination", {AGI: 2.06, STR: 1.1, CRIT: 2.02, HASTE: 1.93, HIT: 2.8,
              EXPERTISE: 2.77, ARP: 0.4, AP: 1, PHYSICAL: 10.55}, ("assassination",), 8.44, hands="one"),
        _Spec("combat", "Combat", {AGI: 1.96, STR: 1.1, CRIT: 1.7, HASTE: 1.72, HIT: 2.42, EXPERTISE: 2.55, ARP: 0.41,
              AP: 1, PHYSICAL: 7.97}, ("combat",), 10.57, hands="one"),
        _Spec("subtlety", "Subtlety", {AGI: 1.93, STR: 1.1, CRIT: 1.63, HASTE: 1.43, HIT: 2.12, EXPERTISE: 2.42,
              ARP: 0.33, AP: 1, PHYSICAL: 6.83}, ("subtlety",), 10.47, hands="one"),
    ),
    WowClass.PRIEST: (
        _Spec("holy", "Holy", _RAID_HEALER, ("holy",)),
        _Spec("discipline", "Discipline", {HEAL: 1, CRIT: 0.48, HASTE: 0.1, INT: 0.2, SPI: 0.1, MP5: 0.19},
              ("discipline",)),
        _Spec("shadow", "Shadow", {SP: 1, SHADOW: 1, INT: 0.26, PIERCE: 2.49, HIT: 1.2, CRIT: 0.99, HASTE: -0.09},
              ("shadow", "shadow magic")),
    ),
    WowClass.SHAMAN: (
        _Spec("elemental", "Elemental", {SP: 1, FIRE: 0.31, NATURE: 0.69, INT: 0.19, SPI: 0.02, PIERCE: 1.81, HIT: 1.18,
              CRIT: 0.61, HASTE: 1.23, MP5: 0.04}, ("elemental", "elemental combat")),
        _Spec("enhancement", "Enhancement", {STR: 2.2, AGI: 1.54, INT: 2.21, SPI: 0.28, AP: 1, HIT: 7.7, CRIT: 2.91,
              HASTE: 2.52, EXPERTISE: 5.02, ARP: 0.39, SP: 1.38, FIRE: 0.69, NATURE: 0.69, PIERCE: 3.09},
              ("enhancement",), 14.44),
        _Spec("restoration", "Restoration", _RAID_HEALER, ("restoration",)),
    ),
    WowClass.MAGE: (
        _Spec("arcane", "Arcane", {SP: 1, ARCANE: 0.9, FIRE: 0.1, INT: 1.05, SPI: 0.22, MP5: 0.31, HIT: 1.51,
              CRIT: 0.64, HASTE: 0.89, PIERCE: 2.8}, ("arcane",)),
        _Spec("fire", "Fire", {SP: 1, FIRE: 0.88, ARCANE: 0.12, INT: 0.32, SPI: 0.02, MP5: 0.05, HIT: 1.47, CRIT: 0.74,
              HASTE: 0.22, PIERCE: 2.2}, ("fire",)),
        _Spec("frost", "Frost", {SP: 1, FROST: 1, INT: 0.32, SPI: 0.14, MP5: 0.38, HIT: 1.41, CRIT: 0.6, HASTE: 0.85,
              PIERCE: 2.85}, ("frost",)),
    ),
    WowClass.WARLOCK: (
        _Spec("affliction", "Affliction", {SP: 1, SHADOW: 1, INT: 0.22, MP5: 0.05, HIT: 0.65, CRIT: 0.77, HASTE: 0.33,
              PIERCE: 0.36}, ("affliction",)),
        _Spec("demonology", "Demonology", {SP: 1, SHADOW: 0.92, FIRE: 0.08, INT: 0.47, SPI: 0.11, MP5: 0.5, HIT: 1.39,
              CRIT: 0.8, HASTE: 0.86, PIERCE: 1.5}, ("demonology",)),
        _Spec("destruction", "Destruction", {SP: 1, FIRE: 0.69, SHADOW: 0.32, INT: 0.32, SPI: 0.12, MP5: 0.32,
              HIT: 0.94, CRIT: 0.74, HASTE: 0.21, PIERCE: 1.5}, ("destruction",)),
    ),
    WowClass.DRUID: (
        _Spec("balance", "Balance", {SP: 1, ARCANE: 0.62, NATURE: 0.38, INT: 0.23, SPI: 0.02, HIT: 1.15, CRIT: 0.72,
              HASTE: 1, MP5: 0.08}, ("balance",)),
        _Spec("feral-cat", "Feral (cat)", {STR: 0.6, AGI: 0.68, INT: 0.05, SPI: 0.02, AP: 0.24, HIT: 0.58, CRIT: 0.53,
              HASTE: 0.21, ARP: 0.08, EXPERTISE: 0.55, MP5: 0.07, PHYSICAL: 1.88}, ("feral combat",), 2.17),
        _Spec("feral-bear", "Feral (bear)", {STR: 0.46, AGI: 0.44, STA: 1.11, AP: 0.21, HIT: 0.73, CRIT: 0.35,
              HASTE: 0.15, ARP: 0.07, EXPERTISE: 2.15, DEFENSE: 1.87, DODGE: 0.22, ARMOR: 0.2, BONUS_ARMOR: 0.2,
              PHYSICAL: 1.05}, weapon_dps=2.92),
        _Spec("restoration", "Restoration", _RAID_HEALER, ("restoration",)),
    ),
}  # fmt: skip


def pick_spec(wow_class: WowClass, asked: str | None, battlenet_spec: str | None) -> _Spec:
    """The spec asked for, else the one Battle.net shows, else the class's first."""
    specs = SPECS[wow_class]
    tree = (battlenet_spec or "").casefold()
    return next(
        (spec for spec in specs if spec.key == asked),
        next((spec for spec in specs if tree in spec.trees), specs[0]),
    )


def _token(name: str) -> tuple[int, set[WowClass]] | None:
    """A tier token's slot and classes, or ``None`` for any other item."""
    piece, _, group = name.removeprefix("Corrupted ").partition(" of the ")
    if not name.startswith("Corrupted ") or piece not in _TOKEN_SLOTS or group not in _TOKEN_CLASSES:
        return None
    return _TOKEN_SLOTS[piece], _TOKEN_CLASSES[group]


def _can_use(item: dict, wow_class: WowClass) -> bool:
    rules = CLASSES[wow_class]
    allowed = item.get("classAllowlist")
    if allowed and rules.wowsims_id not in allowed:
        return False
    kind = item.get("type")
    if kind == _WEAPON:
        if wow_class is WowClass.ROGUE and item.get("handType") == _TWO_HAND:
            return False
        return item.get("weaponType") in rules.weapons
    if kind == _RANGED:
        return item.get("rangedWeaponType") in rules.ranged
    return kind == _BACK or item.get("armorType", 0) <= rules.armor


def is_item_usable(item_id: int, name: str, wow_class: WowClass, wowsims_dir: Path) -> bool:
    """Whether ``wow_class`` can equip or turn in item ``item_id``/``name``.

    The same rule as ``SoftresSuggestions.usable``, for one item instead of a whole raid. An item unknown to the
    wowsims database (no checkout here, or just not in it) is allowed.
    """
    db = item_db(wowsims_dir)
    try:
        items = db.db()
    except FileNotFoundError:
        return True
    token = _token(name)
    if token is not None:
        _, classes = token
        return wow_class in classes
    piece = items.get(item_id)
    if piece is None or "type" not in piece:
        return True
    return _can_use(piece, wow_class)


def _suits(item: dict, wow_class: WowClass, spec: _Spec) -> bool:
    """Whether to suggest ``item``: the class's own armor type, and a weapon the spec fights with."""
    if not _can_use(item, wow_class):
        return False
    if item.get("type") == _WEAPON:
        hand = item.get("handType")
        if hand == _OFF_HAND:
            return spec.hands != "two"
        return spec.hands == "any" or (hand == _TWO_HAND) == (spec.hands == "two")
    return item.get("type") == _BACK or item.get("armorType", 0) in (0, CLASSES[wow_class].armor)


def _points(item: dict, spec: _Spec) -> float:
    values = item.get("scalingOptions", {}).get("0", {})
    points = sum(spec.weights.get(int(stat), 0) * value for stat, value in values.get("stats", {}).items())
    dps = values.get("unroundedDps", 0)
    if item.get("type") == _WEAPON and item.get("handType") != _OFF_HAND:
        points += dps * spec.weapon_dps
    elif item.get("type") == _RANGED:
        points += dps * spec.ranged_dps
    return points


def _slot(item: dict) -> tuple[int, int]:
    """Items that compete for the same place: two-handers, main hands and off hands are kept apart."""
    kind = item["type"]
    if kind != _WEAPON:
        return kind, 0
    hand = item.get("handType", 0)
    return kind, hand if hand in {_OFF_HAND, _TWO_HAND} else 1


@functools.lru_cache(maxsize=64)
def _rare_baseline(db: ItemDB, wow_class: WowClass, spec_key: str) -> dict[tuple[int, int], float]:
    """The best rare's points in each slot; the second best for rings and trinkets, which are worn in pairs."""
    spec = pick_spec(wow_class, spec_key, None)
    best: dict[tuple[int, int], list[float]] = defaultdict(list)
    for item in db.db().values():
        if item.get("quality") == _RARE and item.get("phase") == 1 and "type" in item and _suits(item, wow_class, spec):
            best[_slot(item)].append(_points(item, spec))
    return {
        slot: sorted(points, reverse=True)[: 2 if slot[0] in {_FINGER, _TRINKET} else 1][-1]
        for slot, points in best.items()
    }


def _worn(item: dict, gear: dict[str, CharacterGear], db: ItemDB, spec: _Spec) -> tuple[str, float] | None:
    """The worn piece ``item`` would replace and its points, or ``None`` if there is nothing fair to compare."""
    items = db.db()
    if item["type"] == _WEAPON:
        main = items.get(gear["MAIN_HAND"].item_id) if "MAIN_HAND" in gear else None
        if main is None:
            return None
        two_handed = main.get("handType") == _TWO_HAND
        if (item.get("handType") == _TWO_HAND) != two_handed:
            return None
        slots: tuple[str, ...] = ("OFF_HAND",) if item.get("handType") == _OFF_HAND else ("MAIN_HAND",)
    else:
        slots = _GEAR_SLOTS.get(item["type"], ())
    worn = []
    for slot in slots:
        piece = gear.get(slot)
        known = items.get(piece.item_id) if piece else None
        # The database has no stats for a random suffix ("of the Bear"), so those pieces would score far too low.
        if piece is None or known is None or known.get("randomSuffixOptions"):
            continue
        worn.append((piece.name, _points(known, spec)))
    return min(worn, key=lambda pair: pair[1], default=None) if len(worn) == len(slots) else None


def suggest(
    raid: dict, wow_class: WowClass, spec_key: str | None, character: CharacterPage | None, wowsims_dir: Path
) -> SoftresSuggestions:
    """``raid``'s drops for ``wow_class``, best first for the spec; compared with ``character``'s gear if given."""
    if character is not None and character.wow_class != wow_class:
        character = None
    spec = pick_spec(wow_class, spec_key, character.spec if character else None)
    gear = {piece.slot: piece for piece in character.sheet.gear} if character and character.sheet else {}
    worn_ids = {piece.item_id for piece in gear.values()}
    result = SoftresSuggestions(
        specs=[SoftresSpec(key=option.key, label=option.label) for option in SPECS[wow_class]],
        spec=spec.key,
        character=f"{character.name} {character.surname}" if character and gear else None,
        items=[],
        usable=[],
    )
    db = item_db(wowsims_dir)
    try:
        items = db.db()
    except FileNotFoundError:  # No wowsims checkout here, as in a plain dev setup: the picker still lists every drop.
        return result
    baseline = _rare_baseline(db, wow_class, spec.key)
    tier: dict[int, list[dict]] = defaultdict(list)
    for item in items.values():
        if (
            item["id"] >= _FIRST_TIER_ITEM
            and item.get("setName")
            and CLASSES[wow_class].wowsims_id in item.get("classAllowlist", ())
        ):
            tier[item["type"]].append(item)

    for drop in {item["id"]: item for boss in raid["bosses"] for item in boss["loot"]}.values():
        token = _token(drop["name"])
        if token is not None:
            slot, classes = token
            if wow_class not in classes:
                continue
            result.usable.append(drop["id"])
            piece = max(tier[slot], key=lambda item: _points(item, spec), default=None)
        else:
            piece = items.get(drop["id"])
            if piece is None or "type" not in piece or not _can_use(piece, wow_class):
                continue
            result.usable.append(drop["id"])
            if not _suits(piece, wow_class, spec):
                continue
        if piece is None or piece["id"] in worn_ids:
            continue
        points = _points(piece, spec)
        score = points - baseline.get(_slot(piece), 0)
        worn = _worn(piece, gear, db, spec) if gear else None
        gain = points - worn[1] if worn else None
        if points <= 0 or (gain if gain is not None else score) <= 0:
            continue
        result.items.append(
            SoftresSuggestedItem(
                id=drop["id"],
                score=round(score, 1),
                gain=round(gain, 1) if gain is not None else None,
                replaces=worn[0] if worn else None,
                becomes=piece["name"] if token is not None else None,
            )
        )
    result.items.sort(key=lambda item: item.gain if item.gain is not None else item.score, reverse=True)
    return result


NAME_MATCH_LIMIT = 5
_CLOSE_ENOUGH = 0.75


async def close_names(session: AsyncSession, query: str) -> list[SoftresNameMatch]:
    """Published Battle.net characters whose name is ``query`` or a typo or two away, closest first."""
    typed = " ".join(query.split()).casefold()
    char = BattlenetCharacter
    full = char.name + " " + char.surname
    statement = select(char.name, char.surname, char.wow_class, char.level).where(char.profile_found.is_(True))
    if " " in typed:
        near = func.length(full).between(len(typed) - 3, len(typed) + 3)
        statement = statement.where(near | func.lower(full).startswith(typed, autoescape=True))
    matches = []
    for name, surname, wow_class, level in await session.execute(statement):
        # One word is most likely a first name on its own.
        known = f"{name} {surname}".casefold() if " " in typed else name.casefold()
        matcher = SequenceMatcher(None, typed, known, autojunk=False)
        if known.startswith(typed):  # Still typing.
            ratio = 1.0
        elif matcher.quick_ratio() < _CLOSE_ENOUGH:
            continue
        else:
            ratio = matcher.ratio()
        if ratio >= _CLOSE_ENOUGH:
            matches.append((-ratio, name, surname, wow_class, level))
    matches.sort(key=lambda match: match[:3])
    return [
        SoftresNameMatch(name=name, surname=surname, wow_class=wow_class, level=level)
        for _, name, surname, wow_class, level in matches[:NAME_MATCH_LIMIT]
    ]
