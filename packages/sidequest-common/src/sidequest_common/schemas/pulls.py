"""After-pull review schemas.

The inbound ``PullSummary`` v1 (Companion -> API), the bot's ``Review``, and the HTTP API shapes for uploading,
browsing and reviewing pulls. See ``local://pull-review-contract.md``. All ``t`` fields are integer ms from
``ENCOUNTER_START``; unit references are indexes into ``units``.
"""

from datetime import datetime  # pydantic needs it at runtime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator, model_validator

MAX_GZIP_BYTES = 2 * 1024 * 1024
MAX_DECODED_BYTES = 16 * 1024 * 1024
UPLOAD_RATE_LIMIT_PER_HOUR = 240
DEDUPE_WINDOW_SECONDS = 10
MAX_RECAP_ROWS = 15
MAX_ENEMY_CAST_ROWS = 2000
MAX_PLAYER_CAST_ROWS = 16_384
MAX_UNITS = 500
MAX_BUFFS = 128
MAX_DEATHS = 500
MAX_DAMAGE_TAKEN_ROWS = 5000
MAX_DEBUFF_ROWS = 2000
MAX_INTERRUPT_ROWS = 2000
MAX_DISPEL_ROWS = 2000
MAX_TOTALS_ROWS = 500
MAX_BOSS_HP_ROWS = 50_000
MAX_DAMAGE_HITS = 4096
MAX_DEBUFF_WINDOWS = 4096
MAX_TIMELINE_STEPS = 7200
MAX_NEXT_PULL_ITEMS = 3
MAX_CALLOUTS = 40
MAX_PULL_LIST_LIMIT = 200
DEFAULT_PULL_LIST_LIMIT = 50
NIGHT_GAP = 3 * 60 * 60  # seconds; a gap this long or longer between consecutive pulls starts a new "night"
SOFTRES_LINK_BEFORE = 60 * 60  # seconds; a sheet may start up to 1h before the pull
SOFTRES_LINK_AFTER = 6 * 60 * 60  # seconds; or up to 6h after


class ReviewStatus(StrEnum):
    """``Pull.review_status``: whether the bot has posted an AI review yet."""

    PENDING = "pending"
    DONE = "done"
    FAILED = "failed"
    SKIPPED = "skipped"


# --- PullSummary v1 (Companion -> API) --------------------------------------------------------------------------


class PullLogger(BaseModel):
    """``source.logger``: the Companion's own player.

    Its name (first part of ``Name-Realm``) is used for softres reserve matching at ingest.
    """

    model_config = ConfigDict(extra="forbid")

    guid: str
    name: str = Field(min_length=1, max_length=64)


class PullSource(BaseModel):
    """``source``: where the log came from."""

    model_config = ConfigDict(extra="forbid")

    companion_version: str = Field(max_length=32)
    log_file: str = Field(max_length=260)
    build: str = Field(max_length=32)
    logger: PullLogger


class PullEncounter(BaseModel):
    """``encounter``: the boss, instance and outcome, from ``ENCOUNTER_START``/``ENCOUNTER_END``."""

    model_config = ConfigDict(extra="forbid")

    id: int
    name: str = Field(min_length=1, max_length=120)
    difficulty: int
    group_size: int = Field(ge=1, le=100)
    instance_id: int
    zone: str = Field(min_length=1, max_length=120)
    success: bool
    fight_ms: int = Field(ge=0)


_GameId = Annotated[int, Field(strict=True, gt=0, le=2**31 - 1)]
_Amount = Annotated[int, Field(ge=0)]
_OptionalId = Annotated[int, Field(strict=True, ge=0, le=2**31 - 1)]
# COMBATANT_INFO triples: node, entry, rank; inventory slot, equipped item, permanent enchant.
_Talent = tuple[_GameId, _OptionalId, Annotated[int, Field(strict=True, ge=1, le=5)]]
_Equipped = tuple[Annotated[int, Field(strict=True, ge=1, le=19)], _GameId, _OptionalId]


