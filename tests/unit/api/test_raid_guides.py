"""Checks the hand-written raid guide JSON (``website/src/data/raids/<slug>.json``) against the soft-reserve loot
catalog (``api/src/sidequest_api/domain/softres/raid_loot.json``): every catalog raid has a guide,
and every boss matches exactly one guide stop by name or alias, case-insensitively, so the
soft-reserve sheet's per-boss "Guide" link always has somewhere to point.

See ``local://raid-guides-contract.md``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

_WEBSITE_ROOT = Path(__file__).resolve().parents[3]
_CATALOG_PATH = _WEBSITE_ROOT / "api" / "src" / "sidequest_api" / "domain" / "softres" / "raid_loot.json"
_GUIDES_DIR = _WEBSITE_ROOT / "website" / "src" / "data" / "raids"


def _catalog_raids() -> list[dict[str, Any]]:
    return json.loads(_CATALOG_PATH.read_text())["raids"]


def _guide_path(slug: str) -> Path:
    return _GUIDES_DIR / f"{slug}.json"


def _stop_name_owners(guide: dict[str, Any]) -> dict[str, str]:
    """Every boss stop's own name and aliases, lowercased, mapped to the stop's own name (for a clear assertion
    message); raises if two stops claim the same name or alias."""
    owners: dict[str, str] = {}
    for stop in guide["stops"]:
        if stop["kind"] != "boss":
            continue
        for key in [stop["name"].lower(), *(alias.lower() for alias in stop.get("aliases", []))]:
            assert key not in owners, (
                f"{guide['slug']}: '{key}' names more than one stop ({owners[key]!r} and {stop['name']!r})"
            )
            owners[key] = stop["name"]
    return owners


@pytest.mark.parametrize("raid", _catalog_raids(), ids=lambda raid: raid["slug"])
def test_every_catalog_raid_has_a_guide(raid: dict[str, Any]) -> None:
    path = _guide_path(raid["slug"])
    assert path.exists(), f"No raid guide JSON for catalog raid {raid['slug']!r} at {path}"


@pytest.mark.parametrize("raid", _catalog_raids(), ids=lambda raid: raid["slug"])
def test_every_boss_matches_exactly_one_guide_stop(raid: dict[str, Any]) -> None:
    path = _guide_path(raid["slug"])
    if not path.exists():
        pytest.skip(f"{raid['slug']}'s guide isn't written yet")
    guide = json.loads(path.read_text())
    owners = _stop_name_owners(guide)
    stops = {stop["name"]: stop["loot"] for stop in guide["stops"] if stop["kind"] == "boss"}
    for boss in raid["bosses"]:
        if boss["name"] in {"Trash", "Unassigned"}:
            loot = guide["other_loot"][boss["name"]]
        else:
            assert boss["name"].lower() in owners, (
                f"{raid['slug']}: catalog boss {boss['name']!r} has no matching guide stop (by name or alias)"
            )
            loot = stops[owners[boss["name"].lower()]]
        assert sorted((item["item_id"], item["name"], item["slot"]) for item in loot) == sorted(
            (item["id"], item["name"], item["slot"]) for item in boss["loot"]
        ), f"{raid['slug']}: guide loot differs from the reserve list for {boss['name']}"
