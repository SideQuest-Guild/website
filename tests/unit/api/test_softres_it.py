"""Unit tests for ``softres_it.fetch_raid``: link parsing, HTTP failures, and parsing a Softres.it raid page into
an ``ImportedRaid``. Every raid page below is synthetic, built only for these tests.
"""

from __future__ import annotations

import html
import json
from typing import Any

import httpx
import pytest
from litestar.exceptions import HTTPException, ValidationException

from sidequest_api.domain.softres import softres_it
from sidequest_api.domain.softres.softres_it import ImportedRaid, fetch_raid
from sidequest_common.schemas import MAX_SOFTRES_ENTRIES, SOFTRES_CHARACTER_MAX_LENGTH, WowClass

RAID_ID = "AbCdEf12"
ONYXIA_ITEMS = [
    {"id": 101, "name": "Eskhandar's Collar", "quality": "Epic", "slot": "Neck", "from": "Onyxia"},
    {"id": 102, "name": "Blue Sack of Gems", "quality": "Uncommon", "slot": "", "from": "Onyxia"},
    {"id": 103, "name": "Onyxia Scale Cloak", "quality": "Epic", "slot": "Back", "from": "Trash"},
    {"id": 104, "name": "A Rare Drop", "quality": "Rare", "slot": "Wrist", "from": "Onyxia"},
    {"id": 105, "name": "A Legendary Drop", "quality": "Legendary", "slot": "Held In Off-hand", "from": "Shared"},
    {"id": 106, "name": "A Mystery Trinket", "quality": "Unusual", "slot": "Trinket", "from": None},
]


def _reserve(
    *, name: str, items: list[int], spec: int | None = None, armory_class: str | None = None, hidden: bool = False
) -> dict[str, Any]:
    entry: dict[str, Any] = {"id": 1, "name": name, "items": items, "note": None, "hidden": hidden}
    if spec is not None:
        entry["spec"] = spec
    if armory_class is not None:
        entry["armory_class"] = armory_class
    return entry


def _raid(
    *,
    edition: str = "forever",
    instances: list[dict[str, Any]] | None = None,
    reserves: list[dict[str, Any]] | None = None,
    reserve_limit: int = 1,
    hide_reserves: bool = False,
    locked: bool = False,
    hard_reserves: list[int] | None = None,
    raid_id: str = RAID_ID,
) -> dict[str, Any]:
    return {
        "id": raid_id,
        "edition": edition,
        "locked": locked,
        "reserve_limit": reserve_limit,
        "hide_reserves": hide_reserves,
        "hard_reserves": hard_reserves,
        "instances": instances if instances is not None else [{"name": "Onyxia's Lair", "items": ONYXIA_ITEMS}],
        "reserves": reserves if reserves is not None else [],
    }


def _page_html(raid: dict[str, Any]) -> str:
    data = {"component": "Raid", "props": {"raid": raid}}
    escaped = html.escape(json.dumps(data), quote=True)
    return f'<html><body><div id="app" data-page="{escaped}"></div></body></html>'


def _transport(raid: dict[str, Any] | None, *, status_code: int = 200, body: str | None = None) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == f"https://softres.it/raid/{RAID_ID}"
        content = body if body is not None else _page_html(raid or {})
        return httpx.Response(status_code, text=content)

    return httpx.MockTransport(handler)


async def _fetch(raid: dict[str, Any] | None, link: str = f"https://softres.it/raid/{RAID_ID}") -> ImportedRaid:
    return await fetch_raid(link, transport=_transport(raid))


# --- Link parsing ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "link",
    [
        f"https://softres.it/raid/{RAID_ID}",
        f"https://www.softres.it/raid/{RAID_ID}",
        f"softres.it/raid/{RAID_ID}",
        f"www.softres.it/raid/{RAID_ID}/",
        f"https://softres.it/raid/{RAID_ID}?utm_source=discord",
        f"https://softres.it/raid/{RAID_ID}#extra",
        f"  https://softres.it/raid/{RAID_ID}  ",
    ],
)
async def test_accepts_link_variants(link: str) -> None:
    raid = _raid(reserves=[_reserve(name="Jane Doe", items=[101], armory_class="Druid")])
    result = await fetch_raid(link, transport=_transport(raid))
    assert result.code == RAID_ID


