"""Raid signups in any Discord server with the bot, and each server's settings."""

from datetime import datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from sidequest_common.schemas.events import WowClass, validate_timezone
from sidequest_common.schemas.pulls import PullPending
from sidequest_common.schemas.softres import SOFTRES_RAID_SLUGS

MAX_SIGNUP_ENTRIES = 100
MAX_ASSISTANTS = 10
SIGNUP_TITLE_MAX_LENGTH = 100
SIGNUP_DESCRIPTION_MAX_LENGTH = 1000

PullReviewMode = Literal["off", "chosen", "all"]
SignupLoot = Literal["softres", "msos"]
ReminderMinutes = Literal[0, 15, 30, 60, 120, 1440]
RepeatDays = Literal[0, 7, 14]


class RaidRole(StrEnum):
    """What someone signs up as. Damage is split, unlike guild events, since a pickup raid balances the two."""

    TANK = "tank"
    MELEE = "melee"
    RANGED = "ranged"
    HEALER = "healer"


class RaidAnswer(StrEnum):
    """Whether someone is coming."""

    GOING = "going"
    BENCH = "bench"
    LATE = "late"
    TENTATIVE = "tentative"
    ABSENT = "absent"


def role_limit_field(role: RaidRole | None) -> str | None:
    """The signup field that limits ``role``. Melee and ranged share one."""
    if role is None:
        return None
    return {RaidRole.TANK: "max_tanks", RaidRole.HEALER: "max_healers"}.get(role, "max_dps")


ROLE_SPECS: dict[RaidRole, tuple[tuple[WowClass, str], ...]] = {
    RaidRole.TANK: (
        (WowClass.WARRIOR, "Protection"),
        (WowClass.PALADIN, "Protection"),
        (WowClass.DRUID, "Feral Combat"),
    ),
    RaidRole.MELEE: (
        (WowClass.WARRIOR, "Arms"),
        (WowClass.WARRIOR, "Fury"),
        (WowClass.PALADIN, "Retribution"),
        (WowClass.ROGUE, "Assassination"),
        (WowClass.ROGUE, "Combat"),
        (WowClass.ROGUE, "Subtlety"),
        (WowClass.SHAMAN, "Enhancement"),
        (WowClass.DRUID, "Feral Combat"),
        (WowClass.HUNTER, "Survival"),
    ),
    RaidRole.RANGED: (
        (WowClass.HUNTER, "Beast Mastery"),
        (WowClass.HUNTER, "Marksmanship"),
        (WowClass.HUNTER, "Survival"),
        (WowClass.MAGE, "Arcane"),
        (WowClass.MAGE, "Fire"),
        (WowClass.MAGE, "Frost"),
        (WowClass.WARLOCK, "Affliction"),
        (WowClass.WARLOCK, "Demonology"),
        (WowClass.WARLOCK, "Destruction"),
        (WowClass.PRIEST, "Shadow Magic"),
        (WowClass.SHAMAN, "Elemental Combat"),
        (WowClass.DRUID, "Balance"),
    ),
    RaidRole.HEALER: (
        (WowClass.PRIEST, "Discipline"),
        (WowClass.PRIEST, "Holy"),
        (WowClass.PALADIN, "Holy"),
        (WowClass.SHAMAN, "Restoration"),
        (WowClass.DRUID, "Restoration"),
    ),
}
"""The class and spec choices behind each role button, named as ``/api/game/classes`` names them: icons go by name."""


class DiscordNamed(BaseModel):
    """A channel or role: its ID, as a string, and its name."""

    id: str = Field(pattern=r"^\d{1,20}$")
    name: str = Field(max_length=100)


class DiscordServerReport(BaseModel):
    """What the bot sees in one server it's in."""

    name: str = Field(max_length=100)
    icon_hash: str | None = None
    channels: list[DiscordNamed] = Field(max_length=500, description="Text channels the bot can post in.")
    roles: list[DiscordNamed] = Field(max_length=250)
    managers: list[str] = Field(description="Discord IDs of people with Manage Server.")
    organizers: list[str] = Field(description="Discord IDs of people holding one of `organizer_role_ids`.")


