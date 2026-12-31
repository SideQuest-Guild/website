"""Raid signups in any Discord server with the bot: who may do what where, seats, and what the bot is told to post."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import pytest
from sqlalchemy import select, update

from sidequest_api.domain.raid_signups.services import RaidSignupsService
from sidequest_api.domain.softres.services import SoftresService
from sidequest_common.models import DiscordServer, Pull, RaidSignup, RaidSignupAssistant, RaidSignupEntry, SoftresSheet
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
    assert saved.json()["settings"] == {
        "signups_enabled": True,
        "signup_channel_id": None,
        "raids_page": True,
        **changes,
    }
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


# --- A server's upcoming raids -----------------------------------------------------------------------------------


async def _posted(client: AsyncTestClient, signup: dict) -> dict:
    """The bot's answer that ``signup`` is up in Discord, and what it was given to post."""
    url = f"{SITE}/{signup['id']}"
    done = await client.post(f"{url}/posted", json={"version": 1, "message_id": "5555"}, headers=BOT)
    assert done.status_code < 300, done.text
    return (await client.get(url, headers=BOT)).json()


async def test_a_server_page_lists_its_raids_that_are_not_over_with_counts_but_no_names(
    member_client: AsyncTestClient[Litestar],
    discord_state: dict,
    db_sessionmaker: async_sessionmaker[AsyncSession],
):
    now = datetime.now(UTC)
    later = await _make(
        member_client, discord_state, title="Later", starts_at=(now + timedelta(days=9)).isoformat(), max_tanks=1
    )
    soon = await _make(member_client, discord_state, title="Soon", size=10)
    started = await _make(member_client, discord_state, title="Under way")
    over = await _make(member_client, discord_state, title="Over")
    called_off = await _make(
        member_client, discord_state, title="Called off", starts_at=(now + timedelta(days=10)).isoformat()
    )
    unposted = await _make(member_client, discord_state, title="Not in Discord yet")
    await _report(member_client, 777_001, name="Someone Else's")
    elsewhere = await _make(member_client, discord_state, title="Elsewhere", server_id="777001")
    for signup in (later, soon, started, over, called_off, elsewhere):
        post = await _posted(member_client, signup)
    assert post["raids_page_id"] != later["raids_page_id"], "each server has its own page"
    await member_client.patch(f"/api/raid-signups/{called_off['id']}", json={"cancelled": True})
    for raider, changes in {
        1: {"role": "tank"},
        2: {"role": "healer"},
        3: {"role": "melee"},
        4: {"role": "ranged", "status": "late"},
        5: {"role": None, "status": "late"},
        6: {"role": None, "status": "bench"},
        7: {"role": None, "status": "absent"},
    }.items():
        assert (await _answer(member_client, soon["id"], raider, **changes)).status_code == 200
    async with db_sessionmaker() as session:
        for title, hours in {"Under way": 1, "Over": 4}.items():
            moved = update(RaidSignup).where(RaidSignup.title == title).values(starts_at=now - timedelta(hours=hours))
            await session.execute(moved)
        await session.commit()

    member_client.cookies.clear()
    page = await member_client.get(f"/api/raid-signups/servers/{later['raids_page_id']}")
    assert page.status_code == 200, page.text
    body = page.json()
    assert body["server_name"] == "Pures Pugs"
    assert [(raid["title"], raid["cancelled"]) for raid in body["raids"]] == [
        ("Under way", False),
        ("Soon", False),
        ("Later", False),
        ("Called off", True),
    ]
    counts = {key: body["raids"][1][key] for key in ("tanks", "healers", "dps", "coming", "size", "channel_name")}
    assert counts == {"tanks": 1, "healers": 1, "dps": 2, "coming": 5, "size": 10, "channel_name": "signups"}
    assert body["raids"][2]["coming"] == 0
    assert "Raider" not in page.text
    assert unposted["title"] not in page.text


