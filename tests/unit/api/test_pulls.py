"""HTTP-level tests for after-pull review: upload (gzip/plain), validation, dedupe, attempt/night/prev/next, the
public and member reads, the bot's pending/review/Discord/channel routes, and softres linking.

See ``local://pull-review-contract.md`` for the full HTTP contract.
"""

from __future__ import annotations

import gzip
import json
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import pytest
from sqlalchemy import select, update

from sidequest_common.models import Member, PullUploadAttempt
from sidequest_common.models import Pull as PullRow
from sidequest_common.models import SoftresEntry as SoftresEntryRow
from sidequest_common.models import SoftresSheet as SoftresSheetRow
from tests.conftest import GUILD_ID, TEST_API_KEY
from tests.unit.api.conftest import login_as

if TYPE_CHECKING:
    from litestar.testing import AsyncTestClient
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

PULLS_PATH = "/api/pulls"
BOT_PULLS_PATH = f"/api/guilds/{GUILD_ID}/pulls"
BASE_START = datetime(2026, 12, 11, 2, 15, 3, tzinfo=UTC)


async def _create_member_sync_token(
    client: AsyncTestClient, discord_state: dict, *, discord_id: int, name: str = "Companion"
) -> str:
    """Any guild member's device-sign-in flow, same as SideQuest Companion."""
    created = await client.post("/api/epgp/device-authorizations", json={"device_name": name})
    assert created.status_code == 201, created.text
    await login_as(client, discord_state, discord_id=discord_id, roles=[])
    approve = await client.post(f"/api/epgp/device-authorizations/{created.json()['user_code']}/approve")
    assert approve.status_code == 204, approve.text
    poll = await client.post(
        "/api/epgp/device-authorizations/token", json={"device_code": created.json()["device_code"]}
    )
    assert poll.status_code == 200, poll.text
    return poll.json()["token"]


def _tracks(sample_count: int, *, step_ms: int = 500) -> dict:
    return {
        "step_ms": step_ms,
        "units": {"0": [[i * step_ms, 100.0, -200.0, max(0.0, 100.0 - i)] for i in range(sample_count)]},
    }


def _damage_hits(total: int, *, hit_count: int | None = None) -> dict:
    """A ``damage_hits`` block with ``hit_count`` recorded hits (defaults to ``total``) and the given ``total``."""
    hit_count = total if hit_count is None else hit_count
    return {
        "total": total,
        "hits": [
            {"t": i * 100, "unit": 0, "source": 1, "spell_id": 12345, "spell": "Rot Cloud", "amount": 100 + i}
            for i in range(hit_count)
        ],
    }


def _debuff_windows(count: int) -> list[dict]:
    """``count`` timed ``debuff_windows`` entries, each on unit 0, in application order."""
    return [
        {"unit": 0, "spell_id": 54321, "spell": "Festering Wound", "t": i * 1000, "end": i * 1000 + 500}
        for i in range(count)
    ]


def _pull_payload(
    *,
    encounter_id: int = 3021,
    zone: str = "Hyjal Summit",
    started_at: datetime = BASE_START,
    sample_count: int = 2,
    events_parsed: int = 48211,
    logger_name: str = "Coffee",
    **overrides: object,
) -> dict:
    ended_at = started_at + timedelta(milliseconds=191000)
    payload: dict = {
        "v": 1,
        "source": {
            "companion_version": "0.9.0",
            "log_file": "WoWCombatLog-121126_201500.txt",
            "build": "1.60.1",
            "logger": {"guid": "Player-1-000001", "name": logger_name},
        },
        "encounter": {
            "id": encounter_id,
            "name": "Ancient of Decay",
            "difficulty": 14,
            "group_size": 20,
            "instance_id": 2847,
            "zone": zone,
            "success": False,
            "fight_ms": 191000,
        },
        "started_at": started_at.isoformat().replace("+00:00", "Z"),
        "ended_at": ended_at.isoformat().replace("+00:00", "Z"),
        "boss_hp_pct_end": 42.1,
        "units": [
            {
                "guid": "Player-1-000001",
                "name": logger_name,
                "kind": "player",
                "spec_id": 1488,
                "ilvl": 20.5,
                "max_hp": 1033,
            },
            {"guid": "Creature-1", "name": "Ancient of Decay", "kind": "boss", "npc_id": 4127, "max_hp": 900000},
        ],
        "tracks": _tracks(sample_count),
        "deaths": [
            {
                "unit": 0,
                "t": 84500,
                "x": 1270.1,
                "y": -3819.9,
                "killing_blow": {"source": 1, "spell_id": 12345, "spell": "Rot Cloud", "amount": 900, "overkill": 210},
                "recap": [],
            }
        ],
        "damage_taken": [],
        "debuffs": [],
        "enemy_casts": [],
        "interrupts": [],
        "dispels": [],
        "totals": [],
        "boss_hp": [[0, 100.0], [1000, 99.4]],
        "events_parsed": events_parsed,
    }
    payload.update(overrides)
    return payload


async def _upload(client: AsyncTestClient, payload: dict, *, gzip_body: bool = False, headers: dict | None = None):
    raw = json.dumps(payload).encode()
    request_headers = dict(headers or {})
    if gzip_body:
        raw = gzip.compress(raw)
        request_headers["Content-Encoding"] = "gzip"
    return await client.post(PULLS_PATH, content=raw, headers=request_headers)


# --- upload: happy path, gzip and plain -----------------------------------------------------------------------


