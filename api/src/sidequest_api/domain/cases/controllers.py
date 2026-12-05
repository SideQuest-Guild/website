"""Moderation Cases endpoints."""

from typing import Annotated

from litestar import Controller, delete, get, patch, post, put
from litestar.di import NamedDependency, Provide
from litestar.openapi.datastructures import ResponseSpec
from litestar.params import JSONBody, Parameter, RawBody

from sidequest_api.domain.cases.dependencies import provide_cases_service
from sidequest_api.domain.cases.services import CasesService, case_to_schema, cases_to_schemas
from sidequest_api.lib.openapi import GuildIdPath
from sidequest_common.schemas import (
    ATTACHMENT_MAX_BYTES,
    CaseAttachmentsWanted,
    CaseMessageIn,
    CaseTranscript,
    ModCaseCreate,
    ModCaseSchema,
    ModCaseUpdate,
)

_NOT_A_THREAD_CASE = ResponseSpec(None, description="The case is not a report or response, so it has no thread.")
_UNKNOWN_CASE = ResponseSpec(None, description="No case with that number exists in the guild.")
_UNKNOWN_MESSAGE = ResponseSpec(None, description="No message with that id was ever recorded for the case.")
_UNKNOWN_ATTACHMENT = ResponseSpec(None, description="No attachment with that id was ever recorded for the message.")
_BODY_PATH_MISMATCH = ResponseSpec(
    None, description="The case is not a report or response, or the body's message_id does not match the path."
)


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
        responses={404: _UNKNOWN_CASE},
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
        description="Edits a case: reason or moderator_id/moderator_name on any case; status, resolution, and "
        "thread_id only on a report or response (400 otherwise).",
        response_description="The updated case.",
        responses={
            400: ResponseSpec(
                None, description="status, resolution, or thread_id set on a non-report, non-response case."
            ),
            404: _UNKNOWN_CASE,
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
        "/{case_number:int}/messages/{message_id:int}",
        operation_id="UpsertCaseMessage",
        summary="Record a thread message as it's posted, edited, or read",
        description="Upserts one message on a report or response case's thread: a new message is inserted; a "
        "known one has its author name refreshed, and, if its content changed, keeps the earlier text as an "
        "edit entry before the new content and edited_at are stored. New attachment ids get a metadata row "
        "(never removed). Does not mark the incident post stale; only the transcript merge does that.",
        response_description="Attachments on this message the site has no copy of yet, within the size cap.",
        responses={
            400: _BODY_PATH_MISMATCH,
            404: _UNKNOWN_CASE,
        },
    )
    async def upsert_message(
        self,
        guild_id: GuildIdPath,
        case_number: Annotated[int, Parameter(description="The case's guild-scoped case number.")],
        message_id: Annotated[int, Parameter(description="The Discord message id.")],
        data: JSONBody[CaseMessageIn],
        cases_service: NamedDependency[CasesService],
    ) -> CaseAttachmentsWanted:
        return await cases_service.upsert_message(guild_id, case_number, message_id, data)

    @delete(
        "/{case_number:int}/messages/{message_id:int}",
        operation_id="DeleteCaseMessage",
        status_code=204,
        summary="Mark a thread message deleted",
        description="Marks a recorded message deleted (its content is kept). 404 if it was never recorded.",
        response_description="The message was marked deleted.",
        responses={
            400: ResponseSpec(None, description="The case is not a report or response, so it has no thread."),
            404: _UNKNOWN_MESSAGE,
        },
    )
    async def delete_message(
        self,
        guild_id: GuildIdPath,
        case_number: Annotated[int, Parameter(description="The case's guild-scoped case number.")],
        message_id: Annotated[int, Parameter(description="The Discord message id.")],
        cases_service: NamedDependency[CasesService],
    ) -> None:
        await cases_service.delete_message(guild_id, case_number, message_id)

    @put(
        "/{case_number:int}/messages/{message_id:int}/attachments/{attachment_id:int}",
        operation_id="UploadCaseAttachment",
        status_code=204,
        request_max_body_size=ATTACHMENT_MAX_BYTES,
        summary="Upload a thread message attachment's bytes",
        description="Stores the raw bytes (any Content-Type) of a wanted attachment, up to 10 MiB. 404 for an "
        "unknown case, message, or attachment.",
        response_description="The attachment's bytes were stored.",
        responses={
            400: ResponseSpec(None, description="The case is not a report or response, so it has no thread."),
            404: _UNKNOWN_ATTACHMENT,
            413: ResponseSpec(None, description="The body is over 10 MiB."),
        },
    )
    async def upload_attachment(  # noqa: PLR0917 - every segment is a distinct path id the route needs
        self,
        guild_id: GuildIdPath,
        case_number: Annotated[int, Parameter(description="The case's guild-scoped case number.")],
        message_id: Annotated[int, Parameter(description="The Discord message id.")],
        attachment_id: Annotated[int, Parameter(description="The Discord attachment id.")],
        body: RawBody,
        cases_service: NamedDependency[CasesService],
    ) -> None:
        await cases_service.upload_attachment(guild_id, case_number, message_id, attachment_id, bytes(body))

    @put(
        "/{case_number:int}/transcript",
        operation_id="MergeCaseTranscript",
        summary="Merge a case's thread transcript",
        description="Merges the given messages, oldest first, into what was already recorded for a report or "
        "response case's thread, never replacing it: upserts every message as above, then marks every recorded "
        "message absent from the body deleted. Marks the case's incident stale, if it has one, so the bot "
        "refreshes the incident's post.",
        response_description="Attachments the site has no copy of yet, within the size cap.",
        responses={
            400: ResponseSpec(None, description="The case is not a report or response, so it has no thread."),
            404: _UNKNOWN_CASE,
        },
    )
    async def merge_transcript(
        self,
        guild_id: GuildIdPath,
        case_number: Annotated[int, Parameter(description="The case's guild-scoped case number.")],
        data: JSONBody[CaseTranscript],
        cases_service: NamedDependency[CasesService],
    ) -> CaseAttachmentsWanted:
        return await cases_service.merge_transcript(guild_id, case_number, data)
