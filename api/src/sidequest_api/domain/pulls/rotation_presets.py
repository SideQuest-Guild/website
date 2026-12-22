"""Decode the talent presets shipped with the pinned Forever simulator, without executing TypeScript."""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING

from litestar.exceptions import HTTPException

from sidequest_api.domain.sims import engine
from sidequest_api.domain.talents.services import validate_build_code

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from sidequest_common.schemas import ClassTalents, TalentTreeSchema


# Two upstream forms: makePresetTalents('Frost', ...) and {name: '...', data: SavedTalents.create(...)}.
_TYPESCRIPT_BUILD = re.compile(
    r"(?:makePresetTalents\(\s*|name:\s*)'([^']+)',\s*(?:data:\s*)?"
    r"SavedTalents\.create\(\{\s*talentsString:\s*'([0-9-]+)'"
)
_SIML_BUILD = re.compile(r'^talents\s+"([0-9-]+)"', re.MULTILINE)


def _bundled_builds(directory: Path) -> Iterator[tuple[str, str]]:
    presets = directory / "presets.ts"
    if presets.is_file():
        for match in _TYPESCRIPT_BUILD.finditer(presets.read_text()):
            # No race is recorded on the pull. Don't apply racial-specific variants to an unknown race.
            if "skyborne" not in match[1].casefold():
                yield match[1], match[2]
    for path in sorted((directory / "builds").glob("*.siml")):
        if match := _SIML_BUILD.search(path.read_text()):
            label = " ".join(s.upper() if s in {"bm", "mm", "sv"} else s.title() for s in path.stem.split("_"))
            yield label, match[1]
    for path in sorted((directory / "builds").glob("*.build.json")):
        player = json.loads(path.read_bytes())["player"]
        yield path.name.removesuffix(".build.json").replace("_", " ").title(), player["talentsString"]


def talent_presets(
    directory: Path, class_talents: ClassTalents, tree: TalentTreeSchema, default_code: str
) -> list[tuple[str, str]]:
    """Return named, distinct, level-cap alternatives usable with the player's primary tree and rotation."""
    builds: dict[str, str] = {}
    for label, code in [(tree.name, default_code), *_bundled_builds(directory)]:
        # The sim often omits an empty final tree. The calculator requires one segment per tree.
        segments = [s.rstrip("0") for s in code.split("-")]
        segments.extend([""] * (len(class_talents.trees) - len(segments)))
        full_code = "-".join(segments)
        try:
            validate_build_code(class_talents, full_code)
        except HTTPException:
            continue  # A newer tree may have retired a node or changed prerequisites.
        totals = [sum(map(int, segment)) for segment in segments]
        most = max(totals)
        if sum(totals) != class_talents.max_points or totals.count(most) != 1:
            continue
        if class_talents.trees[totals.index(most)].spec_id == tree.spec_id:
            builds[full_code] = f"WoWSims: {label}"
    return [(label, code) for code, label in builds.items()]


_WARLOCK_BUILDS = {"Affliction": "aff_wrack", "Demonology": "demo_fire_brand", "Destruction": "destro"}


async def load_pull_preset(
    wowsims_dir: Path, wowsimcli: Path, class_name: str, spec: str, tree: TalentTreeSchema
) -> engine.SpecPreset:
    """Use the bundled rotation and its class options, never a preset's gear or world buffs."""
    if class_name != "warlock":
        preset = await engine.load_spec_preset(wowsims_dir, wowsimcli, class_name, spec)
        if class_name == "shaman" and spec == "enhancement":
            return engine.SpecPreset(preset.talents, preset.rotation, ("imbue_mh windfury_weapon",))
        return preset

    # Each warlock tree has its own JSON build instead of a shared defaults.siml.
    build = _WARLOCK_BUILDS[tree.name]
    path = engine.spec_dir(wowsims_dir, class_name, spec) / "builds" / f"{build}.build.json"
    if not path.is_file():
        msg = f"Missing WoWSims {tree.name} rotation."
        raise engine.SimEngineError(msg)
    player = json.loads(path.read_bytes())["player"]
    options = player["warlock"]["options"]["classOptions"]
    settings = [
        f"summon {engine.snake(options['summon'])}",
        f"soul_shards {options['soulShards']}",
        "armor demon_armor",
    ]
    if sacrifice := options.get("sacrificedDemon"):
        settings.append(f"sacrificed_demon {engine.snake(sacrifice)}")
    rotation = await engine.convert_apl(wowsims_dir, wowsimcli, class_name, spec, build, source=player["rotation"])
    return engine.SpecPreset(player["talentsString"], rotation, tuple(settings))
