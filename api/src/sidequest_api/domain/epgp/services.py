"""EPGP loot system services.

The ``SQX1:`` import, decayed-on-read standings, ledger/loot/progression reads, the ``SQI1:`` game-import string,
officer adjustments/characters/roster/sync-tokens, and member self-service characters. See
``local://addon-contract.md``. Decay is never stored: every read applies ``AMOUNT * 0.85 ** resets`` from
``EpgpLedgerEntry.at`` to "now" (weekly resets land Tuesday 15:00 UTC).
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import logging
import re
import secrets
import string
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from litestar.exceptions import HTTPException, NotFoundException, PermissionDeniedException, ValidationException
from litestar.status_codes import HTTP_409_CONFLICT, HTTP_429_TOO_MANY_REQUESTS
from pydantic import ValidationError
from sqlalchemy import delete, func, or_, select, union

from sidequest_api.domain.characters.services import character_display_name, upsert_character_profession
from sidequest_api.domain.recruitment.services import RecruitmentService, build_leaders, winning_groups
from sidequest_api.domain.softres.services import SoftresService
from sidequest_api.domain.weekly.services import latest_issue
from sidequest_api.lib.discord import avatar_url
from sidequest_api.lib.member_auth import is_officer
from sidequest_api.lib.officers import is_officer_character
from sidequest_common.models import (
    AuctionHousePriceRow,
    BattlegroundMatch,
    BattlegroundScore,
    BattlenetCharacter,
    CharacterDirectoryChar,
    CharacterDirectoryCooldowns,
    CharacterDirectoryMarket,
    CharacterDirectorySection,
    CharacterDirectoryStock,
    CharacterProfession,
    CharacterRecipeLink,
    Encounter,
    EpgpDeviceAuthorization,
    EpgpImportAudit,
    EpgpLedgerEntry,
    EpgpSyncToken,
    EventSignup,
    GuildAnnouncement,
    GuildBankLogEntry,
    GuildEvent,
    GuildLogEntry,
    GuildNewsEvent,
    GuildRank,
    GuildRecruit,
    GuildRosterSnapshot,
    ItemName,
    ItemWish,
    LootAward,
    Member,
    MemberBadge,
    MemberNote,
    ProfessionRecipe,
    RaidSession,
    RecruitmentRecruit,
    RecruitVote,
    SessionCharacterPresence,
    WowCharacter,
)
from sidequest_common.schemas import (
    BADGES,
    BASE_GP,
    CHASE_MULTIPLIER,
    DECAY_PERCENT,
    DRIVE_PRIZE_COPPER,
    DRIVE_SETTLE_DAYS,
    EP_VALUES,
    EPGP_RULES,
    GP_BY_INVTYPE,
    IMPORT_PRICES_LIMIT,
    INACTIVE_AFTER_DAYS,
    LEFT_GUILD_AFTER_DAYS,
    LEGENDARY_GP,
    LEVEL_MILESTONE_STEP,
    MAX_DEVICE_NAME_LENGTH,
    MAX_GAME_IMPORT_RECRUITERS,
    MAX_GAME_IMPORT_RECRUITING_DAYS,
    MAX_GAME_IMPORT_RECRUITING_DRIVES,
    MAX_GAME_IMPORT_RECRUITING_LEADERS,
    MAX_IMPORT_BYTES,
    MAX_IMPORT_DRIVE_RECRUITS,
    MAX_RECRUITMENT_LEADERS,
    MIN_GP,
    NO_SIGNUP_KINDS,
    OS_PERCENT,
    ROLE_KINDS,
    SAME_MATCH_SECONDS,
    TRIAL_DAYS,
    WEEKLY_RESET_HOUR_UTC,
    WEEKLY_RESET_WEEKDAY,
    AnnouncementImportCounts,
    AwardImportCounts,
    BankImportCounts,
    BattlegroundImportCounts,
    CharacterSource,
    CouncilKind,
    CouncilLogEntry,
    CouncilLogKind,
    CouncilLogPage,
    DeviceAuthorizationPollStatus,
    DeviceAuthorizationStatus,
    DirCdSection,
    DirCharSection,
    DirectoryImportCounts,
    DirectorySectionImportCounts,
    DirMarketSection,
    DirProfSection,
    DirStockSection,
    DriveRecruitReason,
    DriveRecruitStatus,
    EpgpAdjustmentCreate,
    EpgpCharacter,
    EpgpCharacterList,
    EpgpCharacterUpdate,
    EpgpDeviceAuthorizationCreate,
    EpgpDeviceAuthorizationCreated,
    EpgpDeviceAuthorizationPoll,
    EpgpDeviceAuthorizationPollResult,
    EpgpDeviceAuthorizationStatus,
    EpgpGameImport,
    EpgpImportResult,
    EpgpLedgerPage,
    EpgpLedgerRow,
    EpgpLootPage,
    EpgpLootRow,
    EpgpProgression,
    EpgpProgressionEncounter,
    EpgpProgressionInstance,
    EpgpRoster,
    EpgpRosterRow,
    EpgpRosterUpdate,
    EpgpRules,
    EpgpStandings,
    EpgpStandingsRow,
    EpgpSyncTokenCreate,
    EpgpSyncTokenCreated,
    EpgpSyncTokenList,
    EpgpSyncTokenMe,
    EpgpSyncTokenSummary,
    EventKind,
    ExportBattleground,
    ExportDirectoryEntry,
    ExportGuildLogEntry,
    ExportPayload,
    ExportRecruitPayoutPaid,
    ExportRecruitVote,
    GameImportBadgeRef,
    GameImportCharacter,
    GameImportCrafter,
    GameImportDrive,
    GameImportDriveLeader,
    GameImportDriveRecruit,
    GameImportEvent,
    GameImportInactiveMember,
    GameImportLedgerEntry,
    GameImportLootEntry,
    GameImportMember,
    GameImportNews,
    GameImportOfficerNote,
    GameImportOfficerPart,
    GameImportOfficerRecruit,
    GameImportPayload,
    GameImportPrice,
    GameImportProfession,
    GameImportRecruiter,
    GameImportRecruiting,
    GameImportRecruitingDrive,
    GameImportRecruitingLeader,
    GameImportRecruitingTotals,
    GameImportRecruitPayout,
    GameImportReputation,
    GameImportSheet,
    GameImportSignup,
    GameImportStandingsRow,
    GameImportUnseenMember,
    GuildLogImportCounts,
    ImportAttendanceResult,
    ImportCounts,
    LedgerKind,
    LootImportCounts,
    LootResponse,
    MemberNoteImportCounts,
    MyCharacterCreate,
    ProfessionImportCounts,
    RaidStatus,
    RecruitChecklist,
    RecruitImportCounts,
    RecruitPayoutImportCounts,
    RosterImportCounts,
    SignupImportCounts,
    SignupRole,
    SignupStatus,
    WowClass,
    canonical_character_name,
    character_key,
)

if TYPE_CHECKING:
    from collections.abc import Sequence
    from uuid import UUID

    from sqlalchemy.ext.asyncio import AsyncSession

    from sidequest_api.domain.calendar.services import CalendarService
    from sidequest_common.schemas import (
        ExportAnnouncement,
        ExportBankEntry,
        ExportMemberNote,
        ExportProfession,
        ExportRecruit,
        ExportRoster,
        ExportSignupV2,
    )

EXPORT_PREFIX = "SQX1:"
IMPORT_PREFIX = "SQI1:"
_EXPORT_STRING_RE = re.compile(r"SQX1:([A-Za-z0-9+/=]+)")
_GAME_IMPORT_WINDOW_BEFORE = timedelta(hours=6)
_GAME_IMPORT_WINDOW_AFTER = timedelta(days=14)
_GAME_IMPORT_PAST_WINDOW = timedelta(days=30)
_GAME_IMPORT_PAST_LIMIT = 20
# Two officers who read the same guild bank log row export it with different ids: the game gives a row's age, not
# its time, so each addon estimates `at` from when it looked. The addon matches its own repeat captures within two
# hours (Bank.lua SEEN_TOLERANCE); the site does the same across officers.
_BANK_SAME_ROW_TOLERANCE = timedelta(hours=2)
_ROLE_KINDS = tuple(kind.value for kind in ROLE_KINDS)
_TOKEN_ALPHABET = string.ascii_letters + string.digits + "-_"
_TOKEN_PREFIX = "sqs_"  # noqa: S105 - not a password, a public token format prefix
_TOKEN_RANDOM_LENGTH = 40
_DEVICE_CODE_BYTES = 32
_USER_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O/1/I/L, unambiguous when read aloud
_USER_CODE_LENGTH = 8
_DEVICE_AUTH_TTL = timedelta(seconds=600)
_DEVICE_AUTH_POLL_INTERVAL = 5
_DEVICE_AUTH_PENDING_CAP = 500
_DEVICE_AUTH_USER_CODE_ATTEMPTS = 50

logger = logging.getLogger(__name__)


def _reset_boundary_on_or_before(moment: datetime) -> datetime:
    """The most recent weekly reset instant (Tuesday 15:00 UTC) at or before ``moment``."""
    days_since = (moment.weekday() - WEEKLY_RESET_WEEKDAY) % 7
    candidate = (moment - timedelta(days=days_since)).replace(
        hour=WEEKLY_RESET_HOUR_UTC, minute=0, second=0, microsecond=0
    )
    if candidate > moment:
        candidate -= timedelta(days=7)
    return candidate


def _order_game_import_drive_recruits(rows: Sequence[RecruitmentRecruit]) -> list[GameImportDriveRecruit]:
    """``rows`` as ``GameImportDriveRecruit``, in contract order.

    Counting (soonest ``qualifies_at`` first), then invited (newest invite first), then qualified (newest first),
    then disqualified (newest first).
    """
    counting = sorted(
        (row for row in rows if row.status == "counting"),
        key=lambda row: row.qualifies_at or datetime.max.replace(tzinfo=UTC),
    )
    invited = sorted((row for row in rows if row.status == "invited"), key=lambda row: row.invited_at, reverse=True)
    qualified = sorted(
        (row for row in rows if row.status == "qualified"),
        key=lambda row: row.qualified_at or row.invited_at,
        reverse=True,
    )
    disqualified = sorted(
        (row for row in rows if row.status == "disqualified"), key=lambda row: row.updated_at, reverse=True
    )
    ordered = [*counting, *invited, *qualified, *disqualified]
    return [
        GameImportDriveRecruit(
            recruit=row.recruit_name,
            inviter=row.inviter_name,
            status=DriveRecruitStatus(row.status),
            reason=DriveRecruitReason(row.reason) if row.reason else None,
            qualifies_at=int(row.qualifies_at.timestamp()) if row.qualifies_at else None,
        )
        for row in ordered
    ]


def _recruiting_identity(
    row: RecruitmentRecruit,
    characters_by_id: dict[UUID, WowCharacter],
    members_by_id: dict[int, Member],
    officer_character_ids: set[UUID],
) -> tuple[str, str] | None:
    """``(key, display name)`` for the recruiter owning ``row``'s invite, or ``None`` if that recruiter is an officer.

    Grouped per member (if the inviter character is linked), else per character, else per bare inviter name.
    """
    character = characters_by_id.get(row.inviter_character_id) if row.inviter_character_id else None
    if character is None:
        return f"name:{row.inviter_name}", row.inviter_name
    if character.id in officer_character_ids:
        return None
    if character.member_id is not None:
        member = members_by_id.get(character.member_id)
        name = member.display_name if member is not None else row.inviter_name
        return f"member:{character.member_id}", name
    return f"character:{character.id}", row.inviter_name


def _recruiting_daily_counts(
    drive: GuildEvent, ends_at: datetime, group: Sequence[RecruitmentRecruit]
) -> tuple[list[int], list[int]]:
    """``(daily_invites, daily_joins)`` per UTC day from the drive's start day to its end day. Officers left out."""
    start_day = drive.starts_at.date()
    day_count = min((ends_at.date() - start_day).days + 1, MAX_GAME_IMPORT_RECRUITING_DAYS)
    daily_invites = [0] * day_count
    daily_joins = [0] * day_count
    for row in group:
        if row.reason == "officer":
            continue
        invite_offset = (row.invited_at.date() - start_day).days
        if 0 <= invite_offset < day_count:
            daily_invites[invite_offset] += 1
        if row.joined_at is not None:
            join_offset = (row.joined_at.date() - start_day).days
            if 0 <= join_offset < day_count:
                daily_joins[join_offset] += 1
    return daily_invites, daily_joins


def resets_since(at: datetime, now: datetime) -> int:
    """How many weekly resets have landed strictly between ``at`` and ``now``."""
    if now <= at:
        return 0
    last_before_now = _reset_boundary_on_or_before(now)
    last_before_at = _reset_boundary_on_or_before(at)
    if last_before_now <= last_before_at:
        return 0
    return (last_before_now - last_before_at).days // 7


def decayed_amount(amount: int, at: datetime, now: datetime) -> float:
    """``amount`` after applying ``DECAY_PERCENT`` weekly decay for every reset since ``at``."""
    return amount * ((1 - DECAY_PERCENT / 100) ** resets_since(at, now))


def _import_professions(sheet: dict[str, Any] | None) -> list[GameImportProfession]:
    """A character's professions from its stored Battle.net sheet, for the addon's item-level-style fallback."""
    if sheet is None:
        return []
    return [
        GameImportProfession(name=profession["name"], skill=profession["skill"], max_skill=profession["max_skill"])
        for profession in sheet.get("professions", [])
    ]


def _import_reputations(sheet: dict[str, Any] | None) -> list[GameImportReputation]:
    """A character's tracked reputations from its stored Battle.net sheet.

    Lines stored before ``faction_id``/``tier`` were added (refreshed within 6h) are skipped.
    """
    if sheet is None:
        return []
    reputations = []
    for reputation in sheet.get("reputations", []):
        faction_id = reputation.get("faction_id")
        tier = reputation.get("tier")
        if faction_id is None or tier is None:
            continue
        reputations.append(
            GameImportReputation(
                faction_id=faction_id, standing=tier + 1, value=reputation["value"], max=reputation["max"]
            )
        )
    return reputations


def _game_import_character(
    character: WowCharacter, level: int, battlenet: tuple[int | None, str | None, dict[str, Any] | None] | None
) -> GameImportCharacter:
    """One character's game-import row: live roster data plus its stored Battle.net fallback fields."""
    item_level, spec, sheet = battlenet if battlenet is not None else (None, None, None)
    return GameImportCharacter(
        name=character.key,
        wow_class=WowClass(character.wow_class) if character.wow_class else None,
        level=level,
        is_main=character.is_main,
        item_level=item_level,
        spec=spec,
        professions=_import_professions(sheet),
        reputations=_import_reputations(sheet),
    )


_character_key = character_key
_NO_SIGNUP_KIND_VALUES = {kind.value for kind in NO_SIGNUP_KINDS}


