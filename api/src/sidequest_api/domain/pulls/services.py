"""After-pull review service: ingest, dedupe, softres-link and store a ``PullSummary`` upload.

Also computes attempt/night/prev/next, and serves the bot's pending/review/Discord/channel routes.

See ``local://pull-review-contract.md``.
"""

from __future__ import annotations

import gzip
import json
import re
import secrets
import string
from datetime import UTC, datetime, timedelta
from functools import cache
from typing import TYPE_CHECKING

from advanced_alchemy.repository import SQLAlchemyAsyncRepository
from advanced_alchemy.service import SQLAlchemyAsyncRepositoryService
from litestar.exceptions import HTTPException, NotFoundException, PermissionDeniedException, ValidationException
from litestar.status_codes import HTTP_429_TOO_MANY_REQUESTS
from pydantic import ValidationError as PydanticValidationError
from sqlalchemy import delete, func, select
from sqlalchemy.orm import defer

from sidequest_api.domain.pulls import parses, pickup, report
from sidequest_api.domain.softres.services import character_key as softres_character_key
from sidequest_api.domain.softres.services import list_raids
from sidequest_common.models import GuildConfig, Member, PullParticipant, PullUploadAttempt
from sidequest_common.models import Pull as PullRow
from sidequest_common.models import SoftresEntry as SoftresEntryRow
from sidequest_common.models import SoftresSheet as SoftresSheetRow
from sidequest_common.schemas import (
    CHARACTER_SLUG_PATTERN,
    DEDUPE_WINDOW_SECONDS,
    MAX_DECODED_BYTES,
    MAX_GZIP_BYTES,
    MAX_PULL_LIST_LIMIT,
    NIGHT_GAP,
    SOFTRES_LINK_AFTER,
    SOFTRES_LINK_BEFORE,
    UPLOAD_RATE_LIMIT_PER_HOUR,
    PullChannel,
    PullDetail,
    PullDiscordUpdate,
    PullEncounter,
    PullListItem,
    PullMoved,
    PullNightDeath,
    PullNightEntry,
    PullPending,
    PullSummary,
    PullUploadResult,
    Review,
    ReviewStatus,
)
from sidequest_common.schemas.characters import character_key

if TYPE_CHECKING:
    from collections.abc import Sequence
    from uuid import UUID

    from sqlalchemy import ColumnElement
    from wow import AsyncClient

    from sidequest_common.schemas.pulls import PersonalRecord

_PUBLIC_ID_ALPHABET = string.ascii_letters + string.digits
_PUBLIC_ID_LENGTH = 14
_PUBLIC_ID_ATTEMPTS = 20
DISCORD_POST_WINDOW_MINUTES = 30
"""How long after upload a pull's stats embed is still worth posting to Discord."""
COACH_LATE_REVIEW = timedelta(hours=12)
"""How long a pull is news: a raid moved to the guild's list this soon still gets its post in Discord, and anything
older waits for the coach until the new pulls have their notes, and is never posted."""
PENDING_SCAN_LIMIT = 50
PENDING_RESULT_LIMIT = 10


def _gzip_decode(raw: bytes) -> bytes:
    try:
        return gzip.decompress(raw)
    except OSError as exc:
        msg = "Upload is not valid gzip"
        raise ValidationException(msg) from exc


def _name_charmed_players(data: object) -> bool:
    """File charmed players as players again, in place. Whether there were any.

    The game logs them as a hostile's pet while it lasts, and Companion believed it before 0.18.1.
    """
    units = data.get("units") if isinstance(data, dict) else None
    found = False
    for unit in units if isinstance(units, list) else ():
        if isinstance(unit, dict) and unit.get("kind") == "pet" and str(unit.get("guid")).startswith("Player-"):
            name, *rest = str(unit.get("name")).split("-")
            unit |= {"kind": "player", "name": name, "owner": None}
            # "Name-Surname-Ruleset-Region"; any other shape has a realm there.
            if len(rest) == 3 and rest[0]:  # noqa: PLR2004
                unit["surname"] = rest[0]
            found = True
    return found


def _decode_summary(decoded: bytes) -> tuple[PullSummary, bytes | None]:
    """The upload, and its JSON again if it had to be corrected."""
    try:
        data = json.loads(decoded)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        msg = "Pull payload is not valid JSON"
        raise ValidationException(msg) from exc
    corrected = json.dumps(data).encode() if _name_charmed_players(data) else None
    try:
        return PullSummary.model_validate(data), corrected
    except PydanticValidationError as exc:
        msg = f"Invalid PullSummary: {exc}"
        raise ValidationException(msg) from exc


