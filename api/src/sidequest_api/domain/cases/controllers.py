"""Moderation Cases endpoints."""

from typing import Annotated

from litestar import Controller, get, patch, post, put
from litestar.di import NamedDependency, Provide
from litestar.openapi.datastructures import ResponseSpec
from litestar.params import JSONBody, Parameter

from sidequest_api.domain.cases.dependencies import provide_cases_service
from sidequest_api.domain.cases.services import CasesService, case_to_schema, cases_to_schemas
from sidequest_api.lib.openapi import GuildIdPath
from sidequest_common.schemas import CaseTranscript, ModCaseCreate, ModCaseSchema, ModCaseUpdate


class CasesController(Controller):
    """``/api/guilds/{guild_id:int}/cases``."""

    path = "/cases"
    tags = ["Moderation cases"]
    dependencies = {"cases_service": Provide(provide_cases_service)}

    @post(
        "/",
        operation_id="CreateCase",
        status_code=201,
        summary="Create a moderation case",
        description="Records a moderation action. The API assigns the case number. A `report` needs "
        "reporter_id and is opened automatically; a `response` needs user_id, moderator_id and report_number "
        "and is opened automatically too, joining that report's incident if it has one; every other action "
        "needs user_id and moderator_id.",
        response_description="The created case.",
        responses={409: ResponseSpec(None, description="Too many concurrent writers; could not assign a case number.")},
    )
    async def create_case(
        self,
        guild_id: GuildIdPath,
        data: JSONBody[ModCaseCreate],
        cases_service: NamedDependency[CasesService],
    ) -> ModCaseSchema:
        case = await cases_service.create_case(guild_id, data)
        return await case_to_schema(cases_service.repository.session, case)

    @get(
        "/",
        operation_id="ListCases",
        summary="List moderation cases",
        description="Returns the guild's moderation cases, newest first. Pass user_id to filter to one member.",
        response_description="A page of moderation cases.",
    )
    async def list_cases(
        self,
        guild_id: GuildIdPath,
        cases_service: NamedDependency[CasesService],
        user_id: Annotated[int | None, Parameter(description="Only return cases for this Discord user ID.")] = None,
        limit: Annotated[int, Parameter(description="The maximum number of cases to return.", ge=1, le=100)] = 25,
        offset: Annotated[int, Parameter(description="The number of leading cases to skip.", ge=0)] = 0,
    ) -> list[ModCaseSchema]:
        cases = await cases_service.list_cases(guild_id, user_id=user_id, limit=limit, offset=offset)
        return await cases_to_schemas(cases_service.repository.session, cases)

    @get(
        "/{case_number:int}",
        operation_id="GetCase",
        summary="Get a moderation case",
        description="Returns one moderation case by its case number.",
        response_description="The case.",
        responses={404: ResponseSpec(None, description="No case with that number exists in the guild.")},
    )
    async def get_case(
        self,
        guild_id: GuildIdPath,
        case_number: Annotated[int, Parameter(description="The case's guild-scoped case number.")],
        cases_service: NamedDependency[CasesService],
    ) -> ModCaseSchema:
        case = await cases_service.get_case(guild_id, case_number)
        return await case_to_schema(cases_service.repository.session, case)

    @patch(
        "/{case_number:int}",
        operation_id="UpdateCase",
        summary="Update a moderation case",
        description="Edits a case: reason or moderator_id on any case; status, resolution, and thread_id only on "
        "a report or response (400 otherwise).",
        response_description="The updated case.",
        responses={
            400: ResponseSpec(
                None, description="status, resolution, or thread_id set on a non-report, non-response case."
            ),
            404: ResponseSpec(None, description="No case with that number exists in the guild."),
        },
    )
    async def update_case(
        self,
        guild_id: GuildIdPath,
        case_number: Annotated[int, Parameter(description="The case's guild-scoped case number.")],
        data: JSONBody[ModCaseUpdate],
        cases_service: NamedDependency[CasesService],
    ) -> ModCaseSchema:
        case = await cases_service.update_case(guild_id, case_number, data)
        return await case_to_schema(cases_service.repository.session, case)

    @put(
        "/{case_number:int}/transcript",
        operation_id="ReplaceCaseTranscript",
        status_code=204,
        summary="Save a case's thread transcript",
        description="Replaces every message saved for a report or response case's thread with the given list, "
        "oldest first. Marks the case's incident stale, if it has one, so the bot refreshes the incident's post.",
        response_description="The transcript was saved.",
        responses={
            400: ResponseSpec(None, description="The case is not a report or response, so it has no thread."),
            404: ResponseSpec(None, description="No case with that number exists in the guild."),
        },
    )
    async def replace_transcript(
        self,
        guild_id: GuildIdPath,
        case_number: Annotated[int, Parameter(description="The case's guild-scoped case number.")],
        data: JSONBody[CaseTranscript],
        cases_service: NamedDependency[CasesService],
    ) -> None:
        await cases_service.replace_transcript(guild_id, case_number, data)
