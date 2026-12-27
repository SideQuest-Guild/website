"""Herald publication, privacy, and contest boundaries through the real routes."""

import base64
import json
from datetime import datetime, timedelta

from sidequest_api.domain.weekly import schemas, services
from sidequest_api.domain.weekly.handbook import LESSONS
from sidequest_common.models import HeraldEntry, Member
from tests.conftest import GUILD_ID, TEST_API_KEY
from tests.unit.api.conftest import OFFICER_ROLE_ID, login_as

BOT = f"/api/guilds/{GUILD_ID}/weekly"
NEWS = "/api/weekly"
MONDAY = datetime(2026, 3, 2, 18, tzinfo=services.CENTRAL)


async def test_tavern_runs_without_an_editor_and_only_rewards_published_writers(
    member_client, discord_state, monkeypatch
):
    monkeypatch.setattr(services, "now", lambda: MONDAY)
    headers = {"X-API-Key": TEST_API_KEY}
    week = (await member_client.post(f"{BOT}/dispatch", headers=headers)).json()["issue"]["week"]
    for n in range(5):
        await login_as(member_client, discord_state, discord_id=50 + n, username=f"Writer{n}")
        response = await member_client.post(
            f"{NEWS}/entries", json={"week": week, "kind": "quip", "value": f"Story {n}"}
        )
        assert response.status_code == 201
    monkeypatch.setattr(services, "now", lambda: MONDAY + timedelta(days=7))
    result = (await member_client.post(f"{BOT}/dispatch", headers=headers)).json()
    column = result["issue"]["sections"][0]
    assert column["title"] == "Overheard at the Tavern"
    assert [line["text"] for line in column["lines"]] == [f"Story {n} — Writer{n}" for n in range(4)]
    assert {r["discord_id"] for r in result["rewards"] if r["title"] == "Correspondent"} == {"50", "51", "52", "53"}


async def test_early_tavern_print_keeps_credit_without_reprinting_next_week(db_sessionmaker, monkeypatch):
    from importlib import import_module

    from sidequest_common.models import HeraldEntry, Member

    launch = datetime(2026, 12, 21, 18, tzinfo=services.CENTRAL)
    monkeypatch.setattr(services, "now", lambda: launch)
    migration = import_module("sidequest_api.lib.migrations.versions.64b37a2c6c8e_print_launch_tavern_note")

    def print_note(conn):
        monkeypatch.setattr(migration.op, "get_bind", lambda: conn)
        migration.upgrade()
        migration.upgrade()

    async with db_sessionmaker() as session:
        first = (await services.dispatch(session, GUILD_ID)).issue
        assert first is not None
        editor = 489485360645275650
        session.add_all(
            [
                Member(id=1, discord_id=editor, username="Coffee (Legs)", is_guild_member=True),
                Member(id=2, discord_id=43, username="Other", is_guild_member=True),
            ]
        )
        await session.flush()
        session.add_all(
            [
                HeraldEntry(week=first.week, member_id=1, kind="quip", value="Shoes @home |T"),
                HeraldEntry(week=first.week, member_id=1, kind="spotlight", value="Private letter"),
                HeraldEntry(week=first.week, member_id=2, kind="quip", value="Next Monday"),
            ]
        )
        await session.flush()
        await (await session.connection()).run_sync(print_note)
        session.expire_all()
        current = await services.latest_issue(session)
        assert current is not None
        assert current["revision"] == first.revision + 1
        assert current["sections"][0]["lines"] == [{"text": "Shoes @\u200bhome ¦T — Coffee (Legs)", "url": ""}]
        assert "Private letter" not in str(current)
        monkeypatch.setattr(services, "now", lambda: launch + timedelta(days=7))
        second = await services.dispatch(session, GUILD_ID)
        assert second.issue is not None
        assert "Shoes" not in second.issue.model_dump_json()
        assert "Next Monday" in second.issue.model_dump_json()
        assert {r.discord_id for r in second.rewards if r.title == "Correspondent"} == {str(editor), "43"}


