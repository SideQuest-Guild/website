"""Servers with the bot, and the raid signups posted in them."""

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Literal
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from advanced_alchemy.repository import SQLAlchemyAsyncRepository
from advanced_alchemy.service import SQLAlchemyAsyncRepositoryService
from litestar.exceptions import HTTPException, NotFoundException, PermissionDeniedException, ValidationException
from litestar.status_codes import HTTP_409_CONFLICT
from sqlalchemy import func, or_, select

from sidequest_api.domain.pulls.services import DEDUPE_WINDOW_SECONDS
from sidequest_api.domain.softres.services import raid_name_and_size
from sidequest_api.lib.discord import DISCORD_AUTHORIZE_URL
from sidequest_common.models import (
    DiscordServer,
    Member,
    Pull,
    RaidSignup,
    RaidSignupAssistant,
    RaidSignupEntry,
    RaidSignupPull,
    SoftresSheet,
)
from sidequest_common.schemas import (
    ROLE_SPECS,
    DiscordNamed,
    DiscordServerSettings,
    DiscordServerView,
    RaidAnswer,
    RaidRole,
    RaidSignupAnswered,
    RaidSignupAssistantView,
    RaidSignupPerson,
    RaidSignupPing,
    RaidSignupPost,
    RaidSignupPullPost,
    RaidSignupView,
    ReviewStatus,
    ServerRaid,
    WowClass,
    role_limit_field,
)
from sidequest_common.schemas.raid_signups import MAX_ASSISTANTS, MAX_SIGNUP_ENTRIES

if TYPE_CHECKING:
    from uuid import UUID

    from sidequest_api.domain.pulls.services import PullsService
    from sidequest_api.domain.softres.services import SoftresService
    from sidequest_common.schemas import (
        DiscordServerReport,
        DiscordServerSettingsUpdate,
        RaidSignupAnswer,
        RaidSignupCreate,
        RaidSignupMove,
        RaidSignupPosted,
        RaidSignupUpdate,
    )

SERVER_GONE_AFTER = timedelta(hours=1)
"""The bot reports every server each minute, so one it hasn't mentioned for this long has removed it."""
POST_WINDOW = timedelta(days=1)
"""A signup is posted or edited until this long after its raid; then the bot stops trying."""
PULL_MARGIN = timedelta(hours=1)
"""Raids start early and run late: how far outside a signup's hours its pulls still count."""
PULL_POST_WINDOW = timedelta(hours=6)
MAX_PULL_POSTS = 5
REPEAT_WINDOW = timedelta(days=7)
"""How long after a repeating raid its next signup is still made, if the bot was away or the leader lost access."""
MAX_SERVER_RAIDS = 100
SEATED = (RaidAnswer.GOING.value, RaidAnswer.LATE.value)
ROLE_LIMITS = ("max_tanks", "max_healers", "max_dps")

BOT_PERMISSIONS = 1 << 10 | 1 << 11 | 1 << 14 | 1 << 16 | 1 << 18
"""View Channels, Send Messages, Embed Links, Read Message History and Use External Emoji. Nothing that can change a
server or its members."""


def invite_url(client_id: str | None) -> str | None:
    """The link that adds the bot to a server, or ``None`` when Discord isn't set up here."""
    if client_id is None:
        return None
    query = urlencode({"client_id": client_id, "scope": "bot applications.commands", "permissions": BOT_PERMISSIONS})
    return f"{DISCORD_AUTHORIZE_URL}?{query}"


def _conflict(message: str) -> HTTPException:
    return HTTPException(status_code=HTTP_409_CONFLICT, detail=message)


class DiscordServerRepository(SQLAlchemyAsyncRepository[DiscordServer]):
    """DiscordServer persistence."""

    model_type = DiscordServer


