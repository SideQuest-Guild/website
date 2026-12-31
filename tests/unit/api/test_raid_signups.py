"""Raid signups in any Discord server with the bot: who may do what where, seats, and what the bot is told to post."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import pytest
from sqlalchemy import select, update

from sidequest_common.models import DiscordServer, Pull, RaidSignup, RaidSignupEntry
from tests.conftest import GUILD_ID, TEST_API_KEY
from tests.unit.api.conftest import login_as
from tests.unit.api.test_pulls import _pull_payload, _upload

if TYPE_CHECKING:
    from litestar import Litestar
    from litestar.testing import AsyncTestClient
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

BOT = {"X-API-Key": TEST_API_KEY}
ELSEWHERE = 777_000
MANAGER, ORGANIZER, STRANGER = 501, 502, 503
CHANNEL, ROLE = "9001", "8001"
SITE = f"/api/guilds/{GUILD_ID}/raid-signups"


async def _report(client: AsyncTestClient, guild_id: int = ELSEWHERE, **changes: Any) -> dict:
    body = {
        "name": "Pures Pugs",
        "icon_hash": "abc",
        "channels": [{"id": CHANNEL, "name": "signups"}, {"id": "9002", "name": "pulls"}],
        "roles": [{"id": ROLE, "name": "Raid Leader"}],
        "managers": [str(MANAGER)],
        "organizers": [str(ORGANIZER)],
        **changes,
    }
    response = await client.put(f"/api/guilds/{guild_id}/server", json=body, headers=BOT)
    assert response.status_code == 200, response.text
    return response.json()


def _signup(**changes: Any) -> dict:
    return {
        "server_id": str(ELSEWHERE),
        "channel_id": CHANNEL,
        "title": "Pures Hyjal PUG",
        "raid": "hyjal-summit",
        "loot": "msos",
        "starts_at": (datetime.now(UTC) + timedelta(hours=4)).isoformat(),
        "size": 2,
        **changes,
    }


async def _make(client: AsyncTestClient, discord_state: dict, **changes: Any) -> dict:
    await _report(client)
    await login_as(client, discord_state, discord_id=MANAGER, is_guild_member=False)
    response = await client.post("/api/raid-signups", json=_signup(**changes))
    assert response.status_code == 201, response.text
    return response.json()


async def _answer(client: AsyncTestClient, signup_id: str, discord_id: int, **changes: Any) -> Any:
    body = {"name": f"Raider {discord_id}", "status": "going", "role": "tank", **changes}
    return await client.put(f"{SITE}/{signup_id}/answers/{discord_id}", json=body, headers=BOT)


# --- Servers and settings ----------------------------------------------------------------------------------------


async def test_you_only_see_servers_you_can_post_in(member_client: AsyncTestClient[Litestar], discord_state: dict):
    await _report(member_client)
    await _report(member_client, 777_001, name="Someone Else's", managers=["1"], organizers=[])

    await login_as(member_client, discord_state, discord_id=MANAGER, is_guild_member=False)
    listing = (await member_client.get("/api/servers")).json()
    assert [(server["name"], server["can_manage"]) for server in listing["servers"]] == [("Pures Pugs", True)]
    assert listing["servers"][0]["roles"] == [{"id": ROLE, "name": "Raid Leader"}]
    invite = parse_qs(urlparse(listing["invite_url"]).query)
    assert invite["client_id"] == ["test-client-id"]
    administrator, manage_server, manage_roles = 1 << 3, 1 << 5, 1 << 28
    assert int(invite["permissions"][0]) & (administrator | manage_server | manage_roles) == 0

    await login_as(member_client, discord_state, discord_id=ORGANIZER, is_guild_member=False)
    server = (await member_client.get("/api/servers")).json()["servers"][0]
    assert (server["can_manage"], server["roles"]) == (False, [])

    await login_as(member_client, discord_state, discord_id=STRANGER)
    assert (await member_client.get("/api/servers")).json()["servers"] == []


async def test_only_a_server_manager_changes_its_settings(
    member_client: AsyncTestClient[Litestar], discord_state: dict
):
    await _report(member_client)
    url = f"/api/servers/{ELSEWHERE}"
    assert (await member_client.patch(url, json={"signups_enabled": False})).status_code == 401
    for someone in (ORGANIZER, STRANGER):
        await login_as(member_client, discord_state, discord_id=someone)
        assert (await member_client.patch(url, json={"signups_enabled": False})).status_code == 403

    await login_as(member_client, discord_state, discord_id=MANAGER, is_guild_member=False)
    changes = {"pull_reviews": "all", "pull_channel_id": "9002", "organizer_role_ids": [ROLE]}
    saved = await member_client.patch(url, json=changes)
    assert saved.status_code == 200, saved.text
    assert saved.json()["settings"] == {"signups_enabled": True, "signup_channel_id": None, **changes}
    assert await _report(member_client) == saved.json()["settings"], "the bot is told the settings, and keeps them"

    assert (await member_client.patch(url, json={"pull_channel_id": "1"})).status_code == 400
    assert (await member_client.patch(url, json={"organizer_role_ids": ["1"]})).status_code == 400
    cleared = await member_client.patch(url, json={"pull_channel_id": None})
    assert cleared.json()["settings"]["pull_channel_id"] is None


async def test_a_server_that_removed_the_bot_is_gone(
    member_client: AsyncTestClient[Litestar],
    discord_state: dict,
    db_sessionmaker: async_sessionmaker[AsyncSession],
):
    await _report(member_client)
    async with db_sessionmaker() as session:
        await session.execute(update(DiscordServer).values(seen_at=datetime.now(UTC) - timedelta(hours=2)))
        await session.commit()
    await login_as(member_client, discord_state, discord_id=MANAGER)
    assert (await member_client.get("/api/servers")).json()["servers"] == []
    assert (await member_client.post("/api/raid-signups", json=_signup())).status_code == 404


# --- Making signups ----------------------------------------------------------------------------------------------


async def test_managers_and_organizers_post_signups_and_nobody_else(
    member_client: AsyncTestClient[Litestar], discord_state: dict
):
    await _report(member_client)
    assert (await member_client.post("/api/raid-signups", json=_signup())).status_code == 401
    for someone, status in ((STRANGER, 403), (ORGANIZER, 201), (MANAGER, 201)):
        await login_as(member_client, discord_state, discord_id=someone, is_guild_member=False)
        assert (await member_client.post("/api/raid-signups", json=_signup())).status_code == status

    await member_client.patch(f"/api/servers/{ELSEWHERE}", json={"signups_enabled": False})
    assert (await member_client.post("/api/raid-signups", json=_signup())).status_code == 409


@pytest.mark.parametrize(
    "changes",
    [
        {"channel_id": "1"},
        {"starts_at": "2020-01-01T00:00:00Z"},
        {"loot": "softres"},
        {"softres_code": "abcdefgh"},
        {"raid": "molten-core"},
        {"size": 0},
    ],
    ids=[
        "channel the bot can't use",
        "in the past",
        "soft reserve without a sheet",
        "MS > OS with one",
        "raid",
        "size",
    ],
)
async def test_a_signup_that_makes_no_sense_is_refused(
    member_client: AsyncTestClient[Litestar], discord_state: dict, changes: dict
):
    await _report(member_client)
    await login_as(member_client, discord_state, discord_id=MANAGER)
    assert (await member_client.post("/api/raid-signups", json=_signup(**changes))).status_code == 400


async def test_a_soft_reserve_signup_links_a_sheet_you_run(
    member_client: AsyncTestClient[Litestar], discord_state: dict
):
    await _report(member_client)
    await login_as(member_client, discord_state, discord_id=MANAGER)
    sheet = {"raid": "barrow-deeps", "title": "BD"}
    code = (await member_client.post("/api/softres", json=sheet)).json()["code"]
    body = _signup(loot="softres", softres_code=code, raid=None)

    await login_as(member_client, discord_state, discord_id=ORGANIZER)
    assert (await member_client.post("/api/raid-signups", json=body)).status_code == 403

    await login_as(member_client, discord_state, discord_id=MANAGER)
    made = (await member_client.post("/api/raid-signups", json=body)).json()
    assert (made["softres_code"], made["raid_name"]) == (code, "Barrow Deeps")
    [pending] = (await member_client.get(f"{SITE}/pending", headers=BOT)).json()
    assert pending["softres_url"].endswith(f"/softres/sheet/?id={code}")
    await _answer(member_client, made["id"], STRANGER)

    [listed] = (await member_client.get("/api/raid-signups", params={"sheet": code})).json()
    assert [person["name"] for person in listed["people"]] == [f"Raider {STRANGER}"]


# --- Answers -----------------------------------------------------------------------------------------------------


async def test_a_full_raid_benches_newcomers_but_keeps_seats_people_have(
    member_client: AsyncTestClient[Litestar], discord_state: dict
):
    signup = await _make(member_client, discord_state, size=2)
    assert (await _answer(member_client, signup["id"], 1)).json()["status"] == "going"
    assert (await _answer(member_client, signup["id"], 2, status="late", role="healer")).json()["status"] == "late"

    third = (await _answer(member_client, signup["id"], 3)).json()
    assert (third["status"], third["benched"]) == ("bench", True)
    changed = (await _answer(member_client, signup["id"], 1, role="melee")).json()
    assert (changed["status"], changed["benched"]) == ("going", False)

    await _answer(member_client, signup["id"], 2, status="absent", role=None)
    assert (await _answer(member_client, signup["id"], 3)).json()["status"] == "going"
    people = (await member_client.get(f"/api/raid-signups/{signup['id']}")).json()["people"]
    assert [(person["number"], person["status"], person["role"]) for person in people] == [
        (1, "going", "melee"),
        (2, "absent", "healer"),
        (3, "going", "tank"),
    ]


async def test_your_spec_is_asked_once_per_role(member_client: AsyncTestClient[Litestar], discord_state: dict):
    first = await _make(member_client, discord_state)
    assert (await _answer(member_client, first["id"], 1)).json()["needs_spec"] is True
    picked = (await _answer(member_client, first["id"], 1, wow_class="paladin", spec="Protection")).json()
    assert picked["needs_spec"] is False

    second = (await member_client.post("/api/raid-signups", json=_signup())).json()
    again = (await _answer(member_client, second["id"], 1)).json()
    assert again["needs_spec"] is False
    assert [(p["wow_class"], p["spec"]) for p in again["signup"]["people"]] == [("paladin", "Protection")]
    assert (await _answer(member_client, second["id"], 1, role="healer")).json()["needs_spec"] is True


async def test_a_spec_has_to_fit_the_role(member_client: AsyncTestClient[Litestar], discord_state: dict):
    signup = await _make(member_client, discord_state)
    wrong = await _answer(member_client, signup["id"], 1, role="healer", wow_class="mage", spec="Fire")
    assert wrong.status_code == 400
    assert (await _answer(member_client, signup["id"], 1, role=None)).status_code == 400


async def test_leaving_frees_the_seat(member_client: AsyncTestClient[Litestar], discord_state: dict):
    signup = await _make(member_client, discord_state, size=1)
    await _answer(member_client, signup["id"], 1)
    left = await member_client.delete(f"{SITE}/{signup['id']}/answers/1", headers=BOT)
    assert left.json()["people"] == []
    assert (await _answer(member_client, signup["id"], 2)).json()["status"] == "going"


async def test_closed_cancelled_and_finished_raids_take_no_answers(
    member_client: AsyncTestClient[Litestar],
    discord_state: dict,
    db_sessionmaker: async_sessionmaker[AsyncSession],
):
    signup = await _make(member_client, discord_state)
    url = f"/api/raid-signups/{signup['id']}"
    await member_client.patch(url, json={"closed": True})
    assert (await _answer(member_client, signup["id"], 1)).status_code == 409
    await member_client.patch(url, json={"closed": False})
    assert (await _answer(member_client, signup["id"], 1)).status_code == 200

    async with db_sessionmaker() as session:
        await session.execute(update(RaidSignup).values(starts_at=datetime.now(UTC) - timedelta(hours=5)))
        await session.commit()
    assert (await _answer(member_client, signup["id"], 2)).json()["detail"] == "This raid is over"

    await member_client.patch(url, json={"cancelled": True})
    assert (await _answer(member_client, signup["id"], 2)).json()["detail"] == "This raid was cancelled"
    assert (await member_client.patch(url, json={"title": "Back on"})).status_code == 409


# --- Changing ----------------------------------------------------------------------------------------------------


async def test_the_leader_and_server_managers_change_a_signup(
    member_client: AsyncTestClient[Litestar], discord_state: dict
):
    await _report(member_client)
    await login_as(member_client, discord_state, discord_id=ORGANIZER, is_guild_member=False)
    signup = (await member_client.post("/api/raid-signups", json=_signup())).json()
    for someone, status in ((ORGANIZER, 200), (MANAGER, 200), (STRANGER, 403)):
        from_discord = await member_client.patch(f"{SITE}/{signup['id']}/as/{someone}", json={"size": 20}, headers=BOT)
        assert from_discord.status_code == status
    await login_as(member_client, discord_state, discord_id=STRANGER)
    assert (await member_client.patch(f"/api/raid-signups/{signup['id']}", json={"size": 1})).status_code == 403
    seen = (await member_client.get(f"/api/raid-signups/{signup['id']}")).json()
    assert (seen["size"], seen["can_manage"]) == (20, False)


# --- What the bot is told ----------------------------------------------------------------------------------------


async def test_a_post_is_offered_until_discord_shows_the_latest_version(
    member_client: AsyncTestClient[Litestar], discord_state: dict
):
    signup = await _make(member_client, discord_state)
    [first] = (await member_client.get(f"{SITE}/pending", headers=BOT)).json()
    assert (first["id"], first["channel_id"], first["message_id"]) == (signup["id"], CHANNEL, None)
    assert (first["leader_id"], first["attending_ids"]) == (str(MANAGER), [])

    await member_client.patch(f"/api/raid-signups/{signup['id']}", json={"title": "Changed meanwhile"})
    posted = {"version": first["version"], "message_id": "5555"}
    await member_client.post(f"{SITE}/{signup['id']}/posted", json=posted, headers=BOT)
    for someone, status in ((11, "going"), (12, "tentative"), (13, "late")):
        await _answer(member_client, signup["id"], someone, status=status)
    [again] = (await member_client.get(f"{SITE}/pending", headers=BOT)).json()
    assert (again["title"], again["message_id"]) == ("Changed meanwhile", "5555")
    assert again["attending_ids"] == ["11", "13"]
    seen = (await member_client.get(f"/api/raid-signups/{signup['id']}")).json()
    assert not {"leader_id", "attending_ids", "channel_id"} & seen.keys(), "Discord IDs are only for the bot"

    posted["version"] = again["version"]
    await member_client.post(f"{SITE}/{signup['id']}/posted", json=posted, headers=BOT)
    assert (await member_client.get(f"{SITE}/pending", headers=BOT)).json() == []
    seen = (await member_client.get(f"/api/raid-signups/{signup['id']}")).json()
    assert seen["message_url"] == f"https://discord.com/channels/{ELSEWHERE}/{CHANNEL}/5555"


async def test_a_failed_post_tells_the_leader_and_stops(member_client: AsyncTestClient[Litestar], discord_state: dict):
    signup = await _make(member_client, discord_state)
    failed = {"version": 1, "error": "I can't send messages in that channel."}
    await member_client.post(f"{SITE}/{signup['id']}/posted", json=failed, headers=BOT)
    assert (await member_client.get(f"{SITE}/pending", headers=BOT)).json() == []

    url = f"/api/raid-signups/{signup['id']}"
    assert (await member_client.get(url)).json()["post_error"] == failed["error"]
    await login_as(member_client, discord_state, discord_id=STRANGER)
    assert (await member_client.get(url)).json()["post_error"] is None


async def _review(client: AsyncTestClient, pull_id: str) -> None:
    review = {"status": "done", "headline": "Move out of Rot Cloud", "next_pull": ["Move"]}
    saved = await client.put(f"/api/guilds/{GUILD_ID}/pulls/{pull_id}/review", json=review, headers=BOT)
    assert saved.status_code == 204, saved.text


async def _raid_tonight(client: AsyncTestClient, discord_state: dict, sessions: Any, **changes: Any) -> dict:
    """A signup whose raid started an hour ago, made by ``MANAGER``, who's a guild member and stays signed in."""
    await _report(client)
    await login_as(client, discord_state, discord_id=MANAGER)
    signup = (await client.post("/api/raid-signups", json=_signup(**changes))).json()
    async with sessions() as session:
        await session.execute(update(RaidSignup).values(starts_at=datetime.now(UTC) - timedelta(hours=1)))
        await session.commit()
    return signup


