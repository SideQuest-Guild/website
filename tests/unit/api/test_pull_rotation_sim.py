"""Per-player comparisons, invalid captures and a signed-in request using the real CLI when installed."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from litestar.exceptions import HTTPException
from litestar.testing import AsyncTestClient

from sidequest_api.app import create_app
from sidequest_api.domain.pulls import rotation_sim as rs
from sidequest_api.domain.talents import services as talents_services
from sidequest_common.schemas import (
    ClassTalents,
    PullSummary,
    TalentNode,
    TalentRank,
    TalentTreeSchema,
    WowClass,
)
from sidequest_common.settings import APISettings, DatabaseSettings, WebSettings, WowSimsSettings
from tests.conftest import TEST_API_KEY
from tests.unit.api.conftest import _discord_transport, login_as
from tests.unit.api.fake_battlenet import battlenet, recorded_document, transport

__all__ = ("battlenet",)

PULLS_PATH = "/api/pulls"
ROGUE_SPEC_ID = 1488  # rotation_sim.SPEC_ID_TO_CLASS


@pytest.fixture(autouse=True)
def _clear_rotation_and_talent_caches() -> Iterator[None]:
    """Both the talent-tree cache and this module's process-local rate limit/result cache leak across tests."""
    talents_services._tree_cache.clear()
    rs._rate_limit_log.clear()
    rs._result_cache.clear()
    yield
    talents_services._tree_cache.clear()
    rs._rate_limit_log.clear()
    rs._result_cache.clear()


def _node(node_id: int, row: int, col: int, max_rank: int, *, requires: int | None = None) -> TalentNode:
    return TalentNode(
        id=node_id,
        row=row,
        col=col,
        max_rank=max_rank,
        talent_id=node_id * 10,
        name=f"Node {node_id}",
        ranks=[TalentRank(spell_id=node_id * 100 + r, description="x") for r in range(max_rank)],
        requires=requires,
    )


def _tiny_rogue_talents() -> ClassTalents:
    """A single node in one tree (Combat) — enough to test unknown/illegal/incomplete rejections, not a full build."""
    combat = TalentTreeSchema(spec_id=256, name="Combat", icon_url=None, nodes=[_node(1, 1, 1, 3)])
    assassination = TalentTreeSchema(spec_id=259, name="Assassination", icon_url=None, nodes=[])
    subtlety = TalentTreeSchema(spec_id=261, name="Subtlety", icon_url=None, nodes=[])
    return ClassTalents(wow_class=WowClass.ROGUE, trees=[assassination, combat, subtlety])


def _player_unit(**overrides: object) -> dict:
    unit: dict[str, object] = {
        "guid": "Player-1-1",
        "name": "Shivs",
        "kind": "player",
        "spec_id": ROGUE_SPEC_ID,
        "gear": [[16, 2001, 0]],
        "talents": [[1, 1, 2]],
    }
    unit.update(overrides)
    return unit


def _summary(**overrides: object) -> PullSummary:
    payload: dict[str, object] = {
        "v": 1,
        "source": {
            "companion_version": "0.10.1",
            "log_file": "log.txt",
            "build": "1.60.1",
            "logger": {"guid": "Player-1-1", "name": "Shivs"},
        },
        "encounter": {
            "id": 1,
            "name": "Test Boss",
            "difficulty": 14,
            "group_size": 20,
            "instance_id": 1,
            "zone": "Z",
            "success": False,
            "fight_ms": 90_000,
        },
        "started_at": "2026-12-11T00:00:00Z",
        "ended_at": "2026-12-11T00:01:30Z",
        "boss_hp_pct_end": 10.0,
        "units": [_player_unit()],
        "tracks": {"step_ms": 500, "units": {}},
        "deaths": [],
        "damage_taken": [],
        "debuffs": [],
        "enemy_casts": [],
        "interrupts": [],
        "dispels": [],
        "totals": [],
        "boss_hp": [],
        "events_parsed": 1,
    }
    payload.update(overrides)
    return PullSummary.model_validate(payload)


# --- pure helpers ------------------------------------------------------------------------------------------------


def test_class_name_for_rejects_an_unrecognized_class_id() -> None:
    with pytest.raises(HTTPException, match="Unrecognized class id"):
        rs._class_name_for(999999)


def test_ranks_from_code_round_trips_through_code_from_ranks() -> None:
    ct = _tiny_rogue_talents()
    ranks = {1: 2}
    code = rs._code_from_ranks(ranks, ct)
    assert rs._ranks_from_code(code, ct) == ranks


def test_ranks_from_code_pads_an_omitted_trailing_tree_segment() -> None:
    ct = _tiny_rogue_talents()
    # Only two of the three tree segments given (Assassination has no nodes, so it's ""); the third (Subtlety,
    # also no nodes) is omitted entirely and implicitly all zeros.
    assert rs._ranks_from_code("-2", ct) == {1: 2}


def test_ranks_from_code_rejects_more_segments_than_trees() -> None:
    ct = _tiny_rogue_talents()
    with pytest.raises(ValueError, match="more tree segments"):
        rs._ranks_from_code("0-0-0-0", ct)


def test_dominant_tree_index_picks_the_heaviest_spent_tree() -> None:
    ct = _tiny_rogue_talents()
    assert rs._dominant_tree_index({1: 3}, ct) == 1  # Combat is index 1


def test_talent_diff_reports_only_changed_nodes() -> None:
    ct = _tiny_rogue_talents()
    node_by_id = {n.id: n for t in ct.trees for n in t.nodes}
    assert rs._talent_diff({1: 2}, {1: 3}, node_by_id) == ["Node 1: 2 -> 3 ranks"]
    assert rs._talent_diff({1: 2}, {1: 2}, node_by_id) == []