class PullUnit(BaseModel):
    """One entry in ``units``: a player, a player's pet, the boss, or another hostile NPC."""

    model_config = ConfigDict(extra="forbid")

    guid: str
    name: str = Field(min_length=1, max_length=64)
    surname: str | None = Field(
        default=None, min_length=1, max_length=64, description="Players only, from Companion 0.17.1."
    )
    kind: Literal["player", "pet", "boss", "npc"]
    spec_id: int | None = None
    ilvl: float | None = None
    max_hp: int | None = Field(default=None, ge=0)
    owner: int | None = None
    npc_id: int | None = None
    talents: list[_Talent] | None = Field(default=None, max_length=64)
    gear: list[_Equipped] | None = Field(default=None, max_length=19)
    buffs: list[_GameId] | None = Field(
        default=None,
        max_length=MAX_BUFFS,
        description="Players only, from Companion 0.18: spell ids of the buffs up as the fight started.",
    )

    @property
    def full_name(self) -> str:
        """``Name-Surname``, or just the name when the log's Companion didn't send the surname."""
        return f"{self.name}-{self.surname}" if self.surname else self.name

    @model_validator(mode="after")
    def _check_snapshot(self) -> PullUnit:
        if self.gear is not None or self.talents is not None or self.buffs is not None:
            if self.kind != "player":
                msg = "Only players can have logged gear, talents or buffs"
                raise ValueError(msg)
            for rows in (self.gear, self.talents):
                if rows and len({row[0] for row in rows}) != len(rows):
                    msg = "Duplicate inventory slot or talent node"
                    raise ValueError(msg)
        return self


class PullTracks(BaseModel):
    """``tracks``: per-unit position/HP samples, keyed by the unit's index into ``units`` (as a string key).

    Each row is ``[t, posX, posY, hp_pct]`` or, from Companion 0.10.1, ``[t, posX, posY, hp_pct, uiMapID]`` (the
    combat log's map/floor id for that sample). Both lengths are accepted so an older Companion upload still
    validates.
    """

    model_config = ConfigDict(extra="forbid")

    step_ms: int = Field(ge=1)
    units: dict[str, list[list[float]]] = Field(default_factory=dict)

    @field_validator("units")
    @classmethod
    def _validate_row_lengths(cls, value: dict[str, list[list[float]]]) -> dict[str, list[list[float]]]:
        for rows in value.values():
            for row in rows:
                if len(row) not in (4, 5):
                    msg = f"track row must have 4 or 5 values (got {len(row)})"
                    raise ValueError(msg)
        return value

    @property
    def sample_count(self) -> int:
        """Total track rows across every tracked unit; used to compare upload richness."""
        return sum(len(samples) for samples in self.units.values())


class PullKillingBlow(BaseModel):
    """``deaths[].killing_blow``: the fatal hit."""

    model_config = ConfigDict(extra="forbid")

    source: int
    spell_id: int
    spell: str = Field(max_length=100)
    amount: int = Field(ge=0)
    overkill: int = Field(ge=0)


class PullRecapRow(BaseModel):
    """One row of ``deaths[].recap``: damage or a heal in the last 10s before death."""

    model_config = ConfigDict(extra="forbid")

    t: int
    kind: Literal["damage", "heal"]
    source: int
    spell_id: int
    spell: str = Field(max_length=100)
    amount: int
    hp_pct: float


class PullDeath(BaseModel):
    """One entry in ``deaths``: who died, where, to what, and the run-up to it."""

    model_config = ConfigDict(extra="forbid")

    unit: int
    t: int = Field(ge=0)
    x: float
    y: float
    killing_blow: PullKillingBlow | None = None
    recap: list[PullRecapRow] = Field(default_factory=list, max_length=MAX_RECAP_ROWS)


class PullDamageTaken(BaseModel):
    """One entry in ``damage_taken``: one spell's damage to one group member from non-group sources."""

    model_config = ConfigDict(extra="forbid")

    unit: int
    spell_id: int
    spell: str = Field(max_length=100)
    source_npc_id: int | None = None
    hits: int = Field(ge=0)
    amount: int = Field(ge=0)


class PullDebuff(BaseModel):
    """One entry in ``debuffs``: a hostile-applied debuff's uptime on a group member."""

    model_config = ConfigDict(extra="forbid")

    unit: int
    spell_id: int
    spell: str = Field(max_length=100)
    count: int = Field(ge=0)
    uptime_ms: int = Field(ge=0)