async def _offered(client: AsyncTestClient) -> list[dict]:
    response = await client.get(f"{SITE}/pulls", headers=BOT)
    assert response.status_code == 200, response.text
    return response.json()


async def test_a_raids_reviews_go_to_its_server_once(
    member_client: AsyncTestClient[Litestar],
    discord_state: dict,
    db_sessionmaker: async_sessionmaker[AsyncSession],
):
    signup = await _raid_tonight(member_client, discord_state, db_sessionmaker, pull_reviews=True)
    now = datetime.now(UTC)
    pull = (await _upload(member_client, _pull_payload(started_at=now))).json()["id"]
    elsewhere = _pull_payload(encounter_id=3056, started_at=now, zone="Barrow Deeps")
    other_raid = (await _upload(member_client, elsewhere)).json()["id"]
    last_week = _pull_payload(encounter_id=3055, started_at=now - timedelta(days=7))
    old = (await _upload(member_client, last_week)).json()["id"]
    assert await _offered(member_client) == [], "nothing goes out before its review is finished"

    for each in (pull, other_raid, old):
        await _review(member_client, each)
    [offer] = await _offered(member_client)
    assert (offer["pull"]["id"], offer["server_id"], offer["channel_id"]) == (pull, str(ELSEWHERE), CHANNEL)
    assert offer["review"]["headline"] == "Move out of Rot Cloud"

    url = f"{SITE}/{signup['id']}/pulls/{pull}"
    for _ in range(2):
        assert (await member_client.post(url, headers=BOT)).status_code == 204
    assert await _offered(member_client) == []