@cache
def _raid_zones() -> dict[str, str]:
    """Combat log zone spellings mapped to the same raid catalog used for soft reserves."""
    zones = {}
    for raid in list_raids():
        name = raid.name.casefold().removeprefix("the ")
        for spelling in (name, name.replace("'", "\u2019")):
            zones[spelling] = zones[f"the {spelling}"] = raid.slug
    return zones


# The combat log's instance (map) id per raid slug. The zone name can't be trusted on Forever: a Barrow Deeps log
# names the raid "Winterspring" or "Blackmaw Hold" depending on where the logger zoned in, while its
# ENCOUNTER_START lines always carry map 3052.
_RAID_INSTANCE_IDS = {249: "onyxias-lair", 2981: "hyjal-summit", 3052: "barrow-deeps"}


@cache
def _raid_names() -> dict[str, str]:
    return {raid.slug: raid.name for raid in list_raids()}


def _retained_detail(summary: PullSummary) -> tuple[int, ...]:
    """Break sample-count ties by actual retained evidence, never self-reported totals."""
    return (
        len(summary.damage_hits.hits) if summary.damage_hits else 0,
        len(summary.debuff_windows or ()),
        len(summary.player_casts or ()),
        sum(len(unit.talents or ()) + len(unit.gear or ()) for unit in summary.units),
        sum(row.mitigation is not None for row in summary.totals),
        len(summary.timeline.damage_done) if summary.timeline else 0,
        sum(unit.surname is not None for unit in summary.units),
        sum(len(unit.buffs or ()) for unit in summary.units),
    )


def _pull_zone(encounter: PullEncounter) -> str:
    """The zone stored for a pull: the raid catalog's name when its instance id is a known raid, else as logged."""
    slug = _RAID_INSTANCE_IDS.get(encounter.instance_id)
    return _raid_names()[slug] if slug else encounter.zone


def _raid_zone_filter() -> ColumnElement[bool]:
    return func.lower(func.trim(PullRow.zone)).in_(tuple(_raid_zones()))


def raid_filter() -> ColumnElement[bool]:
    """Only guild raids count toward weekly stories and the guild feed."""
    return PullRow.pug.is_(False) & _raid_zone_filter()


def _scope(guild_id: int, pug_owner: int | None) -> ColumnElement[bool]:
    visibility = (
        PullRow.pug.is_(False) if pug_owner is None else PullRow.pug.is_(True) & (PullRow.uploaded_by == pug_owner)
    )
    return (PullRow.guild_id == guild_id) & visibility


def _pull_scope(pull: PullRow) -> ColumnElement[bool]:
    if pull.pug and pull.uploaded_by is None:
        # An orphaned share link must not join another deleted logger's history.
        return PullRow.id == pull.id
    return _scope(pull.guild_id, pull.uploaded_by if pull.pug else None)


class PullRepository(SQLAlchemyAsyncRepository[PullRow]):
    """Pull persistence."""

    model_type = PullRow