class PullPlayerCast(BaseModel):
    """A player's successful cast, not a cast start, periodic tick or pet attack."""

    model_config = ConfigDict(extra="forbid")

    t: int = Field(ge=0)
    unit: int = Field(ge=0)
    spell_id: _GameId
    spell: str = Field(min_length=1, max_length=100)


class PullEnemyCast(BaseModel):
    """One entry in ``enemy_casts``: a boss/NPC spell cast start or success."""

    model_config = ConfigDict(extra="forbid")

    t: int = Field(ge=0)
    source: int
    event: Literal["start", "success"]
    spell_id: int
    spell: str = Field(max_length=100)
    target: int | None = None


class PullInterrupt(BaseModel):
    """One entry in ``interrupts``."""

    model_config = ConfigDict(extra="forbid")

    t: int = Field(ge=0)
    source: int
    target: int
    spell_id: int
    spell: str = Field(max_length=100)
    extra_spell_id: int
    extra_spell: str = Field(max_length=100)


class PullDispel(BaseModel):
    """One entry in ``dispels``."""

    model_config = ConfigDict(extra="forbid")

    t: int = Field(ge=0)
    source: int
    target: int
    spell_id: int
    spell: str = Field(max_length=100)
    extra_spell_id: int
    extra_spell: str = Field(max_length=100)


class PullMitigation(BaseModel):
    """Combat-log damage suffixes on landed hits, not a threat or armor estimate."""

    model_config = ConfigDict(extra="forbid")

    blocked: int = Field(ge=0)
    resisted: int = Field(ge=0)
    absorbed: int = Field(ge=0)
    melee_hits: int = Field(ge=0)


class PullUnitTotals(BaseModel):
    """One entry in ``totals``: one unit's damage/healing tallies for the pull."""

    model_config = ConfigDict(extra="forbid")

    unit: int
    damage_done: int = Field(ge=0)
    healing_done: int = Field(ge=0)
    overhealing: int = Field(ge=0)
    damage_taken: int = Field(ge=0)
    mitigation: PullMitigation | None = None


class PullDamageHit(BaseModel):
    """One entry in ``damage_hits.hits``: one individual positive incoming hit on a player.

    Kept so the pull review page can show per-hit drill-down for survivors, not just aggregates. ``source`` is
    ``null`` when the hit's source unit couldn't be identified.
    """

    model_config = ConfigDict(extra="forbid")

    t: int = Field(ge=0)
    unit: int = Field(ge=0)
    source: int | None = Field(default=None, ge=0)
    spell_id: int
    spell: str = Field(max_length=100)
    amount: int = Field(gt=0)


class PullDebuffWindow(BaseModel):
    """One entry in ``debuff_windows``: one timed application of a hostile debuff on a unit, in application order.

    Unlike ``debuffs`` (aggregated count/uptime per spell/unit), this is the individual interval the debuff was
    actually active, used by the pull review replay to draw real timed windows instead of inferring them from
    totals. ``end`` is ``null`` when the debuff was still active at the end of Companion's recording window.
    """

    model_config = ConfigDict(extra="forbid")

    unit: int = Field(ge=0)
    spell_id: int
    spell: str = Field(max_length=100)
    t: int = Field(ge=0)
    end: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _validate_end(self) -> PullDebuffWindow:
        if self.end is not None and self.end < self.t:
            msg = f"debuff window end ({self.end}) must be >= t ({self.t})"
            raise ValueError(msg)
        return self


class PullDamageHits(BaseModel):
    """``damage_hits``: individual incoming player hits, absent/``null`` on uploads from before this feature.

    ``total`` counts every positive incoming player hit recorded before Companion's own truncation; ``hits``
    retains up to ``MAX_DAMAGE_HITS`` of the hardest such hits, in chronological order. Never changes any other
    aggregate (``damage_taken``, ``totals``) already derived from the full hit stream.
    """

    model_config = ConfigDict(extra="forbid")

    total: int = Field(ge=0)
    hits: list[PullDamageHit] = Field(default_factory=list, max_length=MAX_DAMAGE_HITS)

    @model_validator(mode="after")
    def _validate_total(self) -> PullDamageHits:
        if self.total < len(self.hits):
            msg = f"damage_hits.total ({self.total}) must be >= the number of hits recorded ({len(self.hits)})"
            raise ValueError(msg)
        return self