@pytest.mark.parametrize(
    ("mode", "asked", "posted"),
    [("off", True, False), ("chosen", False, False), ("chosen", True, True), ("all", False, True)],
)
async def test_the_server_decides_which_raids_get_reviews(
    member_client: AsyncTestClient[Litestar],
    discord_state: dict,
    db_sessionmaker: async_sessionmaker[AsyncSession],
    *,
    mode: str,
    asked: bool,
    posted: bool,
):
    await _raid_tonight(member_client, discord_state, db_sessionmaker, pull_reviews=asked)
    settings = {"pull_reviews": mode, "pull_channel_id": "9002"}
    await member_client.patch(f"/api/servers/{ELSEWHERE}", json=settings)
    pull = (await _upload(member_client, _pull_payload(started_at=datetime.now(UTC)))).json()["id"]
    await _review(member_client, pull)
    assert [offer["channel_id"] for offer in await _offered(member_client)] == (["9002"] if posted else [])


async def test_someone_elses_private_log_stays_off_discord(
    member_client: AsyncTestClient[Litestar],
    discord_state: dict,
    db_sessionmaker: async_sessionmaker[AsyncSession],
):
    await _report(member_client)
    await login_as(member_client, discord_state, discord_id=MANAGER)
    sheet = {"raid": "hyjal-summit", "title": "Hyjal", "starts_at": datetime.now(UTC).isoformat()}
    code = (await member_client.post("/api/softres", json=sheet)).json()["code"]
    body = _signup(loot="softres", softres_code=code, pull_reviews=True)
    assert (await member_client.post("/api/raid-signups", json=body)).status_code == 201

    await login_as(member_client, discord_state, discord_id=STRANGER)
    private = (await _upload(member_client, _pull_payload(started_at=datetime.now(UTC), pug=True))).json()["id"]
    await _review(member_client, private)
    async with db_sessionmaker() as session:
        sheet_id = await session.scalar(select(RaidSignup.softres_sheet_id))
        await session.execute(update(Pull).values(softres_sheet_id=sheet_id))
        await session.execute(update(RaidSignup).values(starts_at=datetime.now(UTC)))
        await session.commit()
    assert await _offered(member_client) == []