class EpgpService:
    """Everything the EPGP domain reads or writes."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    @property
    def session(self) -> AsyncSession:
        """The request's session."""
        return self._session

    # --- Import: SQX1: parsing -------------------------------------------------------------------------------

    def _decode_payload(self, raw_text: str) -> ExportPayload:
        match = _EXPORT_STRING_RE.search(raw_text)
        if match is None:
            msg = "No SQX1: export string found in payload"
            raise ValidationException(msg)
        try:
            decoded = base64.b64decode(match.group(1), validate=True)
        except binascii.Error as exc:
            msg = "SQX1: export string is not valid base64"
            raise ValidationException(msg) from exc
        if len(decoded) > MAX_IMPORT_BYTES:
            msg = f"Decoded export payload exceeds {MAX_IMPORT_BYTES} bytes"
            raise ValidationException(msg)
        try:
            data = json.loads(decoded.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            msg = "SQX1: export string does not decode to JSON"
            raise ValidationException(msg) from exc
        try:
            payload = ExportPayload.model_validate(data)
        except ValidationError as exc:
            first = exc.errors()[0]
            loc = ".".join(str(part) for part in first["loc"])
            msg = f"Invalid export payload at {loc or '<root>'}: {first['msg']}"
            raise ValidationException(msg) from exc
        if payload.v not in (1, 2):
            msg = f"Unsupported export payload version {payload.v}"
            raise ValidationException(msg)
        return payload

    async def _get_or_create_character(
        self, cache: dict[str, WowCharacter], character: str, wow_class: str | None, seen_at: datetime
    ) -> WowCharacter:
        key = _character_key(character)
        row = cache.get(key)
        if row is None:
            row = (
                await self._session.execute(select(WowCharacter).where(WowCharacter.key == key))
            ).scalar_one_or_none()
            if row is None:
                canonical = canonical_character_name(character)
                name, _, surname = canonical.partition("-")
                row = WowCharacter(name=name, surname=surname or None, realm="", key=key, source="import")
                self._session.add(row)
                await self._session.flush()
                await self._auto_link_character(row)
            cache[key] = row
        if wow_class is not None:
            row.wow_class = wow_class
        if row.last_seen_at is None or seen_at > row.last_seen_at:
            row.last_seen_at = seen_at
        return row

    async def _auto_link_character(self, character: WowCharacter) -> None:
        """Link ``character`` to a member when its name matches exactly one member's sign-up character."""
        if character.member_id is not None:
            return
        statement = select(EventSignup.member_id, EventSignup.character).where(EventSignup.character.is_not(None))
        candidate_ids = {
            member_id
            for member_id, signup_character in (await self._session.execute(statement)).all()
            if signup_character and character_key(signup_character) in (character.key, character.name.lower())
        }
        if len(candidate_ids) == 1:
            character.member_id = next(iter(candidate_ids))
            character.source = "signup"

    async def _conflicting_session(
        self, *, instance_id: int, started_at: datetime, ended_at: datetime, recorder: str, external_id: str
    ) -> bool:
        statement = (
            select(RaidSession.id)
            .where(
                RaidSession.instance_id == instance_id,
                RaidSession.recorder != recorder,
                RaidSession.external_id != external_id,
                RaidSession.started_at < ended_at,
                RaidSession.ended_at > started_at,
            )
            .limit(1)
        )
        return (await self._session.execute(statement)).scalar_one_or_none() is not None

    async def _session_internal_id(self, session_id_map: dict[str, UUID | None], external_id: str) -> UUID | None:
        if external_id in session_id_map:
            return session_id_map[external_id]
        row_id = (
            await self._session.execute(select(RaidSession.id).where(RaidSession.external_id == external_id))
        ).scalar_one_or_none()
        session_id_map[external_id] = row_id
        return row_id

    async def import_payload(self, raw_text: str, actor: Member, *, acting_as_officer: bool) -> EpgpImportResult:
        """Decode, validate, and upsert one ``SQX1:`` export string. Readable ``ValidationException`` on bad input.

        Idempotent by each record's ``external_id``: re-importing the same string creates no new rows. Sessions
        that conflict with a different recorder's overlapping session (same ``instance_id``) are skipped, along
        with their encounters/loot/awards, and listed in the result's ``conflicts``.
        """
        payload = self._decode_payload(raw_text)
        character_cache: dict[str, WowCharacter] = {}

        if acting_as_officer:
            result = await self._import_officer_scope(payload, actor, character_cache)
        else:
            result = await self._import_member_scope(payload, actor, character_cache)

        # Both guild scopes commit first: a stale raid sheet must not block the
        # roster. Companion treats 401/403 as a broken login, not a sheet error.
        if payload.softres_update is not None:
            try:
                result.softres_update = await SoftresService(session=self._session).apply_addon_update(
                    payload.softres_update, actor, acting_as_officer=acting_as_officer
                )
            except PermissionDeniedException as exc:
                # Sync is on by default in the addon, so a raider who took over a run may send someone else's sheet.
                await self._session.rollback()
                result.softres_update = {"status": "unchanged", "message": exc.detail}
            except HTTPException as exc:
                await self._session.rollback()
                reason = (
                    "The website has newer edits. Save your local picks before importing again."
                    if exc.status_code == HTTP_409_CONFLICT
                    else exc.detail
                )
                detail = f"Guild data synced. SoftRes not updated: {reason} Pause sync in Raids > Reserves > Sheet."
                raise HTTPException(status_code=HTTP_409_CONFLICT, detail=detail) from exc
            await self._session.commit()
        return result

    async def _import_officer_scope(  # noqa: C901, PLR0912, PLR0915 - one linear upsert pass per contract section
        self, payload: ExportPayload, actor: Member, character_cache: dict[str, WowCharacter]
    ) -> EpgpImportResult:
        session_counts = ImportCounts()
        session_id_map: dict[str, UUID | None] = {}
        conflicts: list[str] = []
        for entry in payload.sessions:
            started_at = datetime.fromtimestamp(entry.started_at, tz=UTC)
            ended_at = datetime.fromtimestamp(entry.ended_at, tz=UTC) if entry.ended_at is not None else started_at
            if await self._conflicting_session(
                instance_id=entry.instance_id,
                started_at=started_at,
                ended_at=ended_at,
                recorder=payload.recorder,
                external_id=entry.id,
            ):
                conflicts.append(entry.id)
                session_id_map[entry.id] = None
                continue
            existing = (
                await self._session.execute(select(RaidSession).where(RaidSession.external_id == entry.id))
            ).scalar_one_or_none()
            is_new = existing is None
            row = existing or RaidSession(external_id=entry.id)
            row.event_id = entry.event_id
            row.instance_name = entry.instance_name
            row.instance_id = entry.instance_id
            row.difficulty_id = entry.difficulty_id
            row.size = entry.size
            row.recorder = payload.recorder
            row.started_at = started_at
            row.ended_at = ended_at
            if is_new:
                self._session.add(row)
            await self._session.flush()
            session_id_map[entry.id] = row.id
            if is_new:
                session_counts.new += 1
            else:
                session_counts.updated += 1
            for member_row in entry.members:
                last_seen = datetime.fromtimestamp(member_row.last_seen, tz=UTC)
                character = await self._get_or_create_character(
                    character_cache,
                    member_row.character,
                    member_row.wow_class.value if member_row.wow_class else None,
                    last_seen,
                )
                first_seen = datetime.fromtimestamp(member_row.first_seen, tz=UTC)
                presence = (
                    await self._session.execute(
                        select(SessionCharacterPresence).where(
                            SessionCharacterPresence.session_id == row.id,
                            SessionCharacterPresence.character_id == character.id,
                        )
                    )
                ).scalar_one_or_none()
                if presence is None:
                    self._session.add(
                        SessionCharacterPresence(
                            session_id=row.id,
                            character_id=character.id,
                            first_seen=first_seen,
                            last_seen=last_seen,
                            standby=member_row.standby,
                        )
                    )
                else:
                    presence.first_seen = min(presence.first_seen, first_seen)
                    presence.last_seen = max(presence.last_seen, last_seen)
                    presence.standby = member_row.standby
            await self._session.flush()

        encounter_counts = ImportCounts()
        encounter_id_map: dict[str, UUID | None] = {}
        for encounter in payload.encounters:
            if encounter.session_id is None:
                encounter_id_map[encounter.id] = None
                continue
            session_internal_id = await self._session_internal_id(session_id_map, encounter.session_id)
            if session_internal_id is None:
                encounter_id_map[encounter.id] = None
                continue
            existing = (
                await self._session.execute(select(Encounter).where(Encounter.external_id == encounter.id))
            ).scalar_one_or_none()
            is_new = existing is None
            row = existing or Encounter(external_id=encounter.id)
            row.session_id = session_internal_id
            row.encounter_id = encounter.encounter_id
            row.name = encounter.name
            row.size = encounter.size
            row.difficulty_id = encounter.difficulty_id
            row.success = encounter.success
            started_at = datetime.fromtimestamp(encounter.started_at, tz=UTC)
            row.started_at = started_at
            row.ended_at = (
                datetime.fromtimestamp(encounter.ended_at, tz=UTC) if encounter.ended_at is not None else started_at
            )
            row.characters = list(encounter.characters)
            row.standby = list(encounter.standby)
            if is_new:
                self._session.add(row)
                encounter_counts.new += 1
                if row.success:
                    await self._add_boss_kill_news(row, session_internal_id)
            else:
                encounter_counts.updated += 1
            await self._session.flush()
            encounter_id_map[encounter.id] = row.id

        loot_counts = LootImportCounts()
        loot_id_map: dict[str, UUID | None] = {}
        for item in payload.loot:
            if item.session_id is None:
                loot_id_map[item.id] = None
                continue
            session_internal_id = await self._session_internal_id(session_id_map, item.session_id)
            if session_internal_id is None:
                loot_id_map[item.id] = None
                continue
            encounter_internal_id = None
            if item.encounter_row_id is not None:
                if item.encounter_row_id in encounter_id_map:
                    encounter_internal_id = encounter_id_map[item.encounter_row_id]
                else:
                    encounter_internal_id = (
                        await self._session.execute(
                            select(Encounter.id).where(Encounter.external_id == item.encounter_row_id)
                        )
                    ).scalar_one_or_none()
            at = datetime.fromtimestamp(item.at, tz=UTC)
            character = await self._get_or_create_character(character_cache, item.character, None, at)
            existing = (
                await self._session.execute(select(LootAward).where(LootAward.external_id == item.id))
            ).scalar_one_or_none()
            if existing is not None and existing.voided_at is not None:
                loot_id_map[item.id] = existing.id
                continue
            is_new = existing is None
            row = existing or LootAward(external_id=item.id)
            row.session_id = session_internal_id
            row.encounter_id = encounter_internal_id
            row.item_id = item.item_id
            row.item_name = item.item_name
            row.quality = item.quality
            row.inv_type = item.inv_type
            row.character_id = character.id
            row.response = item.response.value
            row.gp = item.gp
            row.at = at
            row.officer = item.officer
            row.council_reason = item.council_reason
            row.council_kind = item.council_kind.value if item.council_kind else None
            if is_new:
                self._session.add(row)
                await self._session.flush()
                if item.voided:
                    row.voided_at = at
                loot_counts.new += 1
                if not item.voided and item.response in (LootResponse.MS, LootResponse.OS):
                    await self._add_news(
                        source_key=f"loot:{row.id}",
                        kind="loot",
                        text=f"{character.name} won {row.item_name}!",
                        at=at,
                        character=character.key,
                        item_id=row.item_id,
                        quality=row.quality,
                    )
            elif item.voided:
                row.voided_at = at
                loot_counts.voided += 1
            else:
                loot_counts.updated += 1
            loot_id_map[item.id] = row.id

        award_counts = AwardImportCounts()
        for award in payload.awards:
            session_internal_id: UUID | None = None
            if award.session_id is not None:
                session_internal_id = await self._session_internal_id(session_id_map, award.session_id)
                if session_internal_id is None:
                    continue
            loot_internal_id = None
            if award.loot_id is not None:
                if award.loot_id in loot_id_map:
                    loot_internal_id = loot_id_map[award.loot_id]
                else:
                    loot_internal_id = (
                        await self._session.execute(select(LootAward.id).where(LootAward.external_id == award.loot_id))
                    ).scalar_one_or_none()
            at = datetime.fromtimestamp(award.at, tz=UTC)
            character = await self._get_or_create_character(character_cache, award.character, None, at)
            existing = (
                await self._session.execute(select(EpgpLedgerEntry).where(EpgpLedgerEntry.external_id == award.id))
            ).scalar_one_or_none()
            if existing is not None and existing.voided_at is not None:
                continue
            is_new = existing is None
            row = existing or EpgpLedgerEntry(external_id=award.id)
            row.kind = award.kind.value
            row.amount = award.amount
            row.reason = award.reason.value
            row.note = award.note
            row.character_id = character.id
            row.member_id = None
            row.loot_id = loot_internal_id
            row.session_id = session_internal_id
            row.at = at
            row.officer = award.officer
            row.source = "addon"
            if is_new:
                self._session.add(row)
                await self._session.flush()
                if award.voided:
                    row.voided_at = at
                award_counts.new += 1
            elif award.voided:
                row.voided_at = at
                award_counts.voided += 1
            else:
                award_counts.updated += 1

        roster_counts = await self._import_roster(payload.roster, character_cache)
        profession_counts = await self._import_professions(payload.professions, character_cache)
        signup_counts = await self._import_signups_v2(payload.signups, character_cache)
        bank_counts = await self._import_bank(payload.bank, character_cache, payload.recorder)
        announcement_counts = await self._import_announcements(payload.announcements)
        recruit_counts = await self._import_recruits(payload.recruits, character_cache)
        note_counts = await self._import_member_notes(payload.member_notes, character_cache)
        await self._import_item_names(payload.item_names)
        directory_counts = await self._import_directory(payload.directory, payload.recipe_names, character_cache)
        battleground_counts = await self._import_battlegrounds(payload.battlegrounds, payload.recorder)
        guild_log_counts = await self._import_guild_log(payload.guild_log, payload.recorder)
        recruit_payout_counts = await self._import_recruit_payouts_paid(payload.recruit_payouts_paid)
        await RecruitmentService(self._session).evaluate()

        hand_off_event_id: UUID | None = None
        total_marked = 0
        now = datetime.now(UTC)
        for entry in payload.sessions:
            if session_id_map.get(entry.id) is None or entry.event_id is None:
                continue
            event = await self._session.get(GuildEvent, entry.event_id)
            if event is None:
                continue
            if hand_off_event_id is None:
                hand_off_event_id = entry.event_id
            member_standby: dict[int, bool] = {}
            for member_row in entry.members:
                character = character_cache.get(_character_key(member_row.character))
                if character is None or character.member_id is None:
                    continue
                member_standby[character.member_id] = member_row.standby
            for member_id, standby in member_standby.items():
                signup = (
                    await self._session.execute(
                        select(EventSignup).where(
                            EventSignup.event_id == entry.event_id, EventSignup.member_id == member_id
                        )
                    )
                ).scalar_one_or_none()
                if signup is None:
                    char_name = next(
                        (
                            member_row.character[:24]
                            for member_row in entry.members
                            if character_cache.get(_character_key(member_row.character))
                            and character_cache[_character_key(member_row.character)].member_id == member_id
                        ),
                        None,
                    )
                    self._session.add(
                        EventSignup(
                            event_id=entry.event_id,
                            member_id=member_id,
                            character=char_name,
                            status="signed",
                            attended=True,
                            is_walk_in=True,
                            bench=standby,
                        )
                    )
                    total_marked += 1
                elif signup.attended is None:
                    signup.attended = True
                    total_marked += 1
            if event.attendance_taken_at is None:
                event.attendance_taken_at = now

        self._session.add(
            EpgpImportAudit(
                member_id=actor.id,
                recorder=payload.recorder,
                counts={
                    "sessions": session_counts.model_dump(),
                    "encounters": encounter_counts.model_dump(),
                    "loot": loot_counts.model_dump(),
                    "awards": award_counts.model_dump(),
                    "conflicts": conflicts,
                    "roster": roster_counts.model_dump(),
                    "professions": profession_counts.model_dump(),
                    "signups": signup_counts.model_dump(),
                    "bank": bank_counts.model_dump(),
                    "announcements": announcement_counts.model_dump(),
                    "recruits": recruit_counts.model_dump(),
                    "member_notes": note_counts.model_dump(),
                    "directory": directory_counts.model_dump(),
                    "battlegrounds": battleground_counts.model_dump(),
                    "guild_log": guild_log_counts.model_dump(),
                    "recruit_payouts_paid": recruit_payout_counts.model_dump(),
                },
            )
        )
        await self._session.commit()

        unlinked = sorted({row.key for row in character_cache.values() if row.member_id is None})
        return EpgpImportResult(
            recorder=payload.recorder,
            sessions=session_counts,
            encounters=encounter_counts,
            loot=loot_counts,
            awards=award_counts,
            unlinked_characters=unlinked,
            attendance=ImportAttendanceResult(event_id=hand_off_event_id, marked=total_marked),
            conflicts=conflicts,
            roster=roster_counts,
            professions=profession_counts,
            signups=signup_counts,
            bank=bank_counts,
            announcements=announcement_counts,
            recruits=recruit_counts,
            member_notes=note_counts,
            directory=directory_counts,
            battlegrounds=battleground_counts,
            guild_log=guild_log_counts,
            recruit_payouts_paid=recruit_payout_counts,
        )

    async def _import_member_scope(
        self, payload: ExportPayload, actor: Member, character_cache: dict[str, WowCharacter]
    ) -> EpgpImportResult:
        """The non-officer import path: apply only the holder's own linked characters' ``directory``/``signups``.

        Every other section is ignored without error. No ``EpgpImportAudit`` row is written (no officer-import
        side effects), and no recruitment evaluation or attendance hand-off runs. If the holder has no linked
        characters, every count is zero.
        """
        own_keys = set(
            (await self._session.execute(select(WowCharacter.key).where(WowCharacter.member_id == actor.id)))
            .scalars()
            .all()
        )
        directory = [entry for entry in payload.directory if _character_key(entry.character) in own_keys]
        signups = [entry for entry in payload.signups if _character_key(entry.character) in own_keys]
        directory_counts = await self._import_directory(directory, payload.recipe_names, character_cache)
        signup_counts = await self._import_signups_v2(signups, character_cache)
        await self._session.commit()
        return EpgpImportResult(
            recorder=payload.recorder,
            sessions=ImportCounts(),
            encounters=ImportCounts(),
            loot=LootImportCounts(),
            awards=AwardImportCounts(),
            attendance=ImportAttendanceResult(event_id=None, marked=0),
            directory=directory_counts,
            signups=signup_counts,
            scope="member",
        )

    # --- Import v2: guild hub sections ------------------------------------------------------------------------

    async def _add_news(
        self,
        *,
        source_key: str,
        kind: str,
        text: str,
        at: datetime,
        character: str | None = None,
        item_id: int | None = None,
        quality: int | None = None,
    ) -> None:
        """Insert one ``GuildNewsEvent`` if ``source_key`` hasn't been recorded yet (idempotent on re-import)."""
        existing = (
            await self._session.execute(select(GuildNewsEvent.id).where(GuildNewsEvent.source_key == source_key))
        ).scalar_one_or_none()
        if existing is not None:
            return
        self._session.add(
            GuildNewsEvent(
                source_key=source_key,
                kind=kind,
                text=text[:500],
                at=at,
                character=character,
                item_id=item_id,
                quality=quality,
            )
        )

    async def _add_boss_kill_news(self, encounter: Encounter, session_internal_id: UUID) -> None:
        """``first_kill`` news the first time ``encounter.encounter_id`` is ever beaten, else ``boss_kill``."""
        prior_kill = (
            await self._session.execute(
                select(Encounter.id).where(
                    Encounter.encounter_id == encounter.encounter_id,
                    Encounter.success.is_(True),
                    Encounter.id != encounter.id,
                )
            )
        ).scalar_one_or_none()
        raid_session = await self._session.get(RaidSession, session_internal_id)
        instance_name = raid_session.instance_name if raid_session else ""
        kind = "boss_kill" if prior_kill is not None else "first_kill"
        text = f"{encounter.name} defeated" + (f" ({instance_name})" if instance_name else "") + "!"
        await self._add_news(source_key=f"{kind}:{encounter.id}", kind=kind, text=text, at=encounter.started_at)

    async def _import_roster(
        self, roster: ExportRoster | None, character_cache: dict[str, WowCharacter]
    ) -> RosterImportCounts:
        """Upsert the latest roster sweep row per character; level-ups at multiples of ten become news.

        Also sweeps every stored snapshot: one whose ``last_seen_at`` has aged past ``LEFT_GUILD_AFTER_DAYS`` days
        gets ``left_guild_at`` stamped (never deleted), independent of whether this particular sweep saw it.
        """
        counts = RosterImportCounts()
        if roster is None:
            return counts
        taken_at = datetime.fromtimestamp(roster.taken_at, tz=UTC)
        for member_row in roster.members:
            last_seen_at = taken_at - timedelta(hours=member_row.last_online_hours)
            character = await self._get_or_create_character(
                character_cache,
                member_row.character,
                member_row.wow_class.value if member_row.wow_class else None,
                last_seen_at,
            )
            snapshot = (
                await self._session.execute(
                    select(GuildRosterSnapshot).where(GuildRosterSnapshot.character_id == character.id)
                )
            ).scalar_one_or_none()
            previous_level = snapshot.level if snapshot is not None else 0
            is_new = snapshot is None
            row = snapshot or GuildRosterSnapshot(character_id=character.id)
            row.rank = member_row.rank
            row.rank_index = member_row.rank_index
            row.level = member_row.level
            row.zone = member_row.zone
            row.online = member_row.online
            row.last_seen_at = last_seen_at
            row.left_guild_at = None
            if is_new:
                self._session.add(row)
            counts.updated += 1
            milestone = (member_row.level // LEVEL_MILESTONE_STEP) * LEVEL_MILESTONE_STEP
            previous_milestone = (previous_level // LEVEL_MILESTONE_STEP) * LEVEL_MILESTONE_STEP
            if not is_new and milestone > 0 and milestone > previous_milestone:
                await self._add_news(
                    source_key=f"level:{character.id}:{milestone}",
                    kind="level",
                    text=f"{character.name} reached level {milestone}!",
                    at=last_seen_at,
                    character=character.key,
                )
        await self._session.flush()
        if roster.ranks:
            reported_indices = {export_rank.index for export_rank in roster.ranks}
            for export_rank in roster.ranks:
                rank_row = (
                    await self._session.execute(select(GuildRank).where(GuildRank.rank_index == export_rank.index))
                ).scalar_one_or_none()
                is_new_rank = rank_row is None
                rank_row = rank_row or GuildRank(rank_index=export_rank.index)
                rank_row.name = export_rank.name
                rank_row.is_officer = export_rank.officer
                if is_new_rank:
                    self._session.add(rank_row)
            await self._session.flush()
            await self._session.execute(delete(GuildRank).where(GuildRank.rank_index.not_in(reported_indices)))
        cutoff = taken_at - timedelta(days=LEFT_GUILD_AFTER_DAYS)
        stale = (
            (
                await self._session.execute(
                    select(GuildRosterSnapshot).where(
                        GuildRosterSnapshot.left_guild_at.is_(None), GuildRosterSnapshot.last_seen_at < cutoff
                    )
                )
            )
            .scalars()
            .all()
        )
        for snapshot in stale:
            snapshot.left_guild_at = taken_at
        return counts

    async def _import_professions(
        self, professions: list[ExportProfession], character_cache: dict[str, WowCharacter]
    ) -> ProfessionImportCounts:
        """Upsert per (character, profession); ``recipes`` replaces the stored set for that pair."""
        counts = ProfessionImportCounts()
        for entry in professions:
            scanned_at = datetime.fromtimestamp(entry.scanned_at, tz=UTC)
            character = await self._get_or_create_character(character_cache, entry.character, None, scanned_at)
            await upsert_character_profession(
                self._session,
                character.id,
                entry.profession,
                skill=entry.skill,
                max_skill=entry.max_skill,
                scanned_at=scanned_at,
                recipes=((recipe.id, recipe.name, recipe.item_id) for recipe in entry.recipes),
            )
            counts.updated += 1
        await self._session.flush()
        return counts

    async def _import_signups_v2(
        self, signups: list[ExportSignupV2], character_cache: dict[str, WowCharacter]
    ) -> SignupImportCounts:
        """Relay in-game sign-ups into ``EventSignup``: newest ``at`` wins, unlinked characters are skipped.

        Rows for an event whose kind is in ``NO_SIGNUP_KINDS`` (e.g. a recruitment drive) are skipped: those
        events have no roster, so the in-game addon never offers a sign-up for them, but an older addon might.
        """
        counts = SignupImportCounts()
        for entry in signups:
            key = _character_key(entry.character)
            character = character_cache.get(key)
            if character is None:
                character = (
                    await self._session.execute(select(WowCharacter).where(WowCharacter.key == key))
                ).scalar_one_or_none()
                if character is not None:
                    character_cache[key] = character
            if character is None or character.member_id is None:
                counts.unlinked += 1
                continue
            member = await self._session.get(Member, character.member_id)
            if member is None:
                counts.unlinked += 1
                continue
            event = await self._session.get(GuildEvent, entry.event_id)
            if event is None or event.kind in _NO_SIGNUP_KIND_VALUES:
                continue
            at = datetime.fromtimestamp(entry.at, tz=UTC)
            existing = (
                await self._session.execute(
                    select(EventSignup).where(
                        EventSignup.event_id == entry.event_id, EventSignup.member_id == member.id
                    )
                )
            ).scalar_one_or_none()
            if existing is not None and existing.updated_at is not None and existing.updated_at >= at:
                counts.skipped_older += 1
                continue
            fields = {
                "character": entry.character[:24],
                "wow_class": entry.wow_class.value if entry.wow_class else None,
                "role": entry.role.value if entry.role else None,
                "status": entry.status.value,
                "comment": entry.comment,
            }
            if existing is None:
                self._session.add(EventSignup(event_id=entry.event_id, member_id=member.id, **fields))
            else:
                for field, value in fields.items():
                    setattr(existing, field, value)
            counts.applied += 1
        await self._session.flush()
        return counts

    async def _import_bank(
        self, entries: list[ExportBankEntry], character_cache: dict[str, WowCharacter], recorder: str
    ) -> BankImportCounts:
        """Insert-only guild bank log rows.

        A row the site already has by id changes nothing. A row with the same content (kind, character, item, count,
        money, tab) as one a *different* recorder already sent, within ``_BANK_SAME_ROW_TOLERANCE``, is that officer's
        copy of the same game row: it counts as ``merged`` and stores nothing. Each stored row absorbs at most one
        row per import, so two identical deposits read by two officers stay two rows. The same recorder's rows are
        never matched this way: its addon already dedupes its own captures, so a second identical deposit an hour
        later is a real one.
        """
        counts = BankImportCounts()
        claimed: set[UUID] = set()
        for entry in entries:
            existing = (
                await self._session.execute(
                    select(GuildBankLogEntry.id).where(GuildBankLogEntry.external_id == entry.id)
                )
            ).scalar_one_or_none()
            if existing is not None:
                continue
            at = datetime.fromtimestamp(entry.at, tz=UTC)
            character = (
                await self._get_or_create_character(character_cache, entry.character, None, at)
                if entry.character
                else None
            )
            character_id = character.id if character else None
            same_row = select(GuildBankLogEntry.id).where(
                GuildBankLogEntry.recorder.is_not(None),
                GuildBankLogEntry.recorder != recorder,
                GuildBankLogEntry.kind == entry.kind,
                GuildBankLogEntry.character_id.is_not_distinct_from(character_id),
                GuildBankLogEntry.item_id.is_not_distinct_from(entry.item_id),
                GuildBankLogEntry.count == entry.count,
                GuildBankLogEntry.money == entry.money,
                GuildBankLogEntry.tab.is_not_distinct_from(entry.tab),
                GuildBankLogEntry.at.between(at - _BANK_SAME_ROW_TOLERANCE, at + _BANK_SAME_ROW_TOLERANCE),
            )
            if claimed:
                same_row = same_row.where(GuildBankLogEntry.id.not_in(claimed))
            duplicate = (await self._session.execute(same_row.order_by(GuildBankLogEntry.at).limit(1))).scalar()
            if duplicate is not None:
                claimed.add(duplicate)
                counts.merged += 1
                continue
            self._session.add(
                GuildBankLogEntry(
                    external_id=entry.id,
                    at=at,
                    character_id=character_id,
                    kind=entry.kind,
                    item_id=entry.item_id,
                    item_name=entry.item_name,
                    count=entry.count,
                    money=entry.money,
                    tab=entry.tab,
                    recorder=recorder,
                )
            )
            counts.new += 1
        await self._session.flush()
        return counts

    async def _import_announcements(self, entries: list[ExportAnnouncement]) -> AnnouncementImportCounts:
        """Insert-only game announcements; ``discord: true`` queues one for the bot to post."""
        counts = AnnouncementImportCounts()
        for entry in entries:
            existing = (
                await self._session.execute(
                    select(GuildAnnouncement.id).where(GuildAnnouncement.external_id == entry.id)
                )
            ).scalar_one_or_none()
            if existing is not None:
                continue
            at = datetime.fromtimestamp(entry.at, tz=UTC)
            row = GuildAnnouncement(
                external_id=entry.id,
                text=entry.text,
                author=entry.officer,
                at=at,
                source="game",
                discord=entry.discord,
            )
            self._session.add(row)
            await self._session.flush()
            await self._add_news(source_key=f"announcement:{row.id}", kind="announcement", text=entry.text, at=at)
            counts.new += 1
        return counts

    async def _import_recruits(
        self, recruits: list[ExportRecruit], character_cache: dict[str, WowCharacter]
    ) -> RecruitImportCounts:
        """Upsert recruiting candidates by ``id``; votes upsert per (recruit, officer).

        Setting ``status: "trial"`` also sets the linked member's ``raid_status``/``trial_started_at`` if the
        character is linked and the member has no raid status yet.
        """
        counts = RecruitImportCounts()
        for entry in recruits:
            at = datetime.fromtimestamp(entry.at, tz=UTC)
            existing = (
                await self._session.execute(select(GuildRecruit).where(GuildRecruit.external_id == entry.id))
            ).scalar_one_or_none()
            is_new = existing is None
            row = existing or GuildRecruit(external_id=entry.id)
            row.character = entry.character
            row.wow_class = entry.wow_class.value if entry.wow_class else None
            row.status = entry.status
            row.note = entry.note
            row.checklist = entry.checklist.model_dump()
            row.at = at
            if is_new:
                self._session.add(row)
                counts.new += 1
            else:
                counts.updated += 1
            await self._session.flush()
            for vote in entry.votes:
                vote_at = datetime.fromtimestamp(vote.at, tz=UTC)
                vote_row = (
                    await self._session.execute(
                        select(RecruitVote).where(RecruitVote.recruit_id == row.id, RecruitVote.officer == vote.officer)
                    )
                ).scalar_one_or_none()
                if vote_row is None:
                    self._session.add(RecruitVote(recruit_id=row.id, officer=vote.officer, vote=vote.vote, at=vote_at))
                else:
                    vote_row.vote = vote.vote
                    vote_row.at = vote_at
            if entry.status == "trial":
                key = _character_key(entry.character)
                character = (
                    character_cache.get(key)
                    or (
                        await self._session.execute(select(WowCharacter).where(WowCharacter.key == key))
                    ).scalar_one_or_none()
                )
                if character is not None and character.member_id is not None:
                    member = await self._session.get(Member, character.member_id)
                    if member is not None and member.raid_status is None:
                        member.raid_status = "trial"
                        member.trial_started_at = at
        await self._session.flush()
        return counts

    async def _import_member_notes(
        self, notes: list[ExportMemberNote], character_cache: dict[str, WowCharacter]
    ) -> MemberNoteImportCounts:
        """Upsert officer notes by ``id``; voidable, never un-voided."""
        counts = MemberNoteImportCounts()
        for entry in notes:
            existing = (
                await self._session.execute(select(MemberNote).where(MemberNote.external_id == entry.id))
            ).scalar_one_or_none()
            if existing is not None and existing.voided_at is not None:
                continue
            at = datetime.fromtimestamp(entry.at, tz=UTC)
            key = _character_key(entry.character)
            character = (
                character_cache.get(key)
                or (
                    await self._session.execute(select(WowCharacter).where(WowCharacter.key == key))
                ).scalar_one_or_none()
            )
            is_new = existing is None
            row = existing or MemberNote(external_id=entry.id)
            row.character = entry.character
            row.member_id = character.member_id if character else None
            row.note = entry.note
            row.officer = entry.officer
            row.at = at
            if is_new:
                self._session.add(row)
                counts.new += 1
            elif entry.voided:
                row.voided_at = at
                counts.voided += 1
            else:
                counts.updated += 1
        await self._session.flush()
        return counts

    # --- Import v2: guild directory (addon/docs/directory.md in the addon repo) ---------------------------------

    async def _import_item_names(self, item_names: dict[str, str]) -> None:
        """Upsert item id -> name. Names already stored for an id not present this time are kept."""
        for item_id_str, name in item_names.items():
            try:
                item_id = int(item_id_str)
            except ValueError:
                continue
            row = (
                await self._session.execute(select(ItemName).where(ItemName.item_id == item_id))
            ).scalar_one_or_none()
            if row is None:
                self._session.add(ItemName(item_id=item_id, name=name))
            else:
                row.name = name
        await self._session.flush()

    async def _directory_freshness(self, character_id: UUID, section: str) -> datetime | None:
        return (
            await self._session.execute(
                select(CharacterDirectorySection.at).where(
                    CharacterDirectorySection.character_id == character_id,
                    CharacterDirectorySection.section == section,
                )
            )
        ).scalar_one_or_none()

    async def _mark_directory_fresh(self, character_id: UUID, section: str, at: datetime) -> None:
        row = (
            await self._session.execute(
                select(CharacterDirectorySection).where(
                    CharacterDirectorySection.character_id == character_id,
                    CharacterDirectorySection.section == section,
                )
            )
        ).scalar_one_or_none()
        if row is None:
            self._session.add(CharacterDirectorySection(character_id=character_id, section=section, at=at))
        else:
            row.at = at

    async def _import_directory_prof(
        self,
        character: WowCharacter,
        section: DirProfSection,
        recipe_names: dict[str, str],
        counts: DirectorySectionImportCounts,
    ) -> None:
        """Replace the character's professions wholesale from a ``prof`` section, skipping stale ``at``.

        Recipe names come from the export's ``recipe_names``, falling back to whatever name is already stored for
        that recipe id (the contract never includes names in ``prof.professions[].recipes``, only spell ids).
        """
        at = datetime.fromtimestamp(section.at, tz=UTC)
        stored_at = await self._directory_freshness(character.id, "prof")
        if stored_at is not None and stored_at >= at:
            counts.skipped += 1
            return
        existing_rows = (
            (
                await self._session.execute(
                    select(CharacterProfession).where(CharacterProfession.character_id == character.id)
                )
            )
            .scalars()
            .all()
        )
        existing_by_name = {row.profession: row for row in existing_rows}
        if section.d is None:
            for row in existing_rows:
                await self._session.delete(row)
            await self._mark_directory_fresh(character.id, "prof", at)
            counts.updated += 1
            return
        seen_names: set[str] = set()
        for prof_entry in section.d.professions:
            seen_names.add(prof_entry.name)
            row = existing_by_name.get(prof_entry.name)
            is_new = row is None
            row = row or CharacterProfession(character_id=character.id, profession=prof_entry.name)
            row.skill = prof_entry.skill
            row.max_skill = prof_entry.max_skill
            row.scanned_at = at
            if is_new:
                self._session.add(row)
                await self._session.flush()
            await self._session.execute(delete(CharacterRecipeLink).where(CharacterRecipeLink.profession_id == row.id))
            if prof_entry.recipes is None:
                continue
            for recipe_id in prof_entry.recipes:
                recipe_row = (
                    await self._session.execute(select(ProfessionRecipe).where(ProfessionRecipe.recipe_id == recipe_id))
                ).scalar_one_or_none()
                name = recipe_names.get(str(recipe_id))
                if recipe_row is None:
                    recipe_row = ProfessionRecipe(recipe_id=recipe_id, name=name or f"Recipe {recipe_id}", item_id=None)
                    self._session.add(recipe_row)
                    await self._session.flush()
                elif name:
                    recipe_row.name = name
                self._session.add(CharacterRecipeLink(profession_id=row.id, recipe_id=recipe_row.id))
        for name, row in existing_by_name.items():
            if name not in seen_names:
                await self._session.delete(row)
        await self._mark_directory_fresh(character.id, "prof", at)
        counts.updated += 1

    async def _import_directory_char(
        self, character: WowCharacter, section: DirCharSection, counts: DirectorySectionImportCounts
    ) -> None:
        """Upsert the character's ``char`` section row, skipping stale ``at``; ``d: None`` deletes it."""
        at = datetime.fromtimestamp(section.at, tz=UTC)
        stored_at = await self._directory_freshness(character.id, "char")
        if stored_at is not None and stored_at >= at:
            counts.skipped += 1
            return
        row = (
            await self._session.execute(
                select(CharacterDirectoryChar).where(CharacterDirectoryChar.character_id == character.id)
            )
        ).scalar_one_or_none()
        if section.d is None:
            if row is not None:
                await self._session.delete(row)
            await self._mark_directory_fresh(character.id, "char", at)
            counts.updated += 1
            return
        d = section.d
        if row is None:
            row = CharacterDirectoryChar(
                character_id=character.id, level=d.level, wow_class=d.wow_class.value, race=d.race
            )
            self._session.add(row)
        row.level = d.level
        row.wow_class = d.wow_class.value
        row.race = d.race
        row.spec = d.spec
        row.item_level = d.item_level
        row.attunements = list(d.attunements)
        row.reputations = [reputation.model_dump() for reputation in d.reputations]
        character.wow_class = d.wow_class.value
        await self._mark_directory_fresh(character.id, "char", at)
        counts.updated += 1

    async def _import_directory_cd(
        self, character: WowCharacter, section: DirCdSection, counts: DirectorySectionImportCounts
    ) -> None:
        """Upsert the character's ``cd`` section row, skipping stale ``at``; ``d: None`` deletes it."""
        at = datetime.fromtimestamp(section.at, tz=UTC)
        stored_at = await self._directory_freshness(character.id, "cd")
        if stored_at is not None and stored_at >= at:
            counts.skipped += 1
            return
        row = (
            await self._session.execute(
                select(CharacterDirectoryCooldowns).where(CharacterDirectoryCooldowns.character_id == character.id)
            )
        ).scalar_one_or_none()
        if section.d is None:
            if row is not None:
                await self._session.delete(row)
            await self._mark_directory_fresh(character.id, "cd", at)
            counts.updated += 1
            return
        cooldowns = [{"key": c.key, "ready_at": c.ready_at} for c in section.d.cooldowns]
        if row is None:
            self._session.add(CharacterDirectoryCooldowns(character_id=character.id, cooldowns=cooldowns))
        else:
            row.cooldowns = cooldowns
        await self._mark_directory_fresh(character.id, "cd", at)
        counts.updated += 1

    async def _import_directory_market(
        self, character: WowCharacter, section: DirMarketSection, counts: DirectorySectionImportCounts
    ) -> None:
        """Upsert the character's ``market`` section row, skipping stale ``at``; ``d: None`` deletes it."""
        at = datetime.fromtimestamp(section.at, tz=UTC)
        stored_at = await self._directory_freshness(character.id, "market")
        if stored_at is not None and stored_at >= at:
            counts.skipped += 1
            return
        row = (
            await self._session.execute(
                select(CharacterDirectoryMarket).where(CharacterDirectoryMarket.character_id == character.id)
            )
        ).scalar_one_or_none()
        if section.d is None:
            if row is not None:
                await self._session.delete(row)
            await self._mark_directory_fresh(character.id, "market", at)
            counts.updated += 1
            return
        d = section.d
        sell = [item.model_dump() for item in d.sell]
        buy = [item.model_dump() for item in d.buy]
        requests = [item.model_dump() for item in d.requests]
        if row is None:
            self._session.add(
                CharacterDirectoryMarket(character_id=character.id, sell=sell, buy=buy, requests=requests)
            )
        else:
            row.sell = sell
            row.buy = buy
            row.requests = requests
        await self._mark_directory_fresh(character.id, "market", at)
        counts.updated += 1

    async def _import_directory_stock(
        self, character: WowCharacter, section: DirStockSection, counts: DirectorySectionImportCounts
    ) -> None:
        """Upsert the character's ``stock`` section row, skipping stale ``at``; ``d: None`` deletes it."""
        at = datetime.fromtimestamp(section.at, tz=UTC)
        stored_at = await self._directory_freshness(character.id, "stock")
        if stored_at is not None and stored_at >= at:
            counts.skipped += 1
            return
        row = (
            await self._session.execute(
                select(CharacterDirectoryStock).where(CharacterDirectoryStock.character_id == character.id)
            )
        ).scalar_one_or_none()
        if section.d is None:
            if row is not None:
                await self._session.delete(row)
            await self._mark_directory_fresh(character.id, "stock", at)
            counts.updated += 1
            return
        d = section.d
        bags = [list(pair) for pair in d.bags]
        bank = [list(pair) for pair in d.bank]
        bank_at = datetime.fromtimestamp(d.bank_at, tz=UTC) if d.bank_at is not None else None
        if row is None:
            self._session.add(CharacterDirectoryStock(character_id=character.id, bags=bags, bank=bank, bank_at=bank_at))
        else:
            row.bags = bags
            row.bank = bank
            row.bank_at = bank_at
        await self._mark_directory_fresh(character.id, "stock", at)
        counts.updated += 1

    async def _import_directory(
        self,
        directory: list[ExportDirectoryEntry],
        recipe_names: dict[str, str],
        character_cache: dict[str, WowCharacter],
    ) -> DirectoryImportCounts:
        """Apply every character's directory record.

        Professions land in the shared profession/recipe tables (so ``GET /api/guild/crafters`` picks them up
        automatically); the rest get their own per-character row.
        """
        counts = DirectoryImportCounts()
        for entry in directory:
            sections = entry.sections
            present = [s for s in (sections.prof, sections.char, sections.cd, sections.market, sections.stock) if s]
            seen_at = datetime.fromtimestamp(max(s.at for s in present), tz=UTC) if present else datetime.now(UTC)
            character = await self._get_or_create_character(character_cache, entry.character, None, seen_at)
            if sections.prof is not None:
                await self._import_directory_prof(character, sections.prof, recipe_names, counts.prof)
            if sections.char is not None:
                await self._import_directory_char(character, sections.char, counts.char)
            if sections.cd is not None:
                await self._import_directory_cd(character, sections.cd, counts.cd)
            if sections.market is not None:
                await self._import_directory_market(character, sections.market, counts.market)
            if sections.stock is not None:
                await self._import_directory_stock(character, sections.stock, counts.stock)
        await self._session.flush()
        return counts

    async def _link_battleground_scores(self, match_ids: set[UUID]) -> None:
        """Resolve a whole export in two queries, including any previously unlinked rows on re-import."""
        scores = (
            await self._session.scalars(
                select(BattlegroundScore).where(
                    BattlegroundScore.match_id.in_(match_ids), BattlegroundScore.character_id.is_(None)
                )
            )
        ).all()
        if not scores:
            return
        keys = {score.name: character_key(score.name) for score in scores}
        full = {key for key in keys.values() if "-" in key}
        bare = set(keys.values()) - full
        # Only legacy, single-name recordings may use an unambiguous first name.
        conditions = [WowCharacter.key.in_(full), WowCharacter.slug.in_(full)]
        if bare:
            conditions.append(func.lower(WowCharacter.name).in_(bare))
        characters = await self._session.execute(
            select(WowCharacter.id, WowCharacter.key, WowCharacter.slug, WowCharacter.name).where(or_(*conditions))
        )
        exact: dict[str, UUID] = {}
        aliases: dict[str, UUID | None] = {}
        for character_id, key, slug, name in characters:
            if key in full:
                exact[key] = character_id
            for alias in (slug, name.lower() if bare else None):
                if alias:
                    aliases[alias] = None if alias in aliases else character_id
        for score in scores:
            key = keys[score.name]
            if resolved := exact.get(key) or aliases.get(key):
                score.character_id = resolved

    async def _import_battlegrounds(self, matches: list[ExportBattleground], recorder: str) -> BattlegroundImportCounts:
        """Insert-only battleground scoreboards, deduplicated by ``external_id``.

        A match within ``SAME_MATCH_SECONDS`` of a stored one with the same ``instance_id`` is the same game
        recorded by another member: it counts as ``merged`` and stores nothing new. A scoreboard row links to a
        guild character via its canonical name; ``wow_class`` lowercases into ``WowClass``, else stored as ``None``.
        """
        counts = BattlegroundImportCounts()
        window = timedelta(seconds=SAME_MATCH_SECONDS)
        match_ids: set[UUID] = set()
        for entry in matches:
            existing = (
                await self._session.execute(
                    select(BattlegroundMatch.id).where(BattlegroundMatch.external_id == entry.id)
                )
            ).scalar_one_or_none()
            if existing is not None:
                match_ids.add(existing)
                continue
            ended_at = datetime.fromtimestamp(entry.ended_at, tz=UTC)
            nearby = (
                await self._session.execute(
                    select(BattlegroundMatch.id).where(
                        BattlegroundMatch.instance_id == entry.instance_id,
                        BattlegroundMatch.ended_at >= ended_at - window,
                        BattlegroundMatch.ended_at <= ended_at + window,
                    )
                )
            ).scalar_one_or_none()
            if nearby is not None:
                counts.merged += 1
                match_ids.add(nearby)
                continue
            match = BattlegroundMatch(
                external_id=entry.id,
                map=entry.map,
                instance_id=entry.instance_id,
                ended_at=ended_at,
                duration=entry.duration,
                winner=entry.winner.value if entry.winner is not None else None,
                guild_faction=entry.my_faction.value,
                recorder=recorder,
            )
            self._session.add(match)
            await self._session.flush()
            match_ids.add(match.id)
            for player in entry.players:
                wow_class = player.wow_class.lower() if player.wow_class else None
                if wow_class not in {member.value for member in WowClass}:
                    wow_class = None
                self._session.add(
                    BattlegroundScore(
                        match_id=match.id,
                        name=player.name,
                        faction=player.faction.value,
                        race=player.race,
                        wow_class=wow_class,
                        killing_blows=player.killing_blows,
                        honorable_kills=player.honorable_kills,
                        deaths=player.deaths,
                        honor_gained=player.honor_gained,
                        damage_done=player.damage_done,
                        healing_done=player.healing_done,
                    )
                )
            counts.new += 1
        if match_ids:
            await self._session.flush()
            await self._link_battleground_scores(match_ids)
            await self._session.flush()
        return counts

    async def _import_guild_log(self, entries: list[ExportGuildLogEntry], recorder: str) -> GuildLogImportCounts:
        """Insert-only guild log rows.

        A kind+actor+target match within the dedupe window of a stored row is the same entry (re-uploads change
        nothing).
        """
        counts = GuildLogImportCounts()
        window = timedelta(hours=2)
        for entry in entries:
            at = datetime.fromtimestamp(entry.at, tz=UTC)
            nearby = (
                await self._session.execute(
                    select(GuildLogEntry.id).where(
                        GuildLogEntry.kind == entry.kind.value,
                        GuildLogEntry.actor == entry.actor,
                        GuildLogEntry.target == entry.target,
                        GuildLogEntry.at >= at - window,
                        GuildLogEntry.at <= at + window,
                    )
                )
            ).scalar_one_or_none()
            if nearby is not None:
                counts.merged += 1
                continue
            self._session.add(
                GuildLogEntry(kind=entry.kind.value, actor=entry.actor, target=entry.target, at=at, recorder=recorder)
            )
            counts.new += 1
        await self._session.flush()
        return counts

    async def _import_recruit_payouts_paid(self, entries: list[ExportRecruitPayoutPaid]) -> RecruitPayoutImportCounts:
        """Mark a drive winner's prize paid via the addon's mail-send button; idempotent per (event, inviter).

        The mail only covers a recruit if the inviter was still the drive's winner (most qualifying recruits, ties
        each win) and that recruit had already qualified by ``entry.at``. A winner already paid (any of their
        qualified rows marked paid) stays paid, even if another of their recruits qualifies later; an inviter who
        isn't currently a winner is ignored.
        """
        counts = RecruitPayoutImportCounts()
        for entry in entries:
            at = datetime.fromtimestamp(entry.at, tz=UTC)
            qualified_rows = (
                (
                    await self._session.execute(
                        select(RecruitmentRecruit).where(
                            RecruitmentRecruit.event_id == entry.event_id,
                            RecruitmentRecruit.status == "qualified",
                        )
                    )
                )
                .scalars()
                .all()
            )
            winner_group = winning_groups(qualified_rows).get(entry.inviter)
            unpaid = (
                [
                    row
                    for row in winner_group
                    if row.paid_at is None and row.qualified_at is not None and row.qualified_at <= at
                ]
                if winner_group is not None
                else []
            )
            if not unpaid:
                counts.already_paid += 1
                continue
            for row in unpaid:
                row.paid_at = at
                row.paid_by = entry.officer
                row.paid_via = "addon"
            counts.new += 1
        await self._session.flush()
        return counts

    # --- Standings / ledger / loot / progression reads --------------------------------------------------------

    async def get_standings(self, *, now: datetime | None = None) -> EpgpStandings:  # noqa: C901, PLR0912
        """Decayed-on-read EP/GP standings, highest PR first."""
        reference = now or datetime.now(UTC)
        entries = (
            (await self._session.execute(select(EpgpLedgerEntry).where(EpgpLedgerEntry.voided_at.is_(None))))
            .scalars()
            .all()
        )
        characters = {row.id: row for row in (await self._session.execute(select(WowCharacter))).scalars().all()}

        member_buckets: dict[int, dict[str, float]] = {}
        character_buckets: dict[UUID, dict[str, float]] = {}
        unlinked_names: dict[UUID, str] = {}
        for entry in entries:
            decayed = decayed_amount(entry.amount, entry.at, reference)
            bucket: dict[str, float] | None = None
            if entry.member_id is not None:
                bucket = member_buckets.setdefault(entry.member_id, {"ep": 0.0, "gp": 0.0})
            elif entry.character_id is not None:
                character = characters.get(entry.character_id)
                if character is None:
                    continue
                if character.member_id is not None:
                    bucket = member_buckets.setdefault(character.member_id, {"ep": 0.0, "gp": 0.0})
                else:
                    bucket = character_buckets.setdefault(character.id, {"ep": 0.0, "gp": 0.0})
                    unlinked_names[character.id] = character.name
            if bucket is None:
                continue
            bucket["ep" if entry.kind == "ep" else "gp"] += decayed

        member_ids = set(member_buckets)
        # Everyone confirmed on the guild roster shows up from day one (0 EP, base GP), as does anyone an officer put
        # on the raid roster, so the public Ledger lists the whole guild before any raid is recorded.
        roster_members = (
            (
                await self._session.execute(
                    select(Member).where(
                        or_(
                            Member.raid_status.is_not(None),
                            Member.roster_confirmed_at.is_not(None) & Member.is_guild_member.is_(True),
                        )
                    )
                )
            )
            .scalars()
            .all()
        )
        member_ids.update(member.id for member in roster_members)
        members: dict[int, Member] = {}
        if member_ids:
            members = {
                member.id: member
                for member in (await self._session.execute(select(Member).where(Member.id.in_(member_ids))))
                .scalars()
                .all()
            }

        chars_by_member: dict[int, list[WowCharacter]] = {}
        for character in characters.values():
            if character.member_id is not None:
                chars_by_member.setdefault(character.member_id, []).append(character)

        rows: list[EpgpStandingsRow] = []
        for member_id in member_ids:
            member = members.get(member_id)
            if member is None:
                continue
            bucket = member_buckets.get(member_id, {"ep": 0.0, "gp": 0.0})
            gp_total = max(MIN_GP, BASE_GP + bucket["gp"])
            ep_total = bucket["ep"]
            member_chars = sorted(chars_by_member.get(member_id, []), key=lambda character: character.key)
            main_char = next((c for c in member_chars if c.is_main), member_chars[0] if member_chars else None)
            trial = bool(
                member.raid_status == "trial"
                and member.trial_started_at is not None
                and (reference - member.trial_started_at) < timedelta(days=TRIAL_DAYS)
            )
            rows.append(
                EpgpStandingsRow(
                    member_id=member_id,
                    name=member.display_name,
                    main=main_char.key if main_char else None,
                    main_name=character_display_name(main_char) if main_char else None,
                    wow_class=WowClass(main_char.wow_class) if main_char and main_char.wow_class else None,
                    characters=[character.key for character in member_chars],
                    ep=round(ep_total, 2),
                    gp=round(gp_total, 2),
                    pr=round(ep_total / gp_total, 4) if gp_total else 0.0,
                    trial=trial,
                )
            )

        for character_id, name in unlinked_names.items():
            character = characters[character_id]
            bucket = character_buckets.get(character_id, {"ep": 0.0, "gp": 0.0})
            gp_total = max(MIN_GP, BASE_GP + bucket["gp"])
            ep_total = bucket["ep"]
            rows.append(
                EpgpStandingsRow(
                    member_id=None,
                    name=name,
                    main=character.key,
                    main_name=character_display_name(character),
                    wow_class=WowClass(character.wow_class) if character.wow_class else None,
                    characters=[character.key],
                    ep=round(ep_total, 2),
                    gp=round(gp_total, 2),
                    pr=round(ep_total / gp_total, 4) if gp_total else 0.0,
                    trial=False,
                )
            )

        rows.sort(key=lambda row: -row.pr)
        rules = EpgpRules(
            ep=EP_VALUES,
            gp=GP_BY_INVTYPE,
            chase_multiplier=CHASE_MULTIPLIER,
            legendary_gp=LEGENDARY_GP,
            os_percent=OS_PERCENT,
            base_gp=BASE_GP,
            min_gp=MIN_GP,
            decay_percent=DECAY_PERCENT,
            trial_days=TRIAL_DAYS,
            weekly_reset_weekday=WEEKLY_RESET_WEEKDAY,
            weekly_reset_hour_utc=WEEKLY_RESET_HOUR_UTC,
        )
        return EpgpStandings(generated_at=reference, rules=rules, rows=rows)

    async def _to_ledger_row(self, entry: EpgpLedgerEntry, *, now: datetime) -> EpgpLedgerRow:
        character = await self._session.get(WowCharacter, entry.character_id) if entry.character_id else None
        member_id = entry.member_id if entry.member_id is not None else (character.member_id if character else None)
        member = await self._session.get(Member, member_id) if member_id is not None else None
        item_name = None
        response = None
        if entry.loot_id is not None:
            loot = await self._session.get(LootAward, entry.loot_id)
            item_name = loot.item_name if loot else None
            response = LootResponse(loot.response) if loot else None
        return EpgpLedgerRow(
            id=entry.id,
            at=entry.at,
            kind=LedgerKind(entry.kind),
            amount=entry.amount,
            decayed=round(decayed_amount(entry.amount, entry.at, now), 2),
            reason=entry.reason,
            note=entry.note,
            character=character.key if character else None,
            member_id=member_id,
            member_name=member.display_name if member else None,
            officer=entry.officer,
            item_name=item_name,
            response=response,
            voided=entry.voided_at is not None,
        )

    async def get_ledger(
        self, *, member_id: int | None, character: str | None, limit: int, before: datetime | None
    ) -> EpgpLedgerPage:
        """Ledger entries newest first, filtered by member/character.

        ``member_id`` matches entries tied to the member directly or via a linked character.
        """
        now = datetime.now(UTC)
        statement = select(EpgpLedgerEntry)
        if character is not None:
            char_row = (
                await self._session.execute(select(WowCharacter).where(WowCharacter.key == character.lower()))
            ).scalar_one_or_none()
            if char_row is None:
                return EpgpLedgerPage(entries=[])
            statement = statement.where(EpgpLedgerEntry.character_id == char_row.id)
        if member_id is not None:
            character_ids = (
                (await self._session.execute(select(WowCharacter.id).where(WowCharacter.member_id == member_id)))
                .scalars()
                .all()
            )
            conditions = [EpgpLedgerEntry.member_id == member_id]
            if character_ids:
                conditions.append(EpgpLedgerEntry.character_id.in_(character_ids))
            statement = statement.where(or_(*conditions))
        if before is not None:
            statement = statement.where(EpgpLedgerEntry.at < before)
        statement = statement.order_by(EpgpLedgerEntry.at.desc()).limit(limit)
        rows = (await self._session.execute(statement)).scalars().all()
        return EpgpLedgerPage(entries=[await self._to_ledger_row(row, now=now) for row in rows])

    async def get_loot(
        self,
        *,
        limit: int,
        page: int = 1,
        item_id: int | None = None,
        member_id: int | None = None,
        character_name: str | None = None,
        response: LootResponse | None = None,
        instance_name: str | None = None,
        encounter_name: str | None = None,
        q: str | None = None,
        since: datetime | None = None,
        before: datetime | None = None,
        voided: bool | None = None,
    ) -> EpgpLootPage:
        """Loot awards newest first, filtered and paged.

        ``page``/``page_count``/``total`` on the response cover the whole filtered set, not just this page, so a
        client can page through or export everything matching without silently truncating it.
        """
        conditions = []
        if item_id is not None:
            conditions.append(LootAward.item_id == item_id)
        if character_name is not None:
            conditions.append(WowCharacter.key == character_name.lower())
        if member_id is not None:
            conditions.append(WowCharacter.member_id == member_id)
        if response is not None:
            conditions.append(LootAward.response == response.value)
        if instance_name is not None:
            conditions.append(RaidSession.instance_name == instance_name)
        if encounter_name is not None:
            conditions.append(Encounter.name == encounter_name)
        if q:
            conditions.append(LootAward.item_name.icontains(q, autoescape=True))
        if since is not None:
            conditions.append(LootAward.at >= since)
        if before is not None:
            conditions.append(LootAward.at <= before)
        if voided is not None:
            conditions.append(LootAward.voided_at.is_not(None) if voided else LootAward.voided_at.is_(None))

        # All joins are many-to-one. Keep unlinked awards, and fetch the display fields
        # with the page rather than issuing up to four more queries per award.
        filtered = (
            select(
                LootAward,
                WowCharacter.key,
                WowCharacter.member_id,
                Member,
                RaidSession.instance_name,
                Encounter.name,
            )
            .select_from(LootAward)
            .outerjoin(WowCharacter, WowCharacter.id == LootAward.character_id)
            .outerjoin(Member, Member.id == WowCharacter.member_id)
            .outerjoin(RaidSession, RaidSession.id == LootAward.session_id)
            .outerjoin(Encounter, Encounter.id == LootAward.encounter_id)
            .where(*conditions)
        )
        total = (await self._session.execute(filtered.with_only_columns(func.count(LootAward.id)))).scalar_one()
        page_count = max(1, -(-total // limit))
        statement = filtered.order_by(LootAward.at.desc(), LootAward.id.desc()).limit(limit).offset((page - 1) * limit)
        items: list[EpgpLootRow] = []
        for row, character, winner_id, winner, instance, boss in await self._session.execute(statement):
            items.append(
                EpgpLootRow(
                    id=row.id,
                    at=row.at,
                    item_id=row.item_id,
                    item_name=row.item_name,
                    quality=row.quality,
                    character=character,
                    member_id=winner_id,
                    member_name=winner.display_name if winner else None,
                    response=LootResponse(row.response),
                    gp=row.gp,
                    instance_name=instance,
                    encounter_name=boss,
                    voided=row.voided_at is not None,
                    council_reason=row.council_reason,
                    council_kind=CouncilKind(row.council_kind) if row.council_kind else None,
                )
            )
        return EpgpLootPage(items=items, page=page, page_count=page_count, total=total)

    # --- bot: council loot log ------------------------------------------------------------------------------

    COUNCIL_LOG_LIMIT = 25

    async def _council_log_entry(self, row: LootAward, *, kind: CouncilLogKind, at: datetime) -> CouncilLogEntry:
        character = await self._session.get(WowCharacter, row.character_id) if row.character_id else None
        member = (
            await self._session.get(Member, character.member_id)
            if character and character.member_id is not None
            else None
        )
        raid_session = await self._session.get(RaidSession, row.session_id) if row.session_id else None
        encounter = await self._session.get(Encounter, row.encounter_id) if row.encounter_id else None
        return CouncilLogEntry(
            loot_id=row.id,
            kind=kind,
            item_id=row.item_id,
            item_name=row.item_name,
            quality=row.quality,
            character=character.key if character else "",
            member_name=member.display_name if member else None,
            gp=row.gp,
            council_kind=CouncilKind(row.council_kind) if row.council_kind else None,
            council_reason=row.council_reason,
            instance_name=raid_session.instance_name if raid_session else None,
            encounter_name=encounter.name if encounter else None,
            at=at,
        )

    async def get_pending_council_log(self) -> CouncilLogPage:
        """Council decisions not yet posted, plus voids of already-posted ones, oldest first, capped at 25.

        A row voided before its decision posted (``council_posted_at`` still null) yields nothing: the bot never
        saw the decision, so there is nothing to announce voided.
        """
        session = self._session
        decisions = (
            (
                await session.execute(
                    select(LootAward).where(
                        LootAward.response == LootResponse.COUNCIL.value,
                        LootAward.voided_at.is_(None),
                        LootAward.council_posted_at.is_(None),
                    )
                )
            )
            .scalars()
            .all()
        )
        voids = (
            (
                await session.execute(
                    select(LootAward).where(
                        LootAward.response == LootResponse.COUNCIL.value,
                        LootAward.voided_at.is_not(None),
                        LootAward.council_posted_at.is_not(None),
                        LootAward.council_void_posted_at.is_(None),
                    )
                )
            )
            .scalars()
            .all()
        )
        dated: list[tuple[datetime, LootAward, CouncilLogKind]] = [
            (row.at, row, CouncilLogKind.DECISION) for row in decisions
        ]
        dated += [(row.voided_at or row.at, row, CouncilLogKind.VOID) for row in voids]
        dated.sort(key=lambda entry: entry[0])
        entries = [
            await self._council_log_entry(row, kind=kind, at=at) for at, row, kind in dated[: self.COUNCIL_LOG_LIMIT]
        ]
        return CouncilLogPage(items=entries)

    async def ack_council_posted(self, loot_id: UUID, kind: CouncilLogKind) -> None:
        """Stamps ``council_posted_at``/``council_void_posted_at`` for one council loot row. Idempotent.

        404 if ``loot_id`` doesn't exist or isn't a council row.
        """
        row = await self._session.get(LootAward, loot_id)
        if row is None or row.response != LootResponse.COUNCIL.value:
            msg = f"No council loot {loot_id}"
            raise NotFoundException(msg)
        now = datetime.now(UTC)
        if kind is CouncilLogKind.DECISION:
            if row.council_posted_at is None:
                row.council_posted_at = now
        elif row.council_void_posted_at is None:
            row.council_void_posted_at = now
        await self._session.commit()

    async def get_progression(self) -> EpgpProgression:
        """Kill/wipe tallies per boss, grouped by instance."""
        rows = (
            await self._session.execute(
                select(Encounter, RaidSession.instance_name, RaidSession.instance_id, RaidSession.size)
                .join(RaidSession, Encounter.session_id == RaidSession.id)
                .order_by(RaidSession.instance_id, Encounter.encounter_id, Encounter.started_at)
            )
        ).all()
        instances: dict[int, dict] = {}
        for encounter, instance_name, instance_id, size in rows:
            instance = instances.setdefault(instance_id, {"name": instance_name, "size": size, "encounters": {}})
            bucket = instance["encounters"].setdefault(
                encounter.encounter_id,
                {
                    "name": encounter.name,
                    "kills": 0,
                    "wipes": 0,
                    "first_kill_at": None,
                    "last_attempt_at": encounter.started_at,
                },
            )
            if encounter.success:
                bucket["kills"] += 1
                if bucket["first_kill_at"] is None or encounter.started_at < bucket["first_kill_at"]:
                    bucket["first_kill_at"] = encounter.started_at
            else:
                bucket["wipes"] += 1
            bucket["last_attempt_at"] = max(bucket["last_attempt_at"], encounter.started_at)
        instance_rows = [
            EpgpProgressionInstance(
                instance_id=instance_id,
                name=data["name"],
                size=data["size"],
                encounters=[
                    EpgpProgressionEncounter(
                        encounter_id=encounter_id,
                        name=bucket["name"],
                        first_kill_at=bucket["first_kill_at"],
                        kills=bucket["kills"],
                        wipes=bucket["wipes"],
                        last_attempt_at=bucket["last_attempt_at"],
                    )
                    for encounter_id, bucket in data["encounters"].items()
                ],
            )
            for instance_id, data in instances.items()
        ]
        return EpgpProgression(instances=instance_rows)

    # --- Game-import string -----------------------------------------------------------------------------------

    async def build_game_import(
        self, *, now: datetime | None = None, member: Member | None = None, base_url: str = ""
    ) -> EpgpGameImport:
        """Build the ``SQI1:`` string: rules, standings, killed encounters, upcoming and recent past events.

        Upcoming events (including running drives) carry ``GameImportEvent.recruitment`` for recruitment-kind
        drives; past events never do. ``member``'s own open soft-reserve sheets are added when given.
        """
        reference = now or datetime.now(UTC)
        standings = await self.get_standings(now=reference)
        killed_rows = (
            (await self._session.execute(select(Encounter.encounter_id).where(Encounter.success.is_(True)).distinct()))
            .scalars()
            .all()
        )
        killed_encounters = sorted(set(killed_rows))

        window_start = reference - _GAME_IMPORT_WINDOW_BEFORE
        window_end = reference + _GAME_IMPORT_WINDOW_AFTER
        upcoming = (
            (
                await self._session.execute(
                    select(GuildEvent)
                    .where(
                        GuildEvent.status == "scheduled",
                        GuildEvent.starts_at >= window_start,
                        GuildEvent.starts_at <= window_end,
                    )
                    .order_by(GuildEvent.starts_at)
                )
            )
            .scalars()
            .all()
        )
        # A running recruitment drive (started, not yet ended) stays in the upcoming window even once its
        # ``starts_at`` falls outside it, so the addon can still post the end announcement.
        running_drives = (
            (
                await self._session.execute(
                    select(GuildEvent).where(
                        GuildEvent.kind == EventKind.RECRUITMENT.value,
                        GuildEvent.status == "scheduled",
                        GuildEvent.starts_at <= reference,
                        GuildEvent.ends_at.is_not(None),
                        GuildEvent.ends_at > reference,
                    )
                )
            )
            .scalars()
            .all()
        )
        upcoming_ids = {event.id for event in upcoming}
        upcoming = sorted(
            (*upcoming, *(drive for drive in running_drives if drive.id not in upcoming_ids)),
            key=lambda event: event.starts_at,
        )
        past = (
            (
                await self._session.execute(
                    select(GuildEvent)
                    .where(
                        GuildEvent.status != "cancelled",
                        GuildEvent.starts_at >= reference - _GAME_IMPORT_PAST_WINDOW,
                        GuildEvent.starts_at < window_start,
                    )
                    .order_by(GuildEvent.starts_at.desc())
                    .limit(_GAME_IMPORT_PAST_LIMIT)
                )
            )
            .scalars()
            .all()
        )
        drives_by_id = await self._game_import_drives(upcoming)
        game_events = await self._game_import_events(upcoming, drives_by_id)
        past_events = await self._game_import_events(past)

        members, news, sheets, crafters, recipe_names = await self._build_members_news_sheets_crafters(
            reference, standings
        )
        officer = await self._build_officer_game_import(reference)
        prices = await self._build_prices()
        recruiting = await self._build_recruiting_game_import(reference)
        payload = GameImportPayload(
            v=2,
            generated_at=int(reference.timestamp()),
            rules=EPGP_RULES,
            standings=[GameImportStandingsRow.model_validate(row.model_dump()) for row in standings.rows],
            killed_encounters=killed_encounters,
            events=game_events,
            past_events=past_events,
            members=members,
            news=news,
            herald=await latest_issue(self._session),
            sheets=sheets,
            crafters=crafters,
            recipe_names=recipe_names,
            prices=prices,
            recruiting=recruiting,
            softres_sheets=(
                await SoftresService(session=self._session).member_addon_sheets(member, base_url=base_url)
                if member is not None
                else []
            ),
            officer=officer,
        )
        encoded = base64.b64encode(json.dumps(payload.model_dump(mode="json", by_alias=True)).encode()).decode()
        return EpgpGameImport(payload=f"{IMPORT_PREFIX}{encoded}", generated_at=reference)

    async def _game_import_drives(self, events: Sequence[GuildEvent]) -> dict[UUID, GameImportDrive]:
        """``GameImportDrive`` per recruitment-kind drive among ``events``, for the addon's Events tab.

        Wrapped so a failure evaluating drives can't break the whole game-import build; a failure just omits
        ``recruitment`` from this build's events (same try/except style as ``CharactersService.sync_roster``).
        """
        drives = [event for event in events if event.kind == EventKind.RECRUITMENT.value and event.ends_at is not None]
        if not drives:
            return {}
        try:
            await RecruitmentService(self._session).evaluate()
            drive_ids = [drive.id for drive in drives]
            rows = list(
                (
                    await self._session.execute(
                        select(RecruitmentRecruit).where(RecruitmentRecruit.event_id.in_(drive_ids))
                    )
                )
                .scalars()
                .all()
            )
            by_event: dict[UUID, list[RecruitmentRecruit]] = {}
            for row in rows:
                by_event.setdefault(row.event_id, []).append(row)
            result: dict[UUID, GameImportDrive] = {}
            for drive in drives:
                group = by_event.get(drive.id, [])
                leaders = (await build_leaders(self._session, group))[:MAX_RECRUITMENT_LEADERS]
                result[drive.id] = GameImportDrive(
                    leaders=[
                        GameImportDriveLeader(
                            inviter=leader.inviter,
                            invited=leader.invited,
                            counting=leader.counting,
                            qualified=leader.qualified,
                        )
                        for leader in leaders
                    ],
                    recruits=_order_game_import_drive_recruits(group)[:MAX_IMPORT_DRIVE_RECRUITS],
                )
        except Exception:
            logger.exception("Recruitment drive evaluation failed during game-import build; recruitment omitted")
            return {}
        return result

    async def _build_recruiting_game_import(self, reference: datetime) -> GameImportRecruiting | None:
        """``GameImportPayload.recruiting``: the Recruiting tab's per-drive stats and all-time recruiters.

        Wrapped so a failure can't break the whole game-import build; a failure just omits ``recruiting`` (same
        try/except style as ``_game_import_drives``). Officers are left out everywhere per the drive
        disqualification rule; ``officer_recruits`` is the only place their count surfaces.
        """
        try:
            await RecruitmentService(self._session).evaluate(reference)
            drive_events = (
                (
                    await self._session.execute(
                        select(GuildEvent).where(
                            GuildEvent.kind == EventKind.RECRUITMENT.value,
                            GuildEvent.status != "cancelled",
                            GuildEvent.starts_at <= reference,
                            GuildEvent.ends_at.is_not(None),
                        )
                    )
                )
                .scalars()
                .all()
            )
            if not drive_events:
                return GameImportRecruiting(drives=[], recruiters=[], officer_recruits=0)
            events_by_id = {event.id: event for event in drive_events}
            all_rows = list(
                (
                    await self._session.execute(
                        select(RecruitmentRecruit).where(RecruitmentRecruit.event_id.in_(events_by_id.keys()))
                    )
                )
                .scalars()
                .all()
            )
            officer_recruits = sum(1 for row in all_rows if row.reason == "officer")
            by_event: dict[UUID, list[RecruitmentRecruit]] = {}
            for row in all_rows:
                by_event.setdefault(row.event_id, []).append(row)

            characters_by_id, members_by_id, officer_character_ids = await self._recruiting_recruiter_lookup(all_rows)
            recruiters = self._build_recruiters(
                all_rows,
                by_event,
                events_by_id=events_by_id,
                reference=reference,
                characters_by_id=characters_by_id,
                members_by_id=members_by_id,
                officer_character_ids=officer_character_ids,
            )

            latest_drives = sorted(drive_events, key=lambda event: event.starts_at, reverse=True)[
                :MAX_GAME_IMPORT_RECRUITING_DRIVES
            ]
            drives: list[GameImportRecruitingDrive] = []
            for drive in latest_drives:
                built = await self._build_recruiting_drive(drive, by_event.get(drive.id, []), reference)
                if built is not None:
                    drives.append(built)
        except Exception:
            logger.exception("Recruiting game-import build failed; recruiting omitted")
            return None
        return GameImportRecruiting(drives=drives, recruiters=recruiters, officer_recruits=officer_recruits)

    async def _recruiting_recruiter_lookup(
        self, all_rows: Sequence[RecruitmentRecruit]
    ) -> tuple[dict[UUID, WowCharacter], dict[int, Member], set[UUID]]:
        """Characters/members referenced by ``all_rows``' inviters, and which of those characters are officers."""
        character_ids = {row.inviter_character_id for row in all_rows if row.inviter_character_id is not None}
        characters_by_id = (
            {
                character.id: character
                for character in (
                    await self._session.execute(select(WowCharacter).where(WowCharacter.id.in_(character_ids)))
                )
                .scalars()
                .all()
            }
            if character_ids
            else {}
        )
        member_ids = {character.member_id for character in characters_by_id.values() if character.member_id is not None}
        members_by_id = (
            {
                member.id: member
                for member in (await self._session.execute(select(Member).where(Member.id.in_(member_ids))))
                .scalars()
                .all()
            }
            if member_ids
            else {}
        )
        officer_character_ids = {
            character_id for character_id in characters_by_id if await is_officer_character(self._session, character_id)
        }
        return characters_by_id, members_by_id, officer_character_ids

    def _build_recruiters(
        self,
        all_rows: Sequence[RecruitmentRecruit],
        by_event: dict[UUID, list[RecruitmentRecruit]],
        *,
        events_by_id: dict[UUID, GuildEvent],
        reference: datetime,
        characters_by_id: dict[UUID, WowCharacter],
        members_by_id: dict[int, Member],
        officer_character_ids: set[UUID],
    ) -> list[GameImportRecruiter]:
        """All-time recruiters: grouped per member (else per character, else bare name), officers left out."""
        recruiter_rows: dict[str, dict[str, Any]] = {}
        for row in all_rows:
            if row.reason == "officer":
                continue
            identity = _recruiting_identity(row, characters_by_id, members_by_id, officer_character_ids)
            if identity is None:
                continue
            key, name = identity
            bucket = recruiter_rows.setdefault(
                key,
                {
                    "name": name,
                    "characters": set(),
                    "drives": set(),
                    "invited": 0,
                    "joined": 0,
                    "qualified": 0,
                    "wins": 0,
                    "won_copper": 0,
                },
            )
            bucket["characters"].add(row.inviter_name)
            bucket["drives"].add(row.event_id)
            bucket["invited"] += 1
            if row.joined_at is not None:
                bucket["joined"] += 1
            if row.status == "qualified":
                bucket["qualified"] += 1

        for event_id, group in by_event.items():
            event_ends_at = events_by_id[event_id].ends_at
            if event_ends_at is None or event_ends_at + timedelta(days=DRIVE_SETTLE_DAYS) > reference:
                continue  # not settled yet
            qualified_rows = [row for row in group if row.status == "qualified"]
            for winning_rows in winning_groups(qualified_rows).values():
                identity = _recruiting_identity(winning_rows[0], characters_by_id, members_by_id, officer_character_ids)
                bucket = recruiter_rows.get(identity[0]) if identity is not None else None
                if bucket is None:
                    continue
                bucket["wins"] += 1
                bucket["won_copper"] += DRIVE_PRIZE_COPPER

        recruiters = [
            GameImportRecruiter(
                name=data["name"],
                characters=sorted(data["characters"]),
                drives=len(data["drives"]),
                invited=data["invited"],
                joined=data["joined"],
                qualified=data["qualified"],
                wins=data["wins"],
                won_copper=data["won_copper"],
            )
            for data in recruiter_rows.values()
        ]
        recruiters.sort(key=lambda r: (-r.qualified, -r.wins, -r.joined, -r.invited, r.name.casefold()))
        return recruiters[:MAX_GAME_IMPORT_RECRUITERS]

    async def _build_recruiting_drive(
        self, drive: GuildEvent, group: list[RecruitmentRecruit], reference: datetime
    ) -> GameImportRecruitingDrive | None:
        """One drive's ``GameImportRecruitingDrive``, or ``None`` if it has no ``ends_at`` (shouldn't happen)."""
        ends_at = drive.ends_at
        if ends_at is None:
            return None
        settles_at = ends_at + timedelta(days=DRIVE_SETTLE_DAYS)
        if reference < ends_at:
            state = "live"
        elif reference < settles_at:
            state = "settling"
        else:
            state = "settled"
        totals = GameImportRecruitingTotals(
            invited=len(group),
            joined=sum(1 for row in group if row.joined_at is not None),
            counting=sum(1 for row in group if row.status == "counting"),
            qualified=sum(1 for row in group if row.status == "qualified"),
            disqualified=sum(1 for row in group if row.status == "disqualified"),
            officer=sum(1 for row in group if row.reason == "officer"),
        )
        leaders = await self._build_recruiting_leaders(group)
        qualified_rows = [row for row in group if row.status == "qualified"]
        drive_winning_groups = winning_groups(qualified_rows)
        winners = sorted(drive_winning_groups.keys())
        paid = sorted(
            inviter for inviter, rows_ in drive_winning_groups.items() if any(row.paid_at is not None for row in rows_)
        )
        daily_invites, daily_joins = _recruiting_daily_counts(drive, ends_at, group)
        return GameImportRecruitingDrive(
            event_id=drive.id,
            title=drive.title,
            starts_at=int(drive.starts_at.timestamp()),
            ends_at=int(ends_at.timestamp()),
            settles_at=int(settles_at.timestamp()),
            prize_copper=DRIVE_PRIZE_COPPER,
            state=state,
            totals=totals,
            leaders=leaders,
            winners=winners,
            paid=paid,
            daily_invites=daily_invites,
            daily_joins=daily_joins,
        )

    async def _build_recruiting_leaders(self, group: list[RecruitmentRecruit]) -> list[GameImportRecruitingLeader]:
        """``build_leaders`` order plus each leader's disqualified count, officers left out."""
        leaders_raw = (await build_leaders(self._session, group))[:MAX_GAME_IMPORT_RECRUITING_LEADERS]
        disqualified_by_inviter: dict[str, int] = {}
        for row in group:
            if row.reason != "officer" and row.status == "disqualified":
                disqualified_by_inviter[row.inviter_name] = disqualified_by_inviter.get(row.inviter_name, 0) + 1
        return [
            GameImportRecruitingLeader(
                inviter=leader.inviter,
                member_name=leader.member_name,
                invited=leader.invited,
                joined=leader.joined,
                counting=leader.counting,
                qualified=leader.qualified,
                disqualified=disqualified_by_inviter.get(leader.inviter, 0),
            )
            for leader in leaders_raw
        ]

    async def _game_import_events(
        self, events: Sequence[GuildEvent], drives_by_id: dict[UUID, GameImportDrive] | None = None
    ) -> list[GameImportEvent]:
        """Game-import rows for ``events``, in the given order, with the sign-ups the game can use."""
        signups_by_event: dict[UUID, list[EventSignup]] = {}
        event_ids = [event.id for event in events]
        if event_ids:
            signup_rows = (
                (await self._session.execute(select(EventSignup).where(EventSignup.event_id.in_(event_ids))))
                .scalars()
                .all()
            )
            for signup in signup_rows:
                signups_by_event.setdefault(signup.event_id, []).append(signup)

        game_events = []
        for event in events:
            signups = []
            is_role_kind = event.kind in _ROLE_KINDS
            for signup in signups_by_event.get(event.id, []):
                # A sign-up needs a character to be worth anything in game (invite target, roster line); role
                # and class are required only for ROLE_KINDS events, same as the site's own sign-up API.
                if signup.character is None:
                    continue
                if is_role_kind and (signup.wow_class is None or signup.role is None):
                    continue
                signups.append(
                    GameImportSignup(
                        character=signup.character,
                        wow_class=WowClass(signup.wow_class) if signup.wow_class else None,
                        role=SignupRole(signup.role) if signup.role else None,
                        status=SignupStatus(signup.status),
                        group=signup.chart_group,
                        bench=signup.bench,
                    )
                )
            game_events.append(
                GameImportEvent(
                    id=event.id,
                    title=event.title,
                    kind=EventKind(event.kind),
                    starts_at=int(event.starts_at.timestamp()),
                    ends_at=int(event.ends_at.timestamp()) if event.ends_at is not None else None,
                    size=event.size,
                    signups=signups,
                    recruitment=(drives_by_id or {}).get(event.id),
                )
            )
        return game_events

    async def _build_prices(self) -> list[GameImportPrice]:
        """Lowest cross-house auction price and total quantity for every item the guild trades.

        "Trades" = directory market sell/buy/request items, wishlist items, guild bank log items, and recipes'
        crafted items the site already knows the item id for. No new Battle.net fetches: only items already
        resolved from stored directory/recipe data. Only priced items are returned, capped at
        ``IMPORT_PRICES_LIMIT``.
        """
        session = self._session
        scalar_ids = (
            (
                await session.execute(
                    union(
                        select(ItemWish.item_id),
                        select(GuildBankLogEntry.item_id).where(GuildBankLogEntry.item_id.is_not(None)),
                        select(ProfessionRecipe.item_id).where(ProfessionRecipe.item_id.is_not(None)),
                    )
                )
            )
            .scalars()
            .all()
        )
        item_ids: set[int] = set(scalar_ids)
        market_rows = (
            await session.execute(
                select(CharacterDirectoryMarket.sell, CharacterDirectoryMarket.buy, CharacterDirectoryMarket.requests)
            )
        ).all()
        for sell, buy, requests in market_rows:
            item_ids.update(entry["item_id"] for entry in sell)
            item_ids.update(entry["item_id"] for entry in buy)
            item_ids.update(entry["item_id"] for entry in requests)
        if not item_ids:
            return []
        price_rows = (
            await session.execute(
                select(
                    AuctionHousePriceRow.item_id,
                    func.min(AuctionHousePriceRow.unit_price),
                    func.sum(AuctionHousePriceRow.quantity),
                    func.max(AuctionHousePriceRow.updated_at),
                )
                .where(AuctionHousePriceRow.item_id.in_(item_ids))
                .group_by(AuctionHousePriceRow.item_id)
                .limit(IMPORT_PRICES_LIMIT)
            )
        ).all()
        wanted_rows = (await session.execute(select(ItemWish.item_id, func.count()).group_by(ItemWish.item_id))).all()
        wanted_by_item = {item_id: count for item_id, count in wanted_rows}  # noqa: C416 - dict() fails pyrefly here
        return [
            GameImportPrice(
                item_id=item_id,
                unit_price=unit_price,
                quantity=int(quantity),
                at=int(updated_at.timestamp()),
                wanted=wanted_by_item.get(item_id, 0),
            )
            for item_id, unit_price, quantity, updated_at in price_rows
        ]

    async def _build_members_news_sheets_crafters(
        self, reference: datetime, standings: EpgpStandings
    ) -> tuple[
        list[GameImportMember],
        list[GameImportNews],
        dict[str, GameImportSheet],
        list[GameImportCrafter],
        dict[str, str],
    ]:
        """The game-import payload's public ``members``/``news`` and on-demand ``sheets``/``crafters`` sections."""
        member_rows = (
            (await self._session.execute(select(Member).where(Member.is_guild_member.is_(True)))).scalars().all()
        )
        member_ids = {member.id for member in member_rows} | {
            row.member_id for row in standings.rows if row.member_id is not None
        }
        all_members = (
            {
                member.id: member
                for member in (await self._session.execute(select(Member).where(Member.id.in_(member_ids))))
                .scalars()
                .all()
            }
            if member_ids
            else {}
        )
        characters = (await self._session.execute(select(WowCharacter))).scalars().all()
        chars_by_member: dict[int, list[WowCharacter]] = {}
        characters_by_id = {character.id: character for character in characters}
        for character in characters:
            if character.member_id is not None:
                chars_by_member.setdefault(character.member_id, []).append(character)
        battlenet_by_slug = {
            slug: (item_level, spec, sheet)
            for slug, item_level, spec, sheet in (
                await self._session.execute(
                    select(
                        BattlenetCharacter.slug,
                        BattlenetCharacter.item_level,
                        BattlenetCharacter.spec,
                        BattlenetCharacter.sheet,
                    )
                )
            ).all()
        }
        snapshots = {
            row.character_id: row for row in (await self._session.execute(select(GuildRosterSnapshot))).scalars().all()
        }
        standings_by_member = {row.member_id: row for row in standings.rows if row.member_id is not None}
        badge_rows = (await self._session.execute(select(MemberBadge))).scalars().all()
        badges_by_member: dict[int, list[GameImportBadgeRef]] = {}
        for badge in badge_rows:
            definition = BADGES.get(badge.badge_id)
            if definition is not None:
                badges_by_member.setdefault(badge.member_id, []).append(
                    GameImportBadgeRef(id=definition.id, name=definition.name)
                )
        role_kind_event_count = (
            (
                await self._session.execute(
                    select(GuildEvent.id).where(GuildEvent.kind.in_(_ROLE_KINDS), GuildEvent.status == "completed")
                )
            )
            .scalars()
            .all()
        )
        total_role_events = len(role_kind_event_count)
        attended_rows = (
            await self._session.execute(
                select(EventSignup.member_id, func.count())
                .join(GuildEvent, EventSignup.event_id == GuildEvent.id)
                .where(EventSignup.attended.is_(True), GuildEvent.kind.in_(_ROLE_KINDS))
                .group_by(EventSignup.member_id)
            )
        ).all()
        attended_by_member = {member_id: count for member_id, count in attended_rows}  # noqa: C416 - dict() fails pyrefly here

        members: list[GameImportMember] = []
        sheets: dict[str, GameImportSheet] = {}
        for member_id, member in all_members.items():
            member_chars = sorted(chars_by_member.get(member_id, []), key=lambda character: character.key)
            main_char = next((c for c in member_chars if c.is_main), member_chars[0] if member_chars else None)
            main_snapshot = snapshots.get(main_char.id) if main_char else None
            standings_row = standings_by_member.get(member_id)
            events_attended = attended_by_member.get(member_id, 0)
            members.append(
                GameImportMember(
                    member_id=member_id,
                    name=member.display_name,
                    main=main_char.key if main_char else None,
                    wow_class=WowClass(main_char.wow_class) if main_char and main_char.wow_class else None,
                    rank=main_snapshot.rank if main_snapshot else None,
                    raid_status=member.raid_status,
                    guild_ep=round(standings_row.ep) if standings_row else 0,
                    attendance_rate=round(events_attended / total_role_events, 4) if total_role_events else 0.0,
                    events_attended=events_attended,
                    badges=badges_by_member.get(member_id, []),
                    characters=[
                        _game_import_character(
                            character,
                            snapshots[character.id].level if character.id in snapshots else 0,
                            battlenet_by_slug.get(character.slug or ""),
                        )
                        for character in member_chars
                    ],
                )
            )
            ledger_page = await self.get_ledger(member_id=member_id, character=None, limit=15, before=None)
            char_ids = [character.id for character in member_chars]
            loot_rows = (
                (
                    await self._session.execute(
                        select(LootAward)
                        .where(LootAward.character_id.in_(char_ids), LootAward.voided_at.is_(None))
                        .order_by(LootAward.at.desc())
                        .limit(10)
                    )
                )
                .scalars()
                .all()
                if char_ids
                else []
            )
            sheets[str(member_id)] = GameImportSheet(
                ledger=[
                    GameImportLedgerEntry(
                        at=int(entry.at.timestamp()),
                        kind=entry.kind.value,
                        amount=entry.amount,
                        decayed=entry.decayed,
                        reason=entry.reason,
                        note=entry.note,
                    )
                    for entry in ledger_page.entries
                ],
                loot=[
                    GameImportLootEntry(
                        id=row.external_id,
                        at=int(row.at.timestamp()),
                        item_id=row.item_id,
                        item_name=row.item_name,
                        quality=row.quality,
                        gp=row.gp,
                        response=row.response,
                        character=(
                            characters_by_id[row.character_id].key if row.character_id in characters_by_id else None
                        ),
                        council_reason=row.council_reason,
                        council_kind=row.council_kind,
                    )
                    for row in loot_rows
                ],
            )

        news_cutoff = reference - timedelta(days=14)
        news_rows = (
            (
                await self._session.execute(
                    select(GuildNewsEvent)
                    .where(GuildNewsEvent.at >= news_cutoff)
                    .order_by(GuildNewsEvent.at.desc())
                    .limit(60)
                )
            )
            .scalars()
            .all()
        )
        news = [
            GameImportNews(
                id=str(row.id),
                at=int(row.at.timestamp()),
                kind=row.kind,
                text=row.text,
                character=row.character,
                item_id=row.item_id,
                quality=row.quality,
            )
            for row in news_rows
        ]

        profession_rows = (await self._session.execute(select(CharacterProfession))).scalars().all()
        link_rows = (
            await self._session.execute(
                select(CharacterRecipeLink.profession_id, ProfessionRecipe.recipe_id, ProfessionRecipe.name).join(
                    ProfessionRecipe, CharacterRecipeLink.recipe_id == ProfessionRecipe.id
                )
            )
        ).all()
        recipe_ids_by_profession: dict[UUID, list[int]] = {}
        recipe_names: dict[str, str] = {}
        for profession_id, recipe_id, name in link_rows:
            recipe_ids_by_profession.setdefault(profession_id, []).append(recipe_id)
            recipe_names[str(recipe_id)] = name
        characters_by_id = {character.id: character for character in characters}
        crafters = [
            GameImportCrafter(
                character=characters_by_id[profession.character_id].key,
                member_id=characters_by_id[profession.character_id].member_id,
                profession=profession.profession,
                skill=profession.skill,
                recipes=recipe_ids_by_profession.get(profession.id, []),
            )
            for profession in profession_rows
            if profession.character_id in characters_by_id
        ]
        return members, news, sheets, crafters, recipe_names

    async def _build_officer_game_import(self, reference: datetime) -> GameImportOfficerPart:
        """The officer-only part of the game-import payload: recruits, notes, inactive/unseen members, and payouts.

        A member's last activity is the latest of their roster-sweep ``last_seen``, Battle.net last login, and raid
        presence. ``inactive`` flags a member whose last activity is known and older than ``INACTIVE_AFTER_DAYS``
        days; a member with no activity on record at all is never inactive (raid absence alone never flags anyone)
        and goes in ``unseen`` instead, so officers can tell "never recorded" from "actually gone quiet".
        ``recruit_payouts`` is settled drives' qualified, unpaid recruits, grouped per (event, inviter).
        """
        recruit_rows = (await self._session.execute(select(GuildRecruit))).scalars().all()
        vote_rows = (await self._session.execute(select(RecruitVote))).scalars().all()
        votes_by_recruit: dict[UUID, list[ExportRecruitVote]] = {}
        for vote in vote_rows:
            votes_by_recruit.setdefault(vote.recruit_id, []).append(
                ExportRecruitVote(officer=vote.officer, vote=vote.vote, at=int(vote.at.timestamp()))
            )
        character_by_key = {
            character.key: character
            for character in (await self._session.execute(select(WowCharacter))).scalars().all()
        }

        def _recruit_member_id(character_key: str) -> int | None:
            character = character_by_key.get(character_key)
            return character.member_id if character is not None else None

        officer_recruits = [
            GameImportOfficerRecruit(
                id=recruit.external_id or str(recruit.id),
                character=recruit.character,
                wow_class=WowClass(recruit.wow_class) if recruit.wow_class else None,
                status=recruit.status,
                note=recruit.note,
                checklist=RecruitChecklist.model_validate(recruit.checklist),
                votes=votes_by_recruit.get(recruit.id, []),
                at=int(recruit.at.timestamp()),
                member_id=_recruit_member_id(_character_key(recruit.character)),
            )
            for recruit in recruit_rows
        ]
        note_rows = (await self._session.execute(select(MemberNote))).scalars().all()
        officer_notes = [
            GameImportOfficerNote(
                id=note.external_id,
                character=note.character,
                note=note.note,
                officer=note.officer,
                at=int(note.at.timestamp()),
                voided=note.voided_at is not None,
            )
            for note in note_rows
        ]
        cutoff = reference - timedelta(days=INACTIVE_AFTER_DAYS)
        snapshots = (await self._session.execute(select(GuildRosterSnapshot))).scalars().all()
        last_seen_by_character = {row.character_id: row.last_seen_at for row in snapshots}
        level_by_character = {row.character_id: row.level for row in snapshots}
        # Battle.net's last login, from the roster sync, counts too: it covers members whose game hasn't swept the
        # roster, and characters played on a computer without the addon.
        battlenet_rows = (
            await self._session.execute(
                select(BattlenetCharacter.slug, BattlenetCharacter.last_login_at, BattlenetCharacter.level)
            )
        ).all()
        battlenet_logins = {slug: last_login for slug, last_login, _ in battlenet_rows if last_login is not None}
        battlenet_levels = {slug: level for slug, _, level in battlenet_rows}
        presences = (await self._session.execute(select(SessionCharacterPresence))).scalars().all()
        last_raid_by_character: dict[UUID, datetime] = {}
        for presence in presences:
            current = last_raid_by_character.get(presence.character_id)
            if current is None or presence.last_seen > current:
                last_raid_by_character[presence.character_id] = presence.last_seen
        members = (await self._session.execute(select(Member).where(Member.is_guild_member.is_(True)))).scalars().all()
        characters = (await self._session.execute(select(WowCharacter))).scalars().all()
        chars_by_member: dict[int, list[WowCharacter]] = {}
        for character in characters:
            if character.member_id is not None:
                chars_by_member.setdefault(character.member_id, []).append(character)
        inactive = []
        unseen = []
        for member in members:
            member_chars = chars_by_member.get(member.id, [])
            last_seen = max(
                (
                    seen
                    for c in member_chars
                    for seen in (last_seen_by_character.get(c.id), battlenet_logins.get(c.slug or ""))
                    if seen is not None
                ),
                default=None,
            )
            last_raid = max(
                (last_raid_by_character[c.id] for c in member_chars if c.id in last_raid_by_character),
                default=None,
            )
            last_activity = max((seen for seen in (last_seen, last_raid) if seen is not None), default=None)
            if last_activity is None:
                unseen.append(GameImportUnseenMember(member_id=member.id, name=member.display_name))
            elif last_activity < cutoff:
                level = max(
                    (
                        lvl
                        for c in member_chars
                        for lvl in (level_by_character.get(c.id), battlenet_levels.get(c.slug or ""))
                        if lvl is not None
                    ),
                    default=None,
                )
                inactive.append(
                    GameImportInactiveMember(
                        member_id=member.id,
                        name=member.display_name,
                        last_seen_at=int(last_seen.timestamp()) if last_seen else None,
                        last_raid_at=int(last_raid.timestamp()) if last_raid else None,
                        level=level,
                    )
                )
        payouts = await RecruitmentService(self._session).list_payouts(now=reference)
        recruit_payouts = [
            GameImportRecruitPayout(
                event_id=payout.event_id,
                title=payout.title,
                inviter=payout.inviter,
                copper=payout.copper,
                recruits=payout.recruits,
                settles_at=int(payout.settles_at.timestamp()),
            )
            for payout in payouts
            if payout.paid_at is None
        ]
        return GameImportOfficerPart(
            recruits=officer_recruits,
            member_notes=officer_notes,
            inactive=inactive,
            unseen=unseen,
            recruit_payouts=recruit_payouts,
        )

    # --- Officer: adjustments ----------------------------------------------------------------------------------

    async def create_adjustment(self, data: EpgpAdjustmentCreate, actor: Member) -> EpgpLedgerRow:
        """A site-made EP/GP ledger entry, reason ``adjust``, attributed to ``actor``'s display name."""
        member = await self._session.get(Member, data.member_id)
        if member is None:
            msg = f"No member {data.member_id}"
            raise NotFoundException(msg)
        now = datetime.now(UTC)
        entry = EpgpLedgerEntry(
            kind=data.kind.value,
            amount=data.amount,
            reason="adjust",
            note=data.reason,
            member_id=data.member_id,
            at=now,
            officer=actor.display_name,
            source="site",
        )
        self._session.add(entry)
        await self._session.commit()
        return await self._to_ledger_row(entry, now=now)

    # --- Officer: characters admin ------------------------------------------------------------------------------

    async def _to_character_schema(self, character: WowCharacter) -> EpgpCharacter:
        member = await self._session.get(Member, character.member_id) if character.member_id is not None else None
        return EpgpCharacter(
            id=character.id,
            name=character.name,
            # Earlier addon imports and self-claims stored the second name in realm.
            surname=character.surname or character.realm or None,
            wow_class=WowClass(character.wow_class) if character.wow_class else None,
            member_id=character.member_id,
            member_name=member.display_name if member else None,
            is_main=character.is_main,
            source=CharacterSource(character.source),
            last_seen_at=character.last_seen_at,
        )

    async def list_characters(self) -> EpgpCharacterList:
        """Every known character, officer admin view."""
        rows = (await self._session.execute(select(WowCharacter).order_by(WowCharacter.key))).scalars().all()
        return EpgpCharacterList(characters=[await self._to_character_schema(row) for row in rows])

    async def update_character(self, character_id: UUID, data: EpgpCharacterUpdate) -> EpgpCharacter:
        """Relink a character, or mark it as its member's main."""
        character = await self._session.get(WowCharacter, character_id)
        if character is None:
            msg = f"No character {character_id}"
            raise NotFoundException(msg)
        character.member_id = data.member_id
        character.is_main = data.is_main
        if data.member_id is not None:
            character.source = "officer"
            if data.is_main:
                others = (
                    (
                        await self._session.execute(
                            select(WowCharacter).where(
                                WowCharacter.member_id == data.member_id, WowCharacter.id != character_id
                            )
                        )
                    )
                    .scalars()
                    .all()
                )
                for other in others:
                    other.is_main = False
        await self._session.commit()
        return await self._to_character_schema(character)

    # --- Officer: roster -----------------------------------------------------------------------------------------

    async def list_roster(self) -> EpgpRoster:
        """Guild members' EPGP roster status."""
        rows = (await self._session.execute(select(Member).where(Member.is_guild_member.is_(True)))).scalars().all()
        ordered = sorted(rows, key=lambda member: member.display_name.casefold())
        return EpgpRoster(
            members=[
                EpgpRosterRow(
                    member_id=member.id,
                    name=member.display_name,
                    raid_status=RaidStatus(member.raid_status) if member.raid_status else None,
                    trial_started_at=member.trial_started_at,
                )
                for member in ordered
            ]
        )

    async def update_roster(self, member_id: int, data: EpgpRosterUpdate) -> EpgpRosterRow:
        """Set a member's raid status; setting ``"trial"`` stamps ``trial_started_at`` now."""
        member = await self._session.get(Member, member_id)
        if member is None:
            msg = f"No member {member_id}"
            raise NotFoundException(msg)
        member.raid_status = data.raid_status.value if data.raid_status is not None else None
        if data.raid_status == RaidStatus.TRIAL:
            member.trial_started_at = datetime.now(UTC)
        await self._session.commit()
        return EpgpRosterRow(
            member_id=member.id,
            name=member.display_name,
            raid_status=data.raid_status,
            trial_started_at=member.trial_started_at,
        )

    # --- Guild member: sync tokens ----------------------------------------------------------------------------

    async def list_sync_tokens(self, member: Member) -> EpgpSyncTokenList:
        """``member``'s own non-revoked sync tokens."""
        rows = (
            (
                await self._session.execute(
                    select(EpgpSyncToken)
                    .where(EpgpSyncToken.member_id == member.id, EpgpSyncToken.revoked_at.is_(None))
                    .order_by(EpgpSyncToken.created_at.desc())
                )
            )
            .scalars()
            .all()
        )
        return EpgpSyncTokenList(
            tokens=[
                EpgpSyncTokenSummary(id=row.id, name=row.name, created_at=row.created_at, last_used_at=row.last_used_at)
                for row in rows
            ]
        )

    async def create_sync_token(self, member: Member, data: EpgpSyncTokenCreate) -> EpgpSyncTokenCreated:
        """Create a sync token for ``member``; the plaintext is returned once and never stored."""
        token = _TOKEN_PREFIX + "".join(secrets.choice(_TOKEN_ALPHABET) for _ in range(_TOKEN_RANDOM_LENGTH))
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        row = EpgpSyncToken(member_id=member.id, name=data.name, token_hash=token_hash)
        self._session.add(row)
        await self._session.commit()
        return EpgpSyncTokenCreated(id=row.id, name=row.name, token=token)

    async def revoke_sync_token(self, member: Member, token_id: UUID) -> None:
        """Revoke one of ``member``'s own sync tokens. 404 unknown/not own/already revoked."""
        row = await self._session.get(EpgpSyncToken, token_id)
        if row is None or row.member_id != member.id or row.revoked_at is not None:
            msg = f"No sync token {token_id}"
            raise NotFoundException(msg)
        row.revoked_at = datetime.now(UTC)
        await self._session.commit()

    async def get_sync_token_owner_profile(
        self,
        token_row: EpgpSyncToken,
        *,
        officer_role_ids: list[int],
        calendar_service: CalendarService,
        base_url: str,
    ) -> EpgpSyncTokenMe:
        """What the presenting Bearer sync token's owner can see about themselves (``GET .../sync-tokens/me``).

        403 if the owner is no longer a guild member (the body reveals nothing else); updates ``last_used_at``.
        """
        member = await self._session.get(Member, token_row.member_id)
        if member is None or not member.is_guild_member:
            msg = "Not a guild member"
            raise PermissionDeniedException(msg)
        token_row.last_used_at = datetime.now(UTC)
        await self._session.commit()
        calendar_token = await calendar_service.get_or_create_token(member)
        return EpgpSyncTokenMe(
            display_name=member.display_name,
            avatar_url=avatar_url(member.discord_id, member.avatar_hash),
            is_officer=is_officer(member, officer_role_ids),
            is_guild_member=True,
            calendar_url=f"{base_url}/api/calendar/{calendar_token}.ics",
            token_name=token_row.name,
        )

    async def revoke_presented_sync_token(self, token_row: EpgpSyncToken) -> None:
        """Revoke the presenting Bearer sync token (``DELETE .../sync-tokens/me``)."""
        token_row.revoked_at = datetime.now(UTC)
        await self._session.commit()

    # --- Public: device authorizations (browser sign-in for SideQuest Companion) -----------------------------

    @staticmethod
    def _normalize_user_code(raw: str) -> str:
        return raw.strip().upper().replace("-", "")

    @staticmethod
    def _format_user_code(user_code: str) -> str:
        return f"{user_code[:4]}-{user_code[4:]}"

    async def _unique_device_user_code(self, *, now: datetime) -> str:
        for _ in range(_DEVICE_AUTH_USER_CODE_ATTEMPTS):
            candidate = "".join(secrets.choice(_USER_CODE_ALPHABET) for _ in range(_USER_CODE_LENGTH))
            exists = (
                await self._session.execute(
                    select(EpgpDeviceAuthorization.id).where(
                        EpgpDeviceAuthorization.user_code == candidate,
                        EpgpDeviceAuthorization.expires_at > now,
                    )
                )
            ).scalar_one_or_none()
            if exists is None:
                return candidate
        msg = "Could not generate a unique device user code"
        raise HTTPException(status_code=HTTP_429_TOO_MANY_REQUESTS, detail=msg)

    async def create_device_authorization(
        self, data: EpgpDeviceAuthorizationCreate, *, base_url: str
    ) -> EpgpDeviceAuthorizationCreated:
        """Start a browser sign-in for a device (public). Deletes expired rows; 429 past the pending cap."""
        now = datetime.now(UTC)
        await self._session.execute(delete(EpgpDeviceAuthorization).where(EpgpDeviceAuthorization.expires_at <= now))
        pending = (
            await self._session.execute(
                select(func.count())
                .select_from(EpgpDeviceAuthorization)
                .where(
                    EpgpDeviceAuthorization.expires_at > now,
                    EpgpDeviceAuthorization.approved_at.is_(None),
                    EpgpDeviceAuthorization.denied_at.is_(None),
                )
            )
        ).scalar_one()
        if pending >= _DEVICE_AUTH_PENDING_CAP:
            msg = "Too many pending device sign-ins; try again shortly"
            raise HTTPException(status_code=HTTP_429_TOO_MANY_REQUESTS, detail=msg)
        device_code = secrets.token_urlsafe(_DEVICE_CODE_BYTES)
        device_code_hash = hashlib.sha256(device_code.encode()).hexdigest()
        user_code = await self._unique_device_user_code(now=now)
        expires_at = now + _DEVICE_AUTH_TTL
        self._session.add(
            EpgpDeviceAuthorization(
                device_code_hash=device_code_hash,
                user_code=user_code,
                device_name=data.device_name,
                expires_at=expires_at,
            )
        )
        await self._session.commit()
        formatted_code = self._format_user_code(user_code)
        verification_uri = f"{base_url}/companion/authorize/"
        return EpgpDeviceAuthorizationCreated(
            device_code=device_code,
            user_code=formatted_code,
            verification_uri=verification_uri,
            verification_uri_complete=f"{verification_uri}?code={formatted_code}",
            expires_in=int(_DEVICE_AUTH_TTL.total_seconds()),
            interval=_DEVICE_AUTH_POLL_INTERVAL,
        )

    async def poll_device_authorization(self, data: EpgpDeviceAuthorizationPoll) -> EpgpDeviceAuthorizationPollResult:
        """Poll a device code (public, always 200, never an oracle for unknown/consumed/expired codes)."""
        device_code_hash = hashlib.sha256(data.device_code.encode()).hexdigest()
        row = (
            await self._session.execute(
                select(EpgpDeviceAuthorization).where(EpgpDeviceAuthorization.device_code_hash == device_code_hash)
            )
        ).scalar_one_or_none()
        now = datetime.now(UTC)
        if row is None or row.consumed_at is not None or row.expires_at <= now:
            return EpgpDeviceAuthorizationPollResult(status=DeviceAuthorizationPollStatus.EXPIRED)
        if row.denied_at is not None:
            return EpgpDeviceAuthorizationPollResult(status=DeviceAuthorizationPollStatus.DENIED)
        if row.last_polled_at is not None and (now - row.last_polled_at) < timedelta(
            seconds=_DEVICE_AUTH_POLL_INTERVAL
        ):
            return EpgpDeviceAuthorizationPollResult(status=DeviceAuthorizationPollStatus.SLOW_DOWN)
        row.last_polled_at = now
        if row.approved_at is None:
            await self._session.commit()
            return EpgpDeviceAuthorizationPollResult(status=DeviceAuthorizationPollStatus.PENDING)
        approver = (
            await self._session.get(Member, row.approved_by_member_id)
            if row.approved_by_member_id is not None
            else None
        )
        if approver is None or not approver.is_guild_member:
            row.denied_at = now
            await self._session.commit()
            return EpgpDeviceAuthorizationPollResult(status=DeviceAuthorizationPollStatus.DENIED)
        token_name = f"SideQuest Companion on {row.device_name}"[:MAX_DEVICE_NAME_LENGTH]
        created = await self.create_sync_token(approver, EpgpSyncTokenCreate(name=token_name))
        row.sync_token_id = created.id
        row.consumed_at = now
        await self._session.commit()
        return EpgpDeviceAuthorizationPollResult(
            status=DeviceAuthorizationPollStatus.APPROVED, token=created.token, name=token_name
        )

    async def _get_device_authorization_row(self, user_code: str) -> EpgpDeviceAuthorization:
        normalized = self._normalize_user_code(user_code)
        row = (
            await self._session.execute(
                select(EpgpDeviceAuthorization).where(EpgpDeviceAuthorization.user_code == normalized)
            )
        ).scalar_one_or_none()
        if row is None:
            msg = f"No device authorization {user_code}"
            raise NotFoundException(msg)
        return row

    @staticmethod
    def _device_authorization_status(row: EpgpDeviceAuthorization, *, now: datetime) -> DeviceAuthorizationStatus:
        if row.denied_at is not None:
            return DeviceAuthorizationStatus.DENIED
        if row.approved_at is not None:
            return DeviceAuthorizationStatus.APPROVED
        if row.expires_at <= now:
            return DeviceAuthorizationStatus.EXPIRED
        return DeviceAuthorizationStatus.PENDING

    async def get_device_authorization(self, user_code: str) -> EpgpDeviceAuthorizationStatus:
        """A device authorization's status (any guild member). 404 unknown code."""
        row = await self._get_device_authorization_row(user_code)
        return EpgpDeviceAuthorizationStatus(
            user_code=self._format_user_code(row.user_code),
            device_name=row.device_name,
            created_at=row.created_at,
            expires_at=row.expires_at,
            status=self._device_authorization_status(row, now=datetime.now(UTC)),
        )

    async def approve_device_authorization(self, approver: Member, user_code: str) -> None:
        """Approve a pending device sign-in (any guild member). 404 unknown, 409 not pending."""
        row = await self._get_device_authorization_row(user_code)
        now = datetime.now(UTC)
        if self._device_authorization_status(row, now=now) != DeviceAuthorizationStatus.PENDING:
            msg = f"Device authorization {user_code} is not pending"
            raise HTTPException(status_code=HTTP_409_CONFLICT, detail=msg)
        row.approved_by_member_id = approver.id
        row.approved_at = now
        await self._session.commit()

    async def deny_device_authorization(self, user_code: str) -> None:
        """Deny a pending device sign-in (any guild member). 404 unknown, 409 not pending."""
        row = await self._get_device_authorization_row(user_code)
        now = datetime.now(UTC)
        if self._device_authorization_status(row, now=now) != DeviceAuthorizationStatus.PENDING:
            msg = f"Device authorization {user_code} is not pending"
            raise HTTPException(status_code=HTTP_409_CONFLICT, detail=msg)
        row.denied_at = now
        await self._session.commit()

    # --- Member: self-service characters ------------------------------------------------------------------------

    async def list_my_characters(self, member: Member) -> EpgpCharacterList:
        """The signed-in member's own characters."""
        rows = (
            (
                await self._session.execute(
                    select(WowCharacter).where(WowCharacter.member_id == member.id).order_by(WowCharacter.key)
                )
            )
            .scalars()
            .all()
        )
        return EpgpCharacterList(characters=[await self._to_character_schema(row) for row in rows])

    async def claim_character(self, member: Member, data: MyCharacterCreate) -> EpgpCharacter:
        """Resolve the same first-surname identity as an addon import or Battle.net sync."""
        key = character_key(f"{data.name}-{data.surname}")
        # A roster sync can supply a Battle.net slug on a row with a pre-Forever key.
        matches = (
            await self._session.scalars(
                select(WowCharacter).where(or_(WowCharacter.key == key, WowCharacter.slug == key)).with_for_update()
            )
        ).all()
        existing = matches[0] if matches else None
        if len(matches) > 1 or (
            existing is not None and existing.surname and existing.surname.casefold() != data.surname.casefold()
        ):
            msg = "Conflicting character records. Ask an officer to check your full name."
            raise HTTPException(status_code=HTTP_409_CONFLICT, detail=msg)
        if existing is not None and existing.member_id is not None and existing.member_id != member.id:
            msg = "Another member already claimed that character"
            raise HTTPException(status_code=HTTP_409_CONFLICT, detail=msg)
        if existing is None:
            character = WowCharacter(
                name=data.name,
                surname=data.surname,
                realm="",
                key=key,
                member_id=member.id,
                source="claim",
                wow_class=data.wow_class.value if data.wow_class else None,
            )
            self._session.add(character)
        else:
            character = existing
            character.key = key
            character.surname = character.surname or data.surname
            character.realm = ""
            if character.member_id is None:
                character.member_id = member.id
                character.source = "claim"
            if data.wow_class is not None:
                character.wow_class = data.wow_class.value
        await self._session.commit()
        return await self._to_character_schema(character)

    async def delete_my_character(self, member: Member, character_id: UUID) -> None:
        """Remove one of ``member``'s own characters. 404 unknown/not own character."""
        character = await self._session.get(WowCharacter, character_id)
        if character is None or character.member_id != member.id:
            msg = f"No character {character_id}"
            raise NotFoundException(msg)
        await self._session.delete(character)
        await self._session.commit()
