"""Incidents endpoints: groups of related moderation cases."""

from typing import Annotated, Literal

from litestar import Controller, delete, get, patch, post
from litestar.di import NamedDependency, Provide
from litestar.openapi.datastructures import ResponseSpec
from litestar.params import JSONBody, Parameter

from sidequest_api.domain.cases.services import cases_to_schemas
from sidequest_api.domain.incidents.dependencies import provide_incidents_service
from sidequest_api.domain.incidents.services import IncidentsService
from sidequest_api.lib.openapi import GuildIdPath
from sidequest_common.models import ModIncident
from sidequest_common.schemas import IncidentCaseLink, IncidentCreate, IncidentPostAck, IncidentSchema, IncidentUpdate

CASE_NOT_FOUND = ResponseSpec(None, description="A case number named doesn't exist in the guild.")
INCIDENT_NOT_FOUND = ResponseSpec(None, description="No incident with that number exists in the guild.")
CASE_IN_ANOTHER_INCIDENT = ResponseSpec(
    None, description="A case named is already in a different incident, named in the response detail."
)


async def _to_schema(incident: ModIncident, incidents_service: IncidentsService) -> IncidentSchema:
    cases = await incidents_service.cases_for(incident)
    case_schemas = await cases_to_schemas(incidents_service.repository.session, cases)
    return IncidentSchema(
        guild_id=incident.guild_id,
        incident_number=incident.incident_number,
        title=incident.title,
        status=incident.status,
        notes=incident.notes,
        created_by=incident.created_by,
        created_at=incident.created_at,
        updated_at=incident.updated_at,
        post_channel_id=incident.post_channel_id,
        post_message_id=incident.post_message_id,
        cases=case_schemas,
    )


