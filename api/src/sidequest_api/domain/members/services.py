"""Member persistence, Discord-driven upserts, and Battle.net linking."""

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from advanced_alchemy.repository import SQLAlchemyAsyncRepository
from advanced_alchemy.service import SQLAlchemyAsyncRepositoryService
from litestar.exceptions import NotFoundException
from sqlalchemy import delete, or_, select, update

from sidequest_api.domain.characters.services import link_battlenet_characters
from sidequest_api.domain.pvp.identity import score_character_id
from sidequest_api.lib.battlenet import BattleNetOAuthError
from sidequest_api.lib.roster import confirm_roster, unconfirm_roster
from sidequest_common.models import (
    AuctionAlert,
    AuctionWatch,
    BattlegroundScore,
    BattlenetCharacter,
    EventSignup,
    EventSignupActivity,
    EventVoicePresence,
    GroupSessionMember,
    GroupSessionPair,
    ItemWish,
    McpToken,
    Member,
    MemberActivityHour,
    MemberAwayRange,
    MemberLevel,
    MemberRoleReset,
    OfficerAudit,
    RaidSignup,
    RaidSignupAssistant,
    RaidSignupEntry,
    RaidSignupPull,
    SimJob,
    TalentBuild,
    WowCharacter,
    XPGrant,
)

if TYPE_CHECKING:
    from sidequest_common.schemas import MemberProfileIn

SIGNUP_NOTICE_LIMIT = 25


class MembersRepository(SQLAlchemyAsyncRepository[Member]):
    """Member persistence."""

    model_type = Member