# --- rejections that never reach Battle.net or the CLI --------------------------------------------------------


@pytest.mark.parametrize(
    ("overrides", "index", "status", "reason"),
    [
        ({"kind": "boss", "npc_id": 1, "talents": None, "gear": None}, 0, 400, "not a player"),
        ({"talents": None}, 0, 400, "no talent data"),
        ({"gear": None}, 0, 400, "no gear recorded"),
        ({"spec_id": 424242}, 0, 400, "Unrecognized class id"),
        ({}, 5, 404, "No unit 5"),
        ({"talents": [[99999, 99999, 1]]}, 0, 400, "doesn't recognize"),
        ({"talents": [[1, 1, 5]]}, 0, 400, "only has"),
        ({}, 0, 400, "only a complete build"),
    ],
)
async def test_rejects_unusable_captures(
    member_client: AsyncTestClient, discord_state: dict, overrides: dict, index: int, status: int, reason: str
) -> None:
    await login_as(member_client, discord_state, discord_id=7001, roles=[])
    talents_services._tree_cache["rogue"] = _tiny_rogue_talents()
    summary = _summary(units=[_player_unit(**overrides)])
    upload = await member_client.post(PULLS_PATH, content=summary.model_dump_json().encode())
    assert upload.status_code == 201, upload.text
    response = await member_client.post(f"{PULLS_PATH}/{upload.json()['id']}/rotation/{index}")
    assert response.status_code == status, response.text
    assert reason in response.json()["detail"]


def test_rate_limited_per_member() -> None:
    for _ in range(rs._RATE_LIMIT_MAX_REQUESTS):
        rs._enforce_rate_limit(1)
    rs._enforce_rate_limit(2)
    with pytest.raises(HTTPException, match="rotation sims") as error:
        rs._enforce_rate_limit(1)
    assert error.value.status_code == 429


async def test_sim_pull_rotation_requires_sign_in(member_client: AsyncTestClient) -> None:
    response = await member_client.post(f"{PULLS_PATH}/some-id/rotation/0")
    assert response.status_code == 401


# --- one real happy path: a full 51-point build, run through the real wowsimcli -----------------------------

# WowSimsSettings().DIR defaults to /opt/wowsims (the Dockerfile's layout); local dev instead builds the checkout at
# ~/.cache/wowsims-forever (the wow-forever-sim skill's `setup` command), which is what's available here if at all.
_REAL_WOWSIMS_DIR = Path.home() / ".cache" / "wowsims-forever"


def _fill_tree_max(tree: TalentTreeSchema, budget: int) -> dict[int, int]:
    """Greedily spend up to ``budget`` points in ``tree``, respecting row-gating and prerequisites."""
    nodes_sorted = sorted(tree.nodes, key=lambda n: (n.row, n.col))
    max_rank_by_id = {n.id: n.max_rank for n in nodes_sorted}
    ranks: dict[int, int] = {}
    spent = 0
    for node in nodes_sorted:
        if spent >= budget:
            break
        spent_before_row = sum(ranks.get(n.id, 0) for n in nodes_sorted if n.row < node.row)
        if spent_before_row < 5 * (node.row - 1):
            continue
        if node.requires is not None and ranks.get(node.requires, 0) < max_rank_by_id.get(node.requires, 0):
            continue
        take = min(node.max_rank, budget - spent)
        ranks[node.id] = take
        spent += take
    return ranks


@pytest.mark.skipif(not (_REAL_WOWSIMS_DIR / "bin/wowsimcli").is_file(), reason="no local wowsimcli")
async def test_simulate_logged_balance_build_against_bundled_preset(
    database_url: str, member_web_settings: WebSettings, discord_state: dict, battlenet: dict
) -> None:
    battlenet["documents"]["/data/wow/talent-tree/index"] = recorded_document("static/talent-tree/index")
    for spec_id in (574, 134, 573):
        path = f"talent-tree/1089/playable-specialization/{spec_id}"
        battlenet["documents"][f"/data/wow/{path}"] = recorded_document(f"static/{path}")
    app = create_app(
        DatabaseSettings(URL=database_url),
        APISettings(KEY=TEST_API_KEY),
        member_web_settings,
        WowSimsSettings(DIR=str(_REAL_WOWSIMS_DIR), RUNNER=False),
        discord_transport=_discord_transport(discord_state),
        game_data_transport=transport(battlenet),
    )
    async with AsyncTestClient(app=app) as client:
        await login_as(client, discord_state, discord_id=7001, roles=[])
        trees = ClassTalents.model_validate((await client.get("/api/talents/druid")).json()).trees
        ranks = _fill_tree_max(trees[0], 39)
        ranks.update(_fill_tree_max(trees[2], 51 - sum(ranks.values())))
        player = _player_unit(spec_id=1484, gear=[[16, 873, 0]], talents=[[i, 0, n] for i, n in ranks.items()])
        upload = await client.post(PULLS_PATH, content=_summary(units=[player]).model_dump_json().encode())
        assert upload.status_code == 201, upload.text
        result = await client.post(f"{PULLS_PATH}/{upload.json()['id']}/rotation/0")
        assert result.status_code == 201, result.text
        comparison = result.json()
        assert comparison["baseline"] > 0
        assert comparison["duration"] == 90
        assert any(a["dps"] > 0 and a["changes"] and "Balance" in a["label"] for a in comparison["alternatives"])