class PullTimeline(BaseModel):
    """``timeline``: what the whole group did in each step of the fight, from the start; absent on older uploads.

    ``damage_done`` leaves out hits on the group itself, and ``damage_taken`` counts only those from outside it.
    """

    model_config = ConfigDict(extra="forbid")

    step_ms: int = Field(ge=500, le=10_000)
    damage_done: list[_Amount] = Field(max_length=MAX_TIMELINE_STEPS)
    healing_done: list[_Amount] = Field(max_length=MAX_TIMELINE_STEPS)
    damage_taken: list[_Amount] = Field(max_length=MAX_TIMELINE_STEPS)

    @model_validator(mode="after")
    def _check_lengths(self) -> PullTimeline:
        if not len(self.damage_done) == len(self.healing_done) == len(self.damage_taken):
            msg = "timeline series must have the same length"
            raise ValueError(msg)
        return self


class PullSummary(BaseModel):
    """``PullSummary`` v1, Companion -> API (``POST /api/pulls``) and API -> page (nested in ``PullDetail``)."""

    model_config = ConfigDict(extra="forbid")

    v: Literal[1]
    pug: bool = Field(default=False, strict=True)
    source: PullSource
    encounter: PullEncounter
    started_at: datetime
    ended_at: datetime
    boss_hp_pct_end: float | None = Field(default=None, ge=0, le=100)
    units: list[PullUnit] = Field(default_factory=list, max_length=MAX_UNITS)
    tracks: PullTracks
    deaths: list[PullDeath] = Field(default_factory=list, max_length=MAX_DEATHS)
    damage_taken: list[PullDamageTaken] = Field(default_factory=list, max_length=MAX_DAMAGE_TAKEN_ROWS)
    debuffs: list[PullDebuff] = Field(default_factory=list, max_length=MAX_DEBUFF_ROWS)
    enemy_casts: list[PullEnemyCast] = Field(default_factory=list, max_length=MAX_ENEMY_CAST_ROWS)
    player_casts: list[PullPlayerCast] | None = Field(default=None, max_length=MAX_PLAYER_CAST_ROWS)
    player_casts_truncated: bool = False
    interrupts: list[PullInterrupt] = Field(default_factory=list, max_length=MAX_INTERRUPT_ROWS)
    dispels: list[PullDispel] = Field(default_factory=list, max_length=MAX_DISPEL_ROWS)
    totals: list[PullUnitTotals] = Field(default_factory=list, max_length=MAX_TOTALS_ROWS)
    boss_hp: list[list[float]] = Field(default_factory=list, max_length=MAX_BOSS_HP_ROWS)
    events_parsed: int = Field(default=0, ge=0)
    damage_hits: PullDamageHits | None = None
    debuff_windows: list[PullDebuffWindow] | None = Field(default=None, max_length=MAX_DEBUFF_WINDOWS)
    timeline: PullTimeline | None = None

    @field_validator("player_casts")
    @classmethod
    def _check_player_casts(
        cls, casts: list[PullPlayerCast] | None, info: ValidationInfo
    ) -> list[PullPlayerCast] | None:
        units: list[PullUnit] = info.data.get("units", [])
        previous = 0
        for cast in casts or ():
            if cast.unit >= len(units) or units[cast.unit].kind != "player":
                msg = "player_casts must refer to a player in units"
                raise ValueError(msg)
            if cast.t < previous:
                msg = "player_casts must be in chronological order"
                raise ValueError(msg)
            previous = cast.t
        return casts

    @field_validator("damage_hits")
    @classmethod
    def _validate_damage_hits_indices(cls, value: PullDamageHits | None, info: ValidationInfo) -> PullDamageHits | None:
        if value is None:
            return value
        units: list[PullUnit] = info.data.get("units", [])
        n_units = len(units)
        for hit in value.hits:
            if hit.unit >= n_units:
                msg = f"damage_hits hit unit index {hit.unit} is out of range (units has {n_units} entries)"
                raise ValueError(msg)
            if hit.source is not None and hit.source >= n_units:
                msg = f"damage_hits hit source index {hit.source} is out of range (units has {n_units} entries)"
                raise ValueError(msg)
        return value

    @field_validator("debuff_windows")
    @classmethod
    def _validate_debuff_windows_indices(
        cls, value: list[PullDebuffWindow] | None, info: ValidationInfo
    ) -> list[PullDebuffWindow] | None:
        if value is None:
            return value
        units: list[PullUnit] = info.data.get("units", [])
        n_units = len(units)
        for window in value:
            if window.unit >= n_units:
                msg = f"debuff_windows unit index {window.unit} is out of range (units has {n_units} entries)"
                raise ValueError(msg)
        return value