@pytest.mark.parametrize(
    "link",
    [
        "https://evil.com/raid/AbCdEf12",
        "https://softres.it.evil.com/raid/AbCdEf12",
        "http://softres.it/raid/AbCdEf12",
        "https://softres.it/raid/AbCdEf12/extra",
        "https://user@softres.it/raid/AbCdEf12",
        "not a link",
        "",
        "ftp://softres.it/raid/AbCdEf12",
    ],
)
async def test_rejects_invalid_links(link: str) -> None:
    with pytest.raises(ValidationException):
        await fetch_raid(link, transport=_transport(None))


async def test_link_preserves_id_case() -> None:
    mixed_id = "aBcDeF12"
    raid = _raid(raid_id=mixed_id, reserves=[])

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == f"/raid/{mixed_id}"
        return httpx.Response(200, text=_page_html(raid))

    result = await fetch_raid(f"https://softres.it/raid/{mixed_id}", transport=httpx.MockTransport(handler))
    assert result.code == mixed_id


# --- HTTP failures (502) ---------------------------------------------------------------------------------------


async def test_unreachable_softres_is_502() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route", request=request)

    with pytest.raises(HTTPException) as exc_info:
        await fetch_raid(f"https://softres.it/raid/{RAID_ID}", transport=httpx.MockTransport(handler))
    assert exc_info.value.status_code == 502


async def test_non_200_is_502() -> None:
    with pytest.raises(HTTPException) as exc_info:
        await fetch_raid(f"https://softres.it/raid/{RAID_ID}", transport=_transport(None, status_code=404))
    assert exc_info.value.status_code == 502


async def test_unparseable_page_is_502() -> None:
    with pytest.raises(HTTPException) as exc_info:
        await fetch_raid(f"https://softres.it/raid/{RAID_ID}", transport=_transport(None, body="<html>nope</html>"))
    assert exc_info.value.status_code == 502


async def test_malformed_data_page_json_is_502() -> None:
    body = '<div data-page="not json"></div>'
    with pytest.raises(HTTPException) as exc_info:
        await fetch_raid(f"https://softres.it/raid/{RAID_ID}", transport=_transport(None, body=body))
    assert exc_info.value.status_code == 502


async def test_mismatched_raid_id_in_page_is_502() -> None:
    raid = _raid(raid_id="SomeOtherId")
    with pytest.raises(HTTPException) as exc_info:
        await _fetch(raid)
    assert exc_info.value.status_code == 502