class DiscordServersService(SQLAlchemyAsyncRepositoryService[DiscordServer]):
    """Servers with the bot, who may use it there, and their settings."""

    repository_type = DiscordServerRepository

    @staticmethod
    def settings(server: DiscordServer) -> DiscordServerSettings:
        """The settings part of ``server``."""
        return DiscordServerSettings.model_validate(
            {
                "signups_enabled": server.signups_enabled,
                "signup_channel_id": str(server.signup_channel_id) if server.signup_channel_id else None,
                "organizer_role_ids": server.organizer_role_ids,
                "pull_reviews": server.pull_reviews,
                "pull_channel_id": str(server.pull_channel_id) if server.pull_channel_id else None,
                "raids_page": server.raids_page,
            }
        )

    @staticmethod
    def manages(server: DiscordServer, discord_id: int) -> bool:
        """Whether this Discord user has Manage Server there."""
        return str(discord_id) in server.managers

    def may_post(self, server: DiscordServer, discord_id: int) -> bool:
        """Whether this Discord user may post signups there."""
        return self.manages(server, discord_id) or str(discord_id) in server.organizers

    async def report(self, guild_id: int, data: DiscordServerReport) -> DiscordServerSettings:
        """Save what the bot sees in a server, and tell it that server's settings."""
        server = await self.get_one_or_none(guild_id=guild_id)
        if server is None:
            server = DiscordServer(guild_id=guild_id)
            self.repository.session.add(server)
        for field, value in data.model_dump().items():
            setattr(server, field, value)
        server.seen_at = datetime.now(UTC)
        await self.repository.session.commit()
        await self.repository.session.refresh(server)
        return self.settings(server)

    async def present(self, guild_id: int) -> DiscordServer:
        """A server the bot is in now. 404 otherwise."""
        server = await self.get_one_or_none(guild_id=guild_id)
        if server is None or server.seen_at < datetime.now(UTC) - SERVER_GONE_AFTER:
            msg = "The bot isn't in that server"
            raise NotFoundException(msg)
        return server

    @staticmethod
    def raids_page_id(server: DiscordServer | None) -> UUID | None:
        """The ID in the link to the server's page of upcoming raids, or ``None`` when it has none."""
        return server.id if server is not None and server.raids_page else None

    async def with_raids_page(self, page_id: UUID) -> DiscordServer:
        """The server whose page of upcoming raids this is. 404 when it's turned off or the bot has left."""
        server = await self.get_one_or_none(id=page_id)
        if server is None or not server.raids_page or server.seen_at < datetime.now(UTC) - SERVER_GONE_AFTER:
            msg = "This page doesn't exist, or the server turned it off"
            raise NotFoundException(msg)
        return server

    def view(self, server: DiscordServer, discord_id: int) -> DiscordServerView:
        """``server`` as this Discord user may see it."""
        manages = self.manages(server, discord_id)
        icon = f"https://cdn.discordapp.com/icons/{server.guild_id}/{server.icon_hash}.png?size=64"
        return DiscordServerView(
            id=str(server.guild_id),
            name=server.name,
            icon_url=icon if server.icon_hash else None,
            can_manage=manages,
            channels=[DiscordNamed.model_validate(channel) for channel in server.channels],
            roles=[DiscordNamed.model_validate(role) for role in server.roles] if manages else [],
            settings=self.settings(server),
            raids_page_id=self.raids_page_id(server),
        )

    async def for_member(self, member: Member) -> list[DiscordServerView]:
        """The servers ``member`` may post in or manage, by name."""
        statement = (
            select(DiscordServer)
            .where(DiscordServer.seen_at >= datetime.now(UTC) - SERVER_GONE_AFTER)
            .order_by(func.lower(DiscordServer.name))
        )
        servers = await self.repository.session.scalars(statement)
        return [self.view(server, member.discord_id) for server in servers if self.may_post(server, member.discord_id)]

    async def update_settings(
        self, guild_id: int, member: Member, data: DiscordServerSettingsUpdate
    ) -> DiscordServerView:
        """Change a server's settings. Only people with Manage Server there may."""
        server = await self.present(guild_id)
        if not self.manages(server, member.discord_id):
            msg = "You need Manage Server in that Discord server"
            raise PermissionDeniedException(msg)
        changes = data.model_dump(exclude_unset=True)
        channels = {channel["id"] for channel in server.channels}
        roles = {role["id"] for role in server.roles}
        for field in ("signup_channel_id", "pull_channel_id"):
            if changes.get(field) is not None:
                if changes[field] not in channels:
                    msg = "The bot can't post in that channel"
                    raise ValidationException(msg)
                changes[field] = int(changes[field])
        if not roles.issuperset(changes.get("organizer_role_ids") or ()):
            msg = "That server has no such role"
            raise ValidationException(msg)
        for field, value in changes.items():
            if value is None and field not in ("signup_channel_id", "pull_channel_id"):
                continue
            setattr(server, field, value)
        await self.repository.session.commit()
        await self.repository.session.refresh(server)
        return self.view(server, member.discord_id)


class RaidSignupRepository(SQLAlchemyAsyncRepository[RaidSignup]):
    """RaidSignup persistence."""

    model_type = RaidSignup