class PullsService(SQLAlchemyAsyncRepositoryService[PullRow]):
    """Ingests ``PullSummary`` uploads.

    Handles dedupe, the softres link and the rate limit; also serves reviews, listings, and the bot's
    pending/review/Discord/channel routes.
    """

    repository_type = PullRepository

    # --- Upload (POST /api/pulls) ------------------------------------------------------------------------------

    async def ingest(
        self,
        raw: bytes,
        *,
        content_encoding: str | None,
        guild_id: int,
        uploader: Member,
        actor_key: str,
        base_url: str,
    ) -> tuple[PullUploadResult, int]:
        """Validate, dedupe and store one upload. Returns the response body and the HTTP status (201/200).

        Raises ``ValidationException`` (400) on a bad/oversized payload, ``HTTPException`` (429) over the
        per-token rate limit.
        """
        await self._enforce_rate_limit(actor_key)
        is_gzip = bool(content_encoding) and "gzip" in content_encoding.lower()
        if is_gzip:
            if len(raw) > MAX_GZIP_BYTES:
                msg = f"Compressed upload exceeds {MAX_GZIP_BYTES} bytes"
                raise ValidationException(msg)
            decoded = _gzip_decode(raw)
        else:
            decoded = raw
        if len(decoded) > MAX_DECODED_BYTES:
            msg = f"Decoded upload exceeds {MAX_DECODED_BYTES} bytes"
            raise ValidationException(msg)
        payload, corrected = _decode_summary(decoded)
        gz_bytes = raw if is_gzip and corrected is None else gzip.compress(corrected or decoded)
        sample_count = payload.tracks.sample_count
        death_count = len(payload.deaths)

        session = self.repository.session
        # The Companion only says "pickup" when its owner told it to. A pull this uploader has on their pickup list
        # anyway was sorted there by us or moved by hand, so a repeat upload finds it there.
        scope = _scope(guild_id, uploader.id)
        if not payload.pug:
            scope |= _scope(guild_id, None)
        existing = await self._find_duplicate(scope, payload.encounter.id, payload.started_at)
        if existing is not None:
            duplicate = True
            richer = sample_count > existing.track_sample_count
            if sample_count == existing.track_sample_count:
                retained = _retained_detail(payload)
                richer = any(retained) and retained > _retained_detail(self._decode_payload(existing))
            if richer:
                self._apply_payload(existing, payload, gz_bytes, death_count=death_count, sample_count=sample_count)
                await self._record_participants(existing, payload, replace=True)
                await session.commit()
            elif existing.zone != (zone := _pull_zone(payload.encounter)):
                # A re-upload repairs a pull stored under a misleading logged zone.
                existing.zone = zone
                await session.commit()
            pull = existing
            status_code = 200
        else:
            duplicate = False
            pull = PullRow(public_id=await self._generate_public_id(), guild_id=guild_id, uploaded_by=uploader.id)
            self._apply_payload(pull, payload, gz_bytes, death_count=death_count, sample_count=sample_count)
            if payload.pug or await self._is_pickup(payload, pull.zone, uploader):
                pull.pug = True
            else:
                pull.softres_sheet_id = await self._find_softres_sheet(
                    uploader=uploader,
                    logger_name=payload.source.logger.name,
                    zone=pull.zone,
                    pull_started_at=payload.started_at,
                )
            session.add(pull)
            await self._record_participants(pull, payload, replace=False)
            await session.commit()
            status_code = 201
        return PullUploadResult(
            id=pull.public_id, url=f"{base_url}/pulls/pull/?id={pull.public_id}", duplicate=duplicate
        ), status_code

    async def _record_participants(self, pull: PullRow, payload: PullSummary, *, replace: bool) -> None:
        """Index the same group as the report, in the transaction that writes its payload."""
        session = self.repository.session
        if replace:
            await session.execute(delete(PullParticipant).where(PullParticipant.pull_id == pull.id))
        else:
            await session.flush()  # assign the new pull's id
        played = parses.performances(payload)
        for guid, name in pickup.group(payload).items():
            slug = character_key(name)
            damage, healing, alive_ms = played[guid]
            session.add(
                PullParticipant(
                    pull_id=pull.id,
                    guid=guid,
                    blizzard_id=pickup.player_id(guid),
                    character_slug=slug if name != guid and re.fullmatch(CHARACTER_SLUG_PATTERN, slug) else None,
                    damage=damage,
                    healing=healing,
                    alive_ms=alive_ms,
                )
            )

    def _apply_payload(
        self, pull: PullRow, payload: PullSummary, gz_bytes: bytes, *, death_count: int, sample_count: int
    ) -> None:
        pull.encounter_id = payload.encounter.id
        pull.encounter_name = payload.encounter.name
        pull.zone = _pull_zone(payload.encounter)
        pull.difficulty_id = payload.encounter.difficulty
        pull.group_size = payload.encounter.group_size
        pull.success = payload.encounter.success
        pull.boss_hp_pct_end = payload.boss_hp_pct_end
        pull.fight_ms = payload.encounter.fight_ms
        pull.started_at = payload.started_at
        pull.ended_at = payload.ended_at
        pull.death_count = death_count
        pull.track_sample_count = sample_count
        pull.payload_gz = gz_bytes

    async def _is_pickup(self, payload: PullSummary, zone: str, uploader: Member) -> bool:
        """Whether an upload nobody marked belongs to a pickup run.

        A group that carries on from the uploader's last pull stays on the same list, so moving a night by hand holds
        for the rest of it. Only raids are sorted: a dungeon log never reaches the guild's list.
        """
        players = pickup.group(payload)
        if not players or zone.strip().casefold() not in _raid_zones():
            return False
        session = self.repository.session
        previous = await session.scalar(
            select(PullRow)
            .where(
                PullRow.uploaded_by == uploader.id,
                PullRow.zone == zone,
                PullRow.started_at < payload.started_at,
                PullRow.started_at > payload.started_at - timedelta(seconds=NIGHT_GAP),
            )
            .order_by(PullRow.started_at.desc())
            .limit(1)
        )
        if previous is not None and pickup.same_group(players, pickup.group(self._decode_payload(previous))):
            return previous.pug
        return await pickup.is_pickup(session, players, payload.started_at)

    async def move_night(self, public_id: str, mover: Member, *, pug: bool, officer: bool) -> PullMoved:
        """Put a pull's whole night on the guild's list or on its uploaders' pickup lists.

        Officers can move any of it, everyone else only what they uploaded. 403 when that leaves nothing.
        """
        pull = await self._get_by_public_id(public_id)
        if pull.zone.strip().casefold() not in _raid_zones():
            raise ValidationException(detail="Only raids are listed as guild runs or PUGs")
        segment, _ = await self._night_context(pull)
        allowed = [p for p in segment if p.uploaded_by is not None and (officer or p.uploaded_by == mover.id)]
        if not allowed:
            raise PermissionDeniedException(detail="Only an officer or whoever uploaded these pulls can move them")
        session = self.repository.session
        moved = []
        for row in allowed:
            if row.pug == pug:
                continue
            target = _scope(row.guild_id, row.uploaded_by if pug else None)
            if await self._find_duplicate(target, row.encounter_id, row.started_at) is not None:
                continue  # Someone's copy of this pull is already on that list.
            row.pug = pug
            # The bot posts a pull with its notes, so one that joins the guild's list has them written again.
            if not pug and row.discord_message_id is None and row.started_at > datetime.now(UTC) - COACH_LATE_REVIEW:
                row.review_status = ReviewStatus.PENDING.value
            moved.append(row)
        owners = await session.scalars(select(Member).where(Member.id.in_([row.uploaded_by for row in moved])))
        result = PullMoved(moved=len(moved), owners=sorted(owner.display_name for owner in owners))
        await session.commit()
        return result

    async def _find_duplicate(
        self, scope: ColumnElement[bool], encounter_id: int, started_at: datetime
    ) -> PullRow | None:
        window = timedelta(seconds=DEDUPE_WINDOW_SECONDS)
        stmt = (
            select(PullRow)
            .where(
                scope,
                PullRow.encounter_id == encounter_id,
                PullRow.started_at >= started_at - window,
                PullRow.started_at <= started_at + window,
            )
            .order_by(PullRow.pug)
        )
        return (await self.repository.session.execute(stmt)).scalars().first()

    async def _generate_public_id(self) -> str:
        session = self.repository.session
        for _ in range(_PUBLIC_ID_ATTEMPTS):
            candidate = "".join(secrets.choice(_PUBLIC_ID_ALPHABET) for _ in range(_PUBLIC_ID_LENGTH))
            exists = (
                await session.execute(select(PullRow.id).where(PullRow.public_id == candidate))
            ).scalar_one_or_none()
            if exists is None:
                return candidate
        msg = "Could not generate a unique pull id"
        raise RuntimeError(msg)

    async def _find_softres_sheet(
        self, *, uploader: Member, logger_name: str, zone: str, pull_started_at: datetime
    ) -> UUID | None:
        slug = _raid_zones().get(zone.strip().casefold())
        if slug is None:
            return None
        session = self.repository.session
        window_start = pull_started_at - timedelta(seconds=SOFTRES_LINK_BEFORE)
        window_end = pull_started_at + timedelta(seconds=SOFTRES_LINK_AFTER)
        stmt = select(SoftresSheetRow).where(
            SoftresSheetRow.raid == slug,
            SoftresSheetRow.deleted_at.is_(None),
            SoftresSheetRow.starts_at.is_not(None),
            SoftresSheetRow.starts_at >= window_start,
            SoftresSheetRow.starts_at <= window_end,
        )
        candidates = (await session.execute(stmt)).scalars().all()
        for sheet in candidates:
            if sheet.created_by == uploader.id:
                return sheet.id
        logger_key = softres_character_key(logger_name)
        for sheet in candidates:
            reserved = await session.scalar(
                select(func.count())
                .select_from(SoftresEntryRow)
                .where(SoftresEntryRow.sheet_id == sheet.id, SoftresEntryRow.character_key == logger_key)
            )
            if reserved:
                return sheet.id
        return None

    async def _enforce_rate_limit(self, actor_key: str) -> None:
        session = self.repository.session
        window_start = datetime.now(UTC) - timedelta(hours=1)
        count = await session.scalar(
            select(func.count())
            .select_from(PullUploadAttempt)
            .where(PullUploadAttempt.actor_key == actor_key, PullUploadAttempt.created_at >= window_start)
        )
        if count and count >= UPLOAD_RATE_LIMIT_PER_HOUR:
            msg = f"Rate limit exceeded: {count} uploads from this token in the last hour"
            raise HTTPException(status_code=HTTP_429_TOO_MANY_REQUESTS, detail=msg)
        session.add(PullUploadAttempt(actor_key=actor_key))
        await session.commit()

    # --- Night/attempt math, shared by the public detail/list reads and the bot's pending route ------------------

    async def _night_pulls(self, scope: ColumnElement[bool], zone: str) -> list[PullRow]:
        stmt = (
            select(PullRow)
            .where(scope, PullRow.zone == zone)
            .order_by(PullRow.started_at)
            .options(defer(PullRow.payload_gz), defer(PullRow.review))
        )
        return list((await self.repository.session.execute(stmt)).scalars().all())

    @staticmethod
    def _segment_nights(pulls: Sequence[PullRow]) -> list[list[PullRow]]:
        segments: list[list[PullRow]] = []
        gap = timedelta(seconds=NIGHT_GAP)
        for pull in pulls:
            if segments and (pull.started_at - segments[-1][-1].started_at) < gap:
                segments[-1].append(pull)
            else:
                segments.append([pull])
        return segments

    async def _night_context(self, pull: PullRow) -> tuple[list[PullRow], int]:
        """``(segment, index)``: every pull of the night containing ``pull``, and ``pull``'s position in it."""
        pulls = await self._night_pulls(_pull_scope(pull), pull.zone)
        for segment in self._segment_nights(pulls):
            for index, candidate in enumerate(segment):
                if candidate.id == pull.id:
                    return segment, index
        return [pull], 0

    # --- Reads -------------------------------------------------------------------------------------------------

    async def get_detail(self, public_id: str, *, base_url: str) -> PullDetail:
        """``GET /api/pulls/{id}`` (public). 404 for an unknown ``public_id``."""
        pull = await self._get_by_public_id(public_id)
        segment, index = await self._night_context(pull)
        attempt = sum(1 for p in segment[: index + 1] if p.encounter_id == pull.encounter_id)
        uploaded_by = "Someone"
        if pull.uploaded_by is not None:
            member = await self.repository.session.get(Member, pull.uploaded_by)
            if member is not None:
                uploaded_by = member.display_name
        softres_sheet_code = None
        if pull.softres_sheet_id is not None:
            softres_sheet_code = await self.repository.session.scalar(
                select(SoftresSheetRow.code).where(
                    SoftresSheetRow.id == pull.softres_sheet_id, SoftresSheetRow.deleted_at.is_(None)
                )
            )
        summary = self._decode_payload(pull)
        return PullDetail(
            id=pull.public_id,
            pug=pull.pug,
            url=f"{base_url}/pulls/pull/?id={pull.public_id}",
            zone=pull.zone,
            encounter_name=pull.encounter_name,
            success=pull.success,
            boss_hp_pct_end=pull.boss_hp_pct_end,
            fight_ms=pull.fight_ms,
            started_at=pull.started_at,
            attempt=attempt,
            night_id=segment[0].public_id,
            uploaded_by=uploaded_by,
            prev_id=segment[index - 1].public_id if index > 0 else None,
            next_id=segment[index + 1].public_id if index + 1 < len(segment) else None,
            softres_sheet_id=softres_sheet_code,
            character_slugs=await report.character_slugs(self.repository.session, pickup.group(summary)),
            summary=summary,
            review=Review.model_validate(pull.review) if pull.review else None,
            review_status=ReviewStatus(pull.review_status),
        )

    async def parse_board(
        self, guild_id: int, public_id: str, game_data: AsyncClient | None, *, viewer: Member | None = None
    ) -> parses.ParseBoard:
        """A share URL shows its participants; only the signed-in audience may browse the full board."""
        pull = await self._get_guild_pull(guild_id, public_id)
        if viewer is not None and pull.pug and viewer.id != pull.uploaded_by:
            raise NotFoundException(detail=f"No pull {public_id}")
        return await parses.board(
            self.repository.session,
            pull,
            _pull_scope(pull) & (PullRow.zone == pull.zone),
            game_data,
            leaderboard=viewer is not None,
        )

    async def night_report(self, public_id: str) -> list[report.ReportFight]:
        """Every pull of the night containing ``public_id``. The share link already walks them all, one at a time."""
        segment, _ = await self._night_context(await self._get_by_public_id(public_id))
        return await report.night(self.repository.session, segment)

    async def summary_with_slugs(self, public_id: str) -> tuple[PullSummary, dict[str, str]]:
        """A pull's payload, and its players' character page slugs by GUID."""
        summary = self._decode_payload(await self._get_by_public_id(public_id))
        return summary, await report.character_slugs(self.repository.session, pickup.group(summary))

    async def gear_ids(self, public_id: str) -> set[int]:
        """The items anyone on this pull wore."""
        summary = self._decode_payload(await self._get_by_public_id(public_id))
        return {item for unit in summary.units for _, item, _ in unit.gear or ()}

    async def list_for_guild(
        self,
        guild_id: int,
        *,
        limit: int,
        before: datetime | None,
        base_url: str,
        viewer: Member,
        officer: bool = False,
        pug: bool = False,
    ) -> list[PullListItem]:
        """``GET /api/pulls`` (member session), newest first, capped at ``MAX_PULL_LIST_LIMIT``."""
        limit = min(limit, MAX_PULL_LIST_LIMIT)
        # The live list only displays metadata. Never reload an entire raid night's tracks on every refresh.
        scope = _scope(guild_id, viewer.id if pug else None)
        stmt = select(PullRow).options(defer(PullRow.payload_gz), defer(PullRow.review)).where(scope)
        if not pug:
            stmt = stmt.where(raid_filter())
        if before is not None:
            stmt = stmt.where(PullRow.started_at < before)
        stmt = stmt.order_by(PullRow.started_at.desc()).limit(limit)
        pulls = (await self.repository.session.execute(stmt)).scalars().all()
        night_cache: dict[str, list[list[PullRow]]] = {}
        items = []
        for pull in pulls:
            segments = night_cache.get(pull.zone)
            if segments is None:
                segments = self._segment_nights(await self._night_pulls(scope, pull.zone))
                night_cache[pull.zone] = segments
            segment, index = next(
                ((seg, i) for seg in segments for i, p in enumerate(seg) if p.id == pull.id), ([pull], 0)
            )
            attempt = sum(1 for p in segment[: index + 1] if p.encounter_id == pull.encounter_id)
            items.append(
                PullListItem(
                    id=pull.public_id,
                    pug=pull.pug,
                    url=f"{base_url}/pulls/pull/?id={pull.public_id}",
                    zone=pull.zone,
                    encounter_name=pull.encounter_name,
                    success=pull.success,
                    boss_hp_pct_end=pull.boss_hp_pct_end,
                    fight_ms=pull.fight_ms,
                    started_at=pull.started_at,
                    attempt=attempt,
                    night_id=segment[0].public_id,
                    death_count=pull.death_count,
                    review_status=ReviewStatus(pull.review_status),
                    can_move=pull.uploaded_by is not None
                    and (officer or pull.uploaded_by == viewer.id)
                    and pull.zone.strip().casefold() in _raid_zones(),
                )
            )
        return items

    # --- Bot routes ----------------------------------------------------------------------------------------------

    async def list_pending(
        self, guild_id: int, *, base_url: str, game_data: AsyncClient | None = None
    ) -> list[PullPending]:
        """``GET /api/guilds/{guild_id}/pulls/pending`` (bot), oldest first, max 10.

        A pull is pending while its review is, or while it still has no Discord post, has somewhere to post, and is
        recent enough that a post is still news (a channel set up later never floods it with old pulls). Without
        that, pulls with no channel would sit in the queue forever and crowd out new ones.

        Every pull gets a review. Raids post to Discord, pickup groups the site sorted out included; dungeons and runs
        their logger marked as a PUG in Companion don't. An old pull still waiting for its review is only listed when
        nothing new is, one at a time: each poll sends the whole payload.
        """
        backlog_cutoff = datetime.now(UTC) - COACH_LATE_REVIEW
        is_new = PullRow.created_at >= backlog_cutoff
        post_cutoff = datetime.now(UTC) - timedelta(minutes=DISCORD_POST_WINDOW_MINUTES)
        raid = _raid_zone_filter()
        stmt = (
            select(PullRow, raid)
            .where(
                PullRow.guild_id == guild_id,
                (PullRow.review_status == ReviewStatus.PENDING.value)
                | (raid & PullRow.discord_message_id.is_(None) & (PullRow.created_at >= post_cutoff)),
            )
            .order_by(is_new.desc(), PullRow.started_at)
            .limit(PENDING_SCAN_LIMIT)
        )
        pulls = await self.repository.session.execute(stmt)
        config = await self._get_guild_config(guild_id)
        default_channel_id = config.pull_channel_id if config else None
        results = []
        records_by_night: dict[UUID, dict[UUID, list[PersonalRecord]]] = {}
        previous_entries: dict[UUID, PullNightEntry] = {}
        for pull, is_raid in pulls:
            is_backlog = pull.created_at < backlog_cutoff
            if len(results) >= PENDING_RESULT_LIMIT or (is_backlog and results):
                break
            # Dungeons, runs marked as a PUG and old pulls get a review by link, never a guild announcement.
            announced = is_raid and not is_backlog and await self._may_post(pull)
            channel_id = default_channel_id if announced else None
            if announced and pull.softres_sheet_id is not None:
                sheet_channel = await self.repository.session.scalar(
                    select(SoftresSheetRow.discord_channel_id).where(
                        SoftresSheetRow.id == pull.softres_sheet_id, SoftresSheetRow.deleted_at.is_(None)
                    )
                )
                if sheet_channel is not None:
                    channel_id = sheet_channel
            # A pending announcement belongs to its original channel, even if the guild changes the destination.
            if announced and pull.discord_message_id is not None and pull.discord_channel_id is not None:
                channel_id = pull.discord_channel_id
            if pull.review_status != ReviewStatus.PENDING.value and channel_id is None:
                continue
            segment, index = await self._night_context(pull)
            attempt = sum(1 for p in segment[: index + 1] if p.encounter_id == pull.encounter_id)
            night_id = segment[0].id
            if channel_id is not None and night_id not in records_by_night:
                records_by_night[night_id] = await parses.night_records(
                    self.repository.session, segment, _pull_scope(pull) & (PullRow.zone == pull.zone), game_data
                )
            records = records_by_night.get(night_id, {})
            night = await self._earlier_entries(segment[:index], previous_entries)
            summary = self._decode_payload(pull)
            if not pull.pug:
                # The bot goes by the summary, and this run has been moved to the guild's list since.
                summary = summary.model_copy(update={"pug": False})
            results.append(
                PullPending(
                    id=pull.public_id,
                    url=f"{base_url}/pulls/pull/?id={pull.public_id}",
                    attempt=attempt,
                    channel_id=str(channel_id) if channel_id is not None else None,
                    discord_message_id=str(pull.discord_message_id) if pull.discord_message_id is not None else None,
                    review_status=ReviewStatus(pull.review_status),
                    summary=summary,
                    night=night,
                    records=records.get(pull.id, []),
                    night_records=sum(len(records.get(previous.id, ())) for previous in segment[:index]),
                )
            )
        return results

    async def for_signup(self, pull: PullRow, *, base_url: str) -> PullPending:
        """``pull`` as the bot posts it for a raid signup in another server: its stats, without the guild's records."""
        segment, index = await self._night_context(pull)
        return PullPending(
            id=pull.public_id,
            url=f"{base_url}/pulls/pull/?id={pull.public_id}",
            attempt=sum(1 for p in segment[: index + 1] if p.encounter_id == pull.encounter_id),
            channel_id=None,
            discord_message_id=None,
            review_status=ReviewStatus(pull.review_status),
            summary=self._decode_payload(pull),
            night=[],
        )

    def is_private(self, pull: PullRow) -> bool:
        """Whether its logger turned on PUG mode. See ``_kept_private``."""
        return self._kept_private(pull)

    def _kept_private(self, pull: PullRow) -> bool:
        """Whether its logger turned on PUG mode, which promises to keep the run off Discord."""
        return pull.pug and self._decode_payload(pull).pug

    async def _may_post(self, pull: PullRow) -> bool:
        """Pickup runs are kept once per uploader, so guildies in the same one share the first upload's post."""
        if not pull.pug or pull.discord_message_id is not None:
            return True
        if self._kept_private(pull):
            return False
        window = timedelta(seconds=DEDUPE_WINDOW_SECONDS)
        copies = await self.repository.session.scalars(
            select(PullRow).where(
                PullRow.guild_id == pull.guild_id,
                PullRow.id != pull.id,
                PullRow.encounter_id == pull.encounter_id,
                PullRow.started_at.between(pull.started_at - window, pull.started_at + window),
            )
        )
        return not any(
            copy.discord_message_id is not None
            or ((copy.created_at, copy.id) < (pull.created_at, pull.id) and not self._kept_private(copy))
            for copy in copies
        )

    async def _earlier_entries(
        self, earlier: Sequence[PullRow], entries: dict[UUID, PullNightEntry]
    ) -> list[PullNightEntry]:
        # Only fetch payloads for the actual night, not every historical attempt in the zone.
        missing = {p.id for p in earlier if p.id not in entries and p.death_count}
        deaths = {}
        if missing:
            query = select(PullRow.id, PullRow.payload_gz).where(PullRow.id.in_(missing)).execution_options(yield_per=8)
            async for uid, payload in await self.repository.session.stream(query):
                deaths[uid] = self._night_deaths(payload)
        attempts: dict[int, int] = {}
        for p in earlier:
            attempts[p.encounter_id] = attempts.get(p.encounter_id, 0) + 1
            if p.id not in entries:
                entries[p.id] = PullNightEntry(
                    id=p.public_id,
                    attempt=attempts[p.encounter_id],
                    encounter_name=p.encounter_name,
                    success=p.success,
                    boss_hp_pct_end=p.boss_hp_pct_end,
                    death_count=p.death_count,
                    deaths=deaths.get(p.id, []),
                )
        return [entries[p.id] for p in earlier]

    @staticmethod
    def _night_deaths(payload: bytes) -> list[PullNightDeath]:
        summary = PullSummary.model_validate_json(gzip.decompress(payload))
        units = summary.units
        deaths = []
        for death in summary.deaths:
            name = units[death.unit].name if death.unit < len(units) else "Someone"
            spell = death.killing_blow.spell if death.killing_blow else "something"
            deaths.append(PullNightDeath(name=name, spell=spell))
        return deaths

    @staticmethod
    def _decode_payload(pull: PullRow) -> PullSummary:
        return PullSummary.model_validate(json.loads(gzip.decompress(pull.payload_gz)))

    async def update_review(self, guild_id: int, public_id: str, review: Review) -> None:
        """``PUT /api/guilds/{guild_id}/pulls/{id}/review`` (bot)."""
        pull = await self._get_guild_pull(guild_id, public_id)
        pull.review = review.model_dump(mode="json")
        pull.review_status = review.status
        await self.repository.session.commit()

    async def update_discord(self, guild_id: int, public_id: str, data: PullDiscordUpdate) -> None:
        """``PUT /api/guilds/{guild_id}/pulls/{id}/discord`` (bot)."""
        pull = await self._get_guild_pull(guild_id, public_id)
        if self._kept_private(pull):
            raise NotFoundException(detail=f"No pull {public_id}")
        pull.discord_message_id = int(data.message_id)
        pull.discord_channel_id = int(data.channel_id)
        await self.repository.session.commit()

    async def get_channel(self, guild_id: int) -> PullChannel:
        """``GET /api/guilds/{guild_id}/pulls/channel`` (bot)."""
        config = await self._get_guild_config(guild_id)
        channel_id = config.pull_channel_id if config else None
        return PullChannel(channel_id=str(channel_id) if channel_id is not None else None)

    async def set_channel(self, guild_id: int, channel_id: int | None) -> PullChannel:
        """``PUT /api/guilds/{guild_id}/pulls/channel`` (bot). ``channel_id=None`` clears it."""
        session = self.repository.session
        config = await self._get_guild_config(guild_id)
        if config is None:
            config = GuildConfig(guild_id=guild_id)
            session.add(config)
        config.pull_channel_id = channel_id
        await session.commit()
        return PullChannel(channel_id=str(channel_id) if channel_id is not None else None)

    async def _get_guild_config(self, guild_id: int) -> GuildConfig | None:
        return (
            await self.repository.session.execute(select(GuildConfig).where(GuildConfig.guild_id == guild_id))
        ).scalar_one_or_none()

    async def _get_by_public_id(self, public_id: str) -> PullRow:
        pull = (
            await self.repository.session.execute(select(PullRow).where(PullRow.public_id == public_id))
        ).scalar_one_or_none()
        if pull is None:
            msg = f"No pull {public_id}"
            raise NotFoundException(msg)
        return pull

    async def _get_guild_pull(self, guild_id: int, public_id: str) -> PullRow:
        pull = await self._get_by_public_id(public_id)
        if pull.guild_id != guild_id:
            msg = f"No pull {public_id}"
            raise NotFoundException(msg)
        return pull
