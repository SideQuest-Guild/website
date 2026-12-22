"""Public editions, member entries, the officer's desk and the bot's publication outbox."""

from datetime import date
from typing import Annotated

from litestar import Controller, get, post, put
from litestar.di import NamedDependency
from litestar.exceptions import NotFoundException
from litestar.params import JSONBody, QueryParameter
from sqlalchemy.ext.asyncio import AsyncSession

from sidequest_api.domain.weekly import services
from sidequest_api.domain.weekly.schemas import Ack, Changes, Desk, Dispatch, Editorial, Entry, Newspaper, Participation
from sidequest_api.lib.openapi import SECURITY_SESSION, GuildIdPath
from sidequest_api.lib.website import SKIP_SESSION
from sidequest_common.models import Member
from sidequest_common.settings import WebSettings


class HeraldController(Controller):
    """Public paper with separate member and officer actions."""

    path = "/api/weekly"
    tags = ["Herald"]

    @get(
        opt=SKIP_SESSION,
        operation_id="ReadHerald",
        summary="Read the Herald",
        description="Select a published Monday or omit the date for the latest issue.",
        response_description="The public issue, archive and macros.",
    )
    async def read(
        self,
        db_session: NamedDependency[AsyncSession],
        week: Annotated[date | None, QueryParameter(description="Monday of the selected issue.")] = None,
    ) -> Newspaper:
        """Read the latest paper or a published issue by its Monday date."""
        return await services.read(db_session, week)

    @get(
        "/me",
        operation_id="HeraldParticipation",
        security=SECURITY_SESSION,
        summary="Check your entries",
        description="Members can see their own results for a week.",
        response_description="Your entries and titles.",
    )
    async def participation(
        self,
        db_session: NamedDependency[AsyncSession],
        current_member: NamedDependency[Member],
        week: Annotated[date, QueryParameter(description="Monday of the selected issue.")],
    ) -> Participation:
        """Show only the current reader's results and titles."""
        return await services.participation(db_session, current_member.id, week)

    @post(
        "/entries",
        operation_id="EnterHerald",
        security=SECURITY_SESSION,
        summary="Enter a weekly activity",
        description="Accepts one entry per activity and member until Monday at midnight Central.",
        response_description="Your results after entry.",
    )
    async def enter(
        self, db_session: NamedDependency[AsyncSession], current_member: NamedDependency[Member], data: JSONBody[Entry]
    ) -> Participation:
        """Enter one activity in the current edition."""
        return await services.enter(db_session, current_member.id, data)

    @get(
        "/desk",
        operation_id="PreviewHerald",
        security=SECURITY_SESSION,
        summary="Preview next week's issue",
        description="Officers can review next week's paper before publication.",
        response_description="The draft and submissions.",
    )
    async def preview(
        self,
        db_session: NamedDependency[AsyncSession],
        current_officer: NamedDependency[Member],
        web_settings: NamedDependency[WebSettings],
    ) -> Desk:
        """Preview the next paper and review contributions."""
        del current_officer
        return await services.desk(db_session, web_settings.GUILD_ID)

    @put(
        "/desk",
        operation_id="EditHerald",
        security=SECURITY_SESSION,
        summary="Edit the Herald",
        description="Officers can edit the upcoming issue until Monday at 6 pm Central.",
        response_description="The saved draft and preview.",
    )
    async def edit(
        self,
        db_session: NamedDependency[AsyncSession],
        current_officer: NamedDependency[Member],
        web_settings: NamedDependency[WebSettings],
        data: JSONBody[Editorial],
    ) -> Desk:
        """Save next Monday's editorial choices, without altering any published issue."""
        del current_officer
        return await services.desk(db_session, web_settings.GUILD_ID, data)


def _check(guild_id: int, settings: WebSettings) -> None:
    if guild_id != settings.GUILD_ID:
        raise NotFoundException


class HeraldBotController(Controller):
    """Bot-only feed, publication and delivery receipts."""

    path = "/weekly"
    tags = ["Herald"]

    @post(
        "/changes",
        status_code=204,
        operation_id="RecordHeraldChanges",
        summary="Collect Forever changes",
        description="Record dated, sourced changes from the bot's feed.",
        response_description="Source notes recorded.",
    )
    async def changes(
        self,
        guild_id: GuildIdPath,
        db_session: NamedDependency[AsyncSession],
        web_settings: NamedDependency[WebSettings],
        data: JSONBody[Changes],
    ) -> None:
        """Collect sourced Forever updates for the next issue."""
        _check(guild_id, web_settings)
        await services.ingest(db_session, data.changes)

    @post(
        "/dispatch",
        status_code=200,
        operation_id="DispatchHerald",
        summary="Check the publication queue",
        description="Seal a due edition and list pending posts for this server.",
        response_description="The bot's publication queue.",
    )
    async def dispatch(
        self,
        guild_id: GuildIdPath,
        db_session: NamedDependency[AsyncSession],
        web_settings: NamedDependency[WebSettings],
    ) -> Dispatch:
        """Publish on schedule and return the Discord deliveries that still need acknowledgement."""
        _check(guild_id, web_settings)
        return await services.dispatch(db_session, guild_id)

    @post(
        "/ack",
        status_code=204,
        operation_id="AcknowledgeHerald",
        summary="Confirm a Discord post",
        description="Record the message for one issue or officer preview.",
        response_description="Delivery recorded.",
    )
    async def ack(
        self,
        guild_id: GuildIdPath,
        db_session: NamedDependency[AsyncSession],
        web_settings: NamedDependency[WebSettings],
        data: JSONBody[Ack],
    ) -> None:
        """Record the Discord message for one preview or edition."""
        _check(guild_id, web_settings)
        await services.ack(db_session, data)