class MembersService(SQLAlchemyAsyncRepositoryService[Member]):
    """Looks up and upserts members from their Discord profile."""

    repository_type = MembersRepository

    async def upsert_from_discord(self, user: dict[str, Any], guild_member: dict[str, Any] | None) -> Member:
        """Create or refresh the Member row for a Discord user that just completed OAuth login.

        ``guild_member`` is Discord's ``/users/@me/guilds/{guild_id}/member`` response, or ``None`` if the user
        isn't in the guild. Roles/nick/membership are always overwritten with the latest values from Discord.
        """
        discord_id = int(user["id"])
        member = await self.get_one_or_none(discord_id=discord_id)
        is_guild_member = guild_member is not None
        guild_nick = guild_member.get("nick") if guild_member else None
        roles = [int(role_id) for role_id in guild_member.get("roles", [])] if guild_member else []
        now = datetime.now(UTC)
        fields = {
            "discord_id": discord_id,
            "username": user["username"],
            "global_name": user.get("global_name"),
            "avatar_hash": user.get("avatar"),
            "guild_nick": guild_nick,
            "roles": roles,
            "is_guild_member": is_guild_member,
            "last_login_at": now,
        }
        if member is None:
            return await self.create(Member(**fields), auto_commit=True)
        for field, value in fields.items():
            setattr(member, field, value)
        return await self.update(member, auto_commit=True)

    async def link_battlenet(
        self, member: Member, *, account_id: int, battletag: str, character_ids: list[int] | None = None
    ) -> Member:
        """Attach a Battle.net account to ``member``; relinking the same account refreshes the BattleTag.

        ``character_ids`` (the account's WoW character ids, from the ``wow.profile`` profile fetch) replace any
        previously stored ids and are matched against roster characters right away; a relink picks up new
        characters the account has gained since the last link. Raises ``BattleNetOAuthError("battlenet_taken")``
        if another member already linked that account.
        """
        holder = await self.get_one_or_none(battlenet_id=account_id)
        if holder is not None and holder.id != member.id:
            msg = "That Battle.net account is linked to another member"
            taken = "battlenet_taken"
            raise BattleNetOAuthError(taken, msg)
        # A failed profile request is not proof the account has no characters.
        if character_ids is not None or member.battlenet_id != account_id:
            member.battlenet_character_ids = character_ids or None
        member.battlenet_id = account_id
        member.battletag = battletag
        member.battlenet_linked_at = datetime.now(UTC)
        if character_ids and member.roster_confirmed_at is None and member.roster_removed_at is None:
            in_roster_statement = select(BattlenetCharacter.blizzard_id).where(
                BattlenetCharacter.in_roster.is_(True), BattlenetCharacter.blizzard_id.in_(character_ids)
            )
            if (await self.repository.session.execute(in_roster_statement)).first() is not None:
                confirm_roster(member, via="battlenet")
        updated = await self.update(member, auto_commit=False)
        if character_ids:
            await link_battlenet_characters(self.repository.session, dict.fromkeys(character_ids, member.id))
        await self.repository.session.commit()
        return updated

    async def unlink_battlenet(self, member: Member) -> Member:
        """Remove the member's Battle.net link.

        Characters already auto-linked by it (``source="battlenet"``) stay linked, same as a claim surviving an
        unlink; only the ownership proof itself is forgotten.
        """
        member.battlenet_id = None
        member.battletag = None
        member.battlenet_character_ids = None
        member.battlenet_linked_at = None
        return await self.update(member, auto_commit=True)

    async def delete_account(self, member: Member) -> None:
        """Permanently delete ``member`` and every row that belongs to them.

        Deletes event signups explicitly rather than relying on the database's ``ON DELETE CASCADE`` alone, so
        this holds regardless of whether the engine enforces foreign keys (e.g. SQLite in tests). Also deletes
        the member's sign-up activity (the GM console's sign-up log), per-event voice-presence minutes (keyed by
        Discord ID with no FK), away date ranges, chat-XP totals in every guild (``MemberLevel``, keyed by
        Discord ID with no FK), and nulls any officer-audit rows they authored, keeping each row's
        ``actor_name`` snapshot. Moderation records (``ModCase``) are kept. The member row's ``calendar_token``
        goes with it, so the old calendar link 404s right away.

        Also deletes the member's group-voice presence (``GroupSessionMember``/``GroupSessionPair``, both keyed
        by Discord ID with no FK): once gone, group stats and the leaderboard fall back to "Unknown" for them
        with no site link. The group sessions themselves, and their ``GroupSessionTranscript`` chat logs, are
        kept like ``ModCase`` (moderation/stats history, purged on their own retention schedule); only the
        member's own minutes and pairings are erased.

        Also deletes the member's own MCP (Model Context Protocol) client tokens, their item wishlist, their
        auction price watches and any alerts those watches queued, and their saved talent-calculator builds.

        Also deletes the member's hourly activity counts (``MemberActivityHour``, keyed by Discord ID with no
        FK): stats and the Hall of Heroes activity charts stop showing them.

        Also queues a ``MemberRoleReset`` outbox row (same transaction) so the bot's ``link_roles`` plugin strips
        every Discord role it can manage from ``member``, leaving them gated behind #sign-the-ledger again.

        Also deletes the ``BattlegroundScore`` rows linked to the member's characters: their own battleground
        scoreboard rows go with their account, though the match itself (and other players' rows in it) stays.

        Also deletes the gear sims they asked for in the Discord ``sim`` forum (``SimJob``, keyed by Discord ID as
        text, otherwise purged after 7 days).

        Also deletes the raid signups they made, and their answers and assistant roles on anyone's
        (``RaidSignupEntry`` and ``RaidSignupAssistant``, keyed by Discord ID with no FK).
        """
        session = self.repository.session
        own_signups = select(RaidSignup.id).where(RaidSignup.created_by == member.id)
        for theirs in (RaidSignupEntry, RaidSignupAssistant):
            await session.execute(
                delete(theirs).where(or_(theirs.discord_id == member.discord_id, theirs.signup_id.in_(own_signups)))
            )
        await session.execute(delete(RaidSignupPull).where(RaidSignupPull.signup_id.in_(own_signups)))
        await session.execute(delete(RaidSignup).where(RaidSignup.created_by == member.id))
        await session.execute(
            delete(BattlegroundScore).where(
                score_character_id().in_(select(WowCharacter.id).where(WowCharacter.member_id == member.id))
            )
        )
        await session.execute(delete(EventSignup).where(EventSignup.member_id == member.id))
        await session.execute(delete(EventSignupActivity).where(EventSignupActivity.discord_id == member.discord_id))
        await session.execute(delete(EventVoicePresence).where(EventVoicePresence.discord_id == member.discord_id))
        await session.execute(delete(GroupSessionMember).where(GroupSessionMember.discord_id == member.discord_id))
        await session.execute(
            delete(GroupSessionPair).where(
                or_(
                    GroupSessionPair.discord_id_a == member.discord_id,
                    GroupSessionPair.discord_id_b == member.discord_id,
                )
            )
        )
        await session.execute(delete(MemberAwayRange).where(MemberAwayRange.member_id == member.id))
        await session.execute(delete(MemberLevel).where(MemberLevel.user_id == member.discord_id))
        await session.execute(delete(MemberActivityHour).where(MemberActivityHour.user_id == member.discord_id))
        await session.execute(delete(XPGrant).where(XPGrant.user_id == member.discord_id))
        await session.execute(delete(McpToken).where(McpToken.member_id == member.id))
        await session.execute(delete(ItemWish).where(ItemWish.member_id == member.id))
        await session.execute(
            delete(AuctionAlert).where(
                AuctionAlert.watch_id.in_(select(AuctionWatch.id).where(AuctionWatch.member_id == member.id))
            )
        )
        await session.execute(delete(AuctionWatch).where(AuctionWatch.member_id == member.id))
        await session.execute(delete(TalentBuild).where(TalentBuild.member_id == member.id))
        await session.execute(delete(SimJob).where(SimJob.requested_by == str(member.discord_id)))
        await session.execute(
            update(OfficerAudit).where(OfficerAudit.actor_member_id == member.id).values(actor_member_id=None)
        )
        session.add(MemberRoleReset(discord_id=member.discord_id))
        await self.delete(member.id, auto_commit=True)

    async def get_for_officer_action(self, member_id: int) -> Member:
        """``member_id``'s row. Raises ``NotFoundException`` if no such member has ever signed in."""
        member = await self.get_one_or_none(id=member_id)
        if member is None:
            msg = f"No member {member_id}"
            raise NotFoundException(msg)
        return member

    async def confirm_roster(self, member: Member, *, via: str = "officer") -> Member:
        """Mark ``member`` confirmed on the in-game guild roster. Idempotent: keeps the first confirmation time.

        ``via`` is ``"officer"`` (every session/MCP/Discord caller) or ``"battlenet"`` (the roster sync's
        auto-confirm). An officer confirmation clears a prior removal.
        """
        confirm_roster(member, via=via)
        return await self.update(member, auto_commit=True)

    async def unconfirm_roster(self, member: Member) -> Member:
        """Clear ``member``'s roster confirmation and mark it officer-removed.

        While ``roster_removed_at`` is set, the roster sync's Battle.net auto-confirm skips this member until an
        officer confirms them again.
        """
        unconfirm_roster(member)
        return await self.update(member, auto_commit=True)

    async def get_or_create_from_bot(self, discord_id: int) -> Member:
        """The ``Member`` for ``discord_id``, creating a minimal row if none exists yet.

        For bot-originated actions that know only a Discord id, not a full profile (unlike
        ``confirm_from_discord``): a later ``member-profiles`` push fills in the real name/roles. A freshly
        created row is marked a guild member, since the bot only calls this for someone acting in its guild's
        Discord; an existing row keeps whatever ``is_guild_member`` the last sign-in or push set.
        """
        member = await self.get_one_or_none(discord_id=discord_id)
        if member is None:
            member = await self.create(
                Member(discord_id=discord_id, username=str(discord_id), is_guild_member=True), auto_commit=True
            )
        return member

    async def confirm_from_discord(self, discord_id: int, profile: MemberProfileIn) -> Member:
        """Create or refresh ``discord_id``'s ``Member`` row from their Discord profile, then confirm the roster.

        Creates the row if missing (never signed in, so ``last_login_at`` stays null), else refreshes it like a
        ``member-profiles`` push. Either way confirms via ``"officer"`` and clears a prior removal. Idempotent:
        a second call for an already-confirmed member just refreshes their profile.
        """
        member = await self.get_one_or_none(discord_id=discord_id)
        fields = {
            "discord_id": discord_id,
            "username": profile.username,
            "global_name": profile.global_name,
            "avatar_hash": profile.avatar_hash,
            "guild_nick": profile.guild_nick,
            "roles": profile.roles,
            "is_guild_member": True,
        }
        if member is None:
            member = await self.create(Member(**fields), auto_commit=False)
        else:
            for field, value in fields.items():
                setattr(member, field, value)
        confirm_roster(member, via="officer")
        return await self.update(member, auto_commit=True)

    async def list_unnoticed(self, limit: int = SIGNUP_NOTICE_LIMIT) -> list[Member]:
        """Signed-in members with no signup notice posted yet, oldest first, capped at ``limit``.

        Skips a member who has never signed in (``last_login_at`` null, created by a Discord confirm): posting a
        notice for them would ask an officer to approve someone already confirmed. If they later sign in, this
        picks them up like any other member.
        """
        statement = (
            select(Member)
            .where(Member.officer_notice_posted_at.is_(None), Member.last_login_at.is_not(None))
            .order_by(Member.created_at)
            .limit(limit)
        )
        return list((await self.repository.session.execute(statement)).scalars())

    async def list_unresolved_confirmations(self, limit: int = SIGNUP_NOTICE_LIMIT) -> list[Member]:
        """Members whose posted notice message is stale: confirmed since (e.g. on the site) but not yet resolved."""
        statement = (
            select(Member)
            .where(
                Member.officer_notice_posted_at.is_not(None),
                Member.officer_notice_message_id.is_not(None),
                Member.roster_confirmed_at.is_not(None),
                Member.officer_notice_resolved_at.is_(None),
            )
            .order_by(Member.roster_confirmed_at)
            .limit(limit)
        )
        return list((await self.repository.session.execute(statement)).scalars())

    async def ack_notice(self, member: Member, *, channel_id: int, message_id: int) -> Member:
        """Record that the signup notice for ``member`` now lives at ``channel_id``/``message_id``.

        Idempotent and reusable for both the initial post and later edits: ``officer_notice_posted_at`` is set
        once, and ``officer_notice_resolved_at`` is (re)set whenever the member is currently roster-confirmed,
        since the caller is telling us the message now reflects that.
        """
        member.officer_notice_channel_id = channel_id
        member.officer_notice_message_id = message_id
        if member.officer_notice_posted_at is None:
            member.officer_notice_posted_at = datetime.now(UTC)
        member.officer_notice_resolved_at = datetime.now(UTC) if member.roster_confirmed_at is not None else None
        return await self.update(member, auto_commit=True)
