"""Servers with the bot, and the raid signups posted in them."""

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING
from urllib.parse import urlencode

from advanced_alchemy.repository import SQLAlchemyAsyncRepository
from advanced_alchemy.service import SQLAlchemyAsyncRepositoryService
from litestar.exceptions import HTTPException, NotFoundException, PermissionDeniedException, ValidationException
from litestar.status_codes import HTTP_409_CONFLICT
from sqlalchemy import delete, func, or_, select

from sidequest_api.domain.pulls.services import DEDUPE_WINDOW_SECONDS
from sidequest_api.domain.softres.services import raid_name_and_size
from sidequest_api.lib.discord import DISCORD_AUTHORIZE_URL
from sidequest_common.models import (
    DiscordServer,
    Member,
    Pull,
    RaidSignup,
    RaidSignupEntry,
    RaidSignupPull,
    SoftresSheet,
)
from sidequest_common.schemas import (
    DiscordNamed,
    DiscordServerSettings,
    DiscordServerView,
    RaidAnswer,
    RaidSignupAnswered,
    RaidSignupPerson,
    RaidSignupPost,
    RaidSignupPullPost,
    RaidSignupView,
    ReviewStatus,
)
from sidequest_common.schemas.raid_signups import MAX_SIGNUP_ENTRIES

if TYPE_CHECKING:
    from uuid import UUID

    from sidequest_api.domain.pulls.services import PullsService
    from sidequest_common.schemas import (
        DiscordServerReport,
        DiscordServerSettingsUpdate,
        RaidSignupAnswer,
        RaidSignupCreate,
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
SEATED = (RaidAnswer.GOING.value, RaidAnswer.LATE.value)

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

    async def runs(self, signup: RaidSignup, discord_id: int) -> bool:
        """Whether this Discord user may change ``signup``: whoever made it, or anyone with Manage Server there."""
        creator = await self.repository.session.get(Member, signup.created_by)
        if creator is not None and creator.discord_id == discord_id:
            return True
        server = await self._server(signup)
        return server is not None and DiscordServersService.manages(server, discord_id)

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
        ends_at = self.ends_at(signup)
        message_url = None
        if signup.message_id is not None:
            message_url = f"https://discord.com/channels/{signup.guild_id}/{signup.channel_id}/{signup.message_id}"
        return RaidSignupPost(
            id=signup.id,
            server_id=str(signup.guild_id),
            server_name=server.name if server is not None else "Discord",
            title=signup.title,
            description=signup.description,
            raid=signup.raid,
            raid_name=raid[0] if raid else None,
            loot="softres" if signup.loot == "softres" else "msos",
            softres_code=code,
            starts_at=signup.starts_at,
            ends_at=ends_at,
            size=signup.size,
            pull_reviews=signup.pull_reviews,
            leader_name=signup.leader_name,
            closed=signup.closed or datetime.now(UTC) >= ends_at,
            cancelled=signup.cancelled,
            message_url=message_url,
            post_error=signup.post_error,
            people=[RaidSignupPerson.model_validate(entry) for entry in entries],
            leader_id=str(leader.discord_id) if leader is not None else "",
            attending_ids=[str(entry.discord_id) for entry in entries if entry.status in SEATED],
            channel_id=str(signup.channel_id),
            message_id=str(signup.message_id) if signup.message_id is not None else None,
            version=signup.version,
            url=f"{base_url}/signups/?id={signup.id}",
            softres_url=f"{base_url}/softres/sheet/?id={code}" if code else None,
        )

    async def view(self, signup: RaidSignup, member: Member | None, *, base_url: str) -> RaidSignupView:
        """``signup`` as this visitor may see it. Only whoever runs it learns why a post failed."""
        post = await self.post(signup, base_url=base_url)
        can_manage = member is not None and await self.runs(signup, member.discord_id)
        fields = {name: getattr(post, name) for name in RaidSignupView.model_fields}
        fields["can_manage"] = can_manage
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
        """``member``'s own signups whose raid isn't long over, soonest first."""
        statement = (
            select(RaidSignup)
            .where(RaidSignup.created_by == member.id, RaidSignup.starts_at >= datetime.now(UTC) - POST_WINDOW)
            .order_by(RaidSignup.starts_at)
        )
        signups = await self.repository.session.scalars(statement)
        return [await self.view(signup, member, base_url=base_url) for signup in signups.all()]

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
            pull_reviews=data.pull_reviews,
            created_by=member.id,
            leader_name=member.display_name,
        )
        return await self.create(signup, auto_commit=True, auto_refresh=True)

    async def change(self, signup_id: UUID, discord_id: int, data: RaidSignupUpdate) -> RaidSignup:
        """Change a signup, as whoever runs it."""
        signup = await self.find(signup_id, lock=True)
        if not await self.runs(signup, discord_id):
            msg = "Only the raid leader or a server manager can change this signup"
            raise PermissionDeniedException(msg)
        if signup.cancelled:
            msg = "This raid was cancelled"
            raise _conflict(msg)
        for field, value in data.model_dump(exclude_unset=True, exclude_none=True).items():
            setattr(signup, field, value)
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

    async def answer(
        self, signup_id: UUID, discord_id: int, data: RaidSignupAnswer, *, base_url: str
    ) -> RaidSignupAnswered:
        """Record someone's click. Asking to come when every seat is taken puts them on the bench."""
        signup = await self._open(signup_id)
        entries = await self._entries(signup)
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

        taken = sum(1 for other in entries if other.discord_id != discord_id and other.status in SEATED)
        benched = data.status.value in SEATED and taken >= signup.size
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
        signup.version += 1
        await self.repository.session.commit()
        await self.repository.session.refresh(signup)
        return RaidSignupAnswered(
            signup=await self.post(signup, base_url=base_url),
            status=status,
            benched=benched,
            needs_spec=role is not None and wow_class is None,
        )

    async def withdraw(self, signup_id: UUID, discord_id: int, *, base_url: str) -> RaidSignupPost:
        """Take someone off a signup entirely."""
        signup = await self._open(signup_id)
        await self.repository.session.execute(
            delete(RaidSignupEntry).where(
                RaidSignupEntry.signup_id == signup.id, RaidSignupEntry.discord_id == discord_id
            )
        )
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
