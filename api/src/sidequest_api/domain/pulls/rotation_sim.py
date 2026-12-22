"""Per-player what-if rotation sims for an uploaded pull.

Runs a logged player's captured talents and gear through wowsims/forever (the same engine
:mod:`sidequest_api.domain.sims.engine` uses for gear-swap sims), then compares it against the spec's preset default
talents (and other named presets, via :mod:`sidequest_api.domain.pulls.rotation_presets`), any officer-pinned talent
builds for the same spec, and an alternate rotation preset, all with the same gear and an encounter length matched
to this pull. Everything here reads untrusted upload data (``PullUnit.talents``/``.gear``, ``PullEncounter.fight_ms``),
so inputs are bounded (sim duration, iteration count) and both the number of concurrent sim runs and the rate one
member can trigger them are capped in-process.

Offered to DPS specs only: ``PullUnit.spec_id`` is this server's class id (see :data:`SPEC_ID_TO_CLASS`), not a
Battle.net specialization id, so a player's actual spec is read from which of their class's three talent trees their
*logged* points are heaviest in (:func:`_dominant_tree_index`); a tank or healer result there is refused rather than
guessed at. The captured build must be a complete, legal 51-point spend (checked with the same
:func:`sidequest_api.domain.talents.services.validate_build_code` an officer's saved build goes through) — an
incomplete leveling capture, or one with nodes this sim's talent data doesn't recognize, can't be trusted enough to
compare against alternatives, so it's refused rather than run partially.
"""

from __future__ import annotations

import asyncio
import time
from typing import TYPE_CHECKING

from litestar.exceptions import HTTPException, NotFoundException
from litestar.status_codes import HTTP_400_BAD_REQUEST, HTTP_429_TOO_MANY_REQUESTS
from pydantic import BaseModel

from sidequest_api.domain.pulls.rotation_presets import load_pull_preset, talent_presets
from sidequest_api.domain.sims import engine
from sidequest_api.domain.talents.services import get_class_talents, validate_build_code
from sidequest_api.lib.wowsims import wowsimcli_path
from sidequest_common.schemas import (
    MAX_TALENT_POINTS,
    ClassTalents,
    PullSummary,
    PullUnit,
    TalentBuildSchema,
    TalentNode,
    WowClass,
)

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from wow import AsyncClient

    from sidequest_api.domain.talents.services import TalentBuildsService
    from sidequest_common.schemas import SimRole, SimSlot, TalentTreeSchema

# ``PullUnit.spec_id`` is Companion's own class id (from the combat log's COMBATANT_INFO), not a Battle.net
# specialization id: there's exactly one per class, not one per spec.
SPEC_ID_TO_CLASS: dict[int, str] = {
    1482: "mage",
    1484: "druid",
    1485: "hunter",
    1486: "paladin",
    1487: "priest",
    1488: "rogue",
    1489: "shaman",
    1490: "warlock",
    1491: "warrior",
}
# Combat logs don't report race. Each comparison discloses the same assumed race for every scenario.
_DEFAULT_RACE_BY_CLASS: dict[str, str] = {
    "warrior": "Human",
    "paladin": "Human",
    "priest": "Human",
    "mage": "Human",
    "rogue": "Human",
    "warlock": "Human",
    "hunter": "Night Elf",
    "druid": "Night Elf",
    "shaman": "Orc",
}
# Classes whose sim has one "dps" spec dir serving all three talent trees, each with its own tuned default rotation
# (mage's dps preset is arcane.apl.json even for Fire/Frost; hunter's is BM's turret_hawk for Marksmanship too):
# the dominant tree picks the matching file instead of always using the spec dir's single default.
_TREE_SPECIFIC_ROTATION: dict[str, dict[str, str]] = {
    "mage": {"arcane": "arcane.apl.json", "fire": "deepFire.apl.json", "frost": "frost.apl.json"},
    "hunter": {
        "beast mastery": "turret_hawk.apl.siml",
        "marksmanship": "turret.apl.siml",
        "survival": "default.apl.siml",
    },
}
# Hunter's rotation needs a pet/ammo choice the bundled defaults don't make for every tree; Survival uses no pet.
_HUNTER_PET_SETTINGS: dict[str, tuple[str, ...]] = {
    "beast mastery": ("distance_from_target 12", "ammo thorium_headed_arrow", "pet_type cat", "pet_uptime 1"),
    "marksmanship": ("distance_from_target 12", "ammo thorium_headed_arrow", "pet_type raptor", "pet_uptime 1"),
    "survival": (),
}
# These specs' rotation/talents aren't printable from engine.load_spec_preset's defaults.siml/apls convention (JSON
# player.rotation + builds/*.build.json instead): rotation_presets.load_pull_preset handles them, and
# engine.check_simmable's UNSUPPORTED_SPECS reasons for two of them are now outdated.
_SPECIAL_PRESET_SPECS = frozenset({("warlock", "dps"), ("shaman", "enhancement"), ("paladin", "retribution")})