async def test_midweek_launch_posts_once_and_stays_on_monday_schedule(client, monkeypatch):
    monkeypatch.setattr(services, "now", lambda: MONDAY + timedelta(hours=20))
    launch = (await client.post(f"{BOT}/dispatch")).json()["issue"]
    assert launch["number"] == 1
    assert launch["week"] == "2026-03-02"
    assert (await client.get(NEWS)).json()["issue"] == launch
    assert (await client.post(f"{BOT}/dispatch")).json()["issue"] == launch
    receipt = {"week": launch["week"], "message_id": "42", "preview": False}
    assert (await client.post(f"{BOT}/ack", json=receipt)).status_code == 204
    assert (await client.post(f"{BOT}/dispatch")).json() == {
        "issue": None,
        "preview": None,
        "rewards": [],
        "correction": None,
    }
    monkeypatch.setattr(services, "now", lambda: MONDAY + timedelta(days=7, minutes=-1))
    assert (await client.post(f"{BOT}/dispatch")).json()["issue"] is None
    monkeypatch.setattr(services, "now", lambda: MONDAY + timedelta(days=7))
    next_issue = (await client.post(f"{BOT}/dispatch")).json()["issue"]
    assert next_issue["number"] == 2
    assert next_issue["week"] == "2026-03-09"


async def test_paper_rolls_over_once_across_dst(client, monkeypatch):
    monkeypatch.setattr(services, "now", lambda: MONDAY)
    assert (await client.get(NEWS)).json()["issue"] is None
    assert (await client.post(f"/api/guilds/{GUILD_ID + 1}/weekly/dispatch")).status_code == 404
    source = {
        "url": "https://example.org/update",
        "published_at": MONDAY.isoformat(),
        "text": "New cost",
        "category": "Professions",
    }
    updates = [source, source] + [
        dict(source, category=category, text=f"{category} update")
        for category in ("Classes", "Dungeons", "Raids", "Blue posts")
    ]
    assert (await client.post(f"{BOT}/changes", json={"changes": updates})).status_code == 204
    first = (await client.post(f"{BOT}/dispatch")).json()["issue"]
    assert first["week"] == "2026-03-02"
    assert first["number"] == 1
    assert "New cost" not in str(first)
    assert (await client.post(f"{BOT}/dispatch")).json()["issue"] == first
    assert (
        await client.post(f"{BOT}/ack", json={"week": first["week"], "message_id": "42", "preview": False})
    ).status_code == 204
    monkeypatch.setattr(services, "now", lambda: MONDAY + timedelta(days=6))
    queue = (await client.post(f"{BOT}/dispatch")).json()
    assert queue["issue"] is None
    assert queue["preview"]["week"] == "2026-03-09"
    assert (await client.get(f"{NEWS}?week=2026-03-09")).status_code == 404
    receipt = {"week": "2026-03-09", "message_id": "41", "preview": True}
    assert (await client.post(f"{BOT}/ack", json=receipt)).status_code == 204
    assert (await client.post(f"{BOT}/dispatch")).json()["preview"] is None
    monkeypatch.setattr(services, "now", lambda: MONDAY + timedelta(days=7))
    second = (await client.post(f"{BOT}/dispatch")).json()["issue"]
    assert second["number"] == 2
    assert str(second).count("New cost") == 1
    assert {entry["category"] for entry in updates} <= {s["title"] for s in second["sections"]}
    assert (await client.get(f"{NEWS}?week=2026-03-02")).json()["issue"] == first
    client.headers.pop("X-API-Key")
    assert (await client.post(f"{BOT}/dispatch")).status_code == 401
    assert (await client.get(NEWS)).json()["issue"] == second