class DiscordServerSettings(BaseModel):
    """What a server's admins let the bot do there."""

    model_config = ConfigDict(from_attributes=True)

    signups_enabled: bool = True
    signup_channel_id: str | None = Field(default=None, description="The channel picked by default for a new signup.")
    organizer_role_ids: list[str] = Field(
        default_factory=list, description="Roles whose holders may post signups, besides people with Manage Server."
    )
    pull_reviews: PullReviewMode = Field(
        default="chosen", description="`off`, `chosen` (only raids whose signup asks for them) or `all`."
    )
    pull_channel_id: str | None = Field(
        default=None, description="Where pull reviews are posted; `null` for the signup's own channel."
    )
    raids_page: bool = Field(
        default=True, description="Whether anyone with its link may see a page of the server's upcoming raids."
    )


class DiscordServerSettingsUpdate(BaseModel):
    """Body for `PATCH /api/servers/{id}`. Only the fields present change."""

    signups_enabled: bool | None = None
    signup_channel_id: str | None = None
    organizer_role_ids: list[str] | None = Field(default=None, max_length=25)
    pull_reviews: PullReviewMode | None = None
    pull_channel_id: str | None = None
    raids_page: bool | None = None


class DiscordServerView(BaseModel):
    """One server the signed-in person can post signups in or manage."""

    id: str
    name: str
    icon_url: str | None
    can_manage: bool = Field(description="Whether they have Manage Server there, so may change its settings.")
    channels: list[DiscordNamed]
    roles: list[DiscordNamed] = Field(description="Empty unless `can_manage`.")
    settings: DiscordServerSettings
    raids_page_id: UUID | None = Field(
        default=None, description="The ID of its page of upcoming raids; `null` when that's turned off."
    )


class DiscordServerList(BaseModel):
    """The signed-in person's servers that have the bot, and the link that adds it to another."""

    invite_url: str | None = Field(description="Adds the bot to a server; `null` when Discord sign-in isn't set up.")
    servers: list[DiscordServerView]


def _check_raid(value: str | None) -> None:
    if value is not None and value not in SOFTRES_RAID_SLUGS:
        msg = f"Unknown raid '{value}'"
        raise ValueError(msg)


class RaidSignupCreate(BaseModel):
    """Body for `POST /api/raid-signups`."""

    server_id: str = Field(pattern=r"^\d{1,20}$")
    channel_id: str = Field(pattern=r"^\d{1,20}$")
    title: str = Field(min_length=1, max_length=SIGNUP_TITLE_MAX_LENGTH)
    description: str = Field(default="", max_length=SIGNUP_DESCRIPTION_MAX_LENGTH)
    raid: str | None = None
    loot: SignupLoot
    softres_code: str | None = Field(
        default=None, description="The soft reserve sheet to link, which you must run. Required for `softres` loot."
    )
    starts_at: AwareDatetime
    duration_minutes: int = Field(default=180, ge=15, le=1440)
    size: int = Field(ge=1, le=40)
    max_tanks: int | None = Field(default=None, ge=0, le=40, description="Tank seats; `null` for no limit.")
    max_healers: int | None = Field(default=None, ge=0, le=40, description="Healer seats; `null` for no limit.")
    max_dps: int | None = Field(
        default=None, ge=0, le=40, description="Melee and ranged seats together; `null` for no limit."
    )
    pull_reviews: bool = Field(default=False, description="Post this raid's pull reviews in the server too.")
    reminder_minutes: ReminderMinutes = Field(
        default=0, description="Ping everyone coming this long before the start; `0` for no reminder."
    )
    repeat_days: RepeatDays = Field(
        default=0, description="Post the next signup, this many days later, when the raid ends; `0` for a single raid."
    )
    timezone: str | None = Field(
        default=None,
        max_length=64,
        description="IANA time zone. Required with `repeat_days`, so the local start time survives a clock change.",
    )

    @model_validator(mode="after")
    def _check(self) -> RaidSignupCreate:
        _check_raid(self.raid)
        if self.timezone is not None:
            validate_timezone(self.timezone)
        elif self.repeat_days:
            msg = "A repeating raid needs a time zone"
            raise ValueError(msg)
        if (self.loot == "softres") != (self.softres_code is not None):
            msg = "A soft reserve signup needs a sheet, and an MS > OS one can't have one"
            raise ValueError(msg)
        return self


