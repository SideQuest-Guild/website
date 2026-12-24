"""Soft reserves (SR) services: the raid/loot catalog, sheets, entries, identity, history and the `SQS1:` export.

See ``local://softres-contract.md`` for the full HTTP contract and identity rules.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import string
from csv import writer as csv_writer
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from io import StringIO
from pathlib import Path
from typing import TYPE_CHECKING

from advanced_alchemy.repository import SQLAlchemyAsyncRepository
from advanced_alchemy.service import SQLAlchemyAsyncRepositoryService
from litestar.exceptions import HTTPException, NotFoundException, ValidationException
from litestar.status_codes import HTTP_409_CONFLICT
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from sidequest_api.lib.member_auth import is_officer
from sidequest_common.models import BattlenetCharacter, GroupSession, Member, WowCharacter
from sidequest_common.models import SoftresChange as SoftresChangeRow
from sidequest_common.models import SoftresEntry as SoftresEntryRow
from sidequest_common.models import SoftresSheet as SoftresSheetRow
from sidequest_common.schemas import (
    MAX_EXTRA_ITEMS,
    MAX_SOFTRES_ENTRIES,
    QUALITY_LABELS,
    SOFTRES_ADDON_PREFIX,
    SOFTRES_DISCORD_STALE_MINUTES,
    SOFTRES_DISCORD_TIMEOUT_MESSAGE,
    SoftresAddonExport,
    SoftresBattlenetIdentity,
    SoftresBoss,
    SoftresBossPlan,
    SoftresChange,
    SoftresCharacter,
    SoftresDiscordAck,
    SoftresDiscordGroup,
    SoftresDiscordIdentity,
    SoftresDiscordRequest,
    SoftresDiscordSheetCreated,
    SoftresEntry,
    SoftresEntryIn,
    SoftresIdentity,
    SoftresItem,
    SoftresRaid,
    SoftresSheet,
    SoftresSheetCreate,
    SoftresSheetDiscord,
    SoftresSheetFromDiscord,
    SoftresSheetSummary,
    SoftresSheetUpdate,
    WowClass,
)

if TYPE_CHECKING:
    from uuid import UUID

    from wow import AsyncClient

    from sidequest_api.domain.items.services import ItemsService
    from sidequest_api.domain.softres.softres_it import ImportedRaid

_RAID_LOOT_PATH = Path(__file__).parent / "raid_loot.json"
_CODE_ALPHABET = string.ascii_letters + string.digits
_CODE_LENGTH = 8
_CODE_ATTEMPTS = 20
_TOKEN_BYTES = 24
_MAX_SHEET_LIST = 50
_UNKNOWN_QUALITY = "COMMON"
_QUALITY_INT_BY_LABEL: dict[str, int] = {label: value for value, label in QUALITY_LABELS.items()}
"""Inverse of ``QUALITY_LABELS``: a Battle.net-resolved extra item's quality string back to OneForAll's int."""


class SoftresBattlenetCharacter(BaseModel):
    """One character on the PUG soft-reserves Battle.net session, as stored in the cookie session."""

    name: str
    surname: str
    wow_class: str | None = None
    level: int


class SoftresBattlenetSession(BaseModel):
    """The PUG soft-reserves Battle.net session (``request.session[SOFTRES_BATTLENET_SESSION_KEY]``)."""

    account_id: int
    battletag: str
    characters: list[SoftresBattlenetCharacter] = []


@lru_cache(maxsize=1)
def _raid_catalog() -> dict[str, dict]:
    """The generated OneForAll catalog (``tools/softres_loot.py``), keyed by raid slug."""
    data = json.loads(_RAID_LOOT_PATH.read_text(encoding="utf-8"))
    return {raid["slug"]: raid for raid in data["raids"]}


def list_raids() -> list[SoftresRaid]:
    """Every raid soft reserves covers, from the OneForAll catalog, quality mapped to its label string."""
    raids = []
    for raid in _raid_catalog().values():
        bosses = [
            SoftresBoss(
                name=boss["name"],
                loot=[
                    SoftresItem(
                        id=item["id"],
                        name=item["name"],
                        slot=item["slot"],
                        quality=QUALITY_LABELS.get(item["quality"], _UNKNOWN_QUALITY),
                        boss=boss["name"],
                    )
                    for item in boss["loot"]
                ],
            )
            for boss in raid["bosses"]
        ]
        raids.append(
            SoftresRaid(slug=raid["slug"], name=raid["name"], size=raid["size"], bosses=bosses, source=raid["source"])
        )
    return raids


def raid_name_and_size(slug: str) -> tuple[str, int] | None:
    """``(name, size)`` for a known raid slug, or ``None`` if ``slug`` is unknown."""
    raid = _raid_catalog().get(slug)
    return (raid["name"], raid["size"]) if raid is not None else None


_PSEUDO_BOSS_NAMES = {"Trash", "Unassigned", "Added by the leader"}
"""Boss-group labels that are never real encounters: never valid in a boss plan or boss-kill status."""


def _encounter_names(slug: str) -> list[str]:
    """Every real encounter for raid ``slug``, in catalog order (excludes trash/unassigned/leader-added loot)."""
    raid = _raid_catalog().get(slug)
    if raid is None:
        return []
    return [boss["name"] for boss in raid["bosses"] if boss["name"] not in _PSEUDO_BOSS_NAMES]


def _raid_item_ids(slug: str) -> set[int]:
    raid = _raid_catalog().get(slug)
    if raid is None:
        return set()
    return {item["id"] for boss in raid["bosses"] for item in boss["loot"]}


def character_key(character: str) -> str:
    """The casefolded, whitespace-collapsed key a sheet's entries are keyed by (one entry per name)."""
    return " ".join(character.split()).casefold()


def _battlenet_match(battlenet: SoftresBattlenetSession | None, character: str) -> SoftresBattlenetCharacter | None:
    if battlenet is None:
        return None
    key = character_key(character)
    for candidate in battlenet.characters:
        if character_key(f"{candidate.name} {candidate.surname}") == key:
            return candidate
    return None


def _actor_label(*, member: Member | None, battlenet: SoftresBattlenetSession | None, is_battlenet: bool) -> str:
    if is_battlenet and battlenet is not None:
        return f"Battle.net: {battlenet.battletag}"
    if member is not None:
        return f"Discord: {member.display_name}"
    return "Name only"


def _safe_wow_class(value: str | None) -> WowClass | None:
    try:
        return WowClass(value) if value else None
    except ValueError:
        return None


def _quality_int(label: str) -> int:
    """A Battle.net-resolved extra item's quality label back to the SQS1 export's OneForAll int."""
    return _QUALITY_INT_BY_LABEL.get(label, 1)