async def test_reader_and_officer_boundaries(member_client, discord_state, monkeypatch):
    client = member_client
    monkeypatch.setattr(services, "now", lambda: MONDAY)
    assert (await client.get(f"{NEWS}/desk")).status_code == 401
    await login_as(client, discord_state, discord_id=11, roles=[OFFICER_ROLE_ID])
    draft = (await client.get(f"{NEWS}/desk")).json()["draft"]
    draft.update(image="https://example.org/photo.jpg", answer="Stormwind", headline="Launch", prize="5 gold")
    assert (await client.put(f"{NEWS}/desk", json=draft)).status_code == 400
    draft["clue"] = "Name this city."
    assert (await client.put(f"{NEWS}/desk", json=draft)).json()["preview"]["headline"] == "Launch"
    monkeypatch.setattr(services, "now", lambda: MONDAY + timedelta(days=7))
    headers = {"X-API-Key": TEST_API_KEY}
    response = await client.post(f"{BOT}/dispatch", headers=headers)
    assert response.status_code == 200, response.text
    issue = response.json()["issue"]
    assert issue["headline"] == "Launch"
    export = (await client.get("/api/epgp/game-import")).json()["payload"]
    imported = json.loads(base64.b64decode(export.removeprefix("SQI1:")))
    assert imported["herald"] == issue
    assert "Stormwind" not in (await client.get(NEWS)).text
    assert (await client.put(f"{NEWS}/desk", json=draft)).status_code == 400
    await login_as(client, discord_state, discord_id=12, username="Rook")
    assert (await client.get(f"{NEWS}/desk")).status_code == 403

    async def enter(kind, value):
        return await client.post(f"{NEWS}/entries", json={"week": issue["week"], "kind": kind, "value": value})

    assert (await enter("photo", "javascript:alert(1)")).status_code == 400
    assert (await enter("giveaway", "")).status_code == 400
    assert (await enter("spotlight", "A letter for officer review")).status_code == 201
    assert "A letter for officer review" not in (await client.get(NEWS)).text
    assert "hunt" in (await enter("hunt", "  stormWind ")).json()["correct"]
    assert "hunt" in (await enter("hunt", "Darnassus")).json()["correct"]
    _, quiz, solution = LESSONS[0]
    answer = issue["quiz"]["choices"].index(quiz.choices[solution])
    assert "quiz" not in (await enter("quiz", str((answer + 1) % 3))).json()["correct"]
    assert "quiz" not in (await enter("quiz", str(answer))).json()["correct"]
    monkeypatch.setattr(services, "now", lambda: MONDAY + timedelta(days=14, hours=-18))
    assert (await enter("read", "")).status_code == 400
    monkeypatch.setattr(services, "now", lambda: MONDAY + timedelta(days=14))
    queue = (await client.post(f"{BOT}/dispatch", headers=headers)).json()
    assert "Rook won 5 gold" in str(queue["issue"])
    assert queue["rewards"] == [{"discord_id": "12", "title": "Cartographer"}]
    assert "A letter for officer review" not in str(queue)


async def test_removal_after_preview_excludes_a_discord_member_at_press_time(db_sessionmaker, monkeypatch):
    monkeypatch.setattr(services, "now", lambda: MONDAY)
    async with db_sessionmaker() as session:
        first = (await services.dispatch(session, GUILD_ID)).issue
        assert first is not None
        member = Member(discord_id=42, username="Former", is_guild_member=True)
        session.add(member)
        await session.flush()
        quip = HeraldEntry(week=first.week, member_id=member.id, kind="quip", value="At the tavern")
        session.add_all([quip, HeraldEntry(week=first.week, member_id=member.id, kind="quiz", value="1", correct=True)])
        await session.flush()
        draft = (await services.desk(session, GUILD_ID)).draft
        draft.quip_ids = [quip.id]
        preview = await services.desk(session, GUILD_ID, draft)
        assert "At the tavern" in preview.preview.model_dump_json()
        member.roster_removed_at = MONDAY + timedelta(days=1)
        await session.flush()
        monkeypatch.setattr(services, "now", lambda: MONDAY + timedelta(days=7))
        result = await services.dispatch(session, GUILD_ID)
        assert result.issue is not None
        assert result.issue.number == 2
        assert "At the tavern" not in result.issue.model_dump_json()
        assert "Former won" not in result.issue.model_dump_json()
        assert not result.rewards


