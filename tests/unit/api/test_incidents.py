"""HTTP-level tests for incidents (``/api/guilds/{guild_id}/incidents``) and case transcripts."""

from typing import TYPE_CHECKING

from sidequest_common.schemas import CaseAction, IncidentSchema, ModCaseSchema
from tests.conftest import GUILD_ID

if TYPE_CHECKING:
    from httpx import Response
    from litestar import Litestar
    from litestar.testing import AsyncTestClient


def _report(reporter_id: int = 777, user_id: int | None = 100, reason: str = "trouble in general chat") -> dict:
    body: dict = {"action": CaseAction.REPORT.value, "reporter_id": reporter_id, "reason": reason}
    if user_id is not None:
        body["user_id"] = user_id
    return body


async def _create_report(client: AsyncTestClient[Litestar], **overrides: object) -> ModCaseSchema:
    response = await client.post(f"/api/guilds/{GUILD_ID}/cases", json={**_report(), **overrides})
    assert response.status_code == 201, response.text
    return ModCaseSchema.model_validate(response.json())


async def _create_response(
    client: AsyncTestClient[Litestar], *, report_number: int, user_id: int = 100
) -> ModCaseSchema:
    body = {
        "action": CaseAction.RESPONSE.value,
        "user_id": user_id,
        "moderator_id": 999,
        "report_number": report_number,
    }
    response = await client.post(f"/api/guilds/{GUILD_ID}/cases", json=body)
    assert response.status_code == 201, response.text
    return ModCaseSchema.model_validate(response.json())


async def _create_warn(client: AsyncTestClient[Litestar], *, user_id: int = 100) -> ModCaseSchema:
    body = {"action": CaseAction.WARN.value, "user_id": user_id, "moderator_id": 999, "reason": "spam"}
    response = await client.post(f"/api/guilds/{GUILD_ID}/cases", json=body)
    assert response.status_code == 201, response.text
    return ModCaseSchema.model_validate(response.json())


async def _create_incident(
    client: AsyncTestClient[Litestar], *, case_numbers: list[int], title: str = "Incident"
) -> Response:
    return await client.post(f"/api/guilds/{GUILD_ID}/incidents", json={"title": title, "case_numbers": case_numbers})


# --- Linked-case expansion ------------------------------------------------------------------------------------------


async def test_creating_incident_from_a_report_brings_its_responses(client: AsyncTestClient[Litestar]) -> None:
    report = await _create_report(client)
    response_case = await _create_response(client, report_number=report.case_number)

    created = await _create_incident(client, case_numbers=[report.case_number])
    assert created.status_code == 201, created.text
    incident = IncidentSchema.model_validate(created.json())

    case_numbers = {case.case_number for case in incident.cases}
    assert case_numbers == {report.case_number, response_case.case_number}


async def test_creating_incident_from_a_response_brings_its_report_and_other_responses(
    client: AsyncTestClient[Litestar],
) -> None:
    report = await _create_report(client)
    response_one = await _create_response(client, report_number=report.case_number, user_id=100)
    response_two = await _create_response(client, report_number=report.case_number, user_id=101)

    created = await _create_incident(client, case_numbers=[response_one.case_number])
    assert created.status_code == 201, created.text
    incident = IncidentSchema.model_validate(created.json())

    case_numbers = {case.case_number for case in incident.cases}
    assert case_numbers == {report.case_number, response_one.case_number, response_two.case_number}


# --- 409 rule --------------------------------------------------------------------------------------------------------


async def test_adding_a_case_already_in_a_different_incident_is_409(client: AsyncTestClient[Litestar]) -> None:
    report_one = await _create_report(client, reporter_id=1)
    report_two = await _create_report(client, reporter_id=2)
    first_incident = (await _create_incident(client, case_numbers=[report_one.case_number])).json()

    response = await _create_incident(client, case_numbers=[report_one.case_number, report_two.case_number])
    assert response.status_code == 409
    assert f"#{report_one.case_number}" in response.json()["detail"]
    assert f"#{first_incident['incident_number']}" in response.json()["detail"]


async def test_adding_already_linked_case_to_same_incident_is_idempotent(client: AsyncTestClient[Litestar]) -> None:
    report = await _create_report(client)
    incident = (await _create_incident(client, case_numbers=[report.case_number])).json()

    response = await client.post(
        f"/api/guilds/{GUILD_ID}/incidents/{incident['incident_number']}/cases",
        json={"case_number": report.case_number},
    )
    assert response.status_code == 201, response.text
    assert len(IncidentSchema.model_validate(response.json()).cases) == 1


# --- Incident inheritance on case create -------------------------------------------------------------------------


async def test_new_response_joins_its_reports_incident(client: AsyncTestClient[Litestar]) -> None:
    report = await _create_report(client)
    incident = (await _create_incident(client, case_numbers=[report.case_number])).json()

    response_case = await _create_response(client, report_number=report.case_number, user_id=200)
    assert response_case.incident_number == incident["incident_number"]

    fetched = await client.get(f"/api/guilds/{GUILD_ID}/incidents/{incident['incident_number']}")
    case_numbers = {case.case_number for case in IncidentSchema.model_validate(fetched.json()).cases}
    assert response_case.case_number in case_numbers


# --- Report-only fields allowed on response ------------------------------------------------------------------------