async def test_the_bot_routes_need_its_key(member_client: AsyncTestClient[Litestar], discord_state: dict):
    signup = await _make(member_client, discord_state)
    answer = {"name": "x", "status": "going", "role": "tank"}
    assert (await member_client.put(f"{SITE}/{signup['id']}/answers/1", json=answer)).status_code == 401
    assert (await member_client.get(f"{SITE}/pending")).status_code == 401
    assert (await member_client.get(f"/api/raid-signups/{uuid4()}")).status_code == 404


async def test_deleting_an_account_takes_its_signups_and_answers_along(
    member_client: AsyncTestClient[Litestar],
    discord_state: dict,
    db_sessionmaker: async_sessionmaker[AsyncSession],
):
    signup = await _make(member_client, discord_state)
    await login_as(member_client, discord_state, discord_id=ORGANIZER)
    kept = (await member_client.post("/api/raid-signups", json=_signup())).json()
    for each in (signup, kept):
        await _answer(member_client, each["id"], MANAGER)
        await _answer(member_client, each["id"], STRANGER)

    await login_as(member_client, discord_state, discord_id=MANAGER)
    assert (await member_client.delete("/api/me")).status_code == 204
    async with db_sessionmaker() as session:
        assert [str(signup_id) for signup_id in await session.scalars(select(RaidSignup.id))] == [kept["id"]]
        assert list(await session.scalars(select(RaidSignupEntry.discord_id))) == [STRANGER]