async def test_oversized_body_is_502(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(softres_it, "_MAX_BODY_BYTES", 10)
    raid = _raid(reserves=[])
    with pytest.raises(HTTPException) as exc_info:
        await _fetch(raid)
    assert exc_info.value.status_code == 502


# --- Unsupported / rejected raids (400) ------------------------------------------------------------------------


async def test_rejects_non_forever_edition() -> None:
    raid = _raid(edition="classic")
    with pytest.raises(ValidationException):
        await _fetch(raid)


async def test_rejects_hidden_reserves() -> None:
    raid = _raid(hide_reserves=True)
    with pytest.raises(ValidationException):
        await _fetch(raid)


async def test_rejects_hidden_entry() -> None:
    raid = _raid(reserves=[_reserve(name="Jane Doe", items=[101], hidden=True)])
    with pytest.raises(ValidationException):
        await _fetch(raid)


async def test_rejects_multi_instance_raid() -> None:
    raid = _raid(
        instances=[
            {"name": "Onyxia's Lair", "items": ONYXIA_ITEMS},
            {"name": "Zul'Gurub", "items": []},
        ]
    )
    with pytest.raises(ValidationException):
        await _fetch(raid)


async def test_rejects_unsupported_instance_name() -> None:
    raid = _raid(instances=[{"name": "Molten Core", "items": ONYXIA_ITEMS}])
    with pytest.raises(ValidationException):
        await _fetch(raid)


async def test_rejects_reserve_limit_out_of_bounds() -> None:
    raid = _raid(reserve_limit=5)
    with pytest.raises(ValidationException):
        await _fetch(raid)


async def test_rejects_too_many_entries() -> None:
    reserves = [_reserve(name=f"Player {i}", items=[101]) for i in range(MAX_SOFTRES_ENTRIES + 1)]
    raid = _raid(reserves=reserves)
    with pytest.raises(ValidationException):
        await _fetch(raid)


@pytest.mark.parametrize("items", [[], [101, 101]])
async def test_rejects_invalid_pick_count(items: list[int]) -> None:
    with pytest.raises(ValidationException):
        await _fetch(_raid(reserves=[_reserve(name="One Shoe", items=items)]))


async def test_never_drops_assigned_hard_reserves() -> None:
    entry = _reserve(name="One Shoe", items=[101])
    entry["hard_items"] = [102]
    with pytest.raises(ValidationException):
        await _fetch(_raid(reserves=[entry]))


async def test_rejects_name_too_long() -> None:
    long_name = "X" * (SOFTRES_CHARACTER_MAX_LENGTH + 1)
    raid = _raid(reserves=[_reserve(name=long_name, items=[101])])
    with pytest.raises(ValidationException):
        await _fetch(raid)


async def test_rejects_duplicate_character_by_whitespace_and_hyphen() -> None:
    raid = _raid(
        reserves=[
            _reserve(name="Jane  Doe", items=[101]),
            _reserve(name="Jane-Doe", items=[102]),
        ]
    )
    with pytest.raises(ValidationException):
        await _fetch(raid)


async def test_rejects_item_missing_from_softres_catalog() -> None:
    raid = _raid(reserves=[_reserve(name="Jane Doe", items=[999999])])
    with pytest.raises(ValidationException):
        await _fetch(raid)

    raid_hard = _raid(hard_reserves=[999999])
    with pytest.raises(ValidationException):
        await _fetch(raid_hard)


# --- Successful parsing -----------------------------------------------------------------------------------------


async def test_parses_a_valid_raid() -> None:
    raid = _raid(
        locked=True,
        reserve_limit=2,
        hard_reserves=[104],
        reserves=[
            _reserve(name="Jane Doe", items=[101, 102], armory_class="Druid"),
            _reserve(name="  John Smith ", items=[105, 106], spec=73),
        ],
    )
    result = await _fetch(raid)

    assert result.code == RAID_ID
    assert result.raid == "onyxias-lair"
    assert result.locked is True
    assert result.reserves_per_player == 2
    assert result.hard_reserves == [104]
    assert len(result.entries) == 2

    jane = next(e for e in result.entries if e.character == "Jane Doe")
    assert jane.wow_class == WowClass.DRUID
    assert jane.items == [101, 102]

    john = next(e for e in result.entries if e.character == "John Smith")
    assert john.wow_class == WowClass.WARRIOR  # spec 73 fallback (Protection Warrior)

    assert set(result.items) == {101, 102, 104, 105, 106}
    assert result.items[101].boss == "Onyxia"
    assert result.items[101].quality == "EPIC"
    assert result.items[102].quality == "UNCOMMON"
    assert result.items[104].quality == "RARE"
    assert result.items[105].boss is None  # "Shared" -> no single boss
    assert result.items[105].quality == "LEGENDARY"
    assert result.items[106].quality == "COMMON"  # unrecognized quality falls back


async def test_allow_double_true_when_a_character_repeats_an_item() -> None:
    raid = _raid(reserve_limit=2, reserves=[_reserve(name="Jane Doe", items=[101, 101])])
    result = await _fetch(raid)
    assert result.allow_double is True


async def test_allow_double_false_without_repeats() -> None:
    raid = _raid(reserve_limit=2, reserves=[_reserve(name="Jane Doe", items=[101, 102])])
    result = await _fetch(raid)
    assert result.allow_double is False


async def test_unmapped_spec_falls_back_to_no_class() -> None:
    raid = _raid(reserves=[_reserve(name="Jane Doe", items=[101], spec=99999)])
    result = await _fetch(raid)
    assert result.entries[0].wow_class is None


async def test_unknown_armory_class_falls_back_to_no_class() -> None:
    raid = _raid(reserves=[_reserve(name="Jane Doe", items=[101], armory_class="Death Knight")])
    result = await _fetch(raid)
    assert result.entries[0].wow_class is None


async def test_no_items_referenced_means_empty_items_dict() -> None:
    raid = _raid(reserves=[])
    result = await _fetch(raid)
    assert result.items == {}
    assert result.hard_reserves == []