async def test_status_resolution_thread_id_allowed_on_response(client: AsyncTestClient[Litestar]) -> None:
    report = await _create_report(client)
    response_case = await _create_response(client, report_number=report.case_number)

    patched = await client.patch(
        f"/api/guilds/{GUILD_ID}/cases/{response_case.case_number}",
        json={"status": "closed", "resolution": "handled it", "thread_id": 555},
    )
    assert patched.status_code == 200, patched.text
    updated = ModCaseSchema.model_validate(patched.json())
    assert (updated.status, updated.resolution, updated.thread_id) == ("closed", "handled it", 555)


async def test_status_on_a_warn_case_is_still_400(client: AsyncTestClient[Litestar]) -> None:
    warn = await _create_warn(client)
    response = await client.patch(f"/api/guilds/{GUILD_ID}/cases/{warn.case_number}", json={"status": "closed"})
    assert response.status_code == 400


# --- Transcript ------------------------------------------------------------------------------------------------------


def _transcript_body() -> dict:
    return {
        "messages": [
            {
                "message_id": 1,
                "author_id": 42,
                "author_name": "Someone",
                "content": "hello",
                "attachments": [],
                "posted_at": "2026-11-28T00:00:00Z",
            },
            {
                "message_id": 2,
                "author_id": 43,
                "author_name": "Officer",
                "content": "got it",
                "attachments": [
                    {
                        "attachment_id": 9,
                        "filename": "a.png",
                        "content_type": "image/png",
                        "size": 100,
                        "url": "https://example.com/a.png",
                    }
                ],
                "posted_at": "2026-11-28T00:01:00Z",
            },
        ]
    }


async def test_transcript_merge_round_trips_and_marks_incident_stale(client: AsyncTestClient[Litestar]) -> None:
    report = await _create_report(client)
    incident = (await _create_incident(client, case_numbers=[report.case_number])).json()
    assert incident["cases"][0]["incident_number"] == incident["incident_number"]

    await client.post(
        f"/api/guilds/{GUILD_ID}/incidents/{incident['incident_number']}/post",
        json={
            "channel_id": 1,
            "message_id": 2,
        },
    )
    stale_before = await client.get(f"/api/guilds/{GUILD_ID}/incidents/stale-posts")
    assert stale_before.json() == []

    response = await client.put(
        f"/api/guilds/{GUILD_ID}/cases/{report.case_number}/transcript", json=_transcript_body()
    )
    assert response.status_code == 200
    assert response.json() == {"wanted": [{"message_id": 2, "attachment_id": 9}]}

    stale_after = await client.get(f"/api/guilds/{GUILD_ID}/incidents/stale-posts")
    assert [i["incident_number"] for i in stale_after.json()] == [incident["incident_number"]]


async def test_transcript_on_non_thread_case_is_400(client: AsyncTestClient[Litestar]) -> None:
    warn = await _create_warn(client)
    response = await client.put(f"/api/guilds/{GUILD_ID}/cases/{warn.case_number}/transcript", json=_transcript_body())
    assert response.status_code == 400


async def test_transcript_on_unknown_case_is_404(client: AsyncTestClient[Litestar]) -> None:
    response = await client.put(f"/api/guilds/{GUILD_ID}/cases/999/transcript", json=_transcript_body())
    assert response.status_code == 404


# --- Stale posts / ack round trip -------------------------------------------------------------------------------------


async def test_stale_posts_lists_new_incidents_and_ack_clears_it(client: AsyncTestClient[Litestar]) -> None:
    report = await _create_report(client)
    incident = (await _create_incident(client, case_numbers=[report.case_number])).json()

    stale = await client.get(f"/api/guilds/{GUILD_ID}/incidents/stale-posts")
    assert [i["incident_number"] for i in stale.json()] == [incident["incident_number"]]

    ack = await client.post(
        f"/api/guilds/{GUILD_ID}/incidents/{incident['incident_number']}/post",
        json={"channel_id": 111, "message_id": 222},
    )
    assert ack.status_code == 204

    stale_after = await client.get(f"/api/guilds/{GUILD_ID}/incidents/stale-posts")
    assert stale_after.json() == []

    fetched = await client.get(f"/api/guilds/{GUILD_ID}/incidents/{incident['incident_number']}")
    body = fetched.json()
    assert (body["post_channel_id"], body["post_message_id"]) == (111, 222)


async def test_unknown_incident_is_404(client: AsyncTestClient[Litestar]) -> None:
    response = await client.get(f"/api/guilds/{GUILD_ID}/incidents/999")
    assert response.status_code == 404


async def test_unknown_case_number_on_create_incident_is_404(client: AsyncTestClient[Litestar]) -> None:
    response = await _create_incident(client, case_numbers=[999])
    assert response.status_code == 404


async def test_remove_case_from_incident(client: AsyncTestClient[Litestar]) -> None:
    report = await _create_report(client)
    incident = (await _create_incident(client, case_numbers=[report.case_number])).json()

    response = await client.delete(
        f"/api/guilds/{GUILD_ID}/incidents/{incident['incident_number']}/cases/{report.case_number}"
    )
    assert response.status_code == 200, response.text
    assert IncidentSchema.model_validate(response.json()).cases == []

    missing = await client.delete(
        f"/api/guilds/{GUILD_ID}/incidents/{incident['incident_number']}/cases/{report.case_number}"
    )
    assert missing.status_code == 404
