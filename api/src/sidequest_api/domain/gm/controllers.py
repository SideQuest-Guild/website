"""GM-only console: member management detail, the unified activity log, and moderation case review/edit.

Gating is dependency-based (``current_gm``, registered app-wide in ``create_app``): declaring the parameter
resolves it, raising 401/403 before the handler body runs. See ``local://gm-console-contract.md``.
"""

from datetime import datetime
from email.message import Message
from typing import Annotated
from uuid import UUID

from litestar import Controller, Response, delete, get, patch, post
from litestar.di import NamedDependency, Provide
from litestar.params import JSONBody, Parameter, QueryParameter

from sidequest_api.domain.gm.dependencies import provide_gm_service
from sidequest_api.domain.gm.services import GmService
from sidequest_api.lib.officer_audit import record_officer_audit
from sidequest_api.lib.openapi import NOT_A_GM, NOT_SIGNED_IN, SECURITY_SESSION, ResponseSpec
from sidequest_common.models import Member
from sidequest_common.schemas import (
    GmCase,
    GmCaseReasonUpdate,
    GmIncidentCaseLink,
    GmIncidentCreate,
    GmIncidentDetail,
    GmIncidentSummary,
    GmIncidentUpdate,
    GmMember,
    GmMemberDetail,
    GmTranscriptMessage,
    LogPage,
)

INLINE_CONTENT_TYPES = frozenset({"image/png", "image/jpeg", "image/gif", "image/webp", "video/mp4", "video/webm"})


def _content_disposition_attachment(filename: str) -> str:
    """A safely-encoded ``Content-Disposition: attachment`` header value for ``filename``."""
    message = Message()
    message.add_header("Content-Disposition", "attachment", filename=filename)
    return message["Content-Disposition"]


DEFAULT_LOG_LIMIT = 50
MAX_LOG_LIMIT = 100