async def test_upload_pull_plain_json_201(member_client: AsyncTestClient, discord_state: dict) -> None:
    await login_as(member_client, discord_state, discord_id=7001, roles=[])
    response = await _upload(member_client, _pull_payload())
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["duplicate"] is False
    assert len(body["id"]) >= 12
    assert body["url"] == f"http://localhost:8000/pulls/pull/?id={body['id']}"


async def test_upload_pull_gzip_201(member_client: AsyncTestClient, discord_state: dict) -> None:
    await login_as(member_client, discord_state, discord_id=7002, roles=[])
    response = await _upload(member_client, _pull_payload(encounter_id=3100), gzip_body=True)
    assert response.status_code == 201, response.text
    assert response.json()["duplicate"] is False


async def test_upload_pull_via_sync_token(member_client: AsyncTestClient, discord_state: dict) -> None:
    token = await _create_member_sync_token(member_client, discord_state, discord_id=7003)
    response = await _upload(
        member_client, _pull_payload(encounter_id=3101), headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 201, response.text


async def test_upload_pull_requires_auth(member_client: AsyncTestClient) -> None:
    response = await _upload(member_client, _pull_payload(encounter_id=3102))
    assert response.status_code == 401


# --- upload: validation rejections -----------------------------------------------------------------------------


async def test_upload_pull_rejects_bad_shape(member_client: AsyncTestClient, discord_state: dict) -> None:
    await login_as(member_client, discord_state, discord_id=7010, roles=[])
    payload = _pull_payload(encounter_id=3200)
    del payload["encounter"]["fight_ms"]
    response = await _upload(member_client, payload)
    assert response.status_code == 400, response.text


async def test_upload_pull_rejects_oversized_decoded(member_client: AsyncTestClient, discord_state: dict) -> None:
    await login_as(member_client, discord_state, discord_id=7011, roles=[])
    payload = _pull_payload(encounter_id=3201)
    payload["_pad"] = "x" * (16 * 1024 * 1024 + 4096)
    response = await _upload(member_client, payload)
    assert response.status_code == 400, response.text
    assert "exceeds" in response.json()["detail"]


async def test_upload_pull_rejects_bad_gzip(member_client: AsyncTestClient, discord_state: dict) -> None:
    await login_as(member_client, discord_state, discord_id=7012, roles=[])
    response = await member_client.post(PULLS_PATH, content=b"not gzip at all", headers={"Content-Encoding": "gzip"})
    assert response.status_code == 400, response.text


async def test_upload_pull_rate_limited(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    await login_as(member_client, discord_state, discord_id=7013, roles=[])
    async with db_sessionmaker() as session:
        member = (await session.execute(select(Member).where(Member.discord_id == 7013))).scalar_one()
        actor_key = f"member:{member.id}"
        for _ in range(240):
            session.add(PullUploadAttempt(actor_key=actor_key))
        await session.commit()
    response = await _upload(member_client, _pull_payload(encounter_id=3202))
    assert response.status_code == 429, response.text


async def test_reupload_adds_rotation_evidence_without_losing_it_to_an_older_client(
    member_client: AsyncTestClient, discord_state: dict
) -> None:
    await login_as(member_client, discord_state, discord_id=7020, roles=[])
    original = _pull_payload()
    pull_id = (await _upload(member_client, original)).json()["id"]
    url = f"{PULLS_PATH}/{pull_id}"
    assert (await member_client.get(url)).json()["summary"]["player_casts"] is None
    casts = [{"t": 600, "unit": 0, "spell_id": 1752, "spell": "Sinister Strike"}]
    updated = _pull_payload(player_casts=casts)
    updated["units"][0].update(talents=[[104938, 129598, 5]], gear=[[16, 6505, 0]])
    assert (await _upload(member_client, updated, gzip_body=True)).json()["id"] == pull_id
    await _upload(member_client, original)
    summary = (await member_client.get(url)).json()["summary"]
    assert summary["player_casts"] == casts
    assert summary["units"][0]["gear"] == [[16, 6505, 0]]
    assert summary["units"][0]["talents"] == [[104938, 129598, 5]]


@pytest.mark.parametrize("unit", [1, 2, -1])
async def test_player_cast_cannot_impersonate_another_actor_kind_or_missing_unit(
    member_client: AsyncTestClient, discord_state: dict, unit: int
) -> None:
    await login_as(member_client, discord_state, discord_id=7020, roles=[])
    payload = _pull_payload(player_casts=[{"t": 300, "unit": unit, "spell_id": 1752, "spell": "Sinister Strike"}])
    assert (await _upload(member_client, payload)).status_code == 400


@pytest.mark.parametrize(
    "snapshot",
    [
        {"gear": [[16, 12, 0], [16, 14, 0]]},
        {"talents": [[123, 5, 0]]},
        {"gear": [[20, 12, 0]]},
        {"buffs": [0]},
        {"buffs": [17626] * 129},
        {"kind": "npc", "buffs": [17626]},
    ],
)
async def test_reject_ambiguous_or_invalid_build(
    member_client: AsyncTestClient, discord_state: dict, snapshot: dict
) -> None:
    await login_as(member_client, discord_state, discord_id=7020, roles=[])
    payload = _pull_payload()
    payload["units"][0].update(snapshot)
    assert (await _upload(member_client, payload)).status_code == 400


# --- dedupe -----------------------------------------------------------------------------------------------------


async def test_dedupe_replaces_payload_when_more_track_samples(
    member_client: AsyncTestClient, discord_state: dict
) -> None:
    await login_as(member_client, discord_state, discord_id=7020, roles=[])
    first = await _upload(member_client, _pull_payload(encounter_id=3300, sample_count=2, events_parsed=100))
    assert first.status_code == 201, first.text
    pull_id = first.json()["id"]

    second = await _upload(
        member_client,
        _pull_payload(
            encounter_id=3300, started_at=BASE_START + timedelta(seconds=5), sample_count=10, events_parsed=999
        ),
    )
    assert second.status_code == 200, second.text
    assert second.json()["duplicate"] is True
    assert second.json()["id"] == pull_id

    detail = await member_client.get(f"{PULLS_PATH}/{pull_id}")
    assert detail.json()["summary"]["events_parsed"] == 999


async def test_dedupe_keeps_payload_when_fewer_track_samples(
    member_client: AsyncTestClient, discord_state: dict
) -> None:
    await login_as(member_client, discord_state, discord_id=7021, roles=[])
    first = await _upload(member_client, _pull_payload(encounter_id=3301, sample_count=10, events_parsed=100))
    assert first.status_code == 201, first.text
    pull_id = first.json()["id"]

    second = await _upload(
        member_client,
        _pull_payload(
            encounter_id=3301, started_at=BASE_START + timedelta(seconds=5), sample_count=2, events_parsed=999
        ),
    )
    assert second.status_code == 200, second.text
    assert second.json()["id"] == pull_id

    detail = await member_client.get(f"{PULLS_PATH}/{pull_id}")
    assert detail.json()["summary"]["events_parsed"] == 100


async def test_outside_dedupe_window_creates_a_new_pull(member_client: AsyncTestClient, discord_state: dict) -> None:
    await login_as(member_client, discord_state, discord_id=7022, roles=[])
    first = await _upload(member_client, _pull_payload(encounter_id=3302))
    assert first.status_code == 201, first.text
    second = await _upload(
        member_client, _pull_payload(encounter_id=3302, started_at=BASE_START + timedelta(seconds=30))
    )
    assert second.status_code == 201, second.text
    assert second.json()["id"] != first.json()["id"]


async def test_dedupe_prefers_more_damage_hits_when_track_samples_tie(
    member_client: AsyncTestClient, discord_state: dict
) -> None:
    """Equal track-sample counts: the upload with more actually-retained ``damage_hits.hits`` wins the tie."""
    await login_as(member_client, discord_state, discord_id=7023, roles=[])
    first = await _upload(
        member_client,
        _pull_payload(encounter_id=3303, sample_count=5, events_parsed=100, damage_hits=_damage_hits(3)),
    )
    assert first.status_code == 201, first.text
    pull_id = first.json()["id"]

    second = await _upload(
        member_client,
        _pull_payload(
            encounter_id=3303,
            started_at=BASE_START + timedelta(seconds=5),
            sample_count=5,
            events_parsed=999,
            damage_hits=_damage_hits(7),
        ),
    )
    assert second.status_code == 200, second.text
    assert second.json()["id"] == pull_id

    detail = await member_client.get(f"{PULLS_PATH}/{pull_id}")
    body = detail.json()["summary"]
    assert body["events_parsed"] == 999
    assert body["damage_hits"]["total"] == 7


async def test_dedupe_keeps_payload_when_fewer_damage_hits_at_same_track_samples(
    member_client: AsyncTestClient, discord_state: dict
) -> None:
    await login_as(member_client, discord_state, discord_id=7024, roles=[])
    first = await _upload(
        member_client,
        _pull_payload(encounter_id=3304, sample_count=5, events_parsed=100, damage_hits=_damage_hits(7)),
    )
    assert first.status_code == 201, first.text
    pull_id = first.json()["id"]

    second = await _upload(
        member_client,
        _pull_payload(
            encounter_id=3304,
            started_at=BASE_START + timedelta(seconds=5),
            sample_count=5,
            events_parsed=999,
            damage_hits=_damage_hits(3),
        ),
    )
    assert second.status_code == 200, second.text
    assert second.json()["id"] == pull_id

    detail = await member_client.get(f"{PULLS_PATH}/{pull_id}")
    body = detail.json()["summary"]
    assert body["events_parsed"] == 100
    assert body["damage_hits"]["total"] == 7


async def test_dedupe_more_track_samples_wins_even_with_fewer_damage_hits(
    member_client: AsyncTestClient, discord_state: dict
) -> None:
    """Track-sample richness still takes priority over ``damage_hits``, not the other way around."""
    await login_as(member_client, discord_state, discord_id=7025, roles=[])
    first = await _upload(
        member_client,
        _pull_payload(encounter_id=3305, sample_count=2, events_parsed=100, damage_hits=_damage_hits(50)),
    )
    assert first.status_code == 201, first.text
    pull_id = first.json()["id"]

    second = await _upload(
        member_client,
        _pull_payload(
            encounter_id=3305,
            started_at=BASE_START + timedelta(seconds=5),
            sample_count=10,
            events_parsed=999,
            damage_hits=_damage_hits(1),
        ),
    )
    assert second.status_code == 200, second.text
    assert second.json()["id"] == pull_id

    detail = await member_client.get(f"{PULLS_PATH}/{pull_id}")
    body = detail.json()["summary"]
    assert body["events_parsed"] == 999
    assert body["damage_hits"]["total"] == 1


# --- damage_hits: optional field, bounds and persistence --------------------------------------------------------


async def test_upload_without_damage_hits_is_backward_compatible(
    member_client: AsyncTestClient, discord_state: dict
) -> None:
    await login_as(member_client, discord_state, discord_id=7026, roles=[])
    response = await _upload(member_client, _pull_payload(encounter_id=3310))
    assert response.status_code == 201, response.text
    detail = await member_client.get(f"{PULLS_PATH}/{response.json()['id']}")
    assert detail.json()["summary"]["damage_hits"] is None


async def test_upload_with_damage_hits_persists_and_is_publicly_readable(
    client: AsyncTestClient, member_client: AsyncTestClient, discord_state: dict
) -> None:
    await login_as(member_client, discord_state, discord_id=7027, roles=[])
    payload = _pull_payload(
        encounter_id=3311,
        damage_hits={
            "total": 2,
            "hits": [
                {"t": 1000, "unit": 0, "source": 1, "spell_id": 111, "spell": "Claw", "amount": 500},
                {"t": 2000, "unit": 0, "source": None, "spell_id": 222, "spell": "Bite", "amount": 300},
            ],
        },
    )
    response = await _upload(member_client, payload)
    assert response.status_code == 201, response.text
    detail = await client.get(f"{PULLS_PATH}/{response.json()['id']}")
    assert detail.status_code == 200, detail.text
    hits = detail.json()["summary"]["damage_hits"]
    assert hits["total"] == 2
    assert [h["amount"] for h in hits["hits"]] == [500, 300]
    assert hits["hits"][1]["source"] is None


@pytest.mark.parametrize(
    "damage_hits",
    [
        pytest.param(_damage_hits(4097), id="hits_over_cap"),
        pytest.param(
            {"total": 1, "hits": [{"t": 0, "unit": 0, "source": 1, "spell_id": 111, "spell": "Claw", "amount": 0}]},
            id="non_positive_amount",
        ),
        pytest.param(
            {"total": 0, "hits": [{"t": 0, "unit": 0, "source": 1, "spell_id": 111, "spell": "Claw", "amount": 5}]},
            id="total_below_hit_count",
        ),
        pytest.param(
            {"total": 1, "hits": [{"t": 0, "unit": 99, "source": 1, "spell_id": 111, "spell": "Claw", "amount": 5}]},
            id="unit_index_out_of_range",
        ),
        pytest.param(
            {"total": 1, "hits": [{"t": 0, "unit": 0, "source": 99, "spell_id": 111, "spell": "Claw", "amount": 5}]},
            id="source_index_out_of_range",
        ),
        pytest.param(
            {"total": 1, "hits": [{"t": 0, "unit": -1, "source": 1, "spell_id": 111, "spell": "Claw", "amount": 5}]},
            id="negative_unit",
        ),
        pytest.param(
            {"total": 1, "hits": [{"t": 0, "unit": 0, "source": -1, "spell_id": 111, "spell": "Claw", "amount": 5}]},
            id="negative_source",
        ),
    ],
)
async def test_upload_rejects_invalid_damage_hits(
    member_client: AsyncTestClient, discord_state: dict, damage_hits: dict
) -> None:
    await login_as(member_client, discord_state, discord_id=7028, roles=[])
    payload = _pull_payload(encounter_id=3312, damage_hits=damage_hits)
    response = await _upload(member_client, payload)
    assert response.status_code == 400, response.text


# --- debuff_windows: optional field, bounds, index validation and dedupe tiebreak --------------------------------


async def test_upload_without_debuff_windows_is_backward_compatible(
    member_client: AsyncTestClient, discord_state: dict
) -> None:
    await login_as(member_client, discord_state, discord_id=7029, roles=[])
    response = await _upload(member_client, _pull_payload(encounter_id=3313))
    assert response.status_code == 201, response.text
    detail = await member_client.get(f"{PULLS_PATH}/{response.json()['id']}")
    assert detail.json()["summary"]["debuff_windows"] is None


async def test_upload_with_debuff_windows_persists_and_is_publicly_readable(
    client: AsyncTestClient, member_client: AsyncTestClient, discord_state: dict
) -> None:
    await login_as(member_client, discord_state, discord_id=7031, roles=[])
    payload = _pull_payload(
        encounter_id=3314,
        debuff_windows=[
            {"unit": 0, "spell_id": 111, "spell": "Claw", "t": 1000, "end": 4000},
            {"unit": 1, "spell_id": 222, "spell": "Bite", "t": 2000, "end": None},
        ],
    )
    response = await _upload(member_client, payload)
    assert response.status_code == 201, response.text
    detail = await client.get(f"{PULLS_PATH}/{response.json()['id']}")
    assert detail.status_code == 200, detail.text
    windows = detail.json()["summary"]["debuff_windows"]
    assert [w["spell"] for w in windows] == ["Claw", "Bite"]
    assert windows[0]["end"] == 4000
    assert windows[1]["end"] is None


@pytest.mark.parametrize(
    "debuff_windows",
    [
        pytest.param(_debuff_windows(4097), id="windows_over_cap"),
        pytest.param(
            [{"unit": 99, "spell_id": 111, "spell": "Claw", "t": 0, "end": 100}], id="unit_index_out_of_range"
        ),
        pytest.param([{"unit": -1, "spell_id": 111, "spell": "Claw", "t": 0, "end": 100}], id="negative_unit"),
        pytest.param([{"unit": 0, "spell_id": 111, "spell": "Claw", "t": -1, "end": 100}], id="negative_t"),
        pytest.param([{"unit": 0, "spell_id": 111, "spell": "Claw", "t": 100, "end": 50}], id="end_before_t"),
        pytest.param([{"unit": 0, "spell_id": 111, "spell": "Claw", "t": 0, "end": -1}], id="negative_end"),
    ],
)
async def test_upload_rejects_invalid_debuff_windows(
    member_client: AsyncTestClient, discord_state: dict, debuff_windows: list[dict]
) -> None:
    await login_as(member_client, discord_state, discord_id=7032, roles=[])
    payload = _pull_payload(encounter_id=3315, debuff_windows=debuff_windows)
    response = await _upload(member_client, payload)
    assert response.status_code == 400, response.text


async def test_dedupe_prefers_more_debuff_windows_when_samples_and_hits_tie(
    member_client: AsyncTestClient, discord_state: dict
) -> None:
    """Equal track samples and equal retained ``damage_hits``: more retained ``debuff_windows`` wins the tie."""
    await login_as(member_client, discord_state, discord_id=7033, roles=[])
    first = await _upload(
        member_client,
        _pull_payload(
            encounter_id=3316,
            sample_count=5,
            events_parsed=100,
            damage_hits=_damage_hits(3),
            debuff_windows=_debuff_windows(2),
        ),
    )
    assert first.status_code == 201, first.text
    pull_id = first.json()["id"]

    second = await _upload(
        member_client,
        _pull_payload(
            encounter_id=3316,
            started_at=BASE_START + timedelta(seconds=5),
            sample_count=5,
            events_parsed=999,
            damage_hits=_damage_hits(3),
            debuff_windows=_debuff_windows(6),
        ),
    )
    assert second.status_code == 200, second.text
    assert second.json()["id"] == pull_id

    detail = await member_client.get(f"{PULLS_PATH}/{pull_id}")
    body = detail.json()["summary"]
    assert body["events_parsed"] == 999
    assert len(body["debuff_windows"]) == 6


async def test_dedupe_keeps_payload_when_fewer_debuff_windows_at_same_samples_and_hits(
    member_client: AsyncTestClient, discord_state: dict
) -> None:
    await login_as(member_client, discord_state, discord_id=7034, roles=[])
    first = await _upload(
        member_client,
        _pull_payload(
            encounter_id=3317,
            sample_count=5,
            events_parsed=100,
            damage_hits=_damage_hits(3),
            debuff_windows=_debuff_windows(6),
        ),
    )
    assert first.status_code == 201, first.text
    pull_id = first.json()["id"]

    second = await _upload(
        member_client,
        _pull_payload(
            encounter_id=3317,
            started_at=BASE_START + timedelta(seconds=5),
            sample_count=5,
            events_parsed=999,
            damage_hits=_damage_hits(3),
            debuff_windows=_debuff_windows(2),
        ),
    )
    assert second.status_code == 200, second.text
    assert second.json()["id"] == pull_id

    detail = await member_client.get(f"{PULLS_PATH}/{pull_id}")
    body = detail.json()["summary"]
    assert body["events_parsed"] == 100
    assert len(body["debuff_windows"]) == 6


async def test_dedupe_more_damage_hits_wins_even_with_fewer_debuff_windows(
    member_client: AsyncTestClient, discord_state: dict
) -> None:
    """``damage_hits`` richness still takes priority over ``debuff_windows``, not the other way around."""
    await login_as(member_client, discord_state, discord_id=7035, roles=[])
    first = await _upload(
        member_client,
        _pull_payload(
            encounter_id=3318,
            sample_count=5,
            events_parsed=100,
            damage_hits=_damage_hits(1),
            debuff_windows=_debuff_windows(10),
        ),
    )
    assert first.status_code == 201, first.text
    pull_id = first.json()["id"]

    second = await _upload(
        member_client,
        _pull_payload(
            encounter_id=3318,
            started_at=BASE_START + timedelta(seconds=5),
            sample_count=5,
            events_parsed=999,
            damage_hits=_damage_hits(5),
            debuff_windows=_debuff_windows(1),
        ),
    )
    assert second.status_code == 200, second.text
    assert second.json()["id"] == pull_id

    detail = await member_client.get(f"{PULLS_PATH}/{pull_id}")
    body = detail.json()["summary"]
    assert body["events_parsed"] == 999
    assert len(body["debuff_windows"]) == 1


# --- attempt / night / prev / next --------------------------------------------------------------------------


async def test_attempt_night_prev_next(member_client: AsyncTestClient, discord_state: dict) -> None:
    await login_as(member_client, discord_state, discord_id=7030, roles=[])
    zone = "Barrow Deeps"
    pull1 = await _upload(member_client, _pull_payload(encounter_id=4001, zone=zone, started_at=BASE_START))
    pull2 = await _upload(
        member_client,
        _pull_payload(encounter_id=4001, zone=zone, started_at=BASE_START + timedelta(minutes=1)),
    )
    pull3 = await _upload(
        member_client,
        _pull_payload(encounter_id=4002, zone=zone, started_at=BASE_START + timedelta(hours=4)),
    )
    for response in (pull1, pull2, pull3):
        assert response.status_code == 201, response.text
    id1, id2, id3 = pull1.json()["id"], pull2.json()["id"], pull3.json()["id"]

    detail1 = (await member_client.get(f"{PULLS_PATH}/{id1}")).json()
    detail2 = (await member_client.get(f"{PULLS_PATH}/{id2}")).json()
    detail3 = (await member_client.get(f"{PULLS_PATH}/{id3}")).json()

    assert detail1["attempt"] == 1
    assert detail1["night_id"] == id1
    assert detail1["prev_id"] is None
    assert detail1["next_id"] == id2

    assert detail2["attempt"] == 2
    assert detail2["night_id"] == id1
    assert detail2["prev_id"] == id1
    assert detail2["next_id"] is None

    assert detail3["attempt"] == 1
    assert detail3["night_id"] == id3
    assert detail3["prev_id"] is None
    assert detail3["next_id"] is None


# --- public GET ---------------------------------------------------------------------------------------------


async def test_get_pull_is_public_and_includes_uploader(
    client: AsyncTestClient, member_client: AsyncTestClient, discord_state: dict
) -> None:
    await login_as(member_client, discord_state, discord_id=7040, username="Nox", roles=[])
    uploaded = await _upload(member_client, _pull_payload(encounter_id=5001))
    assert uploaded.status_code == 201, uploaded.text
    public_id = uploaded.json()["id"]

    response = await client.get(f"{PULLS_PATH}/{public_id}")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["uploaded_by"] == "Nox"
    assert body["review"] is None
    assert body["review_status"] == "pending"
    assert body["zone"] == "Hyjal Summit"


async def test_get_pull_unknown_id_is_404(client: AsyncTestClient) -> None:
    response = await client.get(f"{PULLS_PATH}/does-not-exist")
    assert response.status_code == 404


# --- member list, guild scoping -------------------------------------------------------------------------------


async def test_list_pulls_requires_sign_in(member_client: AsyncTestClient) -> None:
    response = await member_client.get(PULLS_PATH)
    assert response.status_code == 401


async def test_list_pulls_requires_guild_membership(member_client: AsyncTestClient, discord_state: dict) -> None:
    await login_as(member_client, discord_state, discord_id=7050, is_guild_member=False)
    response = await member_client.get(PULLS_PATH)
    assert response.status_code == 403


async def test_list_pulls_scoped_to_guild(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    await login_as(member_client, discord_state, discord_id=7051, roles=[])
    uploaded = await _upload(member_client, _pull_payload(encounter_id=6001))
    assert uploaded.status_code == 201, uploaded.text

    from sidequest_common.models import Pull

    async with db_sessionmaker() as session:
        session.add(
            Pull(
                public_id="otherguildpull",
                guild_id=999_999,
                uploaded_by=None,
                encounter_id=7777,
                encounter_name="Someone Else",
                zone="Other Zone",
                difficulty_id=1,
                group_size=10,
                success=True,
                boss_hp_pct_end=0.0,
                fight_ms=1000,
                started_at=BASE_START,
                ended_at=BASE_START + timedelta(seconds=1),
                death_count=0,
                track_sample_count=1,
                payload_gz=gzip.compress(json.dumps(_pull_payload(encounter_id=7777)).encode()),
            )
        )
        await session.commit()

    response = await member_client.get(PULLS_PATH)
    assert response.status_code == 200, response.text
    ids = [row["id"] for row in response.json()]
    assert uploaded.json()["id"] in ids
    assert "otherguildpull" not in ids


# --- bot routes: pending, review, discord, channel ------------------------------------------------------------


async def test_bot_pending_lists_unreviewed_pulls_with_night_context(
    member_client: AsyncTestClient, discord_state: dict
) -> None:
    await login_as(member_client, discord_state, discord_id=7060, roles=[])
    zone = "Onyxia's Lair"
    first = await _upload(member_client, _pull_payload(encounter_id=8001, zone=zone, started_at=BASE_START))
    second = await _upload(
        member_client,
        _pull_payload(encounter_id=8001, zone=zone, started_at=BASE_START + timedelta(minutes=2)),
    )
    assert first.status_code == 201
    assert second.status_code == 201

    pending = await member_client.get(f"{BOT_PULLS_PATH}/pending", headers={"X-API-Key": TEST_API_KEY})
    assert pending.status_code == 200, pending.text
    rows = {row["id"]: row for row in pending.json()}
    assert first.json()["id"] in rows
    assert second.json()["id"] in rows
    second_row = rows[second.json()["id"]]
    assert second_row["attempt"] == 2
    assert len(second_row["night"]) == 1
    assert second_row["night"][0]["id"] == first.json()["id"]
    assert second_row["review_status"] == "pending"
    assert second_row["discord_message_id"] is None


async def test_only_raids_show_in_the_guild_feed_and_receive_discord_destinations(
    member_client: AsyncTestClient, discord_state: dict
) -> None:
    await login_as(member_client, discord_state, discord_id=7063, roles=[])
    bot = {"X-API-Key": TEST_API_KEY}
    await member_client.put(f"{BOT_PULLS_PATH}/channel", json={"channel_id": "123456"}, headers=bot)

    raids = ["The Barrow Deeps", "Hyjal Summit", "Onyxia's Lair"]
    dungeons = ["Scholomance", "Upper Blackrock Spire", "Unknown"]
    ids = {}
    for i, (zone, size) in enumerate(zip(raids + dungeons, (10, 20, 40, 5, 10, 40), strict=True)):
        payload = _pull_payload(zone=zone, encounter_id=8400 + i, started_at=BASE_START + timedelta(minutes=i))
        payload["encounter"].update(group_size=size, success=zone != "Upper Blackrock Spire")
        if zone == "Scholomance":
            payload["encounter"].update(name="Darkmaster Gandling", instance_id=289, difficulty=1)
        response = await _upload(member_client, payload)
        assert response.status_code == 201, response.text
        ids[zone] = response.json()["id"]

    # The three newest pulls aren't raids and must not consume the first page.
    feed = await member_client.get(f"{PULLS_PATH}?limit=3")
    assert [row["zone"] for row in feed.json()] == raids[::-1]
    pending = await member_client.get(f"{BOT_PULLS_PATH}/pending", headers=bot)
    channels = {row["id"]: row["channel_id"] for row in pending.json()}
    for zone in raids:
        assert channels[ids[zone]] == "123456"
    for zone in dungeons:
        assert channels[ids[zone]] is None
        await member_client.put(f"{BOT_PULLS_PATH}/{ids[zone]}/review", json={"status": "skipped"}, headers=bot)

    # The bot must not backfill recent dungeon kills as soon as coaching finishes.
    pending = await member_client.get(f"{BOT_PULLS_PATH}/pending", headers=bot)
    assert {row["id"] for row in pending.json()} == {ids[zone] for zone in raids}
    detail = await member_client.get(f"{PULLS_PATH}/{ids['Scholomance']}")
    assert detail.json()["encounter_name"] == "Darkmaster Gandling"


async def test_a_raid_logged_under_another_zone_name_is_still_a_raid(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    """Forever logs Barrow Deeps as "Winterspring" or "Blackmaw Hold"; its map id (3052) decides, and a re-upload
    of a pull stored before that fix repairs it."""
    await login_as(member_client, discord_state, discord_id=7064, roles=[])
    bot = {"X-API-Key": TEST_API_KEY}
    await member_client.put(f"{BOT_PULLS_PATH}/channel", json={"channel_id": "123456"}, headers=bot)

    payload = _pull_payload(zone="Winterspring", encounter_id=3491, started_at=BASE_START)
    payload["encounter"].update(name="Chillhowl", instance_id=3052, difficulty=243, group_size=10)
    response = await _upload(member_client, payload)
    assert response.status_code == 201, response.text
    pull_id = response.json()["id"]

    feed = await member_client.get(PULLS_PATH)
    assert [(row["id"], row["zone"]) for row in feed.json()] == [(pull_id, "Barrow Deeps")]
    pending = await member_client.get(f"{BOT_PULLS_PATH}/pending", headers=bot)
    assert {row["id"]: row["channel_id"] for row in pending.json()} == {pull_id: "123456"}

    async with db_sessionmaker() as session:
        await session.execute(update(PullRow).where(PullRow.public_id == pull_id).values(zone="Winterspring"))
        await session.commit()
    response = await _upload(member_client, payload)
    assert response.status_code == 200, response.text
    assert response.json()["duplicate"] is True
    feed = await member_client.get(PULLS_PATH)
    assert [row["zone"] for row in feed.json()] == ["Barrow Deeps"]


async def test_bot_pending_drops_reviewed_pulls_with_nowhere_to_post(
    member_client: AsyncTestClient, discord_state: dict
) -> None:
    """Reviewed pulls with no Discord channel never get a post, so they must leave the queue, not crowd it."""
    await login_as(member_client, discord_state, discord_id=7062, roles=[])
    bot = {"X-API-Key": TEST_API_KEY}
    reviewed_ids = []
    for i in range(12):
        uploaded = await _upload(
            member_client, _pull_payload(encounter_id=8200 + i, started_at=BASE_START + timedelta(minutes=i))
        )
        reviewed_ids.append(uploaded.json()["id"])
        done = await member_client.put(
            f"{BOT_PULLS_PATH}/{reviewed_ids[-1]}/review", json={"status": "skipped"}, headers=bot
        )
        assert done.status_code == 204, done.text
    fresh = await _upload(
        member_client, _pull_payload(encounter_id=8300, started_at=BASE_START + timedelta(minutes=30))
    )

    pending = await member_client.get(f"{BOT_PULLS_PATH}/pending", headers=bot)
    assert [row["id"] for row in pending.json()] == [fresh.json()["id"]]

    channel = await member_client.put(f"{BOT_PULLS_PATH}/channel", json={"channel_id": "123456"}, headers=bot)
    assert channel.status_code in (200, 204), channel.text
    pending = await member_client.get(f"{BOT_PULLS_PATH}/pending", headers=bot)
    assert len(pending.json()) == 10  # recent and now postable: back in the queue, oldest first, capped
    assert pending.json()[0]["id"] == reviewed_ids[0]


async def test_bot_pending_requires_api_key(member_client: AsyncTestClient) -> None:
    response = await member_client.get(f"{BOT_PULLS_PATH}/pending")
    assert response.status_code == 401


async def test_bot_pending_404_for_other_guild(member_client: AsyncTestClient) -> None:
    response = await member_client.get(f"/api/guilds/{GUILD_ID + 1}/pulls/pending", headers={"X-API-Key": TEST_API_KEY})
    assert response.status_code == 404


async def test_bot_sets_review_and_discord(member_client: AsyncTestClient, discord_state: dict) -> None:
    await login_as(member_client, discord_state, discord_id=7061, roles=[])
    uploaded = await _upload(member_client, _pull_payload(encounter_id=8100))
    pull_id = uploaded.json()["id"]

    bot = {"X-API-Key": TEST_API_KEY}
    discord_response = await member_client.put(
        f"{BOT_PULLS_PATH}/{pull_id}/discord", json={"message_id": "111222333", "channel_id": "444555666"}, headers=bot
    )
    assert discord_response.status_code == 204, discord_response.text
    await member_client.put(f"{BOT_PULLS_PATH}/channel", json={"channel_id": "777888999"}, headers=bot)
    pending = await member_client.get(f"{BOT_PULLS_PATH}/pending", headers=bot)
    announcement = next(row for row in pending.json() if row["id"] == pull_id)
    assert announcement["channel_id"] == "444555666"
    assert announcement["discord_message_id"] == "111222333"
    assert announcement["review_status"] == "pending"

    review_body = {
        "status": "done",
        "headline": "Wipe at 42%: spread for Rot Cloud.",
        "notes": {"raid": ["Spread out"], "tank": [], "healer": [], "dps": []},
        "players": [{"name": "Coffee", "note": "Stood in Rot Cloud."}],
        "next_pull": ["Spread before 1:20"],
        "model": "anthropic/claude",
    }
    review_response = await member_client.put(
        f"{BOT_PULLS_PATH}/{pull_id}/review", json=review_body, headers={"X-API-Key": TEST_API_KEY}
    )
    assert review_response.status_code == 204, review_response.text

    detail = (await member_client.get(f"{PULLS_PATH}/{pull_id}")).json()
    assert detail["review_status"] == "done"
    assert detail["review"]["headline"] == review_body["headline"]

    pending = await member_client.get(f"{BOT_PULLS_PATH}/pending", headers={"X-API-Key": TEST_API_KEY})
    assert pull_id not in {row["id"] for row in pending.json()}


async def test_bot_review_unknown_pull_is_404(member_client: AsyncTestClient) -> None:
    response = await member_client.put(
        f"{BOT_PULLS_PATH}/does-not-exist/review",
        json={"status": "skipped"},
        headers={"X-API-Key": TEST_API_KEY},
    )
    assert response.status_code == 404


async def test_bot_channel_get_and_put(member_client: AsyncTestClient) -> None:
    initial = await member_client.get(f"{BOT_PULLS_PATH}/channel", headers={"X-API-Key": TEST_API_KEY})
    assert initial.status_code == 200
    assert initial.json()["channel_id"] is None

    set_response = await member_client.put(
        f"{BOT_PULLS_PATH}/channel", json={"channel_id": "123456"}, headers={"X-API-Key": TEST_API_KEY}
    )
    assert set_response.status_code == 200
    assert set_response.json()["channel_id"] == "123456"

    after = await member_client.get(f"{BOT_PULLS_PATH}/channel", headers={"X-API-Key": TEST_API_KEY})
    assert after.json()["channel_id"] == "123456"

    cleared = await member_client.put(
        f"{BOT_PULLS_PATH}/channel", json={"channel_id": None}, headers={"X-API-Key": TEST_API_KEY}
    )
    assert cleared.status_code == 200
    assert cleared.json()["channel_id"] is None


async def test_bot_channel_requires_api_key(member_client: AsyncTestClient) -> None:
    response = await member_client.get(f"{BOT_PULLS_PATH}/channel")
    assert response.status_code == 401


# --- softres linking --------------------------------------------------------------------------------------------


async def test_softres_link_by_leader(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    await login_as(member_client, discord_state, discord_id=7070, roles=[])
    async with db_sessionmaker() as session:
        leader = (await session.execute(select(Member).where(Member.discord_id == 7070))).scalar_one()
        sheet = SoftresSheetRow(
            code="LEADER01",
            raid="hyjal-summit",
            title="Hyjal PUG",
            starts_at=BASE_START - timedelta(minutes=30),
            created_by=leader.id,
        )
        session.add(sheet)
        await session.commit()
        sheet_code = sheet.code

    uploaded = await _upload(member_client, _pull_payload(encounter_id=9001, zone="Hyjal Summit"))
    assert uploaded.status_code == 201, uploaded.text
    detail = (await member_client.get(f"{PULLS_PATH}/{uploaded.json()['id']}")).json()
    assert detail["softres_sheet_id"] == sheet_code


async def test_deleted_softres_sheet_is_not_linked(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    await login_as(member_client, discord_state, discord_id=7073, roles=[])
    async with db_sessionmaker() as session:
        leader = (await session.execute(select(Member).where(Member.discord_id == 7073))).scalar_one()
        sheet = SoftresSheetRow(
            code="DELETED1",
            raid="hyjal-summit",
            title="Hyjal PUG",
            starts_at=BASE_START - timedelta(minutes=30),
            created_by=leader.id,
        )
        session.add(sheet)
        await session.commit()

    linked = await _upload(member_client, _pull_payload(encounter_id=9004, zone="Hyjal Summit"))
    async with db_sessionmaker() as session:
        row = (await session.execute(select(SoftresSheetRow).where(SoftresSheetRow.code == "DELETED1"))).scalar_one()
        row.deleted_at = datetime.now(UTC)
        await session.commit()
    later = await _upload(member_client, _pull_payload(encounter_id=9005, zone="Hyjal Summit"))
    for uploaded in (linked, later):
        assert uploaded.status_code == 201, uploaded.text
        detail = (await member_client.get(f"{PULLS_PATH}/{uploaded.json()['id']}")).json()
        assert detail["softres_sheet_id"] is None


async def test_softres_link_by_reserved_character(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    await login_as(member_client, discord_state, discord_id=7071, roles=[])
    async with db_sessionmaker() as session:
        other = Member(discord_id=990071, username="leader", is_guild_member=True)
        session.add(other)
        await session.flush()
        sheet = SoftresSheetRow(
            code="RESERVE1",
            raid="hyjal-summit",
            title="Hyjal PUG",
            starts_at=BASE_START - timedelta(minutes=10),
            created_by=other.id,
        )
        session.add(sheet)
        await session.flush()
        session.add(SoftresEntryRow(sheet_id=sheet.id, character="Coffee", character_key="coffee"))
        await session.commit()
        sheet_code = sheet.code

    uploaded = await _upload(member_client, _pull_payload(encounter_id=9002, zone="Hyjal Summit", logger_name="Coffee"))
    assert uploaded.status_code == 201, uploaded.text
    detail = (await member_client.get(f"{PULLS_PATH}/{uploaded.json()['id']}")).json()
    assert detail["softres_sheet_id"] == sheet_code


async def test_no_softres_link_when_no_matching_sheet(member_client: AsyncTestClient, discord_state: dict) -> None:
    await login_as(member_client, discord_state, discord_id=7072, roles=[])
    uploaded = await _upload(member_client, _pull_payload(encounter_id=9003, zone="Hyjal Summit"))
    assert uploaded.status_code == 201, uploaded.text
    detail = (await member_client.get(f"{PULLS_PATH}/{uploaded.json()['id']}")).json()
    assert detail["softres_sheet_id"] is None
