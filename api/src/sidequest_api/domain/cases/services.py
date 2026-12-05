"""Moderation case service."""

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from advanced_alchemy.exceptions import IntegrityError
from advanced_alchemy.repository import SQLAlchemyAsyncRepository
from advanced_alchemy.service import SQLAlchemyAsyncRepositoryService
from litestar.exceptions import HTTPException, NotFoundException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: TC002

from sidequest_common.models import ModCase, ModCaseAttachment, ModCaseMessage, ModIncident
from sidequest_common.schemas import (
    ATTACHMENT_MAX_BYTES,
    THREAD_CASE_ACTIONS,
    CaseAttachmentRef,
    CaseAttachmentsWanted,
    ModCaseSchema,
)

if TYPE_CHECKING:
    from uuid import UUID

    from sidequest_common.schemas import CaseMessageIn, CaseTranscript, ModCaseCreate, ModCaseUpdate

REPORT_ONLY_FIELDS = frozenset({"status", "resolution", "thread_id"})

MAX_CASE_NUMBER_RETRIES = 5

_NOT_A_THREAD_CASE = "Only report and response cases have a thread"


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
            user_name=case.user_name,
            moderator_name=case.moderator_name,
            reporter_name=case.reporter_name,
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

        ``reason`` and ``moderator_id``/``moderator_name`` apply to any case; ``status``, ``resolution``, and
        ``thread_id`` only apply to a report or response (400 otherwise).
        """
        case = await self.get_case(guild_id, case_number)
        changes = data.model_dump(exclude_unset=True)
        if REPORT_ONLY_FIELDS & changes.keys() and case.action not in THREAD_CASE_ACTIONS:
            msg = "status, resolution, and thread_id can only be set on a report or response case"
            raise HTTPException(status_code=400, detail=msg)
        for field, value in changes.items():
            setattr(case, field, value)
        return await self.update(case, auto_commit=True)

    # --- Thread messages -------------------------------------------------------------------------------------------

    def _require_thread_case(self, case: ModCase) -> None:
        if case.action not in THREAD_CASE_ACTIONS:
            raise HTTPException(status_code=400, detail=_NOT_A_THREAD_CASE)

    async def _message_row(self, case_id: UUID, message_id: int) -> ModCaseMessage | None:
        statement = select(ModCaseMessage).where(
            ModCaseMessage.case_id == case_id, ModCaseMessage.message_id == message_id
        )
        return (await self.repository.session.execute(statement)).scalar_one_or_none()

    async def _upsert_attachments(self, session: AsyncSession, row: ModCaseMessage, message: CaseMessageIn) -> None:
        if not message.attachments:
            return
        statement = select(ModCaseAttachment.attachment_id).where(ModCaseAttachment.message_row_id == row.id)
        existing_ids = set((await session.execute(statement)).scalars().all())
        for attachment in message.attachments:
            if attachment.attachment_id in existing_ids:
                continue
            session.add(
                ModCaseAttachment(
                    message_row_id=row.id,
                    attachment_id=attachment.attachment_id,
                    filename=attachment.filename,
                    content_type=attachment.content_type,
                    size=attachment.size,
                    source_url=attachment.url,
                    data=None,
                )
            )

    async def _upsert_message(self, session: AsyncSession, case: ModCase, message: CaseMessageIn) -> ModCaseMessage:
        """Insert or refresh one message, recording an edit entry when its content changed. See the contract."""
        row = await self._message_row(case.id, message.message_id)
        if row is None:
            row = ModCaseMessage(
                case_id=case.id,
                message_id=message.message_id,
                author_id=message.author_id,
                author_name=message.author_name,
                content=message.content,
                posted_at=message.posted_at,
                edited_at=message.edited_at,
            )
            session.add(row)
            await session.flush()
        else:
            row.author_name = message.author_name
            if message.content != row.content:
                prior_at = row.edited_at or row.posted_at
                row.edits = [*row.edits, {"content": row.content, "at": prior_at.isoformat()}]
                row.content = message.content
                row.edited_at = message.edited_at or datetime.now(UTC)
        await self._upsert_attachments(session, row, message)
        return row

    async def _wanted_for_message_row(self, session: AsyncSession, row: ModCaseMessage) -> list[CaseAttachmentRef]:
        statement = select(ModCaseAttachment.attachment_id).where(
            ModCaseAttachment.message_row_id == row.id,
            ModCaseAttachment.data.is_(None),
            ModCaseAttachment.size <= ATTACHMENT_MAX_BYTES,
        )
        attachment_ids = (await session.execute(statement)).scalars().all()
        message_id = row.message_id
        return [
            CaseAttachmentRef(message_id=message_id, attachment_id=attachment_id) for attachment_id in attachment_ids
        ]

    async def _wanted_for_case(self, session: AsyncSession, case_id: UUID) -> list[CaseAttachmentRef]:
        statement = (
            select(ModCaseMessage.message_id, ModCaseAttachment.attachment_id)
            .join(ModCaseAttachment, ModCaseAttachment.message_row_id == ModCaseMessage.id)
            .where(
                ModCaseMessage.case_id == case_id,
                ModCaseAttachment.data.is_(None),
                ModCaseAttachment.size <= ATTACHMENT_MAX_BYTES,
            )
        )
        rows = (await session.execute(statement)).tuples().all()
        return [
            CaseAttachmentRef(message_id=message_id, attachment_id=attachment_id) for message_id, attachment_id in rows
        ]

    async def upsert_message(
        self, guild_id: int, case_number: int, message_id: int, data: CaseMessageIn
    ) -> CaseAttachmentsWanted:
        """Insert or refresh one thread message as it's posted, edited, or read. See the contract for the rules."""
        if data.message_id != message_id:
            msg = "message_id in the body must match the path"
            raise HTTPException(status_code=400, detail=msg)
        case = await self.get_case(guild_id, case_number)
        self._require_thread_case(case)
        session = self.repository.session
        row = await self._upsert_message(session, case, data)
        await session.commit()
        return CaseAttachmentsWanted(wanted=await self._wanted_for_message_row(session, row))

    async def delete_message(self, guild_id: int, case_number: int, message_id: int) -> None:
        """Marks a recorded message deleted (content kept). 404 if it was never recorded."""
        case = await self.get_case(guild_id, case_number)
        self._require_thread_case(case)
        session = self.repository.session
        row = await self._message_row(case.id, message_id)
        if row is None:
            msg = f"No message {message_id} recorded for case #{case_number}"
            raise NotFoundException(msg)
        if row.deleted_at is None:
            row.deleted_at = datetime.now(UTC)
            await session.commit()

    async def upload_attachment(
        self, guild_id: int, case_number: int, message_id: int, attachment_id: int, data: bytes
    ) -> None:
        """Stores an attachment's bytes. 404 for an unknown case, message, or attachment."""
        case = await self.get_case(guild_id, case_number)
        self._require_thread_case(case)
        session = self.repository.session
        row = await self._message_row(case.id, message_id)
        if row is None:
            msg = f"No message {message_id} recorded for case #{case_number}"
            raise NotFoundException(msg)
        statement = select(ModCaseAttachment).where(
            ModCaseAttachment.message_row_id == row.id, ModCaseAttachment.attachment_id == attachment_id
        )
        attachment = (await session.execute(statement)).scalar_one_or_none()
        if attachment is None:
            msg = f"No attachment {attachment_id} on message {message_id}"
            raise NotFoundException(msg)
        attachment.data = data
        attachment.size = len(data)
        await session.commit()

    async def merge_transcript(self, guild_id: int, case_number: int, data: CaseTranscript) -> CaseAttachmentsWanted:
        """Merges a thread's messages into what's recorded, never replacing it. See the contract for the rules.

        Marks the case's incident stale, if it has one, so the bot refreshes the incident's post.
        """
        case = await self.get_case(guild_id, case_number)
        self._require_thread_case(case)
        session = self.repository.session
        incoming_ids = {message.message_id for message in data.messages}
        for message in data.messages:
            await self._upsert_message(session, case, message)
        statement = select(ModCaseMessage).where(ModCaseMessage.case_id == case.id)
        existing_rows = (await session.execute(statement)).scalars().all()
        now = datetime.now(UTC)
        for row in existing_rows:
            if row.message_id not in incoming_ids and row.deleted_at is None:
                row.deleted_at = now
        if case.incident_id is not None:
            incident = await session.get(ModIncident, case.incident_id)
            if incident is not None:
                incident.post_stale = True
        await session.commit()
        return CaseAttachmentsWanted(wanted=await self._wanted_for_case(session, case.id))