MAX_ALTERNATIVES = 3
MIN_DURATION_SECONDS = 15
MAX_DURATION_SECONDS = 300
SCENARIO_TARGETS = 1
SCENARIO_MOB_TYPE = "humanoid"
# Fewer than the gear-swap sim queue's default (sidequest_api.domain.sims.engine.SIM_ITERATIONS): this runs
# synchronously on the request (baseline + up to MAX_ALTERNATIVES comparisons), so it needs to stay responsive.
ROTATION_SIM_ITERATIONS = 2000

_RATE_LIMIT_WINDOW_SECONDS = 600.0
_RATE_LIMIT_MAX_REQUESTS = 6
_SIM_CONCURRENCY = 2
_SEMAPHORE_ACQUIRE_TIMEOUT_SECONDS = 20.0
_RESULT_CACHE_TTL_SECONDS = 600.0
_RESULT_CACHE_MAX_ENTRIES = 500

# One WoW client inventory slot -> our sim slot; shirt (4) and tabard (19) carry no sim stats and are skipped.
_INVENTORY_SLOT_TO_SIM_SLOT: dict[int, SimSlot] = {
    1: "head",
    2: "neck",
    3: "shoulder",
    5: "chest",
    6: "waist",
    7: "legs",
    8: "feet",
    9: "wrist",
    10: "hands",
    11: "finger1",
    12: "finger2",
    13: "trinket1",
    14: "trinket2",
    15: "back",
    16: "main_hand",
    17: "off_hand",
    18: "ranged",
}

# Rate limit, concurrency and the result cache are process-local (same limitation as the talent tree cache in
# sidequest_api.domain.talents.services): a best-effort bound on one pod's CPU use, not a cluster-wide guarantee.
_rate_limit_log: dict[int, list[float]] = {}
_sim_semaphore = asyncio.Semaphore(_SIM_CONCURRENCY)
_result_cache: dict[tuple, tuple[float, RotationSimResult]] = {}


class RotationAlternative(BaseModel):
    """One alternative build/rotation, under the same gear and encounter as the baseline."""

    label: str
    dps: float
    noise: bool
    changes: list[str]


class RotationSimResult(BaseModel):
    """Response for ``POST /api/pulls/{public_id}/rotation/{unit}``."""

    baseline: float
    label: str
    duration: int
    iterations: int
    alternatives: list[RotationAlternative]
    notes: list[str]