async def test_only_the_link_opens_a_server_page_and_its_admins_can_turn_it_off(
    member_client: AsyncTestClient[Litestar],
    discord_state: dict,
    db_sessionmaker: async_sessionmaker[AsyncSession],
):
    signup = await _make(member_client, discord_state)
    post = await _posted(member_client, signup)
    page = f"/api/raid-signups/servers/{signup['raids_page_id']}"
    assert post["raids_url"].endswith(f"/servers/raids/?id={signup['raids_page_id']}")
    listing = (await member_client.get("/api/servers")).json()["servers"][0]
    assert listing["raids_page_id"] == signup["raids_page_id"]
    assert (await member_client.get(f"/api/raid-signups/servers/{ELSEWHERE}")).status_code == 404
    assert (await member_client.get(f"/api/raid-signups/servers/{uuid4()}")).status_code == 404

    off = await member_client.patch(f"/api/servers/{ELSEWHERE}", json={"raids_page": False})
    assert (off.json()["settings"]["raids_page"], off.json()["raids_page_id"]) == (False, None)
    assert (await member_client.get(page)).status_code == 404
    post = (await member_client.get(f"{SITE}/{signup['id']}", headers=BOT)).json()
    assert (post["raids_page_id"], post["raids_url"]) == (None, None)

    await member_client.patch(f"/api/servers/{ELSEWHERE}", json={"raids_page": True})
    assert (await member_client.get(page)).status_code == 200, "the old link works again"
    async with db_sessionmaker() as session:
        await session.execute(update(DiscordServer).values(seen_at=datetime.now(UTC) - timedelta(hours=2)))
        await session.commit()
    assert (await member_client.get(page)).status_code == 404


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
        {"repeat_days": 7},
        {"repeat_days": 7, "timezone": "Azeroth/Stormwind"},
        {"reminder_minutes": 7},
    ],
    ids=[
        "channel the bot can't use",
        "in the past",
        "soft reserve without a sheet",
        "MS > OS with one",
        "raid",
        "size",
        "repeating without a time zone",
        "unknown time zone",
        "unknown reminder",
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


# --- The bench, reminders and repeats ------------------------------------------------------------------------------


async def _due(client: AsyncTestClient) -> list[tuple[str, list[str]]]:
    response = await client.post(f"{SITE}/due", headers=BOT)
    assert response.status_code == 200, response.text
    return [(ping["kind"], ping["discord_ids"]) for ping in response.json()]


async def _statuses(client: AsyncTestClient, signup_id: str) -> dict[int, str]:
    people = (await client.get(f"/api/raid-signups/{signup_id}")).json()["people"]
    return {int(person["name"].split()[1]): person["status"] for person in people}


async def _move_start(sessions: Any, starts_at: datetime) -> None:
    async with sessions() as session:
        await session.execute(update(RaidSignup).values(starts_at=starts_at))
        await session.commit()


async def test_a_free_seat_goes_to_the_same_role_first_then_whoever_waited_longest(
    member_client: AsyncTestClient[Litestar], discord_state: dict
):
    signup = await _make(member_client, discord_state, size=2)
    await _answer(member_client, signup["id"], 9, status="absent", role=None)
    await _answer(member_client, signup["id"], 1, role="melee")
    await _answer(member_client, signup["id"], 2, role="healer")
    await _answer(member_client, signup["id"], 3, status="bench", role=None)
    await _answer(member_client, signup["id"], 4, role="ranged")
    await _answer(member_client, signup["id"], 5, status="late", role="healer")
    await _answer(member_client, signup["id"], 9, role="ranged")
    assert await _due(member_client) == []

    left = await member_client.delete(f"{SITE}/{signup['id']}/answers/2", headers=BOT)
    assert {p["name"]: p["status"] for p in left.json()["people"]}["Raider 5"] == "late", "the healer, still late"
    await _answer(member_client, signup["id"], 1, status="tentative", role=None)
    expected = {1: "tentative", 3: "bench", 4: "going", 5: "late", 9: "bench"}
    assert await _statuses(member_client, signup["id"]) == expected, "9 answered first, but only now wants to come"
    assert await _due(member_client) == [("moved", ["4", "5"])]
    assert await _due(member_client) == [], "nobody is pinged twice"

    await member_client.patch(f"/api/raid-signups/{signup['id']}", json={"size": 10})
    assert await _statuses(member_client, signup["id"]) == {**expected, 9: "going"}, "who chose the bench stays there"
    assert await _due(member_client) == [("moved", ["9"])]


async def test_someone_who_gives_up_waiting_gets_no_seat(member_client: AsyncTestClient[Litestar], discord_state: dict):
    signup = await _make(member_client, discord_state, size=1)
    for someone in (1, 2, 3):
        await _answer(member_client, signup["id"], someone)
    await _answer(member_client, signup["id"], 2, status="bench", role=None)
    await _answer(member_client, signup["id"], 1, status="absent", role=None)
    assert await _statuses(member_client, signup["id"]) == {1: "absent", 2: "bench", 3: "going"}

    await member_client.delete(f"{SITE}/{signup['id']}/answers/3", headers=BOT)
    assert await _due(member_client) == [], "3 left again before the ping went out"


async def test_nobody_is_moved_in_once_the_raid_has_started(
    member_client: AsyncTestClient[Litestar], discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
):
    signup = await _make(member_client, discord_state, size=1)
    await _answer(member_client, signup["id"], 1)
    await _answer(member_client, signup["id"], 2)
    await _move_start(db_sessionmaker, datetime.now(UTC) - timedelta(minutes=5))
    await member_client.delete(f"{SITE}/{signup['id']}/answers/1", headers=BOT)
    assert await _statuses(member_client, signup["id"]) == {2: "bench"}
    assert (await _answer(member_client, signup["id"], 2)).json()["status"] == "going", "pressing again still works"


async def test_shrinking_a_raid_takes_nobodys_seat_when_they_change_role(
    member_client: AsyncTestClient[Litestar], discord_state: dict
):
    signup = await _make(member_client, discord_state, size=2)
    for someone in (1, 2):
        await _answer(member_client, signup["id"], someone)
    await member_client.patch(f"/api/raid-signups/{signup['id']}", json={"size": 1})
    assert (await _answer(member_client, signup["id"], 2, role="healer")).json()["status"] == "going"


async def test_a_full_role_waits_for_its_own_seat(member_client: AsyncTestClient[Litestar], discord_state: dict):
    signup = await _make(member_client, discord_state, size=10, max_tanks=1, max_dps=2)
    for someone, role in ((1, "tank"), (2, "melee"), (3, "ranged")):
        assert (await _answer(member_client, signup["id"], someone, role=role)).json()["bench_reason"] is None
    for someone, role in ((4, "melee"), (5, "tank")):
        benched = (await _answer(member_client, signup["id"], someone, role=role)).json()
        assert (benched["status"], benched["benched"], benched["bench_reason"]) == ("bench", True, "role")
    assert (await _answer(member_client, signup["id"], 6, role="healer")).json()["status"] == "going", "no limit"

    refused = await _answer(member_client, signup["id"], 6, role="ranged")
    assert refused.status_code == 409
    assert "Every DPS spot is taken" in refused.json()["detail"]
    assert (await _answer(member_client, signup["id"], 2, role="ranged")).json()["status"] == "going", "still DPS"

    await _answer(member_client, signup["id"], 1, role="healer")
    assert await _statuses(member_client, signup["id"]) == {
        **dict.fromkeys((1, 2, 3, 5, 6), "going"),
        4: "bench",
    }, "the tank who switched to healing left a tank seat, which isn't one for DPS"
    assert await _due(member_client) == [("moved", ["5"])]

    url = f"/api/raid-signups/{signup['id']}"
    assert (await member_client.patch(url, json={"max_dps": None})).json()["max_tanks"] == 1
    assert (await _statuses(member_client, signup["id"]))[4] == "going", "lifting the limit lets them in"


async def _move(client: AsyncTestClient, signup_id: str, someone: int, to: str, leader: int = MANAGER) -> Any:
    people = (await client.get(f"/api/raid-signups/{signup_id}")).json()["people"]
    [person] = [person["id"] for person in people if person["name"] == f"Raider {someone}"]
    return await client.patch(f"{SITE}/{signup_id}/people/{person}/as/{leader}", json={"to": to}, headers=BOT)


async def test_the_leader_decides_who_sits_out(member_client: AsyncTestClient[Litestar], discord_state: dict):
    signup = await _make(member_client, discord_state, size=2, max_tanks=1)
    await _answer(member_client, signup["id"], 1)
    await _answer(member_client, signup["id"], 2, role="healer")
    await _answer(member_client, signup["id"], 3, role="melee")
    await _answer(member_client, signup["id"], 4, status="late", role="melee")

    assert (await _move(member_client, signup["id"], 1, "bench")).status_code == 200
    expected = {1: "bench", 2: "going", 3: "bench", 4: "bench"}
    assert await _statuses(member_client, signup["id"]) == expected, "the leader picks who gets the seat"
    assert (await _move(member_client, signup["id"], 4, "ranged")).status_code == 200
    assert await _statuses(member_client, signup["id"]) == {**expected, 4: "late"}
    assert sorted(await _due(member_client)) == [("benched", ["1"]), ("moved", ["4"])]

    await _move(member_client, signup["id"], 2, "bench")
    again = (await _answer(member_client, signup["id"], 1)).json()
    assert (again["status"], again["bench_reason"]) == ("bench", "leader"), "a click doesn't undo the leader"
    assert (await _statuses(member_client, signup["id"]))[3] == "going", "but the open seat goes to who's waiting"

    for someone in (1, 2):
        moved = await _move(member_client, signup["id"], someone, "tank")
        assert moved.status_code == 200, "no limit holds the leader back"
    assert (await _statuses(member_client, signup["id"])) == {1: "going", 2: "going", 3: "going", 4: "late"}


async def test_moving_to_another_role_only_keeps_a_spec_that_can_do_it(
    member_client: AsyncTestClient[Litestar], discord_state: dict
):
    signup = await _make(member_client, discord_state, size=5)
    await _answer(member_client, signup["id"], 1, wow_class="druid", spec="Feral Combat")
    for to, spec in (("melee", "Feral Combat"), ("healer", None), ("tank", "Feral Combat")):
        moved = await _move(member_client, signup["id"], 1, to)
        [person] = moved.json()["people"]
        assert (person["role"], person["spec"]) == (to, spec)
        if spec is None:
            await _answer(member_client, signup["id"], 1, wow_class="druid", spec="Feral Combat")
    assert await _due(member_client) == [], "a new role alone is no news about a seat"


async def test_only_the_leader_moves_people_and_only_in_a_raid_that_is_on(
    member_client: AsyncTestClient[Litestar], discord_state: dict
):
    signup = await _make(member_client, discord_state, size=5)
    await _answer(member_client, signup["id"], 1)
    await _answer(member_client, signup["id"], 2, status="absent", role=None)
    assert (await _move(member_client, signup["id"], 1, "bench", leader=STRANGER)).status_code == 403
    assert (await _move(member_client, signup["id"], 2, "tank")).status_code == 409
    url = f"/api/raid-signups/{signup['id']}"
    [first, _] = (await member_client.get(url)).json()["people"]
    assert (await member_client.patch(f"{url}/people/{uuid4()}", json={"to": "bench"})).status_code == 404
    assert (await member_client.patch(f"{url}/people/{first['id']}", json={"to": "absent"})).status_code == 400
    benched = await member_client.patch(f"{url}/people/{first['id']}", json={"to": "bench"})
    assert benched.json()["people"][0]["status"] == "bench"

    await login_as(member_client, discord_state, discord_id=STRANGER)
    assert (await member_client.patch(f"{url}/people/{first['id']}", json={"to": "tank"})).status_code == 403
    await login_as(member_client, discord_state, discord_id=MANAGER)
    await member_client.patch(url, json={"cancelled": True})
    assert (await member_client.patch(f"{url}/people/{first['id']}", json={"to": "tank"})).status_code == 409


async def test_an_assistant_helps_run_a_raid_but_does_not_change_it(
    member_client: AsyncTestClient[Litestar], discord_state: dict
):
    signup = await _make(member_client, discord_state, size=5)
    for someone in (1, STRANGER, MANAGER):
        await _answer(member_client, signup["id"], someone)
    url = f"/api/raid-signups/{signup['id']}"
    seen = (await member_client.get(url)).json()
    assert (seen["channel_name"], seen["assistants"], seen["can_assist"]) == ("signups", [], True)
    ids = {person["name"]: person["id"] for person in seen["people"]}
    helper = ids[f"Raider {STRANGER}"]
    for _ in range(2):
        added = await member_client.post(f"{url}/assistants", json={"person_id": helper})
        assert added.status_code == 200, added.text
    [assistant] = added.json()["assistants"]
    assert (assistant["name"], assistant["person_id"]) == (f"Raider {STRANGER}", helper)
    itself = await member_client.post(f"{url}/assistants", json={"person_id": ids[f"Raider {MANAGER}"]})
    assert itself.json()["assistants"] == [assistant], "the leader isn't their own assistant"
    assert (await member_client.post(f"{url}/assistants", json={"person_id": str(uuid4())})).status_code == 404

    await login_as(member_client, discord_state, discord_id=STRANGER, is_guild_member=False)
    mine = (await member_client.get("/api/raid-signups/mine")).json()
    assert [(each["id"], each["can_assist"], each["can_manage"]) for each in mine] == [(signup["id"], True, False)]
    first = f"{url}/people/{ids['Raider 1']}"
    assert (await member_client.patch(first, json={"to": "bench"})).status_code == 200
    for closed in (True, False):
        assert (await member_client.patch(url, json={"closed": closed})).json()["closed"] is closed
    for change in ({"cancelled": True}, {"size": 1}, {"closed": True, "title": "Mine now"}, {}):
        assert (await member_client.patch(url, json=change)).status_code == 403
    assert (await member_client.post(f"{url}/assistants", json={"person_id": ids["Raider 1"]})).status_code == 403
    assert (await member_client.delete(f"{url}/assistants/{assistant['id']}")).status_code == 403

    await login_as(member_client, discord_state, discord_id=MANAGER, is_guild_member=False)
    assert (await member_client.delete(f"{url}/assistants/{assistant['id']}")).json()["assistants"] == []
    await login_as(member_client, discord_state, discord_id=STRANGER, is_guild_member=False)
    assert (await member_client.patch(first, json={"to": "tank"})).status_code == 403
    assert (await member_client.get("/api/raid-signups/mine")).json() == []


async def test_assistants_picked_in_discord_need_no_answer_and_stay_for_the_next_raid(
    member_client: AsyncTestClient[Litestar], discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
):
    signup = await _make(member_client, discord_state, repeat_days=7, timezone="UTC")
    url = f"{SITE}/{signup['id']}/assistants/as"

    async def choose(who: int, *people: int) -> Any:
        body = {"people": [{"id": str(each), "name": f"Helper {each}"} for each in people]}
        return await member_client.put(f"{url}/{who}", json=body, headers=BOT)

    assert (await choose(STRANGER, STRANGER)).status_code == 403
    assert (await choose(MANAGER, *range(1, 12))).status_code == 400, "ten at most"
    assert (await choose(MANAGER, 1, 2)).json()["assistant_ids"] == ["1", "2"]
    chosen = (await choose(MANAGER, 2, 3)).json()
    assert [each["name"] for each in chosen["assistants"]] == ["Helper 2", "Helper 3"]

    await _move_start(db_sessionmaker, datetime.now(UTC) - timedelta(hours=4))
    await _due(member_client)
    _, following = (await member_client.get("/api/raid-signups/mine")).json()
    assert [each["name"] for each in following["assistants"]] == ["Helper 2", "Helper 3"]


async def test_a_reminder_goes_out_once_to_everyone_coming(
    member_client: AsyncTestClient[Litestar], discord_state: dict
):
    soon = datetime.now(UTC) + timedelta(minutes=40)
    signup = await _make(member_client, discord_state, size=5, starts_at=soon.isoformat(), reminder_minutes=30)
    url = f"/api/raid-signups/{signup['id']}"
    for someone, status in ((1, "going"), (2, "late"), (3, "tentative"), (4, "absent")):
        await _answer(member_client, signup["id"], someone, status=status)
    assert await _due(member_client) == [], "not yet"

    await member_client.patch(url, json={"reminder_minutes": 60})
    assert await _due(member_client) == [], "picking a reminder that's already too late sends none"
    sooner = {"starts_at": (soon - timedelta(minutes=20)).isoformat(), "reminder_minutes": 30}
    await member_client.patch(url, json=sooner)
    assert await _due(member_client) == [("reminder", ["1", "2"])], "the raid moved to start sooner"
    assert await _due(member_client) == []
    await member_client.patch(url, json=sooner | {"title": "Same time"})
    assert await _due(member_client) == [], "saving again without a new time doesn't ping again"

    await member_client.patch(url, json={"starts_at": (soon + timedelta(hours=1)).isoformat()})
    assert await _due(member_client) == [], "a later raid is reminded about later"


@pytest.mark.parametrize("too_late", ["cancelled", "started", "nobody"])
async def test_no_reminder_for_a_raid_that_is_off_begun_or_empty(
    member_client: AsyncTestClient[Litestar],
    discord_state: dict,
    db_sessionmaker: async_sessionmaker[AsyncSession],
    too_late: str,
):
    signup = await _make(member_client, discord_state, reminder_minutes=30)
    if too_late != "nobody":
        await _answer(member_client, signup["id"], 1)
    if too_late == "cancelled":
        await member_client.patch(f"/api/raid-signups/{signup['id']}", json={"cancelled": True})
    minutes = -1 if too_late == "started" else 10
    async with db_sessionmaker() as session:
        now = datetime.now(UTC)
        await session.execute(update(RaidSignup).values(starts_at=now + timedelta(minutes=minutes), remind_at=now))
        await session.commit()
    assert await _due(member_client) == []


async def test_a_repeating_raid_gets_its_next_signup_and_a_fresh_sheet_when_it_ends(
    member_client: AsyncTestClient[Litestar], discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
):
    await _report(member_client)
    await login_as(member_client, discord_state, discord_id=MANAGER)
    start = (datetime.now(UTC) + timedelta(hours=4)).replace(microsecond=0)
    sheet = {"raid": "hyjal-summit", "title": "Hyjal", "starts_at": start.isoformat(), "reserves_per_player": 3}
    sheet |= {"locks_at": (start - timedelta(hours=1)).isoformat(), "hard_reserves": [278208]}
    code = (await member_client.post("/api/softres", json=sheet)).json()["code"]
    entry = {"character": "Legs", "wow_class": "paladin", "items": [278209]}
    await member_client.put(f"/api/softres/{code}/entry", json=entry)
    body = _signup(loot="softres", softres_code=code, starts_at=start.isoformat(), reminder_minutes=60)
    body |= {"repeat_days": 7, "timezone": "UTC", "max_tanks": 2, "max_healers": 5}
    signup = (await member_client.post("/api/raid-signups", json=body)).json()
    await _answer(member_client, signup["id"], 1)

    begun = start - timedelta(hours=5)
    await _move_start(db_sessionmaker, begun)
    await _due(member_client)
    assert len((await member_client.get("/api/raid-signups/mine")).json()) == 1, "it hasn't ended yet"
    ended = begun - timedelta(hours=4)
    await _move_start(db_sessionmaker, ended)
    for _ in range(2):
        await _due(member_client)
    old, new = (await member_client.get("/api/raid-signups/mine")).json()
    assert (old["id"], old["repeat_days"]) == (signup["id"], 0)
    assert datetime.fromisoformat(new["starts_at"]) == ended + timedelta(days=7)
    kept = ("title", "raid", "loot", "size", "max_tanks", "max_healers", "max_dps", "leader_name", "server_id")
    assert {key: new[key] for key in kept} == {key: old[key] for key in kept}
    assert (new["repeat_days"], new["reminder_minutes"], new["people"]) == (7, 60, [])

    fresh = (await member_client.get(f"/api/softres/{new['softres_code']}")).json()
    assert new["softres_code"] != code
    assert (fresh["reserves_per_player"], fresh["hard_reserves"], fresh["entries"]) == (3, [278208], [])
    assert datetime.fromisoformat(fresh["starts_at"]) == ended + timedelta(days=7)
    again = await member_client.patch(f"/api/raid-signups/{old['id']}", json={"repeat_days": 7})
    assert again.status_code == 409, "the old one can't start a second series"
    pending = (await member_client.get(f"{SITE}/pending", headers=BOT)).json()
    assert new["id"] in [each["id"] for each in pending]


@pytest.mark.parametrize("stopped", [False, True])
async def test_cancelling_one_raid_keeps_the_next_unless_it_is_stopped(
    member_client: AsyncTestClient[Litestar],
    discord_state: dict,
    db_sessionmaker: async_sessionmaker[AsyncSession],
    *,
    stopped: bool,
):
    signup = await _make(member_client, discord_state, repeat_days=14, timezone="America/Chicago")
    url = f"/api/raid-signups/{signup['id']}"
    await member_client.patch(url, json={"cancelled": True})
    if stopped:
        assert (await member_client.patch(url, json={"repeat_days": 0})).status_code == 200
    await _move_start(db_sessionmaker, datetime.now(UTC) - timedelta(hours=4))
    await _due(member_client)
    mine = (await member_client.get("/api/raid-signups/mine")).json()
    assert [each["cancelled"] for each in mine] == ([True] if stopped else [True, False])


async def test_a_leader_who_lost_access_is_told_and_picks_up_once_it_is_back(
    member_client: AsyncTestClient[Litestar], discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
):
    await _report(member_client)
    await login_as(member_client, discord_state, discord_id=ORGANIZER, is_guild_member=False)
    body = _signup(repeat_days=7, timezone="America/Chicago")
    signup = (await member_client.post("/api/raid-signups", json=body)).json()
    await _move_start(db_sessionmaker, datetime.now(UTC) - timedelta(hours=4))
    await _report(member_client, organizers=[])
    await _due(member_client)
    seen = (await member_client.get(f"/api/raid-signups/{signup['id']}")).json()
    assert "can't post signups in that server any more" in seen["post_error"]
    await _report(member_client)
    await _due(member_client)
    old, new = (await member_client.get("/api/raid-signups/mine")).json()
    assert (old["post_error"], new["repeat_days"]) == (None, 7)


@pytest.mark.parametrize(
    ("days", "late_by", "expected"),
    [
        (7, timedelta(hours=4), datetime(2027, 3, 17, 1, tzinfo=UTC)),
        (14, timedelta(hours=4), datetime(2027, 3, 24, 1, tzinfo=UTC)),
        (7, timedelta(days=6), datetime(2027, 3, 17, 1, tzinfo=UTC)),
    ],
    ids=["a week", "two weeks", "the bot was away for days"],
)
async def test_a_repeated_raid_keeps_its_local_time_when_the_clocks_change(
    member_client: AsyncTestClient[Litestar],
    discord_state: dict,
    db_sessionmaker: async_sessionmaker[AsyncSession],
    days: int,
    late_by: timedelta,
    expected: datetime,
):
    """8 PM in Chicago is 02:00 UTC before March 14, 2027, and 01:00 after."""
    await _make(member_client, discord_state, repeat_days=days, timezone="America/Chicago")
    start = datetime(2027, 3, 10, 2, tzinfo=UTC)
    await _move_start(db_sessionmaker, start)
    async with db_sessionmaker() as session:
        now = start + late_by
        await session.execute(update(DiscordServer).values(seen_at=now))
        await RaidSignupsService(session=session)._make_repeats(SoftresService(session=session), now=now)
        await session.commit()
        starts = list(await session.scalars(select(RaidSignup.starts_at).order_by(RaidSignup.starts_at)))
        assert starts == [start, expected]
        assert list(await session.scalars(select(SoftresSheet.id))) == []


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
    assert (await member_client.post(f"{SITE}/due")).status_code == 401
    assert (await member_client.get(f"/api/raid-signups/{uuid4()}")).status_code == 404


async def test_deleting_an_account_takes_its_signups_and_answers_along(
    member_client: AsyncTestClient[Litestar],
    discord_state: dict,
    db_sessionmaker: async_sessionmaker[AsyncSession],
):
    signup = await _make(member_client, discord_state)
    await login_as(member_client, discord_state, discord_id=ORGANIZER)
    kept = (await member_client.post("/api/raid-signups", json=_signup())).json()
    for each, leader in ((signup, MANAGER), (kept, ORGANIZER)):
        await _answer(member_client, each["id"], MANAGER)
        await _answer(member_client, each["id"], STRANGER)
        helpers = {"people": [{"id": str(helper), "name": "x"} for helper in (MANAGER, STRANGER, 9)]}
        url = f"{SITE}/{each['id']}/assistants/as/{leader}"
        assert (await member_client.put(url, json=helpers, headers=BOT)).status_code == 200

    await login_as(member_client, discord_state, discord_id=MANAGER)
    assert (await member_client.delete("/api/me")).status_code == 204
    async with db_sessionmaker() as session:
        assert [str(signup_id) for signup_id in await session.scalars(select(RaidSignup.id))] == [kept["id"]]
        assert list(await session.scalars(select(RaidSignupEntry.discord_id))) == [STRANGER]
        assert set(await session.scalars(select(RaidSignupAssistant.discord_id))) == {STRANGER, 9}
        assert len(set(await session.scalars(select(RaidSignupAssistant.signup_id)))) == 1