class IncidentsController(Controller):
    """``/api/guilds/{guild_id:int}/incidents``."""

    path = "/incidents"
    tags = ["Incidents"]
    dependencies = {"incidents_service": Provide(provide_incidents_service)}

    @post(
        "/",
        operation_id="CreateIncident",
        status_code=201,
        summary="Create an incident",
        description="Groups the given case numbers, and every case linked to each of them (a report's "
        "responses, or a response's report and its other responses), under a new incident.",
        response_description="The created incident, with every case in it.",
        responses={
            404: CASE_NOT_FOUND,
            409: ResponseSpec(
                None,
                description="A case named is already in a different incident, or too many concurrent writers "
                "could not assign an incident number.",
            ),
        },
    )
    async def create_incident(
        self,
        guild_id: GuildIdPath,
        data: JSONBody[IncidentCreate],
        incidents_service: NamedDependency[IncidentsService],
    ) -> IncidentSchema:
        incident = await incidents_service.create_incident(guild_id, data)
        return await _to_schema(incident, incidents_service)

    @get(
        "/",
        operation_id="ListIncidents",
        summary="List incidents",
        description="Returns the guild's incidents, newest first. Pass status to filter to open or closed ones.",
        response_description="A page of incidents, each with every case in it.",
    )
    async def list_incidents(
        self,
        guild_id: GuildIdPath,
        incidents_service: NamedDependency[IncidentsService],
        status: Annotated[Literal["open", "closed"] | None, Parameter(description="Only return this status.")] = None,
        limit: Annotated[int, Parameter(description="The maximum number of incidents to return.", ge=1, le=100)] = 25,
        offset: Annotated[int, Parameter(description="The number of leading incidents to skip.", ge=0)] = 0,
    ) -> list[IncidentSchema]:
        incidents = await incidents_service.list_incidents(guild_id, status=status, limit=limit, offset=offset)
        return [await _to_schema(incident, incidents_service) for incident in incidents]

    @get(
        "/stale-posts",
        operation_id="ListStaleIncidentPosts",
        summary="List incidents whose post needs refreshing",
        description="Returns every incident whose `#moderator-only` post needs posting or re-editing. The bot "
        "acks each one with `POST /incidents/{incident_number}/post` after posting or editing it.",
        response_description="The incidents with a stale post.",
    )
    async def list_stale_posts(
        self, guild_id: GuildIdPath, incidents_service: NamedDependency[IncidentsService]
    ) -> list[IncidentSchema]:
        incidents = await incidents_service.list_stale_posts(guild_id)
        return [await _to_schema(incident, incidents_service) for incident in incidents]

    @get(
        "/{incident_number:int}",
        operation_id="GetIncident",
        summary="Get an incident",
        description="Returns one incident by its incident number, with every case in it, oldest first.",
        response_description="The incident.",
        responses={404: INCIDENT_NOT_FOUND},
    )
    async def get_incident(
        self,
        guild_id: GuildIdPath,
        incident_number: Annotated[int, Parameter(description="The incident's guild-scoped number.")],
        incidents_service: NamedDependency[IncidentsService],
    ) -> IncidentSchema:
        incident = await incidents_service.get_incident(guild_id, incident_number)
        return await _to_schema(incident, incidents_service)

    @patch(
        "/{incident_number:int}",
        operation_id="UpdateIncident",
        summary="Edit an incident",
        description="Edits the incident's title, status, or notes, and marks its post stale.",
        response_description="The updated incident.",
        responses={404: INCIDENT_NOT_FOUND},
    )
    async def update_incident(
        self,
        guild_id: GuildIdPath,
        incident_number: Annotated[int, Parameter(description="The incident's guild-scoped number.")],
        data: JSONBody[IncidentUpdate],
        incidents_service: NamedDependency[IncidentsService],
    ) -> IncidentSchema:
        incident = await incidents_service.update_incident(guild_id, incident_number, data)
        return await _to_schema(incident, incidents_service)

    @post(
        "/{incident_number:int}/cases",
        operation_id="AddIncidentCase",
        summary="Add a case to an incident",
        description="Adds the given case (and every case linked to it) to the incident. Idempotent for a case "
        "already in this incident; marks the incident's post stale.",
        response_description="The updated incident.",
        responses={
            404: ResponseSpec(None, description="No case or incident with that number exists in the guild."),
            409: CASE_IN_ANOTHER_INCIDENT,
        },
    )
    async def add_case(
        self,
        guild_id: GuildIdPath,
        incident_number: Annotated[int, Parameter(description="The incident's guild-scoped number.")],
        data: JSONBody[IncidentCaseLink],
        incidents_service: NamedDependency[IncidentsService],
    ) -> IncidentSchema:
        incident = await incidents_service.add_case(guild_id, incident_number, data.case_number)
        return await _to_schema(incident, incidents_service)

    @delete(
        "/{incident_number:int}/cases/{case_number:int}",
        operation_id="RemoveIncidentCase",
        status_code=200,
        summary="Remove a case from an incident",
        description="Removes just the given case from the incident, and marks the incident's post stale.",
        response_description="The updated incident.",
        responses={404: ResponseSpec(None, description="No such incident, or the case isn't in it.")},
    )
    async def remove_case(
        self,
        guild_id: GuildIdPath,
        incident_number: Annotated[int, Parameter(description="The incident's guild-scoped number.")],
        case_number: Annotated[int, Parameter(description="The case's guild-scoped number.")],
        incidents_service: NamedDependency[IncidentsService],
    ) -> IncidentSchema:
        incident = await incidents_service.remove_case(guild_id, incident_number, case_number)
        return await _to_schema(incident, incidents_service)

    @post(
        "/{incident_number:int}/post",
        operation_id="AckIncidentPost",
        status_code=204,
        summary="Ack an incident's post",
        description="Records where the bot posted or edited the incident's post in `#moderator-only`, and "
        "clears the stale flag.",
        response_description="The post was acked.",
        responses={404: INCIDENT_NOT_FOUND},
    )
    async def ack_post(
        self,
        guild_id: GuildIdPath,
        incident_number: Annotated[int, Parameter(description="The incident's guild-scoped number.")],
        data: JSONBody[IncidentPostAck],
        incidents_service: NamedDependency[IncidentsService],
    ) -> None:
        await incidents_service.ack_post(guild_id, incident_number, data)