class RaidSignupUpdate(BaseModel):
    """Body for changing a signup. Only the fields present change; `null` clears a role limit."""

    title: str | None = Field(default=None, min_length=1, max_length=SIGNUP_TITLE_MAX_LENGTH)
    description: str | None = Field(default=None, max_length=SIGNUP_DESCRIPTION_MAX_LENGTH)
    starts_at: AwareDatetime | None = None
    duration_minutes: int | None = Field(default=None, ge=15, le=1440)
    size: int | None = Field(default=None, ge=1, le=40)
    max_tanks: int | None = Field(default=None, ge=0, le=40)
    max_healers: int | None = Field(default=None, ge=0, le=40)
    max_dps: int | None = Field(default=None, ge=0, le=40)
    pull_reviews: bool | None = None
    reminder_minutes: ReminderMinutes | None = None
    repeat_days: RepeatDays | None = Field(
        default=None, description="`0` stops repeating, which works on a cancelled raid too."
    )
    timezone: str | None = Field(default=None, max_length=64)
    closed: bool | None = None
    cancelled: bool | None = Field(
        default=None, description="`true` cancels this raid, not the ones after it. It can't be undone."
    )

    @model_validator(mode="after")
    def _check(self) -> RaidSignupUpdate:
        if self.timezone is not None:
            validate_timezone(self.timezone)
        return self


class RaidSignupPerson(BaseModel):
    """One person's answer on a signup."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    number: int = Field(description="Their place in the order people answered.")
    name: str
    status: RaidAnswer
    role: RaidRole | None
    wow_class: WowClass | None
    spec: str | None


class RaidSignupAssistantView(BaseModel):
    """Someone who helps run a signup."""

    id: UUID
    name: str
    person_id: UUID | None = Field(description="Their own answer on the signup, if they gave one.")


class RaidSignupView(BaseModel):
    """One signup, as anyone with its link sees it."""

    id: UUID
    server_id: str
    server_name: str
    channel_name: str | None = Field(default=None, description="The post's channel; `null` once the bot can't see it.")
    title: str
    description: str
    raid: str | None
    raid_name: str | None
    loot: SignupLoot
    softres_code: str | None
    starts_at: datetime
    ends_at: datetime
    size: int
    max_tanks: int | None = Field(default=None, description="Tank seats; `null` for no limit.")
    max_healers: int | None = Field(default=None, description="Healer seats; `null` for no limit.")
    max_dps: int | None = Field(default=None, description="Melee and ranged seats together; `null` for no limit.")
    pull_reviews: bool
    reminder_minutes: int = Field(default=0, description="How long before the start people are pinged; `0` for never.")
    repeat_days: int = Field(default=0, description="Days until the next raid; `0` when it doesn't repeat.")
    leader_name: str
    assistants: list[RaidSignupAssistantView] = Field(default_factory=list)
    closed: bool = Field(description="Closed by the leader, or the raid has ended.")
    cancelled: bool
    raids_page_id: UUID | None = Field(
        default=None, description="The ID of the server's page of upcoming raids; `null` when that's turned off."
    )
    message_url: str | None = Field(description="The post in Discord; `null` until the bot has posted it.")
    post_error: str | None = Field(description="Why the bot couldn't post it, for its leader.")
    can_manage: bool = Field(default=False, description="Whether you lead this raid or manage its server.")
    can_assist: bool = Field(default=False, description="Whether you may move people and close signups.")
    people: list[RaidSignupPerson]


class RaidSignupPost(RaidSignupView):
    """A signup with what the bot needs to post it."""

    channel_id: str
    message_id: str | None
    version: int
    leader_id: str = Field(description="The leader's Discord ID.")
    assistant_ids: list[str] = Field(default_factory=list, description="The assistants' Discord IDs.")
    attending_ids: list[str] = Field(description="Discord IDs of everyone going or late, for a ping.")
    url: str = Field(description="The signup's page on the site.")
    softres_url: str | None
    raids_url: str | None = Field(default=None, description="The server's page of upcoming raids, if it has one.")


class ServerRaid(BaseModel):
    """One upcoming raid on a server's page: how full it is, without anyone's name but the leader's."""

    id: UUID
    title: str
    raid_name: str | None
    channel_name: str | None
    leader_name: str
    loot: SignupLoot
    starts_at: datetime
    ends_at: datetime
    size: int
    max_tanks: int | None
    max_healers: int | None
    max_dps: int | None
    tanks: int = Field(description="Tanks with a seat, late ones included, as in the other counts.")
    healers: int
    dps: int = Field(description="Melee and ranged together.")
    coming: int = Field(description="Everyone with a seat, whatever their role.")
    closed: bool
    cancelled: bool