async def test_corrected_issue_targets_original_message_until_acknowledged(db_sessionmaker, monkeypatch):
    monkeypatch.setattr(services, "now", lambda: MONDAY)
    async with db_sessionmaker() as session:
        first = (await services.dispatch(session, GUILD_ID)).issue
        assert first is not None
        ack = schemas.Ack(week=first.week, message_id="777", preview=False)
        await services.ack(session, ack)
        row = await services._edition(session, first.week)
        assert row.issue is not None
        row.issue = {**row.issue, "revision": 3, "headline": "Corrected"}
        await session.flush()
        for stale in [ack, ack.model_copy(update={"message_id": "888", "revision": 3})]:
            await services.ack(session, stale)
            queue = await services.dispatch(session, GUILD_ID)
            assert queue.issue is None
            assert queue.correction is not None
            assert queue.correction.message_id == "777"
            assert queue.correction.issue.headline == "Corrected"
        await services.ack(session, ack.model_copy(update={"revision": 3}))
        await session.flush()
        assert (await services.dispatch(session, GUILD_ID)).correction is None


async def test_tavern_publishes_only_the_officers_picks(member_client, discord_state, monkeypatch):
    client = member_client
    monkeypatch.setattr(services, "now", lambda: MONDAY)
    headers = {"X-API-Key": TEST_API_KEY}
    week = (await client.post(f"{BOT}/dispatch", headers=headers)).json()["issue"]["week"]

    async def send(value, kind="quip"):
        return await client.post(f"{NEWS}/entries", json={"week": week, "kind": kind, "value": value})

    await login_as(client, discord_state, discord_id=31, username="Rook")
    assert (await send(" ")).status_code == 400
    assert (await send("x" * 161)).status_code == 400
    assert (await send("The tree  won.\n@everyone |T")).status_code == 201
    await send("A duplicate")
    await send("Private letter", "spotlight")
    await login_as(client, discord_state, discord_id=32, username="Pip")
    await send("Not for print")
    assert "The tree" not in (await client.get(NEWS)).text
    await login_as(client, discord_state, discord_id=33, roles=[OFFICER_ROLE_ID])
    desk = (await client.get(f"{NEWS}/desk")).json()
    quip, letter, other = desk["contributions"]
    assert quip["value"] == "The tree won. @everyone |T"
    draft = desk["draft"]
    for ids in ([letter["id"]], [other["id"]] * 5):
        assert (await client.put(f"{NEWS}/desk", json={**draft, "quip_ids": ids})).status_code == 400
    skipped = (await client.put(f"{NEWS}/desk", json={**draft, "skip_tavern": True})).json()
    assert "Overheard at the Tavern" not in str(skipped["preview"])
    draft["quip_ids"] = [quip["id"]]
    saved = (await client.put(f"{NEWS}/desk", json=draft)).json()
    assert "Not for print" not in str(saved["preview"])
    assert "The tree" not in (await client.get(NEWS)).text
    monkeypatch.setattr(services, "now", lambda: MONDAY + timedelta(days=7))
    result = (await client.post(f"{BOT}/dispatch", headers=headers)).json()
    column = result["issue"]["sections"][0]
    assert column == saved["preview"]["sections"][0]
    assert column["title"] == "Overheard at the Tavern"
    assert [line["text"] for line in column["lines"]] == ["The tree won. @\u200beveryone ¦T — Rook"]
    assert result["rewards"] == [{"discord_id": "31", "title": "Correspondent"}]
    assert "Not for print" not in str(result)
    assert (await client.get(NEWS)).json()["issue"] == result["issue"]
    export = (await client.get("/api/epgp/game-import")).json()["payload"]
    assert json.loads(base64.b64decode(export.removeprefix("SQI1:")))["herald"] == result["issue"]