_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _csv_safe(value: str) -> str:
    """Neutralises spreadsheet formula injection in a cell sourced from anonymous typed input."""
    return f"'{value}" if value.startswith(_CSV_FORMULA_PREFIXES) else value


class SoftresSheetRepository(SQLAlchemyAsyncRepository[SoftresSheetRow]):
    """``SoftresSheet`` persistence."""

    model_type = SoftresSheetRow


class SoftresService(SQLAlchemyAsyncRepositoryService[SoftresSheetRow]):
    """Soft-reserves sheets, entries, identity resolution, history and the addon/CSV exports."""

    repository_type = SoftresSheetRepository

    # --- Sheets --------------------------------------------------------------------------------------------------

    async def _unique_code(self) -> str:
        session = self.repository.session
        for _ in range(_CODE_ATTEMPTS):
            candidate = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(_CODE_LENGTH))
            exists = (
                await session.execute(select(SoftresSheetRow.id).where(SoftresSheetRow.code == candidate))
            ).scalar_one_or_none()
            if exists is None:
                return candidate
        msg = "Could not generate a unique sheet code"
        raise HTTPException(status_code=500, detail=msg)

    async def _resolve_extra_items(
        self, item_ids: list[int], *, items_service: ItemsService, game_data: AsyncClient | None
    ) -> list[dict]:
        if not item_ids:
            return []
        if len(item_ids) > MAX_EXTRA_ITEMS:
            msg = f"At most {MAX_EXTRA_ITEMS} extra items"
            raise ValidationException(msg)
        if game_data is None:
            msg = "Battle.net is not configured"
            raise HTTPException(status_code=503, detail=msg)
        resolved = []
        for item_id in item_ids:
            try:
                item = await items_service.get_item(item_id, game_data)
            except NotFoundException as exc:
                msg = f"Unknown item {item_id}"
                raise ValidationException(msg) from exc
            resolved.append(
                {"id": item.item_id, "name": item.name, "slot": item.inventory_type_name, "quality": item.quality}
            )
        return resolved

    async def create_sheet(
        self, creator: Member, data: SoftresSheetCreate, *, items_service: ItemsService, game_data: AsyncClient | None
    ) -> SoftresSheetRow:
        """Creates a new sheet for ``creator``, resolving ``extra_items`` through Battle.net."""
        extra_items = await self._resolve_extra_items(
            data.extra_items, items_service=items_service, game_data=game_data
        )
        code = await self._unique_code()
        sheet = SoftresSheetRow(
            code=code,
            raid=data.raid,
            title=data.title,
            starts_at=data.starts_at,
            locks_at=data.locks_at,
            reserves_per_player=data.reserves_per_player,
            allow_double=data.allow_double,
            hide_reserves=data.hide_reserves,
            note=data.note,
            hard_reserves=list(dict.fromkeys(data.hard_reserves)),
            extra_items=extra_items,
            created_by=creator.id,
        )
        sheet = await self.create(sheet, auto_commit=True)
        await self._log(sheet.id, action="created", character=None, before=[], after=[], actor=creator.display_name)
        return sheet

    async def import_raid(
        self, creator: Member, raid: ImportedRaid, *, target: SoftresSheetRow | None = None
    ) -> SoftresSheetRow:
        """Copy public picks atomically. Never replace players or claim their account identities."""
        if not raid.entries and not raid.hard_reserves:
            msg = "Softres.it returned no public reserves. Check the raid link and visibility. Nothing was imported."
            raise ValidationException(msg)
        session = self.repository.session
        if target is not None:
            # Recheck after the remote fetch, under the sheet lock, before changing any rules.
            await session.refresh(target, with_for_update=True)
            if target.raid != raid.raid:
                msg = "That Softres.it link is for a different raid. Nothing was imported."
                raise ValidationException(msg)
            if await self._entry_count(target.id):
                msg = "This sheet already has player picks. Import into a new sheet instead."
                raise HTTPException(status_code=HTTP_409_CONFLICT, detail=msg)
            sheet = target
        else:
            sheet = SoftresSheetRow(
                code=await self._unique_code(),
                raid=raid.raid,
                title=f"{_raid_catalog()[raid.raid]['name']} · Softres.it {raid.code}",
                note=f"Copied from https://softres.it/raid/{raid.code}. Changes do not sync.",
                reserves_per_player=raid.reserves_per_player,
                allow_double=raid.allow_double,
                hard_reserves=[],
                extra_items=[],
                created_by=creator.id,
            )
        hard = list(dict.fromkeys([*sheet.hard_reserves, *raid.hard_reserves]))
        wanted = {item for pick in raid.entries for item in pick.items}
        if not wanted.isdisjoint(hard):
            msg = "A player picked a hard-reserved item. Resolve the conflict before importing."
            raise ValidationException(msg)
        wanted.update(raid.hard_reserves)
        extra_ids = wanted - self._all_item_ids(sheet)
        if len(extra_ids) + len(sheet.extra_items) > MAX_EXTRA_ITEMS or not extra_ids.issubset(raid.items):
            msg = "This raid has too many extra items or missing loot data. Nothing was imported."
            raise ValidationException(msg)
        now = datetime.now(UTC)
        sheet.reserves_per_player = max(sheet.reserves_per_player, raid.reserves_per_player)
        sheet.allow_double = sheet.allow_double or raid.allow_double
        if raid.locked and not sheet.locked_at:
            sheet.locked_at = now
        sheet.hard_reserves = hard
        if extra_ids:
            extras = [raid.items[i].model_dump(exclude={"boss"}) for i in sorted(extra_ids)]
            sheet.extra_items = [*sheet.extra_items, *extras]
        session.add(sheet)
        await session.flush()
        await self._log(
            sheet.id,
            action="created" if target is None else "settings",
            character=None,
            before=[],
            after=[],
            actor=creator.display_name,
            at=now,
            commit=False,
        )
        for pick in raid.entries:
            session.add(self._manager_entry(sheet, pick))
            await self._log(
                sheet.id,
                action="leader_added",
                character=pick.character,
                before=[],
                after=pick.items,
                actor=creator.display_name,
                at=now,
                commit=False,
            )
        await session.commit()
        await session.refresh(sheet)
        return sheet

    async def list_sheets(self, member: Member, *, officer_role_ids: list[int]) -> list[SoftresSheetSummary]:
        """Sheets ``member`` created; every sheet if they are an officer. Newest first, 50 max."""
        session = self.repository.session
        statement = select(SoftresSheetRow).order_by(SoftresSheetRow.created_at.desc()).limit(_MAX_SHEET_LIST)
        if not is_officer(member, officer_role_ids):
            statement = statement.where(SoftresSheetRow.created_by == member.id)
        sheets = (await session.execute(statement)).scalars().all()
        return [await self._summary_schema(sheet) for sheet in sheets]

    async def get_sheet(self, code: str) -> SoftresSheetRow:
        """The sheet with public id ``code``. 404 if unknown."""
        sheet = await self.get_one_or_none(code=code)
        if sheet is None:
            msg = f"No soft-reserves sheet {code}"
            raise NotFoundException(msg)
        return sheet

    @staticmethod
    def is_locked(sheet: SoftresSheetRow, *, now: datetime | None = None) -> bool:
        """Whether ``sheet`` is locked: ``locked_at`` set, or ``locks_at`` already passed."""
        if sheet.locked_at is not None:
            return True
        now = now or datetime.now(UTC)
        return sheet.locks_at is not None and sheet.locks_at <= now

    @staticmethod
    def can_manage(sheet: SoftresSheetRow, member: Member | None, officer_role_ids: list[int]) -> bool:
        """Whether ``member`` may manage ``sheet``: its creator, or an officer."""
        if member is None:
            return False
        return sheet.created_by == member.id or is_officer(member, officer_role_ids)

    async def _set_boss_status(self, sheet: SoftresSheetRow, name: str, *, down: bool) -> None:
        bosses = _raid_catalog()[sheet.raid]["bosses"]
        if name in _PSEUDO_BOSS_NAMES or not any(boss["name"] == name for boss in bosses):
            msg = "Choose a boss from this raid."
            raise ValidationException(msg)
        # Two officers can mark different kills from stale copies of the same sheet.
        await self.repository.session.refresh(sheet, attribute_names=["downed_bosses"], with_for_update=True)
        marked = set(sheet.downed_bosses)
        if down:
            marked.add(name)
        else:
            marked.discard(name)
        sheet.downed_bosses = [boss["name"] for boss in bosses if boss["name"] in marked]

    @staticmethod
    def _validate_boss_plan(sheet: SoftresSheetRow, plan: SoftresBossPlan) -> dict:
        """Validates ``plan`` against the sheet's raid.

        ``order`` must be exactly its real encounters, once each; ``skipped`` may only name encounters already in
        ``order``. Never touches picks or kills.
        """
        encounters = set(_encounter_names(sheet.raid))
        if len(set(plan.order)) != len(plan.order) or set(plan.order) != encounters:
            msg = "The boss plan must list each of this raid's bosses exactly once."
            raise ValidationException(msg)
        if len(set(plan.skipped)) != len(plan.skipped) or not set(plan.skipped) <= set(plan.order):
            msg = "Skipped bosses must be drawn from the boss plan's order, without duplicates."
            raise ValidationException(msg)
        return {"order": list(plan.order), "skipped": list(plan.skipped)}

    @staticmethod
    def _apply_lock(sheet: SoftresSheetRow, data: SoftresSheetUpdate, now: datetime) -> str:
        if data.locked is None:
            if "locks_at" in data.model_fields_set:
                sheet.locks_at = data.locks_at
            return "settings"
        if data.locked:
            sheet.locked_at = now
            return "locked"
        sheet.locked_at = None
        sheet.locks_at = None
        return "unlocked"

    async def update_sheet(
        self,
        sheet: SoftresSheetRow,
        data: SoftresSheetUpdate,
        *,
        items_service: ItemsService,
        game_data: AsyncClient | None,
        actor: Member,
    ) -> SoftresSheetRow:
        """Applies the present fields of ``data`` to ``sheet``, logging a `settings`/`locked`/`unlocked` change."""
        now = datetime.now(UTC)
        if data.boss_status is not None:
            await self._set_boss_status(sheet, data.boss_status.name, down=data.boss_status.down)
        if data.boss_plan is not None:
            sheet.boss_plan = self._validate_boss_plan(sheet, data.boss_plan)
        if data.title is not None:
            sheet.title = data.title
        if "starts_at" in data.model_fields_set:
            sheet.starts_at = data.starts_at
        if data.reserves_per_player is not None:
            sheet.reserves_per_player = data.reserves_per_player
        if data.allow_double is not None:
            sheet.allow_double = data.allow_double
        if data.hide_reserves is not None:
            sheet.hide_reserves = data.hide_reserves
        if data.note is not None:
            sheet.note = data.note
        if data.hard_reserves is not None:
            sheet.hard_reserves = list(dict.fromkeys(data.hard_reserves))
        if data.extra_items is not None:
            sheet.extra_items = await self._resolve_extra_items(
                data.extra_items, items_service=items_service, game_data=game_data
            )
        action = self._apply_lock(sheet, data, now)
        await self.update(sheet, auto_commit=True)
        await self._log(sheet.id, action=action, character=None, before=[], after=[], actor=actor.display_name, at=now)
        return sheet

    async def delete_sheet(self, sheet: SoftresSheetRow) -> None:
        """Deletes ``sheet`` and its entries/history (``ON DELETE CASCADE``)."""
        await self.delete(sheet.id, auto_commit=True)

    # --- Discord one-click PUG group ----------------------------------------------------------------------------

    async def _discord_status(self, sheet: SoftresSheetRow, *, now: datetime) -> str | None:
        """``sheet.discord_status``, derived: ``ready`` with an ended ``GroupSession`` reads as ``ended``.

        A ``requested`` older than ``SOFTRES_DISCORD_STALE_MINUTES`` reads as ``failed``.
        """
        status = sheet.discord_status
        if status is None:
            return None
        if status == "ready" and sheet.discord_session_id is not None:
            group_session = await self.repository.session.get(GroupSession, sheet.discord_session_id)
            if group_session is not None and group_session.ended_at is not None:
                return "ended"
            return "ready"
        if status == "requested" and sheet.discord_requested_at is not None:
            stale_at = sheet.discord_requested_at + timedelta(minutes=SOFTRES_DISCORD_STALE_MINUTES)
            if now >= stale_at:
                return "failed"
        return status

    async def discord_schema(
        self, sheet: SoftresSheetRow, *, guild_id: int, now: datetime | None = None
    ) -> SoftresSheetDiscord | None:
        """``sheet``'s Discord group, as every viewer sees it. ``None`` until a manager first requests one."""
        if sheet.discord_status is None:
            return None
        now = now or datetime.now(UTC)
        status = await self._discord_status(sheet, now=now)
        went_stale = sheet.discord_status == "requested" and status == "failed"
        error = SOFTRES_DISCORD_TIMEOUT_MESSAGE if went_stale else sheet.discord_error
        channel_url = (
            f"https://discord.com/channels/{guild_id}/{sheet.discord_channel_id}"
            if status == "ready" and sheet.discord_channel_id is not None
            else None
        )
        assert sheet.discord_requested_at is not None  # noqa: S101 - set together with discord_status
        return SoftresSheetDiscord(
            status=status,  # type: ignore[arg-type]
            invite_url=sheet.discord_invite_url if status == "ready" else None,
            channel_url=channel_url,
            requested_at=sheet.discord_requested_at,
            error=error if status == "failed" else None,
        )

    async def request_discord(self, sheet: SoftresSheetRow, *, actor: Member) -> SoftresSheetRow:
        """Requests a one-click PUG Discord group for ``sheet``. 409 ``discord_busy`` if one is already live."""
        now = datetime.now(UTC)
        status = await self._discord_status(sheet, now=now)
        if status in ("requested", "ready"):
            msg = "discord_busy"
            raise HTTPException(status_code=HTTP_409_CONFLICT, detail=msg)
        sheet.discord_status = "requested"
        sheet.discord_requested_at = now
        sheet.discord_requested_by = actor.id
        sheet.discord_invite_url = None
        sheet.discord_channel_id = None
        sheet.discord_session_id = None
        sheet.discord_error = None
        await self.update(sheet, auto_commit=True)
        await self._log(
            sheet.id, action="discord_requested", character=None, before=[], after=[], actor=actor.display_name, at=now
        )
        return sheet

    async def list_discord_requests(self, *, base_url: str) -> list[SoftresDiscordRequest]:
        """Sheets awaiting the bot's Discord group ack, oldest first.

        Only those requested within the last ``SOFTRES_DISCORD_STALE_MINUTES`` minutes: a stale request reads as
        ``failed`` on the sheet and is not listed here again.
        """
        session = self.repository.session
        now = datetime.now(UTC)
        stale_before = now - timedelta(minutes=SOFTRES_DISCORD_STALE_MINUTES)
        statement = (
            select(SoftresSheetRow)
            .where(
                SoftresSheetRow.discord_status == "requested",
                SoftresSheetRow.discord_requested_at >= stale_before,
            )
            .order_by(SoftresSheetRow.discord_requested_at)
        )
        sheets = (await session.execute(statement)).scalars().all()
        requests = []
        for sheet in sheets:
            if sheet.discord_requested_by is None:
                continue
            requester = await session.get(Member, sheet.discord_requested_by)
            if requester is None:
                continue
            name_size = raid_name_and_size(sheet.raid)
            requests.append(
                SoftresDiscordRequest(
                    code=sheet.code,
                    title=sheet.title,
                    raid_name=name_size[0] if name_size else sheet.raid,
                    raid_size=name_size[1] if name_size else 0,
                    reserves_per_player=sheet.reserves_per_player,
                    starts_at=sheet.starts_at,
                    sheet_url=f"{base_url}/softres/sheet/?id={sheet.code}",
                    requester_discord_id=str(requester.discord_id),
                    requested_at=sheet.discord_requested_at,  # type: ignore[arg-type]
                )
            )
        return requests

    async def ack_discord_request(self, code: str, data: SoftresDiscordAck) -> None:
        """Records the bot's Discord group creation result. 404 unknown code; 409 if not awaiting an ack."""
        sheet = await self.get_sheet(code)
        if sheet.discord_status != "requested":
            msg = "Already acknowledged"
            raise HTTPException(status_code=HTTP_409_CONFLICT, detail=msg)
        now = datetime.now(UTC)
        if data.ok:
            sheet.discord_status = "ready"
            sheet.discord_invite_url = data.invite_url
            sheet.discord_channel_id = int(data.channel_id) if data.channel_id is not None else None
            sheet.discord_session_id = data.session_id
            sheet.discord_error = None
            action = "discord_ready"
        else:
            sheet.discord_status = "failed"
            sheet.discord_invite_url = None
            sheet.discord_channel_id = None
            sheet.discord_session_id = None
            sheet.discord_error = data.error
            action = "discord_failed"
        await self.update(sheet, auto_commit=True)
        await self._log(sheet.id, action=action, character=None, before=[], after=[], actor="Discord bot", at=now)

    async def get_discord_group(self, channel_id: int, *, base_url: str) -> SoftresDiscordGroup:
        """The listen-in speaker list for the sheet-opened PUG group on ``channel_id``. 404 if none.

        Speakers: the sheet's creator and Discord group requester, entries saved by a signed-in Discord member,
        and members whose linked ``WowCharacter`` (name + surname) matches an entry's character, case-insensitively.
        """
        session = self.repository.session
        statement = select(SoftresSheetRow).where(SoftresSheetRow.discord_channel_id == channel_id)
        sheet = (await session.execute(statement)).scalar_one_or_none()
        if sheet is None:
            msg = f"No soft-reserves Discord group on channel {channel_id}"
            raise NotFoundException(msg)
        entries = await self._entries(sheet.id)
        member_ids: list[int] = [sheet.created_by]
        if sheet.discord_requested_by is not None:
            member_ids.append(sheet.discord_requested_by)
        member_ids.extend(entry.member_id for entry in entries if entry.member_id is not None)
        entry_keys = {entry.character_key for entry in entries}
        if entry_keys:
            characters_statement = select(WowCharacter).where(
                WowCharacter.member_id.is_not(None), WowCharacter.surname.is_not(None)
            )
            characters = (await session.execute(characters_statement)).scalars()
            member_ids.extend(
                character.member_id  # type: ignore[misc]
                for character in characters
                if character_key(f"{character.name} {character.surname}") in entry_keys
            )
        unique_ids = list(dict.fromkeys(member_ids))
        members_statement = select(Member).where(Member.id.in_(unique_ids))
        discord_id_by_member_id = {
            member.id: str(member.discord_id) for member in (await session.execute(members_statement)).scalars()
        }
        speaker_discord_ids = [discord_id_by_member_id[mid] for mid in unique_ids if mid in discord_id_by_member_id]
        return SoftresDiscordGroup(
            code=sheet.code,
            title=sheet.title,
            sheet_url=f"{base_url}/softres/sheet/?id={sheet.code}",
            speaker_discord_ids=speaker_discord_ids,
        )

    async def create_sheet_from_discord(
        self, data: SoftresSheetFromDiscord, *, creator: Member, base_url: str
    ) -> SoftresDiscordSheetCreated:
        """Starts a sheet for an already-open PUG Discord raid group, linked ready.

        409 ``already_linked`` (with the existing sheet's ``code`` in ``extra``) if the group's channel already
        has a non-ended linked sheet.
        """
        channel_id = int(data.channel_id)
        session = self.repository.session
        now = datetime.now(UTC)
        existing = (
            await session.execute(select(SoftresSheetRow).where(SoftresSheetRow.discord_channel_id == channel_id))
        ).scalar_one_or_none()
        if existing is not None and await self._discord_status(existing, now=now) != "ended":
            msg = "already_linked"
            raise HTTPException(status_code=HTTP_409_CONFLICT, detail=msg, extra={"code": existing.code})
        code = await self._unique_code()
        sheet = SoftresSheetRow(
            code=code,
            raid=data.raid,
            title=data.title,
            starts_at=data.starts_at,
            reserves_per_player=data.reserves_per_player,
            created_by=creator.id,
            discord_status="ready",
            discord_requested_at=now,
            discord_requested_by=creator.id,
            discord_invite_url=data.invite_url,
            discord_channel_id=channel_id,
            discord_session_id=data.session_id,
        )
        sheet = await self.create(sheet, auto_commit=True)
        await self._log(
            sheet.id,
            action="created",
            character=None,
            before=[],
            after=[],
            actor=f"Discord: {creator.display_name}",
            at=now,
        )
        await self._log(
            sheet.id, action="discord_ready", character=None, before=[], after=[], actor="Discord bot", at=now
        )
        return SoftresDiscordSheetCreated(code=sheet.code, sheet_url=f"{base_url}/softres/sheet/?id={sheet.code}")

    # --- Item validation -------------------------------------------------------------------------------------

    def _all_item_ids(self, sheet: SoftresSheetRow) -> set[int]:
        return _raid_item_ids(sheet.raid) | {item["id"] for item in sheet.extra_items}

    def _validate_entry_items(self, sheet: SoftresSheetRow, items: list[int]) -> None:
        if not items:
            msg = "items must not be empty"
            raise ValidationException(msg)
        if len(items) > sheet.reserves_per_player:
            msg = f"At most {sheet.reserves_per_player} items on this sheet"
            raise ValidationException(msg)
        if not sheet.allow_double and len(items) != len(set(items)):
            msg = "Repeats are not allowed on this sheet"
            raise ValidationException(msg)
        allowed = self._all_item_ids(sheet)
        hard_reserves = set(sheet.hard_reserves)
        for item_id in items:
            if item_id not in allowed:
                msg = f"Unknown item {item_id}"
                raise ValidationException(msg)
            if item_id in hard_reserves:
                msg = f"Item {item_id} is hard-reserved"
                raise ValidationException(msg)

    # --- Entries: lookups --------------------------------------------------------------------------------------

    async def _entries(self, sheet_id: UUID) -> list[SoftresEntryRow]:
        session = self.repository.session
        statement = (
            select(SoftresEntryRow).where(SoftresEntryRow.sheet_id == sheet_id).order_by(SoftresEntryRow.created_at)
        )
        return list((await session.execute(statement)).scalars())

    async def _entry_count(self, sheet_id: UUID) -> int:
        session = self.repository.session
        statement = select(SoftresEntryRow.id).where(SoftresEntryRow.sheet_id == sheet_id)
        return len((await session.execute(statement)).scalars().all())

    async def _find_by_member(self, sheet_id: UUID, member_id: int) -> SoftresEntryRow | None:
        session = self.repository.session
        statement = select(SoftresEntryRow).where(
            SoftresEntryRow.sheet_id == sheet_id, SoftresEntryRow.member_id == member_id
        )
        return (await session.execute(statement)).scalar_one_or_none()

    async def _find_by_battlenet(self, sheet_id: UUID, account_id: int) -> SoftresEntryRow | None:
        session = self.repository.session
        statement = select(SoftresEntryRow).where(
            SoftresEntryRow.sheet_id == sheet_id, SoftresEntryRow.battlenet_account_id == account_id
        )
        return (await session.execute(statement)).scalar_one_or_none()

    async def _find_by_token(self, sheet_id: UUID, token: str) -> SoftresEntryRow | None:
        session = self.repository.session
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        statement = select(SoftresEntryRow).where(
            SoftresEntryRow.sheet_id == sheet_id, SoftresEntryRow.token_hash == token_hash
        )
        return (await session.execute(statement)).scalar_one_or_none()

    async def _find_by_name(self, sheet_id: UUID, key: str) -> SoftresEntryRow | None:
        session = self.repository.session
        statement = select(SoftresEntryRow).where(
            SoftresEntryRow.sheet_id == sheet_id, SoftresEntryRow.character_key == key
        )
        return (await session.execute(statement)).scalar_one_or_none()

    async def resolve_viewer_entry(
        self,
        sheet: SoftresSheetRow,
        *,
        member: Member | None,
        battlenet: SoftresBattlenetSession | None,
        token: str | None,
    ) -> SoftresEntryRow | None:
        """The viewer's own entry on ``sheet``: by session member, else softres Battle.net account, else token."""
        if member is not None:
            found = await self._find_by_member(sheet.id, member.id)
            if found is not None:
                return found
        account_id = battlenet.account_id if battlenet else member.battlenet_id if member else None
        if account_id is not None:
            found = await self._find_by_battlenet(sheet.id, account_id)
            if found is not None:
                return found
        if token:
            return await self._find_by_token(sheet.id, token)
        return None

    # --- Entries: mutations ------------------------------------------------------------------------------------

    @staticmethod
    def _resolve_put_identity(
        data: SoftresEntryIn, *, member: Member | None, battlenet: SoftresBattlenetSession | None
    ) -> tuple[int | None, int | None, str | None, bool]:
        """``(member_id, battlenet_account_id, wow_class, is_battlenet)`` for a ``PUT /entry`` save."""
        battlenet_character = _battlenet_match(battlenet, data.character)
        if battlenet_character is not None:
            member_id = member.id if member is not None else None
            return member_id, battlenet.account_id, battlenet_character.wow_class, True  # type: ignore[union-attr]
        if member is not None:
            return member.id, None, (data.wow_class.value if data.wow_class else None), False
        return None, None, (data.wow_class.value if data.wow_class else None), False

    @staticmethod
    def _apply_entry_fields(entry: SoftresEntryRow, data: SoftresEntryIn, *, key: str, wow_class: str | None) -> None:
        entry.character = data.character
        entry.character_key = key
        entry.wow_class = wow_class
        entry.items = data.items
        entry.note = data.note

    async def _find_by_identity(
        self, sheet_id: UUID, *, member_id: int | None, battlenet_account_id: int | None, token: str | None
    ) -> SoftresEntryRow | None:
        """Same member → Battle.net → token fallthrough as ``resolve_viewer_entry``, for a ``PUT /entry`` save."""
        if member_id is not None:
            found = await self._find_by_member(sheet_id, member_id)
            if found is not None:
                return found
        if battlenet_account_id is not None:
            found = await self._find_by_battlenet(sheet_id, battlenet_account_id)
            if found is not None:
                return found
        if token:
            return await self._find_by_token(sheet_id, token)
        return None

    async def _update_or_taken(self, entry: SoftresEntryRow) -> None:
        """Commits already-mutated, session-attached ``entry``; turns a racing unique-name commit into 409 ``taken``.

        ``SoftresEntryRow`` lives in a different table than this service's bound model (``SoftresSheetRow``), so
        the generic ``self.update()`` would look ``entry.id`` up there instead; a plain commit persists the
        attribute changes the caller already made.
        """
        session = self.repository.session
        try:
            await session.commit()
        except IntegrityError as exc:
            await session.rollback()
            msg = "taken"
            raise HTTPException(status_code=HTTP_409_CONFLICT, detail=msg) from exc
        await session.refresh(entry)

    async def _delete_entry(self, entry: SoftresEntryRow) -> None:
        """Deletes a session-attached ``entry`` directly: ``self.delete()`` is bound to ``SoftresSheetRow``."""
        session = self.repository.session
        await session.delete(entry)
        await session.commit()

    async def put_entry(
        self,
        sheet: SoftresSheetRow,
        data: SoftresEntryIn,
        *,
        member: Member | None,
        battlenet: SoftresBattlenetSession | None,
        token: str | None,
    ) -> tuple[SoftresEntryRow, str | None]:
        """Creates or replaces the viewer's own entry. 409 ``locked``/``taken``/``full``; 400 on bad items."""
        if self.is_locked(sheet):
            msg = "locked"
            raise HTTPException(status_code=HTTP_409_CONFLICT, detail=msg)
        self._validate_entry_items(sheet, data.items)
        key = character_key(data.character)
        battlenet = battlenet or await self._guild_battlenet(member)
        member_id, battlenet_account_id, wow_class, is_battlenet = self._resolve_put_identity(
            data, member=member, battlenet=battlenet
        )
        existing_by_identity = await self._find_by_identity(
            sheet.id, member_id=member_id, battlenet_account_id=battlenet_account_id, token=token
        )
        existing_by_name = await self._find_by_name(sheet.id, key)
        actor_label = _actor_label(member=member, battlenet=battlenet, is_battlenet=is_battlenet)
        now = datetime.now(UTC)

        if existing_by_name is not None and (
            existing_by_identity is None or existing_by_name.id != existing_by_identity.id
        ):
            if not (is_battlenet and not existing_by_name.battlenet_account_id):
                msg = "taken"
                raise HTTPException(status_code=HTTP_409_CONFLICT, detail=msg)
            before = list(existing_by_name.items)
            self._apply_entry_fields(existing_by_name, data, key=key, wow_class=wow_class)
            existing_by_name.member_id = member_id
            existing_by_name.battlenet_account_id = battlenet_account_id
            existing_by_name.token_hash = None
            await self._update_or_taken(existing_by_name)
            await self._log(
                sheet.id,
                action="claimed",
                character=data.character,
                before=before,
                after=data.items,
                actor=actor_label,
                at=now,
            )
            return existing_by_name, None

        if existing_by_identity is not None:
            before = list(existing_by_identity.items)
            if member_id is not None:
                existing_by_identity.member_id = member_id
            if battlenet_account_id is not None or existing_by_identity.character_key != key:
                existing_by_identity.battlenet_account_id = battlenet_account_id
            self._apply_entry_fields(existing_by_identity, data, key=key, wow_class=wow_class)
            await self._update_or_taken(existing_by_identity)
            await self._log(
                sheet.id,
                action="changed",
                character=data.character,
                before=before,
                after=data.items,
                actor=actor_label,
                at=now,
            )
            return existing_by_identity, None

        if await self._entry_count(sheet.id) >= MAX_SOFTRES_ENTRIES:
            msg = "full"
            raise HTTPException(status_code=HTTP_409_CONFLICT, detail=msg)
        new_token, token_hash = None, None
        if member_id is None and battlenet_account_id is None:
            new_token = secrets.token_urlsafe(_TOKEN_BYTES)
            token_hash = hashlib.sha256(new_token.encode()).hexdigest()
        entry = SoftresEntryRow(
            sheet_id=sheet.id,
            character=data.character,
            character_key=key,
            wow_class=wow_class,
            items=data.items,
            note=data.note,
            member_id=member_id,
            battlenet_account_id=battlenet_account_id,
            token_hash=token_hash,
        )
        session = self.repository.session
        session.add(entry)
        try:
            await session.commit()
        except IntegrityError as exc:
            await session.rollback()
            msg = "taken"
            raise HTTPException(status_code=HTTP_409_CONFLICT, detail=msg) from exc
        await session.refresh(entry)
        await self._log(
            sheet.id,
            action="reserved",
            character=data.character,
            before=[],
            after=data.items,
            actor=actor_label,
            at=now,
        )
        return entry, new_token

    async def delete_own_entry(
        self,
        sheet: SoftresSheetRow,
        *,
        member: Member | None,
        battlenet: SoftresBattlenetSession | None,
        token: str | None,
    ) -> None:
        """Deletes the viewer's own entry. 404 if they have none."""
        entry = await self.resolve_viewer_entry(sheet, member=member, battlenet=battlenet, token=token)
        if entry is None:
            msg = "No soft reserve to remove"
            raise NotFoundException(msg)
        actor_label = _actor_label(
            member=member, battlenet=battlenet, is_battlenet=entry.battlenet_account_id is not None
        )
        before = list(entry.items)
        character = entry.character
        await self._delete_entry(entry)
        await self._log(sheet.id, action="removed", character=character, before=before, after=[], actor=actor_label)

    @staticmethod
    def _manager_entry(sheet: SoftresSheetRow, data: SoftresEntryIn) -> SoftresEntryRow:
        return SoftresEntryRow(
            sheet_id=sheet.id,
            character=data.character,
            character_key=character_key(data.character),
            wow_class=data.wow_class.value if data.wow_class else None,
            items=data.items,
            note=data.note,
        )

    async def add_entry_as_manager(
        self, sheet: SoftresSheetRow, data: SoftresEntryIn, *, actor: Member
    ) -> SoftresEntryRow:
        """Adds an entry for someone else (e.g. a whispered SR). Ignores locks. 409 ``taken``."""
        self._validate_entry_items(sheet, data.items)
        entry = self._manager_entry(sheet, data)
        if await self._find_by_name(sheet.id, entry.character_key) is not None:
            msg = "taken"
            raise HTTPException(status_code=HTTP_409_CONFLICT, detail=msg)
        session = self.repository.session
        session.add(entry)
        try:
            await session.commit()
        except IntegrityError as exc:
            await session.rollback()
            msg = "taken"
            raise HTTPException(status_code=HTTP_409_CONFLICT, detail=msg) from exc
        await session.refresh(entry)
        await self._log(
            sheet.id,
            action="leader_added",
            character=data.character,
            before=[],
            after=data.items,
            actor=actor.display_name,
        )
        return entry

    async def _get_entry(self, sheet_id: UUID, entry_id: UUID) -> SoftresEntryRow:
        entry = await self.repository.session.get(SoftresEntryRow, entry_id)
        if entry is None or entry.sheet_id != sheet_id:
            msg = f"No soft-reserves entry {entry_id}"
            raise NotFoundException(msg)
        return entry

    async def update_entry_as_manager(
        self, sheet: SoftresSheetRow, entry_id: UUID, data: SoftresEntryIn, *, actor: Member
    ) -> SoftresEntryRow:
        """Fixes a typo'd name/class/items on an existing entry. Ignores locks. 404 unknown, 409 ``taken``."""
        entry = await self._get_entry(sheet.id, entry_id)
        self._validate_entry_items(sheet, data.items)
        key = character_key(data.character)
        other = await self._find_by_name(sheet.id, key)
        if other is not None and other.id != entry.id:
            msg = "taken"
            raise HTTPException(status_code=HTTP_409_CONFLICT, detail=msg)
        before = list(entry.items)
        entry.character = data.character
        entry.character_key = key
        entry.wow_class = data.wow_class.value if data.wow_class else None
        entry.items = data.items
        entry.note = data.note
        await self._update_or_taken(entry)
        await self._log(
            sheet.id,
            action="leader_changed",
            character=data.character,
            before=before,
            after=data.items,
            actor=actor.display_name,
        )
        return entry

    async def delete_entry_as_manager(self, sheet: SoftresSheetRow, entry_id: UUID, *, actor: Member) -> None:
        """Removes an entry. Ignores locks. 404 unknown."""
        entry = await self._get_entry(sheet.id, entry_id)
        before = list(entry.items)
        character = entry.character
        await self._delete_entry(entry)
        await self._log(
            sheet.id, action="leader_removed", character=character, before=before, after=[], actor=actor.display_name
        )

    # --- History -------------------------------------------------------------------------------------------------

    async def _log(
        self,
        sheet_id: UUID,
        *,
        action: str,
        character: str | None,
        before: list[int],
        after: list[int],
        actor: str,
        at: datetime | None = None,
        commit: bool = True,
    ) -> None:
        session = self.repository.session
        session.add(
            SoftresChangeRow(
                sheet_id=sheet_id,
                action=action,
                character=character,
                items_before=before,
                items_after=after,
                actor=actor,
                at=at or datetime.now(UTC),
            )
        )
        if commit:
            await session.commit()

    async def history(self, sheet: SoftresSheetRow) -> list[SoftresChange]:
        """``sheet``'s logged changes, newest first."""
        session = self.repository.session
        statement = (
            select(SoftresChangeRow).where(SoftresChangeRow.sheet_id == sheet.id).order_by(SoftresChangeRow.at.desc())
        )
        rows = (await session.execute(statement)).scalars()
        return [SoftresChange.model_validate(row) for row in rows]

    # --- Schema building -------------------------------------------------------------------------------------

    async def entry_schema(self, entry: SoftresEntryRow, *, reveal: bool) -> SoftresEntry:
        """``entry`` as a response schema; ``discord_name`` only filled when ``reveal`` (the viewer can manage)."""
        discord_name = None
        if reveal and entry.member_id is not None:
            member = await self.repository.session.get(Member, entry.member_id)
            discord_name = member.display_name if member is not None else None
        return SoftresEntry(
            id=entry.id,
            character=entry.character,
            wow_class=_safe_wow_class(entry.wow_class),
            items=list(entry.items),
            note=entry.note,
            discord=entry.member_id is not None,
            battlenet=entry.battlenet_account_id is not None,
            discord_name=discord_name,
            created_at=entry.created_at,
            updated_at=entry.updated_at,
        )

    async def _summary_schema(self, sheet: SoftresSheetRow) -> SoftresSheetSummary:
        leader = await self.repository.session.get(Member, sheet.created_by)
        name_size = raid_name_and_size(sheet.raid)
        count = await self._entry_count(sheet.id)
        return SoftresSheetSummary(
            code=sheet.code,
            title=sheet.title,
            raid=sheet.raid,
            raid_name=name_size[0] if name_size else sheet.raid,
            starts_at=sheet.starts_at,
            locked=self.is_locked(sheet),
            entry_count=count,
            leader_name=leader.display_name if leader is not None else "Unknown",
            created_at=sheet.created_at,
        )

    async def sheet_schema(
        self,
        sheet: SoftresSheetRow,
        *,
        member: Member | None,
        officer_role_ids: list[int],
        battlenet: SoftresBattlenetSession | None,
        token: str | None,
        guild_id: int,
    ) -> SoftresSheet:
        """The full response for a sheet, scoped to one viewer (what they may see, and their own entry)."""
        manager = self.can_manage(sheet, member, officer_role_ids)
        mine_row = await self.resolve_viewer_entry(sheet, member=member, battlenet=battlenet, token=token)
        entries = await self._entries(sheet.id)
        locked = self.is_locked(sheet)
        hidden = sheet.hide_reserves and not locked and not manager
        leader = await self.repository.session.get(Member, sheet.created_by)
        name_size = raid_name_and_size(sheet.raid)
        return SoftresSheet(
            code=sheet.code,
            title=sheet.title,
            raid=sheet.raid,
            raid_name=name_size[0] if name_size else sheet.raid,
            raid_size=name_size[1] if name_size else 0,
            starts_at=sheet.starts_at,
            locks_at=sheet.locks_at,
            reserves_per_player=sheet.reserves_per_player,
            allow_double=sheet.allow_double,
            hide_reserves=sheet.hide_reserves,
            locked=locked,
            locked_at=sheet.locked_at,
            note=sheet.note,
            hard_reserves=list(sheet.hard_reserves),
            downed_bosses=sheet.downed_bosses,
            boss_plan=SoftresBossPlan(**sheet.boss_plan) if sheet.boss_plan else None,
            extra_items=[
                SoftresItem(id=item["id"], name=item["name"], slot=item["slot"], quality=item["quality"], boss=None)
                for item in sheet.extra_items
            ],
            leader_name=leader.display_name if leader is not None else "Unknown",
            can_manage=manager,
            entry_count=len(entries),
            hidden=hidden,
            entries=[] if hidden else [await self.entry_schema(entry, reveal=manager) for entry in entries],
            mine=await self.entry_schema(mine_row, reveal=manager) if mine_row is not None else None,
            created_at=sheet.created_at,
            updated_at=sheet.updated_at,
            discord=await self.discord_schema(sheet, guild_id=guild_id),
        )

    # --- Identity ----------------------------------------------------------------------------------------------

    async def _guild_battlenet(self, member: Member | None) -> SoftresBattlenetSession | None:
        if member is None or member.battlenet_id is None or not member.battletag:
            return None
        account = SoftresBattlenetSession(account_id=member.battlenet_id, battletag=member.battletag)
        if member.battlenet_character_ids:
            statement = select(
                BattlenetCharacter.name,
                BattlenetCharacter.surname,
                BattlenetCharacter.wow_class,
                BattlenetCharacter.level,
            ).where(BattlenetCharacter.blizzard_id.in_(member.battlenet_character_ids))
            rows = await self.repository.session.execute(statement)
            account.characters = [SoftresBattlenetCharacter.model_validate(row, from_attributes=True) for row in rows]
        return account

    async def identity(self, member: Member | None, battlenet: SoftresBattlenetSession | None) -> SoftresIdentity:
        """How the viewer may identify a soft reserve: their Discord/Battle.net identity, and pickable characters."""
        discord = (
            SoftresDiscordIdentity(name=member.display_name, is_guild_member=member.is_guild_member) if member else None
        )
        guild_linked = battlenet is None
        battlenet = battlenet or await self._guild_battlenet(member)
        bnet = SoftresBattlenetIdentity(battletag=battlenet.battletag, guild_linked=guild_linked) if battlenet else None
        characters: dict[str, SoftresCharacter] = {}
        if member is not None:
            session = self.repository.session
            statement = select(WowCharacter).where(WowCharacter.member_id == member.id)
            rows = (await session.execute(statement)).scalars()
            for row in rows:
                if not row.surname:
                    continue
                characters[character_key(f"{row.name} {row.surname}")] = SoftresCharacter(
                    name=row.name,
                    surname=row.surname,
                    wow_class=_safe_wow_class(row.wow_class),
                    level=None,
                    source="guild",
                )
        if battlenet is not None:
            for char in battlenet.characters:
                characters[character_key(f"{char.name} {char.surname}")] = SoftresCharacter(
                    name=char.name,
                    surname=char.surname,
                    wow_class=_safe_wow_class(char.wow_class),
                    level=char.level,
                    source="battlenet",
                )
        return SoftresIdentity(discord=discord, battlenet=bnet, characters=list(characters.values()))

    # --- Addon/CSV exports ---------------------------------------------------------------------------------------

    async def build_addon_export(self, sheet: SoftresSheetRow, *, base_url: str) -> SoftresAddonExport:
        """Builds the ``SQS1:`` string the leader pastes into the SideQuest addon.

        ``url`` is absolute: the addon whispers it to players, who are never on the site.
        """
        now = datetime.now(UTC)
        entries = await self._entries(sheet.id)
        item_by_id: dict[int, dict] = {}
        raid = _raid_catalog().get(sheet.raid, {})
        for boss in raid.get("bosses", ()):
            for item in boss["loot"]:
                item_by_id.setdefault(item["id"], {**item, "boss": boss["name"]})
        for extra in sheet.extra_items:
            item_by_id.setdefault(extra["id"], {**extra, "boss": "", "quality": _quality_int(extra["quality"])})
        wanted_ids: set[int] = set(sheet.hard_reserves)
        for entry in entries:
            wanted_ids.update(entry.items)
        items = [
            {
                "id": item_id,
                "name": item_by_id[item_id]["name"] if item_id in item_by_id else str(item_id),
                "quality": item_by_id[item_id]["quality"] if item_id in item_by_id else 1,
                "boss": item_by_id[item_id].get("boss", "") if item_id in item_by_id else "",
            }
            for item_id in sorted(wanted_ids)
        ]
        name_size = raid_name_and_size(sheet.raid)
        payload: dict[str, object] = {
            "v": 1,
            "code": sheet.code,
            "url": f"{base_url}/softres/sheet/?id={sheet.code}",
            "title": sheet.title,
            "raid": name_size[0] if name_size else sheet.raid,
            "size": name_size[1] if name_size else 0,
            "reserves": sheet.reserves_per_player,
            "allow_double": sheet.allow_double,
            "locked": self.is_locked(sheet, now=now),
            "generated_at": now.isoformat().replace("+00:00", "Z"),
            "items": items,
            "hard_reserves": list(sheet.hard_reserves),
            "entries": [
                {
                    "name": entry.character.replace(" ", "-", 1) if " " in entry.character else entry.character,
                    **({"class": entry.wow_class.upper()} if entry.wow_class else {}),
                    "items": list(entry.items),
                    "verified": entry.battlenet_account_id is not None,
                }
                for entry in entries
            ],
        }
        if sheet.boss_plan:
            payload["boss_plan"] = sheet.boss_plan
        discord_status = await self._discord_status(sheet, now=now)
        if discord_status == "ready" and sheet.discord_invite_url:
            payload["discord"] = sheet.discord_invite_url
        encoded = base64.b64encode(json.dumps(payload).encode()).decode()
        return SoftresAddonExport(payload=f"{SOFTRES_ADDON_PREFIX}{encoded}", generated_at=now)

    async def build_csv(self, sheet: SoftresSheetRow) -> str:
        """``character,class,item_id,item,boss,note,updated_at`` rows, one per soft reserve."""
        entries = await self._entries(sheet.id)
        raid = _raid_catalog().get(sheet.raid, {})
        item_by_id: dict[int, dict] = {}
        for boss in raid.get("bosses", ()):
            for item in boss["loot"]:
                item_by_id.setdefault(item["id"], {**item, "boss": boss["name"]})
        for extra in sheet.extra_items:
            item_by_id.setdefault(extra["id"], {**extra, "boss": ""})
        buffer = StringIO()
        writer = csv_writer(buffer)
        writer.writerow(["character", "class", "item_id", "item", "boss", "note", "updated_at"])
        for entry in entries:
            for item_id in entry.items:
                item = item_by_id.get(item_id, {})
                writer.writerow(
                    [
                        _csv_safe(entry.character),
                        entry.wow_class or "",
                        item_id,
                        item.get("name", ""),
                        item.get("boss", ""),
                        _csv_safe(entry.note),
                        entry.updated_at.isoformat(),
                    ]
                )
        return buffer.getvalue()
