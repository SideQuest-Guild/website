"""GM console schemas: member management, moderation cases, and the merged activity log.

See ``local://gm-console-contract.md``.
"""

from datetime import datetime  # pydantic needs it at runtime
from typing import Literal
from uuid import UUID  # pydantic needs it at runtime

from pydantic import BaseModel, ConfigDict, Field

from sidequest_common.schemas.moderation import INCIDENT_NOTES_MAX_LENGTH, INCIDENT_TITLE_MAX_LENGTH


class RoleTag(BaseModel):
    """A Discord role, as last reported by the bot's ``PUT /api/guilds/{guild_id}/roles``."""

    id: str
    name: str
    color: str | None = Field(description="#rrggbb hex color, or None when the role has no color set.")


class GmMember(BaseModel):
    """One member as shown in the GM console's member list/detail."""

    id: int
    discord_id: str
    username: str
    display_name: str
    avatar_url: str | None
    roles: list[RoleTag]
    is_guild_member: bool
    is_officer: bool
    is_gm: bool
    roster_confirmed_at: datetime | None
    battletag: str | None
    battlenet_linked_at: datetime | None
    first_seen_at: datetime
    last_login_at: datetime | None
    signup_count: int
    case_count: int
    level: int | None


class GmSignup(BaseModel):
    """One of a member's event sign-ups, as shown on their GM console detail page."""

    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)

    event_id: UUID
    title: str
    kind: str
    starts_at: datetime
    event_status: str
    status: str
    character: str | None
    wow_class: str | None = Field(alias="class")
    role: str | None
    comment: str | None


class GmCase(BaseModel):
    """One moderation case, with Discord ids resolved to display names when known on the site."""

    case_number: int
    action: str
    user_id: str | None
    user_name: str | None
    moderator_id: str | None
    moderator_name: str | None
    reason: str | None
    duration_seconds: int | None
    created_at: datetime
    reporter_id: str | None = None
    reporter_name: str | None = None
    status: Literal["open", "closed"] | None = None
    resolution: str | None = None
    report_number: int | None = None
    thread_url: str | None = None
    incident_number: int | None = None
    """The incident this case belongs to, if any."""
    has_transcript: bool = False
    """Whether the case's report/response thread has a saved transcript."""


class GmTranscriptAttachment(BaseModel):
    """One attachment on a transcript message."""

    filename: str
    content_type: str | None
    size: int | None
    """Bytes, when known (attachments saved before the site kept copies don't have it)."""
    url: str
    """The site's own copy (``/api/gm/case-attachments/{id}``) when ``kept``; otherwise Discord's link, which
    expires."""
    kept: bool


class GmTranscriptEdit(BaseModel):
    """An earlier version of an edited message."""

    content: str
    at: datetime
    """When this version was posted or last edited."""


class GmTranscriptMessage(BaseModel):
    """One message from a report or response thread, with every earlier version and whether it was deleted."""

    message_id: str
    author_id: str
    author_name: str
    content: str
    """The latest text (the text when it was deleted, for a deleted message)."""
    posted_at: datetime
    edited_at: datetime | None
    deleted_at: datetime | None
    edits: list[GmTranscriptEdit]
    """Earlier versions, oldest first."""
    attachments: list[GmTranscriptAttachment]


class GmIncidentSummary(BaseModel):
    """One incident as listed on the GM console's incidents panel."""

    incident_number: int
    title: str
    status: Literal["open", "closed"]
    notes: str | None
    created_at: datetime
    updated_at: datetime
    case_count: int
    people: list[str]
    """Display names of everyone involved, in the order their case appears, deduplicated."""


class GmIncidentDetail(BaseModel):
    """One incident with every case in it, oldest first."""

    incident_number: int
    title: str
    status: Literal["open", "closed"]
    notes: str | None
    created_by: int | None
    created_at: datetime
    updated_at: datetime
    cases: list[GmCase]


class GmIncidentCreate(BaseModel):
    """Body for ``POST /api/gm/incidents``: a new incident holding ``case_numbers`` and their linked cases."""

    title: str = Field(min_length=1, max_length=INCIDENT_TITLE_MAX_LENGTH)
    case_numbers: list[int] = Field(min_length=1, max_length=50)


class GmIncidentUpdate(BaseModel):
    """Body for ``PATCH /api/gm/incidents/{incident_number}``; only the fields sent change."""

    title: str | None = Field(default=None, min_length=1, max_length=INCIDENT_TITLE_MAX_LENGTH)
    status: Literal["open", "closed"] | None = None
    notes: str | None = Field(default=None, max_length=INCIDENT_NOTES_MAX_LENGTH)


class GmIncidentCaseLink(BaseModel):
    """Body for ``POST /api/gm/incidents/{incident_number}/cases``: add a case and its linked cases."""

    case_number: int = Field(ge=1)


class GmMemberDetail(BaseModel):
    """A member's full GM console profile."""

    member: GmMember
    signups: list[GmSignup]
    cases: list[GmCase]
    xp: int | None
    message_count: int | None


class LogActor(BaseModel):
    """Who performed a logged action, when known (officer-sourced entries only)."""

    display_name: str
    avatar_url: str | None


class LogEntry(BaseModel):
    """One row of the GM console's unified activity log."""

    id: str
    at: datetime
    kind: str
    actor: LogActor | None
    summary: str
    detail: str | None
    member_id: int | None
    event_id: UUID | None
    case_number: int | None


class LogPage(BaseModel):
    """A page of the activity log, newest first."""

    entries: list[LogEntry]
    next_before: datetime | None


class GmCaseReasonUpdate(BaseModel):
    """Body for ``PATCH /api/gm/cases/{case_number}``."""

    reason: str = Field(min_length=1, max_length=1000)
