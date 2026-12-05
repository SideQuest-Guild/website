"""Moderation case service."""

from typing import TYPE_CHECKING

from advanced_alchemy.exceptions import IntegrityError
from advanced_alchemy.repository import SQLAlchemyAsyncRepository
from advanced_alchemy.service import SQLAlchemyAsyncRepositoryService
from litestar.exceptions import HTTPException, NotFoundException
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: TC002

from sidequest_common.models import ModCase, ModCaseMessage, ModIncident
from sidequest_common.schemas import THREAD_CASE_ACTIONS, ModCaseSchema

if TYPE_CHECKING:
    from uuid import UUID

    from sidequest_common.schemas import CaseTranscript, ModCaseCreate, ModCaseUpdate

REPORT_ONLY_FIELDS = frozenset({"status", "resolution", "thread_id"})

MAX_CASE_NUMBER_RETRIES = 5


async def incident_numbers(session: AsyncSession, incident_ids: set[UUID]) -> dict[UUID, int]:
    """``{incident_id: incident_number}`` for the given ids, for filling ``ModCaseSchema.incident_number``."""
    if not incident_ids:
        return {}
    statement = select(ModIncident.id, ModIncident.incident_number).where(ModIncident.id.in_(incident_ids))
    return dict((await session.execute(statement)).tuples().all())


async def cases_to_schemas(session: AsyncSession, cases: list[ModCase]) -> list[ModCaseSchema]:
    """Converts ``ModCase`` rows to ``ModCaseSchema``, resolving each case's ``incident_number`` in one query."""
    numbers = await incident_numbers(session, {case.incident_id for case in cases if case.incident_id is not None})
    return [
        ModCaseSchema(
            guild_id=case.guild_id,
            case_number=case.case_number,
            action=case.action,
            user_id=case.user_id,
            moderator_id=case.moderator_id,
            reason=case.reason,
            duration_seconds=case.duration_seconds,
            created_at=case.created_at,
            reporter_id=case.reporter_id,
            status=case.status,
            thread_id=case.thread_id,
            resolution=case.resolution,
            report_number=case.report_number,
            incident_number=numbers.get(case.incident_id) if case.incident_id is not None else None,
        )
        for case in cases
    ]


async def case_to_schema(session: AsyncSession, case: ModCase) -> ModCaseSchema:
    """Converts one ``ModCase`` to its schema. See ``cases_to_schemas`` for the batch form."""
    return (await cases_to_schemas(session, [case]))[0]


class CasesRepository(SQLAlchemyAsyncRepository[ModCase]):
    """ModCase persistence."""

    model_type = ModCase


class CasesService(SQLAlchemyAsyncRepositoryService[ModCase]):
    """Records and queries moderation cases, assigning sequential per-guild case numbers."""

    repository_type = CasesRepository

    async def create_case(self, guild_id: int, data: ModCaseCreate) -> ModCase:
        """Record a new case. Retries the number assignment if a concurrent writer wins the race.

        A case whose ``report_number`` points at a report already in an incident joins that incident too.
        """
        incident_id = (
            await self._incident_id_for_report(guild_id, data.report_number) if data.report_number is not None else None
        )
        for _ in range(MAX_CASE_NUMBER_RETRIES):
            case_number = await self._next_case_number(guild_id)
            case_data = data.model_dump()
            if data.action in THREAD_CASE_ACTIONS:
                case_data["status"] = "open"
            case = ModCase(guild_id=guild_id, case_number=case_number, incident_id=incident_id, **case_data)
            try:
                case = await self.create(case, auto_commit=True)
            except IntegrityError:
                await self.repository.session.rollback()
                continue
            if incident_id is not None:
                await self._mark_incident_stale(incident_id)
            return case
        msg = "Could not assign a case number; too many concurrent writers"
        raise HTTPException(status_code=409, detail=msg)

    async def _incident_id_for_report(self, guild_id: int, report_number: int) -> UUID | None:
        session = self.repository.session
        statement = select(ModCase.incident_id).where(
            ModCase.guild_id == guild_id, ModCase.case_number == report_number
        )
        return (await session.execute(statement)).scalar_one_or_none()

    async def _mark_incident_stale(self, incident_id: UUID) -> None:
        session = self.repository.session
        incident = await session.get(ModIncident, incident_id)
        if incident is not None:
            incident.post_stale = True
            await session.commit()

    async def _next_case_number(self, guild_id: int) -> int:
        session = self.repository.session
        result = await session.execute(select(func.max(ModCase.case_number)).where(ModCase.guild_id == guild_id))
        current_max = result.scalar()
        return (current_max or 0) + 1

    async def list_cases(
        self, guild_id: int, *, user_id: int | None = None, limit: int = 25, offset: int = 0
    ) -> list[ModCase]:
        """Cases for ``guild_id``, newest first, optionally only for ``user_id``."""
        session = self.repository.session
        statement = select(ModCase).where(ModCase.guild_id == guild_id)
        if user_id is not None:
            statement = statement.where(ModCase.user_id == user_id)
        statement = statement.order_by(ModCase.case_number.desc()).limit(limit).offset(offset)
        return list((await session.execute(statement)).scalars().all())

    async def get_case(self, guild_id: int, case_number: int) -> ModCase:
        """One case; raises NotFoundException if it doesn't exist."""
        case = await self.get_one_or_none(guild_id=guild_id, case_number=case_number)
        if case is None:
            msg = f"No case #{case_number} in guild {guild_id}"
            raise NotFoundException(msg)
        return case

    async def update_case(self, guild_id: int, case_number: int, data: ModCaseUpdate) -> ModCase:
        """Apply the fields present in ``data``.

        ``reason`` and ``moderator_id`` apply to any case; ``status``, ``resolution``, and ``thread_id`` only
        apply to a report or response (400 otherwise).
        """
        case = await self.get_case(guild_id, case_number)
        changes = data.model_dump(exclude_unset=True)
        if REPORT_ONLY_FIELDS & changes.keys() and case.action not in THREAD_CASE_ACTIONS:
            msg = "status, resolution, and thread_id can only be set on a report or response case"
            raise HTTPException(status_code=400, detail=msg)
        for field, value in changes.items():
            setattr(case, field, value)
        return await self.update(case, auto_commit=True)

    async def replace_transcript(self, guild_id: int, case_number: int, data: CaseTranscript) -> None:
        """Replaces the case's saved transcript. Report and response cases only (400 otherwise).

        Marks the case's incident stale, if it has one, so the bot refreshes the incident's post.
        """
        case = await self.get_case(guild_id, case_number)
        if case.action not in THREAD_CASE_ACTIONS:
            msg = "Only report and response cases can have a saved transcript"
            raise HTTPException(status_code=400, detail=msg)
        session = self.repository.session
        await session.execute(delete(ModCaseMessage).where(ModCaseMessage.case_id == case.id))
        session.add_all(
            [
                ModCaseMessage(
                    case_id=case.id,
                    message_id=message.message_id,
                    author_id=message.author_id,
                    author_name=message.author_name,
                    content=message.content,
                    attachments=message.attachments,
                    posted_at=message.posted_at,
                )
                for message in data.messages
            ]
        )
        if case.incident_id is not None:
            incident = await session.get(ModIncident, case.incident_id)
            if incident is not None:
                incident.post_stale = True
        await session.commit()
