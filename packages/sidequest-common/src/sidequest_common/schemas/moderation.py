"""Moderation case schemas."""

from datetime import datetime  # pydantic needs it at runtime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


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


class ModCaseCreate(BaseModel):
    """Body for ``POST /cases``; the API assigns ``case_number``.

    A ``report`` needs ``reporter_id``; every other action needs ``user_id`` and ``moderator_id``.
    """

    action: CaseAction
    user_id: int | None = None
    moderator_id: int | None = None
    reporter_id: int | None = None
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
        return self


class ModCaseUpdate(BaseModel):
    """Body for ``PATCH /cases/{case_number}``.

    ``status``, ``resolution``, and ``thread_id`` only apply to report cases; setting them on any other case is a
    400 from the API (it knows the case's action, so that check lives there, not here).
    """

    reason: str | None = Field(default=None, max_length=1000)
    moderator_id: int | None = None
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
    status: Literal["open", "closed"] | None = None
    thread_id: int | None = None
    resolution: str | None = None
    report_number: int | None = None