def _enforce_rate_limit(member_id: int) -> None:
    now = time.monotonic()
    history = [t for t in _rate_limit_log.get(member_id, ()) if now - t < _RATE_LIMIT_WINDOW_SECONDS]
    if len(history) >= _RATE_LIMIT_MAX_REQUESTS:
        minutes = int(_RATE_LIMIT_WINDOW_SECONDS // 60)
        msg = f"You've run {len(history)} rotation sims in the last {minutes} minutes; wait a bit and try again."
        raise HTTPException(status_code=HTTP_429_TOO_MANY_REQUESTS, detail=msg)
    history.append(now)
    _rate_limit_log[member_id] = history


def _cache_get(key: tuple) -> RotationSimResult | None:
    hit = _result_cache.get(key)
    if hit is None:
        return None
    stored_at, result = hit
    if time.monotonic() - stored_at > _RESULT_CACHE_TTL_SECONDS:
        del _result_cache[key]
        return None
    return result


def _cache_put(key: tuple, result: RotationSimResult) -> None:
    now = time.monotonic()
    if len(_result_cache) >= _RESULT_CACHE_MAX_ENTRIES:
        expired = [k for k, (stored_at, _) in _result_cache.items() if now - stored_at > _RESULT_CACHE_TTL_SECONDS]
        for k in expired:
            del _result_cache[k]
    if len(_result_cache) >= _RESULT_CACHE_MAX_ENTRIES:
        # Still full after evicting expired entries: drop the oldest ones rather than grow unbounded.
        oldest = sorted(_result_cache.items(), key=lambda item: item[1][0])
        for k, _ in oldest[: len(_result_cache) - _RESULT_CACHE_MAX_ENTRIES + 1]:
            del _result_cache[k]
    _result_cache[key] = (now, result)


def _class_name_for(spec_id: int) -> str:
    class_name = SPEC_ID_TO_CLASS.get(spec_id)
    if class_name is None:
        msg = f"Unrecognized class id {spec_id} logged for this player; the sim doesn't know it"
        raise HTTPException(status_code=HTTP_400_BAD_REQUEST, detail=msg)
    return class_name


def _build_gear(
    triples: list[tuple[int, int, int]], db: engine.ItemDB
) -> tuple[dict[SimSlot, engine.GearEntry], list[str]]:
    enchant_by_effect_id = {row.get("effectId"): name for name, row in db.names()["enchants"].items()}
    gear: dict[SimSlot, engine.GearEntry] = {}
    problems: list[str] = []
    for slot_id, item_id, enchant_id in triples:
        slot = _INVENTORY_SLOT_TO_SIM_SLOT.get(slot_id)
        if slot is None:
            continue
        name = db.item_name_by_id(item_id)
        if not name:
            problems.append(f"item {item_id} logged in the {slot} slot isn't in the sim database")
            continue
        enchant = enchant_by_effect_id.get(enchant_id) if enchant_id else None
        if enchant_id and enchant is None:
            problems.append(f"the enchant on {slot} isn't in the sim database")
        display_name = db.db().get(item_id, {}).get("name", name)
        gear[slot] = engine.GearEntry(name=name, item_id=item_id, enchant=enchant, display_name=display_name)
    return gear, problems


def _ranks_from_triples(
    triples: list[tuple[int, int, int]], node_by_id: dict[int, TalentNode]
) -> tuple[dict[int, int], list[int]]:
    """Raw (unclipped) node -> rank from logged triples, and any node ids this sim's talent data doesn't have."""
    ranks: dict[int, int] = {}
    unknown: list[int] = []
    for node_id, _entry_id, rank in triples:
        if node_id not in node_by_id:
            unknown.append(node_id)
            continue
        ranks[node_id] = rank
    return ranks, unknown


def _code_from_ranks(ranks: dict[int, int], class_talents: ClassTalents) -> str:
    return "-".join("".join(str(ranks.get(node.id, 0)) for node in tree.nodes) for tree in class_talents.trees)


def _ranks_from_code(code: str, class_talents: ClassTalents) -> dict[int, int]:
    """The inverse of :func:`_code_from_ranks`.

    A trailing tree with no points spent is sometimes omitted entirely (fewer segments than trees): missing
    segments are padded with "no points" rather than rejected. Raises ``ValueError`` on any other shape mismatch.
    """
    segments = code.split("-")
    if len(segments) > len(class_talents.trees):
        msg = "talent code has more tree segments than this class has trees"
        raise ValueError(msg)
    segments = [*segments, *([""] * (len(class_talents.trees) - len(segments)))]
    result: dict[int, int] = {}
    for tree, segment in zip(class_talents.trees, segments, strict=True):
        if len(segment) > len(tree.nodes):
            msg = "talent code has more digits than this tree has nodes"
            raise ValueError(msg)
        ranks = [int(digit) for digit in segment] + [0] * (len(tree.nodes) - len(segment))
        for node, rank in zip(tree.nodes, ranks, strict=True):
            if rank:
                result[node.id] = rank
    return result


def _talent_diff(before: dict[int, int], after: dict[int, int], node_by_id: dict[int, TalentNode]) -> list[str]:
    changes: list[str] = []
    for node_id in sorted(set(before) | set(after)):
        before_rank, after_rank = before.get(node_id, 0), after.get(node_id, 0)
        if before_rank == after_rank:
            continue
        node = node_by_id.get(node_id)
        name = node.name if node else f"talent {node_id}"
        changes.append(f"{name}: {before_rank} -> {after_rank} ranks")
    return changes


def _dominant_tree_index(ranks: dict[int, int], class_talents: ClassTalents) -> int:
    """The index of the tree the most logged points are spent in."""
    totals = [sum(ranks.get(node.id, 0) for node in tree.nodes) for tree in class_talents.trees]
    return totals.index(max(totals))


def _sim_duration(fight_ms: int) -> tuple[int, str | None]:
    seconds = round(fight_ms / 1000)
    clamped = max(MIN_DURATION_SECONDS, min(seconds, MAX_DURATION_SECONDS))
    if clamped == seconds:
        return clamped, None
    return clamped, f"This pull's fight length ({seconds}s) was clamped to {clamped}s for the sim."


async def _rotation_for_dominant_tree(
    wowsims_dir: Path, wowsimcli: Path, class_name: str, spec: str, *, tree_name: str, default_rotation: Path
) -> Path:
    """The dominant tree's own rotation file for a class whose single sim spec dir covers all three trees.

    Falls back to ``default_rotation`` for classes without a per-tree mapping, or when the mapped file is missing.
    """
    mapping = _TREE_SPECIFIC_ROTATION.get(class_name)
    filename = mapping.get(tree_name.strip().lower()) if mapping else None
    if not filename:
        return default_rotation
    apl_file = engine.spec_dir(wowsims_dir, class_name, spec) / "apls" / filename
    if not apl_file.exists():
        return default_rotation
    if apl_file.suffix == ".siml":
        return apl_file.resolve()
    return await engine.convert_apl(wowsims_dir, wowsimcli, class_name, spec, apl_file.stem, source=apl_file)


def _extra_rotation_settings(class_name: str, tree_name: str) -> tuple[str, ...]:
    if class_name == "hunter":
        return _HUNTER_PET_SETTINGS.get(tree_name.strip().lower(), ())
    return ()


def _alt_rotation_file(wowsims_dir: Path, class_name: str, spec: str, default_rotation: Path) -> Path | None:
    """Another ``apls/*.apl.siml`` file for this spec besides the one in use, or ``None``."""
    directory = engine.spec_dir(wowsims_dir, class_name, spec) / "apls"
    if not directory.is_dir():
        return None
    default_resolved = default_rotation.resolve()
    for candidate in sorted(directory.glob("*.apl.siml")):
        if candidate.resolve() != default_resolved:
            return candidate.resolve()
    return None


def _rotation_label(path: Path) -> str:
    name = path.name
    for suffix in (".apl.siml", ".apl.json"):
        if name.endswith(suffix):
            return name[: -len(suffix)].replace("_", " ")
    return path.stem


async def _matching_pinned_builds(
    class_name: str,
    spec_id: int,
    class_talents: ClassTalents,
    talent_builds_service: TalentBuildsService,
    *,
    limit: int,
) -> list[tuple[TalentBuildSchema, dict[int, int]]]:
    """Officer-pinned builds for ``class_name`` whose heaviest-spent tree is the Battle.net tree ``spec_id``."""
    if limit <= 0:
        return []
    builds = await talent_builds_service.list_pinned(WowClass(class_name))
    matches: list[tuple[TalentBuildSchema, dict[int, int]]] = []
    for build in builds:
        try:
            validate_build_code(class_talents, build.code)
        except HTTPException:
            continue
        ranks = _ranks_from_code(build.code, class_talents)
        if sum(ranks.values()) != class_talents.max_points:
            continue
        primary_tree = class_talents.trees[_dominant_tree_index(ranks, class_talents)]
        if primary_tree.spec_id != spec_id:
            continue
        matches.append((build, ranks))
        if len(matches) >= limit:
            break
    return matches


def _resolve_unit(summary: PullSummary, unit_index: int) -> PullUnit:
    if unit_index < 0 or unit_index >= len(summary.units):
        msg = f"No unit {unit_index} in this pull"
        raise NotFoundException(msg)
    unit = summary.units[unit_index]
    if unit.kind != "player":
        msg = f"Unit {unit_index} ({unit.name}) is a {unit.kind}, not a player; only players can be rotation-sim'd"
        raise HTTPException(status_code=HTTP_400_BAD_REQUEST, detail=msg)
    if unit.spec_id is None:
        msg = f"{unit.name}'s pull log has no class id recorded; re-upload from a newer Companion to get it"
        raise HTTPException(status_code=HTTP_400_BAD_REQUEST, detail=msg)
    if not unit.talents:
        msg = f"{unit.name}'s pull log has no talent data; a full 51-point build is needed to sim this"
        raise HTTPException(status_code=HTTP_400_BAD_REQUEST, detail=msg)
    if not unit.gear:
        msg = f"{unit.name}'s pull log has no gear recorded; re-upload from a newer Companion to get it"
        raise HTTPException(status_code=HTTP_400_BAD_REQUEST, detail=msg)
    return unit


def _validated_baseline_ranks(
    unit: PullUnit, class_talents: ClassTalents, node_by_id: dict[int, TalentNode]
) -> dict[int, int]:
    """``unit.talents`` as a node -> rank map, after requiring it to be a complete, legal 51-point build.

    Raises ``HTTPException`` (400) for an unrecognized node, an illegal spend (over a node's max rank, a row not
    yet open, a missing prerequisite, or over the 51-point cap: see
    :func:`sidequest_api.domain.talents.services.validate_build_code`), or an incomplete one (under 51 points):
    none of those can be trusted enough to compare against alternatives.
    """
    ranks, unknown = _ranks_from_triples(unit.talents, node_by_id)  # type: ignore[arg-type]
    if unknown:
        ids = ", ".join(str(i) for i in unknown[:5])
        msg = f"{unit.name}'s pull log has talent node id(s) this sim's data doesn't recognize ({ids}); can't sim it"
        raise HTTPException(status_code=HTTP_400_BAD_REQUEST, detail=msg)
    code = _code_from_ranks(ranks, class_talents)
    validate_build_code(class_talents, code)  # raises HTTPException (400) on an illegal spend
    total = sum(ranks.values())
    if total != MAX_TALENT_POINTS:
        msg = (
            f"{unit.name}'s pull log has {total} of {MAX_TALENT_POINTS} talent points spent; only a complete build "
            "can be sim'd (a leveling capture can't be compared fairly)"
        )
        raise HTTPException(status_code=HTTP_400_BAD_REQUEST, detail=msg)
    return ranks


async def run_rotation_sim(
    summary: PullSummary,
    unit_index: int,
    *,
    public_id: str,
    member_id: int,
    game_data: AsyncClient,
    talent_builds_service: TalentBuildsService,
    wowsims_dir: Path,
) -> RotationSimResult:
    """Sim ``summary.units[unit_index]``'s captured build against its preset/pinned/rotation alternatives.

    Raises ``NotFoundException`` for a bad unit index, ``HTTPException`` (400) for anything this pull's data can't
    support (not a player, missing class id/talents/gear, an incomplete or illegal talent spend, a tank/healer
    result, or an unrunnable spec), and (429) over the per-member rate limit or while the sim backend is saturated.
    """
    _enforce_rate_limit(member_id)
    unit = _resolve_unit(summary, unit_index)
    class_name = _class_name_for(unit.spec_id)  # type: ignore[arg-type]

    class_talents = await get_class_talents(WowClass(class_name), game_data)
    node_by_id = {node.id: node for tree in class_talents.trees for node in tree.nodes}
    baseline_ranks = _validated_baseline_ranks(unit, class_talents, node_by_id)
    dominant_tree: TalentTreeSchema = class_talents.trees[_dominant_tree_index(baseline_ranks, class_talents)]
    spec, role = _resolve_spec_and_role(unit.name, class_name, dominant_tree)

    db = engine.item_db(wowsims_dir)
    gear = _required_gear(unit.name, unit.gear, db)  # type: ignore[arg-type]

    baseline_code = _code_from_ranks(baseline_ranks, class_talents)
    cache_key = (
        public_id,
        unit_index,
        class_name,
        baseline_code,
        tuple(sorted((slot, entry.item_id, entry.enchant) for slot, entry in gear.items())),
        summary.encounter.fight_ms,
    )
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached

    wowsimcli = wowsimcli_path(wowsims_dir)
    try:
        preset, rotation_for_baseline, rotation_settings = await _load_rotation(
            wowsims_dir, wowsimcli, class_name=class_name, spec=spec, dominant_tree=dominant_tree
        )
    except (engine.SimEngineError, OSError) as exc:
        msg = f"The simulator has no usable rotation for {dominant_tree.name} right now."
        raise HTTPException(status_code=HTTP_400_BAD_REQUEST, detail=msg) from exc
    duration, notes = _baseline_notes(summary.encounter.fight_ms, class_name, spec, rotation_settings)
    plan = await _build_comparison_plan(
        wowsims_dir,
        class_name=class_name,
        spec=spec,
        class_talents=class_talents,
        dominant_tree=dominant_tree,
        preset_talents=preset.talents,
        rotation_for_baseline=rotation_for_baseline,
        baseline_code=baseline_code,
        baseline_ranks=baseline_ranks,
        node_by_id=node_by_id,
        talent_builds_service=talent_builds_service,
    )
    if not plan:
        notes.append("No meaningful alternative talent builds or rotations are available to compare for this spec.")

    race = _DEFAULT_RACE_BY_CLASS[class_name]

    def siml_for(talents: str, rotation: Path) -> str:
        return engine.build_siml(
            class_name=class_name,
            spec=spec,
            race=race,
            talents=talents,
            rotation=rotation,
            gear=gear,
            targets=SCENARIO_TARGETS,
            mob=SCENARIO_MOB_TYPE,
            duration=duration,
            role=role,
            iterations=ROTATION_SIM_ITERATIONS,
            rotation_settings=rotation_settings,
        )

    baseline_dps, alternatives = await _execute_plan(
        wowsimcli,
        wowsims_dir,
        siml_for,
        baseline_code,
        rotation_for_baseline=rotation_for_baseline,
        plan=plan,
        role=role,
        notes=notes,
    )

    result = RotationSimResult(
        baseline=baseline_dps,
        label=f"{unit.name}: {dominant_tree.name} {class_name.title()} (captured talents)",
        duration=duration,
        iterations=ROTATION_SIM_ITERATIONS,
        alternatives=alternatives,
        notes=notes,
    )
    _cache_put(cache_key, result)
    return result


def _resolve_spec_and_role(unit_name: str, class_name: str, dominant_tree: TalentTreeSchema) -> tuple[str, SimRole]:
    """The engine spec key and role for the tree the most logged points are spent in.

    Raises ``HTTPException`` (400) for an unmappable tree, a tank/healer result, or an unrunnable spec.
    """
    try:
        is_ambiguous_feral = class_name == "druid" and dominant_tree.name.strip().lower() == "feral combat"
        spec = engine.normalize_spec(class_name, dominant_tree.name, "feralcat" if is_ambiguous_feral else None)
    except engine.SimEngineError as exc:
        raise HTTPException(status_code=HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    role: SimRole = engine.role_for(class_name, spec)
    if role != "dps":
        msg = (
            f"{unit_name}'s heaviest-spent tree ({dominant_tree.name}) is a {role} spec; only DPS specs are "
            "compared here, not tanks or healers"
        )
        raise HTTPException(status_code=HTTP_400_BAD_REQUEST, detail=msg)
    if (class_name, spec) not in _SPECIAL_PRESET_SPECS:
        try:
            engine.check_simmable(class_name, spec)
        except engine.SimEngineError as exc:
            raise HTTPException(status_code=HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return spec, role


def _required_gear(
    unit_name: str, triples: list[tuple[int, int, int]], db: engine.ItemDB
) -> dict[SimSlot, engine.GearEntry]:
    """``triples`` resolved to sim gear. Raises ``HTTPException`` (400) if any piece can't be sim'd at all."""
    gear, gear_problems = _build_gear(triples, db)
    if gear_problems:
        msg = f"Can't sim {unit_name}'s gear as logged: {'; '.join(gear_problems[:5])}"
        raise HTTPException(status_code=HTTP_400_BAD_REQUEST, detail=msg)
    if not gear:
        msg = f"None of {unit_name}'s logged gear is in the sim's item database; can't run a sim"
        raise HTTPException(status_code=HTTP_400_BAD_REQUEST, detail=msg)
    return gear


async def _load_rotation(
    wowsims_dir: Path, wowsimcli: Path, *, class_name: str, spec: str, dominant_tree: TalentTreeSchema
) -> tuple[engine.SpecPreset, Path, tuple[str, ...]]:
    """The spec's preset (talents/rotation/settings), the dominant tree's own rotation file, and merged settings."""
    if (class_name, spec) in _SPECIAL_PRESET_SPECS:
        preset = await load_pull_preset(wowsims_dir, wowsimcli, class_name, spec, dominant_tree)
    else:
        preset = await engine.load_spec_preset(wowsims_dir, wowsimcli, class_name, spec)
    rotation_for_baseline = await _rotation_for_dominant_tree(
        wowsims_dir, wowsimcli, class_name, spec, tree_name=dominant_tree.name, default_rotation=preset.rotation
    )
    rotation_settings = (*preset.rotation_settings, *_extra_rotation_settings(class_name, dominant_tree.name))
    return preset, rotation_for_baseline, rotation_settings


def _baseline_notes(
    fight_ms: int, class_name: str, spec: str, rotation_settings: tuple[str, ...]
) -> tuple[int, list[str]]:
    """The clamped sim duration, and the modeling-assumption notes every result carries."""
    duration, duration_note = _sim_duration(fight_ms)
    notes: list[str] = []
    if duration_note:
        notes.append(duration_note)
    notes.append(
        f"This pull logs no mob type or real boss model; simmed against {SCENARIO_TARGETS} generic level-60 "
        f"{SCENARIO_MOB_TYPE} target."
    )
    race = _DEFAULT_RACE_BY_CLASS[class_name]
    notes.append(f"Assumed {race} because the log omits race. No consumables or raid buffs.")
    notes.append(
        f"Rotation modeled with the sim's preset {class_name.title()} {spec} priority list, not a literal replay "
        "of this pull's casts."
    )
    if rotation_settings:
        notes.append(f"Assumed class settings: {', '.join(rotation_settings)}.")
    return duration, notes


async def _build_comparison_plan(
    wowsims_dir: Path,
    *,
    class_name: str,
    spec: str,
    class_talents: ClassTalents,
    dominant_tree: TalentTreeSchema,
    preset_talents: str,
    rotation_for_baseline: Path,
    baseline_code: str,
    baseline_ranks: dict[int, int],
    node_by_id: dict[int, TalentNode],
    talent_builds_service: TalentBuildsService,
) -> list[tuple[str, str, Path, list[str]]]:
    """Officer-pinned builds first, then named talent presets, with one slot reserved for an alternate rotation.

    Talent comparisons keep the baseline's own rotation, isolating the talent variable; only the "alternate
    rotation" entry changes it.
    """
    plan: list[tuple[str, str, Path, list[str]]] = []
    alt_rotation_path = _alt_rotation_file(wowsims_dir, class_name, spec, rotation_for_baseline)
    talent_slot_budget = MAX_ALTERNATIVES - (1 if alt_rotation_path is not None else 0)

    pinned = await _matching_pinned_builds(
        class_name, dominant_tree.spec_id, class_talents, talent_builds_service, limit=talent_slot_budget
    )
    compared = [baseline_ranks]
    for build, build_ranks in pinned:
        if build_ranks in compared:
            continue
        compared.append(build_ranks)
        changes = _talent_diff(baseline_ranks, build_ranks, node_by_id)
        plan.append((f"Pinned build: {build.name}", build.code, rotation_for_baseline, changes))

    remaining = talent_slot_budget - len(plan)
    if remaining > 0:
        spec_directory = engine.spec_dir(wowsims_dir, class_name, spec)
        for label, code in talent_presets(spec_directory, class_talents, dominant_tree, preset_talents):
            if remaining <= 0:
                break
            preset_ranks = _ranks_from_code(code, class_talents)
            if preset_ranks in compared:
                continue
            compared.append(preset_ranks)
            changes = _talent_diff(baseline_ranks, preset_ranks, node_by_id)
            plan.append((label, code, rotation_for_baseline, changes))
            remaining -= 1

    if alt_rotation_path is not None and len(plan) < MAX_ALTERNATIVES:
        default_name, alt_name = _rotation_label(rotation_for_baseline), _rotation_label(alt_rotation_path)
        rotation_change = [f"rotation: {default_name} -> {alt_name}"]
        plan.append((f"Alternate rotation: {alt_name}", baseline_code, alt_rotation_path, rotation_change))

    return plan


async def _execute_plan(
    wowsimcli: Path,
    wowsims_dir: Path,
    siml_for: Callable[[str, Path], str],
    baseline_code: str,
    *,
    rotation_for_baseline: Path,
    plan: list[tuple[str, str, Path, list[str]]],
    role: SimRole,
    notes: list[str],
) -> tuple[float, list[RotationAlternative]]:
    """Run the baseline, then each plan entry, under the shared concurrency limit. Skips an entry that errors."""
    try:
        async with asyncio.timeout(_SEMAPHORE_ACQUIRE_TIMEOUT_SECONDS), _sim_semaphore:
            baseline_player = await engine.run_scenario(
                wowsimcli, siml_for(baseline_code, rotation_for_baseline), wowsims_dir
            )
            baseline_metrics = engine.metrics_from_player(baseline_player, role)
            if not baseline_metrics["dps"]:
                msg = "The sim produced no damage output for this build; try again or report this pull"
                raise HTTPException(status_code=HTTP_400_BAD_REQUEST, detail=msg)
            alternatives: list[RotationAlternative] = []
            for label, talents_code, rotation_path, changes in plan:
                try:
                    player = await engine.run_scenario(wowsimcli, siml_for(talents_code, rotation_path), wowsims_dir)
                except engine.SimEngineError:
                    notes.append(f"Skipped '{label}': the simulator couldn't run it with this gear and rotation.")
                    continue
                metrics = engine.metrics_from_player(player, role)
                if not metrics["dps"]:
                    notes.append(f"Skipped '{label}': the sim produced no damage output for it")
                    continue
                noise = engine.is_noise(
                    baseline_metrics["dps"],
                    metrics["dps"],
                    baseline_metrics["_sd"]["dps"],
                    metrics["_sd"]["dps"],
                    ROTATION_SIM_ITERATIONS,
                )
                alternatives.append(RotationAlternative(label=label, dps=metrics["dps"], noise=noise, changes=changes))
    except TimeoutError:
        msg = "The sim backend is busy with other requests right now; try again in a few seconds."
        raise HTTPException(status_code=HTTP_429_TOO_MANY_REQUESTS, detail=msg) from None
    except engine.SimEngineError as exc:
        msg = "The simulator couldn't run the captured build with its logged gear and rotation."
        raise HTTPException(status_code=HTTP_400_BAD_REQUEST, detail=msg) from exc
    return baseline_metrics["dps"], alternatives