class GmController(Controller):
    """``/api/gm``."""

    path = "/api/gm"
    tags = ["GM console"]
    security = SECURITY_SESSION
    dependencies = {"gm_service": Provide(provide_gm_service)}

    @get(
        "/members",
        operation_id="ListGmMembers",
        summary="List members",
        description="Returns every signed-in member, Discord members first, then sorted by display name.",
        response_description="The members.",
        responses={401: NOT_SIGNED_IN, 403: NOT_A_GM},
    )
    async def list_members(
        self, current_gm: NamedDependency[Member], gm_service: NamedDependency[GmService]
    ) -> list[GmMember]:
        del current_gm
        return await gm_service.list_members()

    @get(
        "/members/{member_id:int}",
        operation_id="GetGmMemberDetail",
        summary="Get a member's detail",
        description="Returns one member's profile, event signups, and moderation cases.",
        response_description="The member's detail.",
        responses={
            401: NOT_SIGNED_IN,
            403: NOT_A_GM,
            404: ResponseSpec(None, description="Unknown member."),
        },
    )
    async def get_member_detail(
        self,
        member_id: Annotated[int, Parameter(description="The member's ID.")],
        current_gm: NamedDependency[Member],
        gm_service: NamedDependency[GmService],
    ) -> GmMemberDetail:
        del current_gm
        return await gm_service.get_member_detail(member_id)

    @get(
        "/log",
        operation_id="GetGmLog",
        summary="Get the activity log",
        description=(
            "Returns a merged activity log across event sign-ups, sign-ins, Battle.net links, officer actions, "
            "and moderation."
        ),
        response_description="A page of log entries, newest first.",
        responses={401: NOT_SIGNED_IN, 403: NOT_A_GM},
    )
    async def get_log(
        self,
        current_gm: NamedDependency[Member],
        gm_service: NamedDependency[GmService],
        kind: Annotated[list[str] | None, Parameter(description="Only return entries of these kinds.")] = None,
        before: Annotated[datetime | None, Parameter(description="Only return entries before this time.")] = None,
        limit: Annotated[int, QueryParameter(ge=1, le=MAX_LOG_LIMIT, description="Max entries to return.")] = (
            DEFAULT_LOG_LIMIT
        ),
    ) -> LogPage:
        del current_gm
        return await gm_service.get_log(kinds=kind, before=before, limit=limit)

    @get(
        "/cases",
        operation_id="ListGmCases",
        summary="List moderation cases",
        description="Returns site-guild moderation cases, newest first, optionally filtered to one user.",
        response_description="The moderation cases.",
        responses={401: NOT_SIGNED_IN, 403: NOT_A_GM},
    )
    async def list_cases(
        self,
        current_gm: NamedDependency[Member],
        gm_service: NamedDependency[GmService],
        user_id: Annotated[int | None, Parameter(description="Only list cases for this Discord user ID.")] = None,
    ) -> list[GmCase]:
        del current_gm
        return await gm_service.list_cases(user_id=user_id)

    @patch(
        "/cases/{case_number:int}",
        operation_id="UpdateGmCaseReason",
        summary="Edit a moderation case's reason",
        description="Edits a case's reason and writes a `case.edit` audit row.",
        response_description="The updated case.",
        responses={
            401: NOT_SIGNED_IN,
            403: NOT_A_GM,
            404: ResponseSpec(None, description="Unknown case."),
        },
    )
    async def update_case_reason(
        self,
        case_number: Annotated[int, Parameter(description="The case's number.")],
        data: JSONBody[GmCaseReasonUpdate],
        current_gm: NamedDependency[Member],
        gm_service: NamedDependency[GmService],
    ) -> GmCase:
        case = await gm_service.update_case_reason(case_number, data.reason)
        await record_officer_audit(
            gm_service.session,
            actor=current_gm,
            action="case.edit",
            subject_type="case",
            subject_id=str(case_number),
            summary=f"Edited the reason on case #{case_number}",
        )
        return case

    @get(
        "/cases/{case_number:int}/transcript",
        operation_id="GetGmCaseTranscript",
        summary="Get a case's saved transcript",
        description="Returns the messages recorded for a report or response case's thread, oldest first, as a "
        "live-captured and close-time merge: each message's current text, every earlier version if it was "
        "edited, and whether it was deleted. Never loads attachment bytes.",
        response_description="The saved messages, oldest first.",
        responses={401: NOT_SIGNED_IN, 403: NOT_A_GM, 404: ResponseSpec(None, description="Unknown case.")},
    )
    async def get_case_transcript(
        self,
        case_number: Annotated[int, Parameter(description="The case's number.")],
        current_gm: NamedDependency[Member],
        gm_service: NamedDependency[GmService],
    ) -> list[GmTranscriptMessage]:
        del current_gm
        return await gm_service.get_transcript(case_number)

    @get(
        "/case-attachments/{attachment_id:uuid}",
        operation_id="GetGmCaseAttachment",
        summary="Get a transcript attachment's bytes",
        description="Returns the site's own copy of one transcript message attachment. Images and short-form "
        "video are served inline with their stored Content-Type; everything else (SVG, HTML, PDF, unknown...) "
        "is served as `application/octet-stream` for download, never rendered.",
        response_description="The attachment's raw bytes.",
        responses={
            401: NOT_SIGNED_IN,
            403: NOT_A_GM,
            404: ResponseSpec(None, description="Unknown attachment, not yet uploaded, or not in the site guild."),
        },
    )
    async def get_case_attachment(
        self,
        attachment_id: Annotated[UUID, Parameter(description="The attachment's ID.")],
        current_gm: NamedDependency[Member],
        gm_service: NamedDependency[GmService],
    ) -> Response[bytes]:
        del current_gm
        attachment = await gm_service.get_attachment(attachment_id)
        assert attachment.data is not None  # noqa: S101 - get_attachment guarantees stored bytes or raises 404
        headers = {"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=3600"}
        content_type = attachment.content_type
        if content_type in INLINE_CONTENT_TYPES:
            headers["Content-Disposition"] = "inline"
            media_type = content_type
        else:
            media_type = "application/octet-stream"
            headers["Content-Disposition"] = _content_disposition_attachment(attachment.filename)
        return Response(content=attachment.data, media_type=media_type, headers=headers)

    @get(
        "/incidents",
        operation_id="ListGmIncidents",
        summary="List incidents",
        description="Returns site-guild incidents, newest first, each with its case count and who's involved.",
        response_description="The incidents.",
        responses={401: NOT_SIGNED_IN, 403: NOT_A_GM},
    )
    async def list_incidents(
        self, current_gm: NamedDependency[Member], gm_service: NamedDependency[GmService]
    ) -> list[GmIncidentSummary]:
        del current_gm
        return await gm_service.list_incidents()

    @get(
        "/incidents/{incident_number:int}",
        operation_id="GetGmIncident",
        summary="Get an incident",
        description="Returns one incident with every case in it, oldest first.",
        response_description="The incident.",
        responses={401: NOT_SIGNED_IN, 403: NOT_A_GM, 404: ResponseSpec(None, description="Unknown incident.")},
    )
    async def get_incident(
        self,
        incident_number: Annotated[int, Parameter(description="The incident's number.")],
        current_gm: NamedDependency[Member],
        gm_service: NamedDependency[GmService],
    ) -> GmIncidentDetail:
        del current_gm
        return await gm_service.get_incident_detail(incident_number)

    @post(
        "/incidents",
        operation_id="CreateGmIncident",
        status_code=201,
        summary="Create an incident",
        description="Groups the given case numbers, and every case linked to each of them, under a new "
        "incident, and writes an `incident.create` audit row.",
        response_description="The created incident.",
        responses={
            401: NOT_SIGNED_IN,
            403: NOT_A_GM,
            404: ResponseSpec(None, description="A case number named doesn't exist."),
            409: ResponseSpec(None, description="A case named is already in a different incident."),
        },
    )
    async def create_incident(
        self,
        data: JSONBody[GmIncidentCreate],
        current_gm: NamedDependency[Member],
        gm_service: NamedDependency[GmService],
    ) -> GmIncidentDetail:
        detail = await gm_service.create_incident(data, created_by=current_gm.discord_id)
        await record_officer_audit(
            gm_service.session,
            actor=current_gm,
            action="incident.create",
            subject_type="incident",
            subject_id=str(detail.incident_number),
            summary=f"Opened incident #{detail.incident_number}: {detail.title}",
        )
        return detail

    @patch(
        "/incidents/{incident_number:int}",
        operation_id="UpdateGmIncident",
        summary="Edit an incident",
        description="Edits the incident's title, status, or notes, and writes an `incident.edit` audit row.",
        response_description="The updated incident.",
        responses={401: NOT_SIGNED_IN, 403: NOT_A_GM, 404: ResponseSpec(None, description="Unknown incident.")},
    )
    async def update_incident(
        self,
        incident_number: Annotated[int, Parameter(description="The incident's number.")],
        data: JSONBody[GmIncidentUpdate],
        current_gm: NamedDependency[Member],
        gm_service: NamedDependency[GmService],
    ) -> GmIncidentDetail:
        detail = await gm_service.update_incident(incident_number, data)
        await record_officer_audit(
            gm_service.session,
            actor=current_gm,
            action="incident.edit",
            subject_type="incident",
            subject_id=str(incident_number),
            summary=f"Edited incident #{incident_number}",
        )
        return detail

    @post(
        "/incidents/{incident_number:int}/cases",
        operation_id="AddGmIncidentCase",
        summary="Add a case to an incident",
        description="Adds the given case, and every case linked to it, to the incident, and writes an "
        "`incident.add_case` audit row.",
        response_description="The updated incident.",
        responses={
            401: NOT_SIGNED_IN,
            403: NOT_A_GM,
            404: ResponseSpec(None, description="Unknown incident or case."),
            409: ResponseSpec(None, description="The case is already in a different incident."),
        },
    )
    async def add_incident_case(
        self,
        incident_number: Annotated[int, Parameter(description="The incident's number.")],
        data: JSONBody[GmIncidentCaseLink],
        current_gm: NamedDependency[Member],
        gm_service: NamedDependency[GmService],
    ) -> GmIncidentDetail:
        detail = await gm_service.add_incident_case(incident_number, data.case_number)
        await record_officer_audit(
            gm_service.session,
            actor=current_gm,
            action="incident.add_case",
            subject_type="incident",
            subject_id=str(incident_number),
            summary=f"Added case #{data.case_number} to incident #{incident_number}",
        )
        return detail

    @delete(
        "/incidents/{incident_number:int}/cases/{case_number:int}",
        operation_id="RemoveGmIncidentCase",
        status_code=200,
        summary="Remove a case from an incident",
        description="Removes just that case from the incident, and writes an `incident.remove_case` audit row.",
        response_description="The updated incident.",
        responses={
            401: NOT_SIGNED_IN,
            403: NOT_A_GM,
            404: ResponseSpec(None, description="Unknown incident, or the case isn't in it."),
        },
    )
    async def remove_incident_case(
        self,
        incident_number: Annotated[int, Parameter(description="The incident's number.")],
        case_number: Annotated[int, Parameter(description="The case's number.")],
        current_gm: NamedDependency[Member],
        gm_service: NamedDependency[GmService],
    ) -> GmIncidentDetail:
        detail = await gm_service.remove_incident_case(incident_number, case_number)
        await record_officer_audit(
            gm_service.session,
            actor=current_gm,
            action="incident.remove_case",
            subject_type="incident",
            subject_id=str(incident_number),
            summary=f"Removed case #{case_number} from incident #{incident_number}",
        )
        return detail
