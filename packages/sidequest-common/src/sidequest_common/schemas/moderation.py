"""Moderation case, incident and transcript schemas."""

from datetime import datetime  # pydantic needs it at runtime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

INCIDENT_TITLE_MAX_LENGTH = 200
INCIDENT_NOTES_MAX_LENGTH = 4000
TRANSCRIPT_MAX_MESSAGES = 2000
TRANSCRIPT_CONTENT_MAX_LENGTH = 4000
TRANSCRIPT_MAX_ATTACHMENTS = 10
ATTACHMENT_MAX_BYTES = 10 * 1024 * 1024
"""The largest attachment the site keeps a copy of (Discord's own upload limit without Nitro); bigger ones keep only
their name, size and Discord link."""
NAME_MAX_LENGTH = 100
"""Discord display names as the bot saw them, stored with a case so it reads right for people with no site account."""


class CaseAction(StrEnum):
    """Kinds of moderation action recorded as cases."""

    WARN = "warn"
    TIMEOUT = "timeout"
    UNTIMEOUT = "untimeout"
    KICK = "kick"
    BAN = "ban"
    UNBAN = "unban"
    AUTOMOD = "automod"
    REPORT = "report"
    RESPONSE = "response"
    """An officer asked a member for their side of a report, in a private thread with them."""


THREAD_CASE_ACTIONS = frozenset({CaseAction.REPORT, CaseAction.RESPONSE})
"""Cases that have a private thread, an open/closed status, a closing note and a saved transcript."""


class ModCaseCreate(BaseModel):
    """Body for ``POST /cases``; the API assigns ``case_number``.

    A ``report`` needs ``reporter_id``. A ``response`` needs ``user_id`` (the member asked), ``moderator_id`` (the
    officer asking) and ``report_number``. Every other action needs ``user_id`` and ``moderator_id``. A case with a
    ``report_number`` joins that report's incident, if it has one.
    """

    action: CaseAction
    user_id: int | None = None
    moderator_id: int | None = None
    reporter_id: int | None = None
    user_name: str | None = Field(default=None, max_length=NAME_MAX_LENGTH)
    moderator_name: str | None = Field(default=None, max_length=NAME_MAX_LENGTH)
    reporter_name: str | None = Field(default=None, max_length=NAME_MAX_LENGTH)
    thread_id: int | None = None
    report_number: int | None = Field(default=None, ge=1)
    reason: str | None = Field(default=None, max_length=1000)
    duration_seconds: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _validate_required_fields(self) -> ModCaseCreate:
        if self.action == CaseAction.REPORT:
            if self.reporter_id is None:
                msg = "A report needs reporter_id"
                raise ValueError(msg)
        elif self.user_id is None or self.moderator_id is None:
            msg = "user_id and moderator_id are required for this action"
            raise ValueError(msg)
        elif self.action == CaseAction.RESPONSE and self.report_number is None:
            msg = "A response needs report_number"
            raise ValueError(msg)
        return self


class ModCaseUpdate(BaseModel):
    """Body for ``PATCH /cases/{case_number}``.

    ``status``, ``resolution``, and ``thread_id`` only apply to report and response cases; setting them on any other
    case is a 400 from the API (it knows the case's action, so that check lives there, not here).
    """

    reason: str | None = Field(default=None, max_length=1000)
    moderator_id: int | None = None
    moderator_name: str | None = Field(default=None, max_length=NAME_MAX_LENGTH)
    status: Literal["open", "closed"] | None = None
    resolution: str | None = Field(default=None, max_length=1000)
    thread_id: int | None = None


class ModCaseSchema(BaseModel):
    """A recorded case."""

    model_config = ConfigDict(from_attributes=True)

    guild_id: int
    case_number: int
    action: CaseAction
    user_id: int | None = None
    moderator_id: int | None = None
    reason: str | None
    duration_seconds: int | None
    created_at: datetime
    reporter_id: int | None = None
    user_name: str | None = None
    moderator_name: str | None = None
    reporter_name: str | None = None
    status: Literal["open", "closed"] | None = None
    thread_id: int | None = None
    resolution: str | None = None
    report_number: int | None = None
    incident_number: int | None = None
    """The incident this case belongs to, if any."""


class IncidentCreate(BaseModel):
    """Body for ``POST /incidents``: a new incident holding ``case_numbers`` (each with its linked cases)."""

    title: str = Field(min_length=1, max_length=INCIDENT_TITLE_MAX_LENGTH)
    case_numbers: list[int] = Field(min_length=1, max_length=50)
    created_by: int | None = None
    """Discord id of the officer opening it."""


class IncidentUpdate(BaseModel):
    """Body for ``PATCH /incidents/{incident_number}``; only the fields sent change."""

    title: str | None = Field(default=None, min_length=1, max_length=INCIDENT_TITLE_MAX_LENGTH)
    status: Literal["open", "closed"] | None = None
    notes: str | None = Field(default=None, max_length=INCIDENT_NOTES_MAX_LENGTH)


class IncidentCaseLink(BaseModel):
    """Body for ``POST /incidents/{incident_number}/cases``: add a case (and its linked cases) to the incident."""

    case_number: int = Field(ge=1)


class IncidentSchema(BaseModel):
    """An incident and every case in it, oldest case first."""

    guild_id: int
    incident_number: int
    title: str
    status: Literal["open", "closed"]
    notes: str | None = None
    created_by: int | None = None
    created_at: datetime
    updated_at: datetime
    post_channel_id: int | None = None
    post_message_id: int | None = None
    cases: list[ModCaseSchema] = Field(default_factory=list)


class IncidentPostAck(BaseModel):
    """Body for ``POST /incidents/{incident_number}/post``: where the bot posted or edited the incident's post."""

    channel_id: int
    message_id: int


class CaseAttachmentIn(BaseModel):
    """One attachment on a thread message, as the bot read it from Discord."""

    attachment_id: int
    filename: str = Field(max_length=255)
    content_type: str | None = Field(default=None, max_length=100)
    size: int = Field(ge=0)
    url: str = Field(max_length=2000)
    """Discord's link at the time; it expires, so the site keeps its own copy (``PUT .../attachments/{id}``)."""


class CaseMessageIn(BaseModel):
    """One message from a report or response thread, sent by the bot as it's posted, edited, or read at close."""

    message_id: int
    author_id: int
    author_name: str = Field(max_length=NAME_MAX_LENGTH)
    content: str = Field(default="", max_length=TRANSCRIPT_CONTENT_MAX_LENGTH)
    attachments: list[CaseAttachmentIn] = Field(default_factory=list, max_length=TRANSCRIPT_MAX_ATTACHMENTS)
    posted_at: datetime
    edited_at: datetime | None = None


class CaseTranscript(BaseModel):
    """Body for ``PUT /cases/{case_number}/transcript``: the whole thread as the bot reads it at close, oldest first.

    Merged into what was recorded while the thread was open, never replacing it: a new message is added, a changed
    one keeps its earlier text as an edit, and a recorded message missing from the thread is marked deleted.
    """

    messages: list[CaseMessageIn] = Field(max_length=TRANSCRIPT_MAX_MESSAGES)


class CaseAttachmentRef(BaseModel):
    """One attachment the site has no copy of yet."""

    message_id: int
    attachment_id: int


class CaseAttachmentsWanted(BaseModel):
    """Answer to a message or transcript save: attachments to upload with ``PUT .../attachments/{attachment_id}``.

    Lists only attachments at most ``ATTACHMENT_MAX_BYTES`` big; a bigger one is kept as its name, size and link.
    """

    wanted: list[CaseAttachmentRef] = Field(default_factory=list)