class RaidSignupsService(SQLAlchemyAsyncRepositoryService[RaidSignup]):
    """Raid signups and the answers on them."""

    repository_type = RaidSignupRepository

    # --- Reading ---------------------------------------------------------------------------------------------

    async def find(self, signup_id: UUID, *, lock: bool = False) -> RaidSignup:
        """The signup. 404 when unknown. ``lock`` it before changing its answers, so seats are counted right."""
        statement = select(RaidSignup).where(RaidSignup.id == signup_id)
        if lock:
            statement = statement.with_for_update().execution_options(populate_existing=True)
        signup = await self.repository.session.scalar(statement)
        if signup is None:
            msg = "No such signup"
            raise NotFoundException(msg)
        return signup

    async def _server(self, signup: RaidSignup) -> DiscordServer | None:
        return await self.repository.session.scalar(
            select(DiscordServer).where(DiscordServer.guild_id == signup.guild_id)
        )

    async def _entries(self, signup: RaidSignup) -> list[RaidSignupEntry]:
        statement = (
            select(RaidSignupEntry).where(RaidSignupEntry.signup_id == signup.id).order_by(RaidSignupEntry.number)
        )
        return list(await self.repository.session.scalars(statement))

    @staticmethod
    def ends_at(signup: RaidSignup) -> datetime:
        """When the raid is meant to end."""
        return signup.starts_at + timedelta(minutes=signup.duration_minutes)

    @staticmethod
    def _reminder_due(signup: RaidSignup) -> datetime | None:
        """When to ping everyone coming, or ``None`` for a signup without a reminder."""
        if not signup.reminder_minutes:
            return None
        return signup.starts_at - timedelta(minutes=signup.reminder_minutes)

    async def runs(self, signup: RaidSignup, discord_id: int) -> bool:
        """Whether this Discord user may change ``signup``: whoever made it, or anyone with Manage Server there."""
        creator = await self.repository.session.get(Member, signup.created_by)
        if creator is not None and creator.discord_id == discord_id:
            return True
        server = await self._server(signup)
        return server is not None and DiscordServersService.manages(server, discord_id)

    async def _assistants(self, signup: RaidSignup) -> list[RaidSignupAssistant]:
        statement = (
            select(RaidSignupAssistant)
            .where(RaidSignupAssistant.signup_id == signup.id)
            .order_by(func.lower(RaidSignupAssistant.name), RaidSignupAssistant.discord_id)
        )
        return list(await self.repository.session.scalars(statement))

    async def assists(self, signup: RaidSignup, discord_id: int) -> bool:
        """Whether this Discord user may move people and close signups: an assistant, or anyone who runs ``signup``."""
        assistants = await self._assistants(signup)
        return any(each.discord_id == discord_id for each in assistants) or await self.runs(signup, discord_id)

    async def post(self, signup: RaidSignup, *, base_url: str) -> RaidSignupPost:
        """``signup`` with everything the bot needs to post it."""
        session = self.repository.session
        server = await self._server(signup)
        code = None
        if signup.softres_sheet_id is not None:
            code = await session.scalar(
                select(SoftresSheet.code).where(
                    SoftresSheet.id == signup.softres_sheet_id, SoftresSheet.deleted_at.is_(None)
                )
            )
        raid = raid_name_and_size(signup.raid) if signup.raid else None
        leader = await session.get(Member, signup.created_by)
        entries = await self._entries(signup)
        answers = {entry.discord_id: entry.id for entry in entries}
        assistants = await self._assistants(signup)
        channels = {channel["id"]: channel["name"] for channel in server.channels} if server is not None else {}
        raids_page_id = DiscordServersService.raids_page_id(server)
        ends_at = self.ends_at(signup)
        message_url = None
        if signup.message_id is not None:
            message_url = f"https://discord.com/channels/{signup.guild_id}/{signup.channel_id}/{signup.message_id}"
        return RaidSignupPost(
            id=signup.id,
            server_id=str(signup.guild_id),
            server_name=server.name if server is not None else "Discord",
            channel_name=channels.get(str(signup.channel_id)),
            title=signup.title,
            description=signup.description,
            raid=signup.raid,
            raid_name=raid[0] if raid else None,
            loot="softres" if signup.loot == "softres" else "msos",
            softres_code=code,
            starts_at=signup.starts_at,
            ends_at=ends_at,
            size=signup.size,
            max_tanks=signup.max_tanks,
            max_healers=signup.max_healers,
            max_dps=signup.max_dps,
            pull_reviews=signup.pull_reviews,
            reminder_minutes=signup.reminder_minutes,
            repeat_days=signup.repeat_days,
            leader_name=signup.leader_name,
            assistants=[
                RaidSignupAssistantView(id=each.id, name=each.name, person_id=answers.get(each.discord_id))
                for each in assistants
            ],
            closed=signup.closed or datetime.now(UTC) >= ends_at,
            cancelled=signup.cancelled,
            raids_page_id=raids_page_id,
            message_url=message_url,
            post_error=signup.post_error,
            people=[RaidSignupPerson.model_validate(entry) for entry in entries],
            leader_id=str(leader.discord_id) if leader is not None else "",
            assistant_ids=[str(each.discord_id) for each in assistants],
            attending_ids=[str(entry.discord_id) for entry in entries if entry.status in SEATED],
            channel_id=str(signup.channel_id),
            message_id=str(signup.message_id) if signup.message_id is not None else None,
            version=signup.version,
            url=f"{base_url}/signups/?id={signup.id}",
            softres_url=f"{base_url}/softres/sheet/?id={code}" if code else None,
            raids_url=f"{base_url}/servers/raids/?id={raids_page_id}" if raids_page_id else None,
        )

    async def view(self, signup: RaidSignup, member: Member | None, *, base_url: str) -> RaidSignupView:
        """``signup`` as this visitor may see it. Only whoever runs it learns why a post failed."""
        post = await self.post(signup, base_url=base_url)
        can_manage = member is not None and await self.runs(signup, member.discord_id)
        fields = {name: getattr(post, name) for name in RaidSignupView.model_fields}
        fields["can_manage"] = can_manage
        fields["can_assist"] = can_manage or (member is not None and str(member.discord_id) in post.assistant_ids)
        if not can_manage:
            fields["post_error"] = None
        return RaidSignupView(**fields)

    async def for_sheet(self, code: str, member: Member | None, *, base_url: str) -> list[RaidSignupView]:
        """The signups linked to a soft reserve sheet, soonest first, without cancelled ones."""
        statement = (
            select(RaidSignup)
            .join(SoftresSheet, SoftresSheet.id == RaidSignup.softres_sheet_id)
            .where(SoftresSheet.code == code, SoftresSheet.deleted_at.is_(None), RaidSignup.cancelled.is_(False))
            .order_by(RaidSignup.starts_at)
        )
        signups = await self.repository.session.scalars(statement)
        return [await self.view(signup, member, base_url=base_url) for signup in signups.all()]

    async def for_member(self, member: Member, *, base_url: str) -> list[RaidSignupView]:
        """The signups ``member`` leads or helps with whose raid isn't long over, soonest first."""
        helping = select(RaidSignupAssistant.signup_id).where(RaidSignupAssistant.discord_id == member.discord_id)
        statement = (
            select(RaidSignup)
            .where(
                or_(RaidSignup.created_by == member.id, RaidSignup.id.in_(helping)),
                RaidSignup.starts_at >= datetime.now(UTC) - POST_WINDOW,
            )
            .order_by(RaidSignup.starts_at)
        )
        signups = await self.repository.session.scalars(statement)
        return [await self.view(signup, member, base_url=base_url) for signup in signups.all()]

    async def for_server(self, server: DiscordServer) -> list[ServerRaid]:
        """The raids posted in ``server`` that aren't over, soonest first, each with how many seats are taken."""
        session = self.repository.session
        now = datetime.now(UTC)
        statement = (
            select(RaidSignup)
            .where(
                RaidSignup.guild_id == server.guild_id,
                RaidSignup.message_id.is_not(None),
                RaidSignup.starts_at >= now - POST_WINDOW,
            )
            .order_by(RaidSignup.starts_at, RaidSignup.id)
            .limit(MAX_SERVER_RAIDS)
        )
        signups = [signup for signup in await session.scalars(statement) if self.ends_at(signup) > now]
        seated = await session.execute(
            select(RaidSignupEntry.signup_id, RaidSignupEntry.role, func.count())
            .where(RaidSignupEntry.signup_id.in_([each.id for each in signups]), RaidSignupEntry.status.in_(SEATED))
            .group_by(RaidSignupEntry.signup_id, RaidSignupEntry.role)
        )
        taken: dict[UUID, dict[str | None, int]] = {}
        for signup_id, role, count in seated:
            taken.setdefault(signup_id, {})[role] = count
        channels = {channel["id"]: channel["name"] for channel in server.channels}
        raids = []
        for signup in signups:
            seats = taken.get(signup.id, {})
            raid = raid_name_and_size(signup.raid) if signup.raid else None
            raids.append(
                ServerRaid(
                    id=signup.id,
                    title=signup.title,
                    raid_name=raid[0] if raid else None,
                    channel_name=channels.get(str(signup.channel_id)),
                    leader_name=signup.leader_name,
                    loot="softres" if signup.loot == "softres" else "msos",
                    starts_at=signup.starts_at,
                    ends_at=self.ends_at(signup),
                    size=signup.size,
                    max_tanks=signup.max_tanks,
                    max_healers=signup.max_healers,
                    max_dps=signup.max_dps,
                    tanks=seats.get(RaidRole.TANK.value, 0),
                    healers=seats.get(RaidRole.HEALER.value, 0),
                    dps=seats.get(RaidRole.MELEE.value, 0) + seats.get(RaidRole.RANGED.value, 0),
                    coming=sum(seats.values()),
                    closed=signup.closed,
                    cancelled=signup.cancelled,
                )
            )
        return raids

    # --- Making and changing ---------------------------------------------------------------------------------

    async def create_signup(
        self, member: Member, server: DiscordServer, data: RaidSignupCreate, sheet: SoftresSheet | None
    ) -> RaidSignup:
        """Queue a signup for the bot to post. The caller has checked who runs ``sheet``."""
        if not server.signups_enabled:
            msg = "Signups are turned off in that server"
            raise _conflict(msg)
        if data.channel_id not in {channel["id"] for channel in server.channels}:
            msg = "The bot can't post in that channel"
            raise ValidationException(msg)
        if data.starts_at <= datetime.now(UTC):
            msg = "Pick a start time that hasn't passed"
            raise ValidationException(msg)
        signup = RaidSignup(
            guild_id=server.guild_id,
            channel_id=int(data.channel_id),
            title=data.title.strip(),
            description=data.description.strip(),
            raid=sheet.raid if sheet is not None else data.raid,
            loot=data.loot,
            softres_sheet_id=sheet.id if sheet is not None else None,
            starts_at=data.starts_at,
            duration_minutes=data.duration_minutes,
            size=data.size,
            max_tanks=data.max_tanks,
            max_healers=data.max_healers,
            max_dps=data.max_dps,
            pull_reviews=data.pull_reviews,
            reminder_minutes=data.reminder_minutes,
            repeat_days=data.repeat_days,
            timezone=data.timezone,
            created_by=member.id,
            leader_name=member.display_name,
        )
        due = self._reminder_due(signup)
        signup.remind_at = due if due is not None and due > datetime.now(UTC) else None
        return await self.create(signup, auto_commit=True, auto_refresh=True)

    async def change(self, signup_id: UUID, discord_id: int, data: RaidSignupUpdate) -> RaidSignup:
        """Change a signup, as whoever runs it. Assistants may only close and reopen it."""
        signup = await self.find(signup_id, lock=True)
        closing = data.model_fields_set == {"closed"}
        if not await (self.assists if closing else self.runs)(signup, discord_id):
            msg = "Only the raid leader or a server manager can change this signup"
            raise PermissionDeniedException(msg)
        sent = data.model_dump(exclude_unset=True)
        changes = {field: value for field, value in sent.items() if value is not None or field in ROLE_LIMITS}
        if signup.cancelled and changes.keys() != {"repeat_days"}:
            msg = "This raid was cancelled"
            raise _conflict(msg)
        now = datetime.now(UTC)
        if changes.get("repeat_days") and not signup.repeat_days and now >= self.ends_at(signup):
            # Its next signup may be up already, and must not be made a second time.
            msg = "This raid is over"
            raise _conflict(msg)
        old_start, old_reminder = signup.starts_at, signup.reminder_minutes
        for field, value in changes.items():
            setattr(signup, field, value)
        if signup.repeat_days and signup.timezone is None:
            msg = "A repeating raid needs a time zone"
            raise ValidationException(msg)
        if (signup.starts_at, signup.reminder_minutes) != (old_start, old_reminder):
            due = self._reminder_due(signup)
            # A raid moved to start sooner is worth a ping right away; a reminder that's only just too late isn't.
            late = due is not None and due <= now and signup.starts_at == old_start
            signup.remind_at = None if late else due
        self._fill_seats(signup, await self._entries(signup))
        signup.version += 1
        await self.repository.session.commit()
        await self.repository.session.refresh(signup)
        return signup

    # --- Answers ---------------------------------------------------------------------------------------------

    async def _open(self, signup_id: UUID) -> RaidSignup:
        signup = await self.find(signup_id, lock=True)
        if signup.cancelled:
            msg = "This raid was cancelled"
            raise _conflict(msg)
        if signup.closed:
            msg = "Signups are closed for this raid"
            raise _conflict(msg)
        if datetime.now(UTC) >= self.ends_at(signup):
            msg = "This raid is over"
            raise _conflict(msg)
        return signup

    async def _last_pick(self, discord_id: int, role: str) -> tuple[str | None, str | None]:
        """The class and spec this person last picked for ``role``, on any signup."""
        statement = (
            select(RaidSignupEntry.wow_class, RaidSignupEntry.spec)
            .where(
                RaidSignupEntry.discord_id == discord_id,
                RaidSignupEntry.role == role,
                RaidSignupEntry.wow_class.is_not(None),
            )
            .order_by(RaidSignupEntry.updated_at.desc())
            .limit(1)
        )
        row = (await self.repository.session.execute(statement)).first()
        return (row[0], row[1]) if row is not None else (None, None)

    @staticmethod
    def _limit(role: str | None) -> str | None:
        return role_limit_field(RaidRole(role)) if role is not None else None

    def _full(
        self, signup: RaidSignup, others: list[RaidSignupEntry], role: str | None
    ) -> Literal["full", "role"] | None:
        """What stops someone from joining ``others`` as ``role``: the raid is ``full``, or just the ``role``."""
        seated = [entry for entry in others if entry.status in SEATED]
        if len(seated) >= signup.size:
            return "full"
        return "role" if self._role_full(signup, seated, role) else None

    def _role_full(self, signup: RaidSignup, seated: list[RaidSignupEntry], role: str | None) -> bool:
        field = self._limit(role)
        limit = getattr(signup, field) if field is not None else None
        return limit is not None and sum(1 for entry in seated if self._limit(entry.role) == field) >= limit

    def _fill_seats(self, signup: RaidSignup, entries: list[RaidSignupEntry], *, role: str | None = None) -> None:
        """Give free seats to whoever is waiting: first someone with ``role``, then whoever has waited longest.

        A seat only goes to someone whose role isn't full. Only people benched for want of a seat wait: pressing Bench
        means they'd rather not have one. From the start on nobody is moved, since they've stopped waiting by then.
        """
        if signup.cancelled or datetime.now(UTC) >= signup.starts_at:
            return
        queue = sorted(
            (entry.waiting_since, entry.number, entry) for entry in entries if entry.waiting_since is not None
        )
        waiting = [entry for *_, entry in queue]
        if role is not None:
            waiting.sort(key=lambda entry: (entry.role != role, self._limit(entry.role) != self._limit(role)))
        for entry in waiting:
            if self._full(signup, entries, entry.role) is not None:
                continue
            entry.status = entry.wanted or RaidAnswer.GOING.value
            entry.waiting_since = entry.wanted = None
            entry.tell_moved = True

    async def answer(
        self, signup_id: UUID, discord_id: int, data: RaidSignupAnswer, *, base_url: str
    ) -> RaidSignupAnswered:
        """Record someone's click. Asking to come when there's no seat for them puts them on the bench."""
        signup = await self._open(signup_id)
        entries = await self._entries(signup)
        # A seat the leader emptied by hand goes to whoever is waiting before it goes to a newcomer.
        self._fill_seats(signup, entries)
        entry = next((entry for entry in entries if entry.discord_id == discord_id), None)
        if entry is None and len(entries) >= MAX_SIGNUP_ENTRIES:
            msg = "This signup is full"
            raise _conflict(msg)

        role = data.role.value if data.role is not None else (entry.role if entry is not None else None)
        wow_class = data.wow_class.value if data.wow_class is not None else None
        spec = data.spec
        if wow_class is None and role is not None:
            wow_class, spec = (
                (entry.wow_class, entry.spec)
                if entry is not None and entry.role == role and entry.wow_class
                else await self._last_pick(discord_id, role)
            )

        had_seat = entry is not None and entry.status in SEATED
        old_role = entry.role if entry is not None else None
        others = [other for other in entries if other is not entry]
        reason: Literal["full", "role", "leader"] | None = None
        if data.status.value in SEATED and not had_seat:
            reason = "leader" if entry is not None and entry.held else self._full(signup, others, role)
        elif data.status.value in SEATED and self._limit(role) != self._limit(old_role):
            seated = [other for other in others if other.status in SEATED]
            if self._role_full(signup, seated, role):
                msg = f"Every {role} spot is taken, so your signup stays as it was. To wait for one, take yourself off "
                msg += "first, then press that role again."
                raise _conflict(msg.replace("melee", "DPS").replace("ranged", "DPS"))
        benched = reason is not None
        waits = benched and reason != "leader"
        status = RaidAnswer.BENCH if benched else data.status

        if entry is None:
            number = max((other.number for other in entries), default=0) + 1
            entry = RaidSignupEntry(signup_id=signup.id, discord_id=discord_id, number=number)
            self.repository.session.add(entry)
        entry.name = data.name
        entry.status = status.value
        entry.role = role
        entry.wow_class = wow_class
        entry.spec = spec
        entry.waiting_since = (entry.waiting_since or datetime.now(UTC)) if waits else None
        entry.wanted = data.status.value if waits else None
        entry.tell_moved = False
        if had_seat:
            self._fill_seats(signup, entries, role=old_role)
        signup.version += 1
        await self.repository.session.commit()
        await self.repository.session.refresh(signup)
        return RaidSignupAnswered(
            signup=await self.post(signup, base_url=base_url),
            status=status,
            benched=benched,
            bench_reason=reason,
            needs_spec=role is not None and wow_class is None,
        )

    async def move(self, signup_id: UUID, entry_id: UUID, discord_id: int, data: RaidSignupMove) -> RaidSignup:
        """Give someone a seat in a role, or bench them, as the leader or an assistant. No limit holds them back.

        A seat emptied this way isn't filled at once, so the leader can choose who gets it.
        """
        signup = await self.find(signup_id, lock=True)
        if not await self.assists(signup, discord_id):
            msg = "Only the raid leader, an assistant or a server manager can move people"
            raise PermissionDeniedException(msg)
        if signup.cancelled or datetime.now(UTC) >= self.ends_at(signup):
            msg = "This raid was cancelled" if signup.cancelled else "This raid is over"
            raise _conflict(msg)
        entry = next((entry for entry in await self._entries(signup) if entry.id == entry_id), None)
        if entry is None:
            msg = "They're no longer on this signup"
            raise NotFoundException(msg)
        if entry.status == RaidAnswer.ABSENT.value:
            msg = f"{entry.name} can't come"
            raise _conflict(msg)
        had_seat = entry.status in SEATED
        if data.to == "bench":
            entry.status = RaidAnswer.BENCH.value
            entry.held = True
            entry.tell_moved = had_seat
        else:
            if entry.role != data.to.value:
                await self._change_role(entry, data.to)
            if not had_seat:
                entry.status = entry.wanted or RaidAnswer.GOING.value
            entry.held = False
            entry.tell_moved = entry.tell_moved or not had_seat
        entry.waiting_since = entry.wanted = None
        signup.version += 1
        await self.repository.session.commit()
        await self.repository.session.refresh(signup)
        return signup

    async def _run_by(self, signup_id: UUID, discord_id: int) -> RaidSignup:
        signup = await self.find(signup_id, lock=True)
        if not await self.runs(signup, discord_id):
            msg = "Only the raid leader or a server manager can choose assistants"
            raise PermissionDeniedException(msg)
        return signup

    async def add_assistant(self, signup_id: UUID, person_id: UUID, discord_id: int) -> RaidSignup:
        """Let someone who answered the signup help run it."""
        signup = await self._run_by(signup_id, discord_id)
        entry = next((entry for entry in await self._entries(signup) if entry.id == person_id), None)
        if entry is None:
            msg = "They're no longer on this signup"
            raise NotFoundException(msg)
        chosen = {each.discord_id: each.name for each in await self._assistants(signup)}
        return await self._set_assistants(signup, chosen | {entry.discord_id: entry.name})

    async def remove_assistant(self, signup_id: UUID, assistant_id: UUID, discord_id: int) -> RaidSignup:
        """Take an assistant off."""
        signup = await self._run_by(signup_id, discord_id)
        kept = {each.discord_id: each.name for each in await self._assistants(signup) if each.id != assistant_id}
        return await self._set_assistants(signup, kept)

    async def choose_assistants(self, signup_id: UUID, discord_id: int, people: dict[int, str]) -> RaidSignup:
        """Make exactly ``people``, names by Discord id, the assistants."""
        return await self._set_assistants(await self._run_by(signup_id, discord_id), people)

    async def _set_assistants(self, signup: RaidSignup, people: dict[int, str]) -> RaidSignup:
        """Save them all, without the leader, who needs no help from themselves."""
        session = self.repository.session
        leader = await session.get(Member, signup.created_by)
        chosen = {each: name for each, name in people.items() if leader is None or each != leader.discord_id}
        if len(chosen) > MAX_ASSISTANTS:
            msg = f"A raid can have {MAX_ASSISTANTS} assistants at most"
            raise _conflict(msg)
        for assistant in await self._assistants(signup):
            if assistant.discord_id in chosen:
                assistant.name = chosen.pop(assistant.discord_id)
            else:
                await session.delete(assistant)
        session.add_all(
            RaidSignupAssistant(signup_id=signup.id, discord_id=each, name=name) for each, name in chosen.items()
        )
        signup.version += 1
        await session.commit()
        await session.refresh(signup)
        return signup

    async def _change_role(self, entry: RaidSignupEntry, role: RaidRole) -> None:
        """Keep their class and spec if it can do ``role``; else use the one they last picked for it."""
        entry.role = role.value
        if entry.wow_class is None or (WowClass(entry.wow_class), entry.spec) not in ROLE_SPECS[role]:
            entry.wow_class = entry.spec = None
            entry.wow_class, entry.spec = await self._last_pick(entry.discord_id, role.value)

    async def withdraw(self, signup_id: UUID, discord_id: int, *, base_url: str) -> RaidSignupPost:
        """Take someone off a signup entirely."""
        signup = await self._open(signup_id)
        entries = await self._entries(signup)
        entry = next((entry for entry in entries if entry.discord_id == discord_id), None)
        if entry is not None:
            entries.remove(entry)
            await self.repository.session.delete(entry)
            if entry.status in SEATED:
                self._fill_seats(signup, entries, role=entry.role)
        signup.version += 1
        await self.repository.session.commit()
        await self.repository.session.refresh(signup)
        return await self.post(signup, base_url=base_url)

    # --- What the bot has to do ------------------------------------------------------------------------------

    async def to_post(self, *, base_url: str) -> list[RaidSignupPost]:
        """Signups whose message is missing or out of date, oldest change first."""
        statement = (
            select(RaidSignup)
            .where(
                RaidSignup.version > RaidSignup.posted_version,
                RaidSignup.starts_at >= datetime.now(UTC) - POST_WINDOW,
                or_(RaidSignup.message_id.is_not(None), RaidSignup.cancelled.is_(False)),
            )
            .order_by(RaidSignup.updated_at)
            .limit(20)
        )
        signups = (await self.repository.session.scalars(statement)).all()
        return [await self.post(signup, base_url=base_url) for signup in signups]

    async def posted(self, signup_id: UUID, data: RaidSignupPosted) -> None:
        """Record what the bot did. A failure isn't retried until the signup changes again."""
        signup = await self.find(signup_id, lock=True)
        signup.posted_version = max(signup.posted_version, data.version)
        if data.message_id is not None:
            signup.message_id = int(data.message_id)
        signup.post_error = data.error
        await self.repository.session.commit()

    async def due(self, softres_service: SoftresService, *, base_url: str) -> list[RaidSignupPing]:
        """Queue repeating raids' next signups, and hand over the pings that are due.

        A ping is marked sent here, not after Discord has it: one that goes missing is better than one that repeats.
        """
        session = self.repository.session
        now = datetime.now(UTC)
        await self._make_repeats(softres_service, now=now)

        pings: list[RaidSignupPing] = []
        reminders = await session.scalars(
            select(RaidSignup).where(RaidSignup.remind_at <= now).with_for_update(skip_locked=True)
        )
        for signup in reminders.all():
            signup.remind_at = None
            if signup.cancelled or signup.starts_at <= now:
                continue
            post = await self.post(signup, base_url=base_url)
            if post.attending_ids:
                pings.append(RaidSignupPing(kind="reminder", signup=post, discord_ids=post.attending_ids))

        moved = await session.scalars(
            select(RaidSignupEntry)
            .where(RaidSignupEntry.tell_moved.is_(True))
            .order_by(RaidSignupEntry.number)
            .with_for_update(skip_locked=True)
        )
        by_signup: dict[tuple[UUID, Literal["moved", "benched"]], list[str]] = {}
        for entry in moved.all():
            entry.tell_moved = False
            kind = "moved" if entry.status in SEATED else "benched"
            by_signup.setdefault((entry.signup_id, kind), []).append(str(entry.discord_id))
        for (signup_id, kind), discord_ids in by_signup.items():
            post = await self.post(await self.find(signup_id), base_url=base_url)
            if not post.cancelled and post.starts_at > now:
                pings.append(RaidSignupPing(kind=kind, signup=post, discord_ids=discord_ids))
        await session.commit()
        return pings

    async def _make_repeats(self, softres_service: SoftresService, *, now: datetime) -> None:
        """Make the next signup of every repeating raid that has ended. A cancelled raid's next one is made too."""
        statement = (
            select(RaidSignup)
            .where(RaidSignup.repeat_days > 0, RaidSignup.starts_at.between(now - REPEAT_WINDOW, now))
            .with_for_update(skip_locked=True)
        )
        for signup in (await self.repository.session.scalars(statement)).all():
            if now >= self.ends_at(signup):
                await self._make_next(signup, softres_service, now=now)

    async def _make_next(self, signup: RaidSignup, softres_service: SoftresService, *, now: datetime) -> None:
        session = self.repository.session
        server = await self._server(signup)
        leader = await session.get(Member, signup.created_by)
        if server is None or leader is None or server.seen_at < now - SERVER_GONE_AFTER:
            return
        sheet = await session.get(SoftresSheet, signup.softres_sheet_id) if signup.softres_sheet_id else None
        problem = None
        if not server.signups_enabled:
            problem = "signups are turned off in that server."
        elif str(leader.discord_id) not in {*server.managers, *server.organizers}:
            problem = f"{signup.leader_name} can't post signups in that server any more."
        elif str(signup.channel_id) not in {channel["id"] for channel in server.channels}:
            problem = "the bot can't post in that channel any more."
        elif signup.loot == "softres" and (sheet is None or sheet.deleted_at is not None):
            problem = "its soft reserve sheet was deleted."
        if problem is not None:
            # Tried again until REPEAT_WINDOW is over, so putting it right is enough.
            signup.post_error = f"The next raid wasn't posted: {problem}"
            return

        # Added to the leader's local time, so 8 PM stays 8 PM when the clocks change.
        local = signup.starts_at.astimezone(ZoneInfo(signup.timezone or "UTC"))
        starts_at = signup.starts_at
        while starts_at <= now:
            local += timedelta(days=signup.repeat_days)
            starts_at = local.astimezone(UTC)
        if sheet is not None:
            sheet = await softres_service.copy_for_next_raid(
                sheet, moved_by=starts_at - signup.starts_at, starts_at=starts_at
            )
        carried = ("guild_id", "channel_id", "title", "description", "raid", "loot", "duration_minutes", "size")
        carried += ROLE_LIMITS
        carried += ("pull_reviews", "reminder_minutes", "repeat_days", "timezone", "created_by", "leader_name")
        following = RaidSignup(
            starts_at=starts_at,
            softres_sheet_id=sheet.id if sheet is not None else None,
            **{field: getattr(signup, field) for field in carried},
        )
        due = self._reminder_due(following)
        following.remind_at = due if due is not None and due > now else None
        session.add(following)
        await session.flush()
        session.add_all(
            RaidSignupAssistant(signup_id=following.id, discord_id=each.discord_id, name=each.name)
            for each in await self._assistants(signup)
        )
        signup.repeat_days = 0
        signup.post_error = None

    async def pulls_to_post(
        self, pulls_service: PullsService, *, site_guild_id: int, base_url: str
    ) -> list[RaidSignupPullPost]:
        """Finished pull reviews to post in signups' servers, oldest first.

        SideQuest's own server is left out: its pull reviews already have their own channel.
        """
        session = self.repository.session
        now = datetime.now(UTC)
        statement = (
            select(RaidSignup, DiscordServer)
            .join(DiscordServer, DiscordServer.guild_id == RaidSignup.guild_id)
            .where(
                RaidSignup.guild_id != site_guild_id,
                RaidSignup.cancelled.is_(False),
                RaidSignup.starts_at.between(now - timedelta(days=2), now + PULL_MARGIN),
                or_(
                    DiscordServer.pull_reviews == "all",
                    (DiscordServer.pull_reviews == "chosen") & RaidSignup.pull_reviews.is_(True),
                ),
                DiscordServer.seen_at >= now - SERVER_GONE_AFTER,
            )
        )
        results: list[RaidSignupPullPost] = []
        for signup, server in (await session.execute(statement)).tuples().all():
            for pull in await self._new_pulls(signup, pulls_service, now=now):
                if len(results) >= MAX_PULL_POSTS:
                    return results
                results.append(
                    RaidSignupPullPost(
                        signup_id=signup.id,
                        server_id=str(server.guild_id),
                        channel_id=str(server.pull_channel_id or signup.channel_id),
                        pull=await pulls_service.for_signup(pull, base_url=base_url),
                        review=pull.review,
                    )
                )
        return results

    async def _new_pulls(self, signup: RaidSignup, pulls_service: PullsService, *, now: datetime) -> list[Pull]:
        """This raid's reviewed pulls that aren't posted yet, once each when several raiders uploaded them."""
        session = self.repository.session
        ours = Pull.uploaded_by == signup.created_by
        if signup.softres_sheet_id is not None:
            ours = or_(ours, Pull.softres_sheet_id == signup.softres_sheet_id)
        statement = (
            select(Pull)
            .where(
                ours,
                Pull.started_at.between(signup.starts_at - PULL_MARGIN, self.ends_at(signup) + PULL_MARGIN),
                Pull.created_at >= now - PULL_POST_WINDOW,
                Pull.review_status != ReviewStatus.PENDING.value,
            )
            .order_by(Pull.started_at)
        )
        raid = raid_name_and_size(signup.raid) if signup.raid else None
        if raid is not None:
            statement = statement.where(func.lower(func.trim(Pull.zone)) == raid[0].lower())
        posted = (
            await session.execute(
                select(Pull.encounter_id, Pull.started_at)
                .join(RaidSignupPull, RaidSignupPull.pull_id == Pull.id)
                .where(RaidSignupPull.signup_id == signup.id)
            )
        ).tuples()
        seen = list(posted.all())
        window = timedelta(seconds=DEDUPE_WINDOW_SECONDS)
        fresh: list[Pull] = []
        for pull in await session.scalars(statement):
            if any(boss == pull.encounter_id and abs(at - pull.started_at) <= window for boss, at in seen):
                continue
            # PUG mode promises a logger their run stays off Discord. Only they can go back on that, by asking for it.
            if pull.uploaded_by != signup.created_by and pulls_service.is_private(pull):
                continue
            seen.append((pull.encounter_id, pull.started_at))
            fresh.append(pull)
        return fresh

    async def pull_posted(self, signup_id: UUID, public_id: str) -> None:
        """Never offer this pull for this signup again."""
        session = self.repository.session
        signup = await self.find(signup_id, lock=True)
        pull_id = await session.scalar(select(Pull.id).where(Pull.public_id == public_id))
        if pull_id is None:
            msg = "No such pull"
            raise NotFoundException(msg)
        done = await session.scalar(
            select(RaidSignupPull.id).where(RaidSignupPull.signup_id == signup.id, RaidSignupPull.pull_id == pull_id)
        )
        if done is None:
            session.add(RaidSignupPull(signup_id=signup.id, pull_id=pull_id))
        await session.commit()