# --- Review (bot -> API -> page) ----------------------------------------------------------------------------


class ReviewNotes(BaseModel):
    """``Review.notes``: per-role coaching notes."""

    model_config = ConfigDict(extra="forbid")

    raid: list[str] = Field(default_factory=list)
    tank: list[str] = Field(default_factory=list)
    healer: list[str] = Field(default_factory=list)
    dps: list[str] = Field(default_factory=list)


class ReviewPlayerNote(BaseModel):
    """``Review.players[]``: one player's own coaching note."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=64)
    note: str = Field(min_length=1, max_length=1000)


class TierValues(BaseModel):
    """One number per kill-time tier (seconds, raid DPS, or a player's DPS/HPS need)."""

    model_config = ConfigDict(extra="forbid")

    reasonable: int = Field(ge=0)
    stretch: int = Field(ge=0)
    optimal: int = Field(ge=0)


class KillTargets(BaseModel):
    """``PullAnalysis.targets``: how fast the boss should die, from the raid guide or estimated from its health."""

    model_config = ConfigDict(extra="forbid")

    source: Literal["guide", "derived"]
    seconds: TierValues
    raid_dps: TierValues


class PlayerThroughput(BaseModel):
    """``PullAnalysis.players[]``: one player's output against the kill-time tiers (tanks have no verdict)."""

    model_config = ConfigDict(extra="forbid")

    unit: int
    name: str = Field(min_length=1, max_length=64)
    role: Literal["tank", "healer", "dps"]
    active_s: float = Field(ge=0)
    dps: int = Field(ge=0)
    hps: int = Field(ge=0)
    need: TierValues | None = None
    verdict: Literal["optimal", "stretch", "reasonable", "short"] | None = None


class Callout(BaseModel):
    """``PullAnalysis.callouts[]``: one plain-English line about one player, ready to post in raid chat."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["avoidable", "death", "low_dps", "low_hps"]
    unit: int
    name: str = Field(min_length=1, max_length=64)
    text: str = Field(min_length=1, max_length=200)


class PullAnalysis(BaseModel):
    """``Review.analysis``: the bot's deterministic numbers for a pull (roles, throughput checks, callouts)."""

    model_config = ConfigDict(extra="forbid")

    boss_max_hp: int | None = Field(default=None, ge=0)
    targets: KillTargets | None = None
    tanks: list[int] = Field(default_factory=list)
    healers: list[int] = Field(default_factory=list)
    dps: list[int] = Field(default_factory=list)
    players: list[PlayerThroughput] = Field(default_factory=list)
    callouts: list[Callout] = Field(default_factory=list, max_length=MAX_CALLOUTS)


class Review(BaseModel):
    """Body for ``PUT /api/guilds/{guild_id}/pulls/{id}/review`` (bot), and ``GET /api/pulls/{id}``'s ``review``.

    ``status`` is ``"done"``/``"failed"``/``"skipped"`` (never ``"pending"``: that's the absence of a review).
    """

    model_config = ConfigDict(extra="forbid")

    status: Literal["done", "failed", "skipped"]
    headline: str | None = Field(default=None, max_length=300)
    notes: ReviewNotes | None = None
    players: list[ReviewPlayerNote] = Field(default_factory=list)
    next_pull: list[str] = Field(default_factory=list, max_length=MAX_NEXT_PULL_ITEMS)
    model: str | None = Field(default=None, max_length=100)
    analysis: PullAnalysis | None = None


# --- HTTP API --------------------------------------------------------------------------------------------------


class PullUploadResult(BaseModel):
    """Response for ``POST /api/pulls``: 201 for a new pull, 200 for a deduped one."""

    id: str = Field(description="The pull's public, url-safe id.")
    url: str
    duplicate: bool


class PullDetail(BaseModel):
    """Response for ``GET /api/pulls/{id}`` (public, unguessable id)."""

    id: str
    url: str
    zone: str
    encounter_name: str
    success: bool
    boss_hp_pct_end: float | None
    fight_ms: int
    started_at: datetime
    attempt: int = Field(description="1-based count of pulls of the same encounter in the same night, up to this one.")
    night_id: str = Field(description="The first pull's id in this night (a group of pulls <3h apart).")
    uploaded_by: str = Field(description="The uploader's display name.")
    prev_id: str | None = Field(default=None, description="The previous pull in the night, any encounter.")
    next_id: str | None = Field(default=None, description="The next pull in the night, any encounter.")
    softres_sheet_id: str | None = Field(default=None, description="The linked soft-reserves sheet's code, if any.")
    pug: bool = False
    character_slugs: dict[str, str] = Field(default_factory=dict, description="Character page slugs by player GUID.")
    summary: PullSummary
    review: Review | None
    review_status: ReviewStatus


class PullListItem(BaseModel):
    """One row of ``GET /api/pulls`` (member session, guild-scoped, newest first)."""

    id: str
    url: str
    zone: str
    encounter_name: str
    success: bool
    boss_hp_pct_end: float | None
    fight_ms: int
    started_at: datetime
    attempt: int
    night_id: str
    death_count: int
    review_status: ReviewStatus
    pug: bool = False
    can_move: bool = Field(default=False, description="Whether you can move this pull between guild raids and PUGs.")


class PullMove(BaseModel):
    """Body for ``PUT /api/pulls/{id}/run``: which list the pull's whole night belongs on."""

    model_config = ConfigDict(extra="forbid")

    pug: bool


class PullMoved(BaseModel):
    """What ``PUT /api/pulls/{id}/run`` did."""

    moved: int
    owners: list[str] = Field(description="Whose PUG list the pulls are on now, or were on before.")


class PullNightDeath(BaseModel):
    """One death in ``PullPending.night[].deaths``: just enough for the bot's stats embed."""

    name: str
    spell: str


class PullNightEntry(BaseModel):
    """One earlier pull of the same night, in ``PullPending.night``."""

    id: str
    attempt: int
    encounter_name: str
    success: bool
    boss_hp_pct_end: float | None
    death_count: int
    deaths: list[PullNightDeath]


class PersonalRecord(BaseModel):
    """An improvement over an earlier kill, not a character's first recorded result."""

    name: str
    metric: Literal["DPS", "HPS"]
    value: float
    previous_best: float


class PullPending(BaseModel):
    """One row of ``GET /api/guilds/{guild_id}/pulls/pending`` (bot, oldest first, max 10)."""

    id: str
    url: str
    attempt: int
    channel_id: str | None
    discord_message_id: str | None
    review_status: ReviewStatus
    summary: PullSummary
    night: list[PullNightEntry]
    records: list[PersonalRecord] = Field(default_factory=list)
    night_records: int = 0


class PullDiscordUpdate(BaseModel):
    """Body for ``PUT /api/guilds/{guild_id}/pulls/{id}/discord`` (bot): the bot's posted stats embed."""

    model_config = ConfigDict(extra="forbid")

    message_id: str
    channel_id: str


class PullChannel(BaseModel):
    """Response for ``GET /api/guilds/{guild_id}/pulls/channel`` (bot)."""

    channel_id: str | None


class PullChannelUpdate(BaseModel):
    """Body for ``PUT /api/guilds/{guild_id}/pulls/channel`` (bot). ``null`` clears it."""

    model_config = ConfigDict(extra="forbid")

    channel_id: str | None = None
