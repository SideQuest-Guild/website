"""Incident service: groups related moderation cases under one incident number."""

from __future__ import annotations

from typing import TYPE_CHECKING

from advanced_alchemy.exceptions import IntegrityError
from advanced_alchemy.repository import SQLAlchemyAsyncRepository
from advanced_alchemy.service import SQLAlchemyAsyncRepositoryService
from litestar.exceptions import HTTPException, NotFoundException
from sqlalchemy import func, select

from sidequest_common.models import ModCase, ModIncident
from sidequest_common.schemas import CaseAction

if TYPE_CHECKING:
    from typing import Literal
    from uuid import UUID

    from sidequest_common.schemas import IncidentCreate, IncidentPostAck, IncidentUpdate

MAX_INCIDENT_NUMBER_RETRIES = 5


class IncidentsRepository(SQLAlchemyAsyncRepository[ModIncident]):
    """ModIncident persistence."""

    model_type = ModIncident


class IncidentsService(SQLAlchemyAsyncRepositoryService[ModIncident]):
    """Creates and edits incidents, and links/unlinks the cases grouped under them."""

    repository_type = IncidentsRepository

    async def create_incident(self, guild_id: int, data: IncidentCreate) -> ModIncident:
        """Create a new incident holding ``data.case_numbers`` and every case linked to each of them.

        404 if a case number doesn't exist; 409 if one is already in a different incident.
        """
        cases = await self._resolve_cases_to_link(guild_id, data.case_numbers, target_incident_id=None)
        for _ in range(MAX_INCIDENT_NUMBER_RETRIES):
            incident_number = await self._next_incident_number(guild_id)
            incident = ModIncident(
                guild_id=guild_id, incident_number=incident_number, title=data.title, created_by=data.created_by
            )
            try:
                incident = await self.create(incident, auto_commit=True)
            except IntegrityError:
                await self.repository.session.rollback()
                continue
            for case in cases:
                case.incident_id = incident.id
            incident.post_stale = True
            await self.repository.session.commit()
            return incident
        msg = "Could not assign an incident number; too many concurrent writers"
        raise HTTPException(status_code=409, detail=msg)

    async def _next_incident_number(self, guild_id: int) -> int:
        session = self.repository.session
        statement = select(func.max(ModIncident.incident_number)).where(ModIncident.guild_id == guild_id)
        current_max = (await session.execute(statement)).scalar()
        return (current_max or 0) + 1

    async def list_incidents(
        self, guild_id: int, *, status: Literal["open", "closed"] | None = None, limit: int = 25, offset: int = 0
    ) -> list[ModIncident]:
        """Incidents for ``guild_id``, newest first, optionally only ``status``."""
        session = self.repository.session
        statement = select(ModIncident).where(ModIncident.guild_id == guild_id)
        if status is not None:
            statement = statement.where(ModIncident.status == status)
        statement = statement.order_by(ModIncident.incident_number.desc()).limit(limit).offset(offset)
        return list((await session.execute(statement)).scalars().all())

    async def list_stale_posts(self, guild_id: int) -> list[ModIncident]:
        """Incidents whose ``#moderator-only`` post needs posting or re-editing."""
        session = self.repository.session
        statement = select(ModIncident).where(ModIncident.guild_id == guild_id, ModIncident.post_stale.is_(True))
        return list((await session.execute(statement)).scalars().all())

    async def get_incident(self, guild_id: int, incident_number: int) -> ModIncident:
        """One incident; raises NotFoundException if it doesn't exist."""
        incident = await self.get_one_or_none(guild_id=guild_id, incident_number=incident_number)
        if incident is None:
            msg = f"No incident #{incident_number} in guild {guild_id}"
            raise NotFoundException(msg)
        return incident

    async def cases_for(self, incident: ModIncident) -> list[ModCase]:
        """The incident's cases, oldest first."""
        session = self.repository.session
        statement = select(ModCase).where(ModCase.incident_id == incident.id).order_by(ModCase.case_number.asc())
        return list((await session.execute(statement)).scalars().all())

    async def update_incident(self, guild_id: int, incident_number: int, data: IncidentUpdate) -> ModIncident:
        """Apply the fields present in ``data`` and mark the incident's post stale."""
        incident = await self.get_incident(guild_id, incident_number)
        changes = data.model_dump(exclude_unset=True)
        for field, value in changes.items():
            setattr(incident, field, value)
        incident.post_stale = True
        return await self.update(incident, auto_commit=True)

    async def add_case(self, guild_id: int, incident_number: int, case_number: int) -> ModIncident:
        """Adds ``case_number`` (and every case linked to it) to the incident. Idempotent for cases already in it.

        404 if the case doesn't exist; 409 if it's already in a different incident.
        """
        incident = await self.get_incident(guild_id, incident_number)
        cases = await self._resolve_cases_to_link(guild_id, [case_number], target_incident_id=incident.id)
        for case in cases:
            case.incident_id = incident.id
        incident.post_stale = True
        await self.repository.session.commit()
        return incident

    async def remove_case(self, guild_id: int, incident_number: int, case_number: int) -> ModIncident:
        """Removes just ``case_number`` from the incident. 404 if it isn't in it."""
        incident = await self.get_incident(guild_id, incident_number)
        case = await self._get_case_or_404(guild_id, case_number)
        if case.incident_id != incident.id:
            msg = f"Case #{case_number} is not in incident #{incident_number}"
            raise NotFoundException(msg)
        case.incident_id = None
        incident.post_stale = True
        await self.repository.session.commit()
        return incident

    async def ack_post(self, guild_id: int, incident_number: int, data: IncidentPostAck) -> None:
        """Records where the bot posted or edited the incident's post, and clears the stale flag."""
        incident = await self.get_incident(guild_id, incident_number)
        incident.post_channel_id = data.channel_id
        incident.post_message_id = data.message_id
        incident.post_stale = False
        await self.update(incident, auto_commit=True)

    # --- Case linking ------------------------------------------------------------------------------------------

    async def _get_case_or_404(self, guild_id: int, case_number: int) -> ModCase:
        session = self.repository.session
        statement = select(ModCase).where(ModCase.guild_id == guild_id, ModCase.case_number == case_number)
        case = (await session.execute(statement)).scalar_one_or_none()
        if case is None:
            msg = f"No case #{case_number} in guild {guild_id}"
            raise NotFoundException(msg)
        return case

    async def _linked_case_numbers(self, guild_id: int, case: ModCase) -> set[int]:
        """A report brings every case whose ``report_number`` is it.

        Any other case with a ``report_number`` brings that report and its linked cases.
        """
        if case.action == CaseAction.REPORT:
            report_number = case.case_number
        elif case.report_number is not None:
            report_number = case.report_number
        else:
            return set()
        session = self.repository.session
        statement = select(ModCase.case_number).where(
            ModCase.guild_id == guild_id, ModCase.report_number == report_number
        )
        linked = set((await session.execute(statement)).scalars().all())
        linked.add(report_number)
        return linked

    async def _resolve_cases_to_link(
        self, guild_id: int, seed_case_numbers: list[int], *, target_incident_id: UUID | None
    ) -> list[ModCase]:
        """Expands ``seed_case_numbers`` to every case they link to.

        404s unknown numbers, 409s a case already in a different incident than ``target_incident_id``.
        """
        case_numbers: set[int] = set()
        for number in seed_case_numbers:
            case = await self._get_case_or_404(guild_id, number)
            case_numbers.add(case.case_number)
            case_numbers.update(await self._linked_case_numbers(guild_id, case))
        session = self.repository.session
        cases = []
        for number in sorted(case_numbers):
            case = await self._get_case_or_404(guild_id, number)
            if case.incident_id is not None and case.incident_id != target_incident_id:
                other = await session.get(ModIncident, case.incident_id)
                other_number = other.incident_number if other is not None else "?"
                msg = f"Case #{case.case_number} is already in incident #{other_number}"
                raise HTTPException(status_code=409, detail=msg)
            cases.append(case)
        return cases