class ServerRaids(BaseModel):
    """A server's upcoming raids."""

    server_name: str
    raids: list[ServerRaid] = Field(description="Soonest first, with those under way.")


class RaidSignupPosted(BaseModel):
    """The bot's answer after posting or editing a signup."""

    version: int
    message_id: str | None = Field(default=None, description="`null` when it couldn't be posted.")
    error: str | None = Field(default=None, max_length=300)


class RaidSignupAnswer(BaseModel):
    """Someone's click on a signup post."""

    name: str = Field(min_length=1, max_length=100)
    status: RaidAnswer
    role: RaidRole | None = None
    wow_class: WowClass | None = None
    spec: str | None = Field(default=None, max_length=20)

    @model_validator(mode="after")
    def _check(self) -> RaidSignupAnswer:
        if self.status is RaidAnswer.GOING and self.role is None:
            msg = "Pick a role"
            raise ValueError(msg)
        picked = (self.wow_class, self.spec)
        if self.role is not None and picked != (None, None) and picked not in ROLE_SPECS[self.role]:
            msg = f"{self.spec} {self.wow_class} can't sign up as {self.role}"
            raise ValueError(msg)
        return self


class RaidSignupAssistantAdd(BaseModel):
    """Body for making someone on the signup an assistant."""

    person_id: UUID


class RaidSignupAssistants(BaseModel):
    """Body for setting a signup's assistants from Discord: everyone who should be one."""

    people: list[DiscordNamed] = Field(max_length=MAX_ASSISTANTS)


class RaidSignupMove(BaseModel):
    """Body for moving someone, as the raid leader."""

    to: RaidRole | Literal["bench"] = Field(description="The role to give them a seat in, or `bench`.")


class RaidSignupAnswered(BaseModel):
    """What came of a click."""

    signup: RaidSignupPost
    status: RaidAnswer
    benched: bool = Field(description="Whether they asked to come but went on the bench.")
    bench_reason: Literal["full", "role", "leader"] | None = Field(
        default=None,
        description="Why: the raid is full, their role is full, or the leader benched them. `null` unless `benched`.",
    )
    needs_spec: bool = Field(description="Whether to ask for their class and spec: none is known for this role yet.")


class RaidSignupPing(BaseModel):
    """People to ping about a signup. The bot is handed each one once."""

    kind: Literal["reminder", "moved", "benched"] = Field(
        description="`reminder`: the raid starts soon. `moved`: they were given a seat. `benched`: the leader did that."
    )
    signup: RaidSignupPost
    discord_ids: list[str]


class RaidSignupPullPost(BaseModel):
    """A finished pull review to post in a signup's server."""

    signup_id: UUID
    server_id: str
    channel_id: str
    pull: PullPending
    review: dict | None = Field(description="The saved coaching review; `null` when there is none.")
