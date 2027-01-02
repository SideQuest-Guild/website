"""Soft reserves (SR) schemas: raid/loot catalogs, sheets, entries, identity, change log and the addon export.

See ``local://softres-contract.md`` for the full HTTP contract and the addon's ``SQS1:`` payload shape.
"""

from datetime import datetime  # pydantic needs it at runtime
from typing import Annotated, Literal
from uuid import UUID  # pydantic needs it at runtime

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from sidequest_common.schemas.events import WowClass

SOFTRES_RAID_SLUGS = ("barrow-deeps", "hyjal-summit", "onyxias-lair")
MIN_RESERVES_PER_PLAYER = 1
MAX_RESERVES_PER_PLAYER = 4
DEFAULT_RESERVES_PER_PLAYER = 2
MAX_SOFTRES_ENTRIES = 100
MAX_EXTRA_ITEMS = 40
SOFTRES_ENTRY_NOTE_MAX_LENGTH = 140
SOFTRES_SHEET_NOTE_MAX_LENGTH = 500
SOFTRES_SHEET_TITLE_MAX_LENGTH = 100
SOFTRES_CHARACTER_MAX_LENGTH = 24

SOFTRES_LIMITS_CAP_MIN = 1
SOFTRES_LIMITS_CAP_MAX = 40
SOFTRES_LIMITS_COPIES_MIN = 1
SOFTRES_LIMITS_COPIES_MAX = 12
SOFTRES_LIMITS_SHORT_TEXT_MAX_LENGTH = 40
"""Max length of a limits `why` line or an item's `note`."""
MAX_SOFTRES_LIMIT_ITEMS = 200
MAX_SOFTRES_BONUS_RESERVES = 60
SOFTRES_BONUS_MAX_N = 8
SOFTRES_BONUS_PLAYER_MAX = 12
"""A player's bonus reserves, added up by player/class/role, never push their total above this many."""
SOFTRES_BONUS_ROLES = ("tank", "healer", "dps")
_FORBIDDEN_SHORT_TEXT_CHARS = frozenset("|()")
_LAST_CONTROL_CHAR_CODE = 0x20


def _clean_short_text(value: str, *, label: str) -> str:
    """Trims ``value`` for a limits `why`/`note` line; rejects control characters and ``| ( )``."""
    cleaned = " ".join(value.split())
    if len(cleaned) > SOFTRES_LIMITS_SHORT_TEXT_MAX_LENGTH:
        msg = f"{label} must be at most {SOFTRES_LIMITS_SHORT_TEXT_MAX_LENGTH} characters"
        raise ValueError(msg)
    if any(ch in _FORBIDDEN_SHORT_TEXT_CHARS or ord(ch) < _LAST_CONTROL_CHAR_CODE for ch in value):
        msg = f"{label} can't use |, (, ), or control characters"
        raise ValueError(msg)
    return cleaned


QUALITY_LABELS: dict[int, str] = {2: "UNCOMMON", 3: "RARE", 4: "EPIC", 5: "LEGENDARY"}
"""OneForAll's quality ints, mapped to the site's upper-case quality constant strings (``qualityClass()``)."""

SOFTRES_ADDON_PREFIX = "SQS1:"
SOFTRES_ADDON_RETURN_PREFIX = "SQR1:"

MAX_ADDON_ITEMS_PER_ENTRY = 12
"""Loose upper bound on one addon-return entry's `items`; the sheet's `reserves_per_player`/`allow_double` are
the real limit, enforced at apply time."""
MAX_ADDON_HARD_RESERVES = 200
MAX_ADDON_BOSS_NAMES = 60
MAX_ADDON_LOOT = 200
MAX_ADDON_PAYLOAD_CHARS = 400_000
"""Bounds the raw ``SQR1:`` string before it's even base64-decoded."""
MAX_ADDON_PAYLOAD_BYTES = 300_000
"""Bounds the decoded JSON bytes, defense in depth under `MAX_ADDON_PAYLOAD_CHARS`."""

SOFTRES_DELETED_RETENTION_DAYS = 30
"""How long a deleted sheet can be restored before it is erased."""
SOFTRES_DISCORD_STALE_MINUTES = 10
"""A `discord_status == "requested"` older than this reads as `failed` with ``SOFTRES_DISCORD_TIMEOUT_MESSAGE``."""

SOFTRES_DISCORD_TIMEOUT_MESSAGE = "The Discord bot didn't answer; try again."


class SoftresItem(BaseModel):
    """One item in a raid's loot table, or in a sheet's resolved ``extra_items``/addon export item list."""

    id: int
    name: str
    slot: str
    quality: str = Field(description="Upper-case quality constant, e.g. `EPIC`.")
    boss: str | None = Field(description="The boss it drops from; `null` for a leader-added item, `Trash` for trash.")
    icon: str | None = Field(default=None, description="Wowhead icon name; `null` for a leader-added item.")
    added: datetime | None = Field(
        default=None, description="When it joined the raid's loot table; `null` if it was always there."
    )


class SoftresBoss(BaseModel):
    """One raid boss and its loot table, in kill order. The last pseudo-boss `Trash` holds Barrow Deeps' trash loot."""

    name: str
    loot: list[SoftresItem]


class SoftresRaid(BaseModel):
    """One of the three Forever raids soft reserves covers, with its full loot table from the OneForAll catalog."""

    slug: str
    name: str
    size: int
    bosses: list[SoftresBoss]
    source: str = Field(description="Attribution line for the loot data (OneForAll version, license, its sources).")


class SoftresSpec(BaseModel):
    """A spec to pick suggestions for."""

    key: str
    label: str


class SoftresSuggestedItem(BaseModel):
    """One drop worth reserving. Points are in the spec's main stat, so they don't compare across specs."""

    id: int
    score: float = Field(description="Points over the best rare anyone can wear in that slot.")
    gain: float | None = Field(description="Points over the worn piece it replaces; `null` with nothing to compare.")
    replaces: str | None = Field(description="The worn piece `gain` is measured against.")
    becomes: str | None = Field(description="The set piece a tier token turns into for this class and spec.")


class SoftresSuggestions(BaseModel):
    """A raid's drops for one class and spec. Trinket procs, on-use effects and set bonuses aren't scored."""

    specs: list[SoftresSpec]
    spec: str
    character: str | None = Field(description="Whose worn gear was compared; `null` without any.")
    items: list[SoftresSuggestedItem] = Field(description="Best first.")
    usable: list[int] = Field(description="Every drop this class can equip or turn in, for any spec.")


class SoftresNameMatch(BaseModel):
    """A published Battle.net character with a name close to the one typed."""

    model_config = ConfigDict(from_attributes=True, populate_by_name=True, serialize_by_alias=True)

    name: str
    surname: str
    wow_class: WowClass | None = Field(alias="class")
    level: int


class SoftresEntry(BaseModel):
    """One character's soft reserve on a sheet, as returned to a viewer who may see it."""

    model_config = ConfigDict(from_attributes=True, populate_by_name=True, serialize_by_alias=True)

    id: UUID
    character: str
    wow_class: WowClass | None = Field(alias="class", default=None)
    items: list[int] = Field(description="1 to `reserves_per_player` item ids, order kept.")
    note: str
    discord: bool = Field(description="Whether the entry was made while signed in with Discord.")
    battlenet: bool = Field(description="Whether the character was picked from a verified Battle.net account.")
    discord_name: str | None = Field(
        default=None, description="The Discord member's display name; filled in only for a viewer who may manage."
    )
    created_at: datetime
    updated_at: datetime


class SoftresCharacter(BaseModel):
    """One character a viewer may reserve as: from their softres Battle.net session, or a guild roster link."""

    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)

    name: str
    surname: str
    wow_class: WowClass | None = Field(alias="class", default=None)
    level: int | None
    source: Literal["battlenet", "guild"]


class SoftresDiscordIdentity(BaseModel):
    """The viewer's signed-in Discord identity, for ``SoftresIdentity``."""

    name: str
    is_guild_member: bool


class SoftresBattlenetIdentity(BaseModel):
    """A guild link or a separate, forgettable Battle.net session."""

    battletag: str
    guild_linked: bool


class SoftresIdentity(BaseModel):
    """``GET /api/softres/me``: how the viewer may identify a soft reserve, and which characters they can pick."""

    discord: SoftresDiscordIdentity | None
    battlenet: SoftresBattlenetIdentity | None
    characters: list[SoftresCharacter] = Field(
        description="Pickable characters: the Battle.net session's, plus the viewer's linked guild characters."
    )


class SoftresSheetDiscord(BaseModel):
    """A sheet's one-click PUG Discord group, for `SoftresSheet.discord`. `null` until a manager requests one."""

    status: Literal["requested", "ready", "failed", "ended"]
    invite_url: str | None = Field(default=None, description="The group's 24h invite link; only set when ready.")
    channel_url: str | None = Field(
        default=None, description="The group's text channel URL (`discord.com/channels/...`); only set when ready."
    )
    requested_at: datetime
    error: str | None = Field(default=None, description="Shown to the leader verbatim; only set when failed.")


SoftresLateRule = Literal["full", "half", "one", "none"]
"""How many soft reserves someone gets who joins after the first kill: all, half (rounded up), one or none."""
SoftresHardKind = Literal["patterns", "crystals", "mounts", "boe"]
"""Loot a leader hard-reserves by type. The raid tables don't list these drops, so the addon matches them in game."""


class SoftresBossPlan(BaseModel):
    """A leader's reorder/skip plan for a raid's encounters (`SoftresSheet.boss_plan`, `PATCH` body).

    `order` is every real encounter (excluding `Trash`, `Unassigned` and leader-added items), in run order;
    `skipped` is the subset not run this time. Only changes route and visibility, never picks or kills.
    """

    order: list[str]
    skipped: list[str]
    extra_rule: Literal["ms_os", "one_sr"] = Field(
        default="ms_os", description="Loot policy announced for extra bosses, separate from this sheet's picks."
    )
    late_rule: SoftresLateRule = Field(default="full", description="Soft reserves for players who join mid-raid.")
    hr_kinds: list[SoftresHardKind] = Field(default_factory=list, max_length=4, description="Hard-reserved loot types.")


def _upper_class(name: str) -> str:
    upper = name.strip().upper()
    if upper not in WowClass.__members__:
        msg = "Choose a class."
        raise ValueError(msg)
    return upper


class SoftresLimitItem(BaseModel):
    """One item's own rules within ``SoftresLimits.items``.

    It replaces the sheet's own cap, and may restrict who may reserve it, say why it's hard-reserved/for
    disenchant, or note who it's for.
    """

    id: int = Field(ge=1, le=2_147_483_647)
    cap: int | None = Field(default=None, ge=SOFTRES_LIMITS_CAP_MIN, le=SOFTRES_LIMITS_CAP_MAX)
    classes: list[str] | None = Field(default=None, description="Upper-case class names; only these may reserve it.")
    note: str | None = Field(default=None, max_length=SOFTRES_LIMITS_SHORT_TEXT_MAX_LENGTH)
    de: bool | None = Field(default=None, description="Whether a hard-reserved item is for disenchant.")
    open: bool | None = Field(default=None, description="Nobody can reserve it; everyone rolls when it drops.")

    @model_validator(mode="after")
    def _normalize(self) -> SoftresLimitItem:
        if self.classes is not None:
            classes = sorted({_upper_class(name) for name in self.classes}) or None
            self.classes = classes
        if self.note is not None:
            self.note = _clean_short_text(self.note, label="Note") or None
        if self.de is False:
            self.de = None
        if self.open is False:
            self.open = None
        return self


class SoftresLimitsWhy(BaseModel):
    """Why a sheet's hard reserves or disenchants are held (``SoftresLimits.why``), shown to players."""

    hr: str | None = Field(default=None, max_length=SOFTRES_LIMITS_SHORT_TEXT_MAX_LENGTH)
    de: str | None = Field(default=None, max_length=SOFTRES_LIMITS_SHORT_TEXT_MAX_LENGTH)
    kinds: (
        dict[
            SoftresHardKind | Literal["cheap"],
            Annotated[str, Field(max_length=SOFTRES_LIMITS_SHORT_TEXT_MAX_LENGTH)],
        ]
        | None
    ) = Field(
        default=None,
        description="A whole type's own reason, in place of `hr`/`de`. `cheap` is every green and blue.",
    )

    @model_validator(mode="after")
    def _normalize(self) -> SoftresLimitsWhy:
        if self.hr is not None:
            self.hr = _clean_short_text(self.hr, label="Why hard reserved") or None
        if self.de is not None:
            self.de = _clean_short_text(self.de, label="Why disenchant") or None
        if self.kinds is not None:
            cleaned = {kind: _clean_short_text(text, label="Reason") for kind, text in sorted(self.kinds.items())}
            self.kinds = {kind: text for kind, text in cleaned.items() if text} or None
        return self


class SoftresBonusReserve(BaseModel):
    """Extra soft reserves for a player, class or role (``SoftresLimits.bonus``), added on top of their own limit."""

    who: Literal["player", "class", "role"]
    name: str = Field(min_length=1, max_length=SOFTRES_CHARACTER_MAX_LENGTH)
    n: int = Field(ge=1, le=SOFTRES_BONUS_MAX_N)

    @model_validator(mode="after")
    def _normalize(self) -> SoftresBonusReserve:
        name = " ".join(self.name.split())
        if self.who == "player":
            name = name.replace("-", " ", 1)  # the addon writes "First-Surname"
        elif self.who == "class":
            name = _upper_class(name)
        elif self.who == "role":
            lower = name.lower()
            if lower not in SOFTRES_BONUS_ROLES:
                msg = "Choose tank, healer or dps."
                raise ValueError(msg)
            name = lower
        self.name = name
        return self


_LIMITS_OPTIONAL_FIELDS = ("cap", "copies", "usable", "cheap", "de_kinds", "why", "items", "bonus")


class SoftresLimits(BaseModel):
    """A sheet's reserve limits (the `limits` contract), shared verbatim with the addon's `SQS1:`/`SQR1:` payloads.

    Keys are omitted when unset; `v` is always 1. Normalises on validation: empty/unset keys and empty item rows
    are dropped, `items`/`bonus` are sorted, and classes are upper-cased.
    """

    v: Literal[1] = 1
    cap: int | None = Field(
        default=None,
        ge=SOFTRES_LIMITS_CAP_MIN,
        le=SOFTRES_LIMITS_CAP_MAX,
        description="How many players may reserve one item.",
    )
    copies: int | None = Field(
        default=None,
        ge=SOFTRES_LIMITS_COPIES_MIN,
        le=SOFTRES_LIMITS_COPIES_MAX,
        description="How often one player may reserve the same item. Only matters with `allow_double`.",
    )
    usable: bool | None = Field(default=None, description="Players can't reserve what their class can't use.")
    cheap: Literal["hr", "de"] | None = Field(
        default=None, description="Every green and blue is hard reserved (`hr`) or for disenchant (`de`)."
    )
    de_kinds: list[SoftresHardKind] | None = Field(
        default=None, description="Which of `rules.hr_kinds` are for disenchant rather than hard reserved."
    )
    why: SoftresLimitsWhy | None = None
    items: list[SoftresLimitItem] | None = Field(default=None, max_length=MAX_SOFTRES_LIMIT_ITEMS)
    bonus: list[SoftresBonusReserve] | None = Field(default=None, max_length=MAX_SOFTRES_BONUS_RESERVES)

    def is_empty(self) -> bool:
        """Whether nothing besides `v` is set: an addon update with only `v` clears the sheet's limits."""
        return all(getattr(self, field) is None for field in _LIMITS_OPTIONAL_FIELDS)

    @model_validator(mode="after")
    def _normalize(self) -> SoftresLimits:
        if self.usable is False:
            self.usable = None
        if self.de_kinds is not None:
            self.de_kinds = sorted(set(self.de_kinds)) or None
        if self.why is not None and self.why.hr is None and self.why.de is None and self.why.kinds is None:
            self.why = None
        if self.items is not None:
            by_id = {item.id: item for item in self.items}
            kept = [item for item in by_id.values() if item.model_dump(exclude={"id"}, exclude_none=True)]
            self.items = sorted(kept, key=lambda item: item.id) or None
        if self.bonus is not None:
            by_key = {(entry.who, entry.name): entry for entry in self.bonus}
            self.bonus = sorted(by_key.values(), key=lambda entry: (entry.who, entry.name)) or None
        return self


class SoftresHelper(BaseModel):
    """Someone who may help run a sheet, besides its creator and officers."""

    id: UUID
    name: str
    joined_at: datetime
    is_me: bool = Field(description="Whether this is the viewer.")


class SoftresHelperJoin(BaseModel):
    """Body for `POST /api/softres/{code}/helpers`."""

    helper_code: str = Field(min_length=1, max_length=20, description="The code from the raid leader. Case is ignored.")


class SoftresSheet(BaseModel):
    """One soft-reserves sheet, as returned by `GET/POST/PATCH /api/softres[/{code}]`."""

    model_config = ConfigDict(from_attributes=True)

    code: str
    title: str
    raid: str
    raid_name: str
    raid_size: int
    starts_at: datetime | None
    locks_at: datetime | None
    reserves_per_player: int
    allow_double: bool
    hide_reserves: bool
    locked: bool = Field(description="`locked_at` set, or `locks_at` passed.")
    locked_at: datetime | None
    note: str
    hard_reserves: list[int]
    downed_bosses: list[str]
    boss_plan: SoftresBossPlan | None = Field(
        description="The leader's run order/skip plan for this raid's encounters; `null` until one is saved."
    )
    extra_items: list[SoftresItem]
    limits: SoftresLimits | None = Field(default=None, description="The sheet's reserve limits; `null` until set.")
    require_sign_in: bool = Field(
        default=False, description="Whether a viewer needs a Discord or Battle.net identity to save their own entry."
    )
    leader_name: str
    can_manage: bool = Field(description="Whether the viewer may run the sheet: its creator, a helper or an officer.")
    is_owner: bool = Field(
        default=False,
        description="Whether the viewer may also delete it and manage helpers: its creator or an officer.",
    )
    helper_code: str | None = Field(default=None, description="The code to share with helpers. Owners only.")
    helpers: list[SoftresHelper] = Field(default_factory=list, description="Who helps run it. Managers only.")
    entry_count: int = Field(description="The true entry count, even when `entries` is withheld from this viewer.")
    hidden: bool = Field(description="Whether `entries` was withheld from this viewer.")
    entries: list[SoftresEntry]
    mine: SoftresEntry | None = Field(description="The viewer's own entry, found by member, Battle.net, or token.")
    created_at: datetime
    updated_at: datetime
    ended_at: datetime | None = Field(default=None, description="When the leader ended the raid.")
    discord: SoftresSheetDiscord | None = Field(
        default=None, description="The sheet's one-click PUG Discord group, if one was ever requested."
    )


class SoftresSheetSummary(BaseModel):
    """One sheet in a list view (`GET /api/softres`)."""

    model_config = ConfigDict(from_attributes=True)

    code: str
    title: str
    raid: str
    raid_name: str
    starts_at: datetime | None
    locked: bool
    entry_count: int
    leader_name: str
    created_at: datetime
    ended_at: datetime | None = None


class SoftresDeletedSheet(SoftresSheetSummary):
    """A deleted sheet that can still be restored (`GET /api/softres/deleted`)."""

    deleted_at: datetime
    deleted_by: str
    erased_at: datetime


def _validate_raid_slug(value: str) -> str:
    if value not in SOFTRES_RAID_SLUGS:
        msg = f"Unknown raid '{value}'"
        raise ValueError(msg)
    return value


class SoftresImport(BaseModel):
    """Public Softres.it raid link and, optionally, an existing empty sheet to fill."""

    link: str = Field(min_length=1, max_length=2048)
    sheet_code: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9]{8}$")


class SoftresSheetCreate(BaseModel):
    """Body for `POST /api/softres`."""

    raid: str
    title: str = Field(max_length=SOFTRES_SHEET_TITLE_MAX_LENGTH)
    starts_at: datetime | None = None
    locks_at: datetime | None = None
    reserves_per_player: int = Field(
        default=DEFAULT_RESERVES_PER_PLAYER, ge=MIN_RESERVES_PER_PLAYER, le=MAX_RESERVES_PER_PLAYER
    )
    allow_double: bool = False
    hide_reserves: bool = False
    note: str = Field(default="", max_length=SOFTRES_SHEET_NOTE_MAX_LENGTH)
    hard_reserves: list[int] = Field(default_factory=list)
    extra_items: list[int] = Field(default_factory=list, max_length=MAX_EXTRA_ITEMS)
    limits: SoftresLimits | None = None
    require_sign_in: bool = False
    discord_group: bool = Field(default=False, description="Start a Discord PUG group for this sheet immediately.")

    @model_validator(mode="after")
    def _check_raid(self) -> SoftresSheetCreate:
        _validate_raid_slug(self.raid)
        return self


class SoftresBossStatus(BaseModel):
    """Change one encounter without overwriting other managers' progress."""

    name: str
    down: bool


class SoftresSheetUpdate(BaseModel):
    """Body for `PATCH /api/softres/{code}` (manager). Only present fields change; `raid` may not be changed.

    `locked: true` sets `locked_at` to now; `locked: false` clears both `locked_at` and `locks_at`.
    """

    title: str | None = Field(default=None, max_length=SOFTRES_SHEET_TITLE_MAX_LENGTH)
    starts_at: datetime | None = None
    locks_at: datetime | None = None
    reserves_per_player: int | None = Field(default=None, ge=MIN_RESERVES_PER_PLAYER, le=MAX_RESERVES_PER_PLAYER)
    allow_double: bool | None = None
    hide_reserves: bool | None = None
    note: str | None = Field(default=None, max_length=SOFTRES_SHEET_NOTE_MAX_LENGTH)
    hard_reserves: list[int] | None = None
    boss_status: SoftresBossStatus | None = None
    boss_plan: SoftresBossPlan | None = None
    extra_items: list[int] | None = Field(default=None, max_length=MAX_EXTRA_ITEMS)
    limits: SoftresLimits | None = Field(
        default=None, description='Present replaces the whole object; a `{"v": 1}` object clears it.'
    )
    require_sign_in: bool | None = None
    unlisted: bool | None = Field(default=None, description="Keep this raid out of the guild's past raids.")
    locked: bool | None = None
    ended: bool | None = Field(
        default=None, description="`true` ends the raid and locks the sheet; `false` reopens it, leaving it locked."
    )


class SoftresEntryIn(BaseModel):
    """Body for `PUT /api/softres/{code}/entry`, `POST .../entries` and `PUT .../entries/{id}`."""

    model_config = ConfigDict(populate_by_name=True)

    character: str = Field(min_length=1, max_length=SOFTRES_CHARACTER_MAX_LENGTH)
    wow_class: WowClass | None = Field(alias="class", default=None)
    items: list[int]
    note: str = Field(default="", max_length=SOFTRES_ENTRY_NOTE_MAX_LENGTH)


class SoftresEntryResult(BaseModel):
    """Response for `PUT /api/softres/{code}/entry`: the saved entry, and a new token for a newly created one."""

    entry: SoftresEntry
    token: str | None = Field(description="The `X-Softres-Token` bearer secret; only set when the entry is new.")


class SoftresChange(BaseModel):
    """One logged change on a sheet's history (`GET /api/softres/{code}/history`, manager)."""

    model_config = ConfigDict(from_attributes=True)

    at: datetime
    action: Literal[
        "reserved",
        "changed",
        "removed",
        "claimed",
        "leader_added",
        "leader_changed",
        "leader_removed",
        "created",
        "settings",
        "locked",
        "unlocked",
        "ended",
        "reopened",
        "deleted",
        "restored",
        "discord_requested",
        "discord_ready",
        "discord_failed",
        "helper_code",
        "helper_joined",
        "helper_left",
        "helper_removed",
        "loot",
    ]
    character: str | None
    items_before: list[int]
    items_after: list[int]
    detail: str | None = None
    actor: str


class SoftresAddonExport(BaseModel):
    """The string a leader pastes into an addon: SideQuest's `SQS1:` export, or Gargul's."""

    payload: str
    generated_at: datetime


class SoftresAddonEntryIn(BaseModel):
    """One character's reserve in a decoded `SQR1:` addon-return payload's `entries`."""

    model_config = ConfigDict(populate_by_name=True)

    name: str = Field(
        min_length=1,
        max_length=SOFTRES_CHARACTER_MAX_LENGTH,
        description="First-Surname (or a single typed name); the API converts the first `-` back to a space.",
    )
    wow_class: str | None = Field(
        alias="class", default=None, description="Matched case-insensitively; an unknown value is dropped, not 400."
    )
    items: list[int] = Field(min_length=1, max_length=MAX_ADDON_ITEMS_PER_ENTRY)


class SoftresAddonLoot(BaseModel):
    """One drop in the addon's loot log: awarded, disenchanted, just looted or traded, or seen on a corpse."""

    model_config = ConfigDict(populate_by_name=True)

    id: int = Field(ge=1, le=2_147_483_647)
    name: str | None = Field(default=None, max_length=100)
    kind: Literal["award", "de", "looted", "traded", "dropped"]
    to: str | None = Field(default=None, max_length=60)
    from_: str | None = Field(alias="from", default=None, max_length=60)
    how: str | None = Field(default=None, max_length=60, description="e.g. `SR roll 87`.")
    at: int = Field(ge=1_700_000_000, le=4_000_000_000, description="Unix seconds.")


class SoftresLoot(BaseModel):
    """One drop in a raid recap."""

    item_id: int
    name: str
    slot: str
    quality: str = Field(description="Upper-case quality constant, e.g. `EPIC`.")
    icon: str | None = Field(description="Wowhead icon name; `null` for an item Wowhead couldn't name either.")
    kind: Literal["award", "de", "looted", "traded", "dropped"]
    character: str | None = Field(description="Who has it; `null` for an item disenchanted or not handed out.")
    wow_class: WowClass | None = Field(default=None, description="From the character's reserve, if they made one.")
    from_character: str | None = Field(default=None, description="Who handed it over in a trade.")
    detail: str | None = Field(default=None, description="How it was won, e.g. `SR roll 87`.")
    reserved: bool = Field(description="Whether that character had soft-reserved it.")
    at: datetime


class SoftresRecapBoss(BaseModel):
    """One boss (or `Trash`/`Other drops`) in a raid recap, with its loot in the order it was handed out."""

    name: str
    encounter: bool = Field(description="False for the `Trash` and `Other drops` groups.")
    down: bool
    killed_at: datetime | None = Field(description="From the recorded kill; `null` if no pull log covers it.")
    fight_ms: int | None = None
    pulls: int = Field(description="Recorded attempts, the kill included.")
    best_pct: float | None = Field(default=None, description="Lowest boss health reached, when it wasn't killed.")
    pull_id: str | None = Field(
        default=None, description="The kill's pull review, or else the closest attempt's; guild members only."
    )
    loot: list[SoftresLoot]


class SoftresRecap(BaseModel):
    """`GET /api/softres/{code}/recap`: the raid in the order it happened."""

    started_at: datetime | None
    ended_at: datetime | None
    bosses: list[SoftresRecapBoss]
    report_id: str | None = Field(
        default=None,
        description="A pull to open the night's raid report from; guild members only, `null` with no pulls.",
    )


class SoftresRun(BaseModel):
    """One raid run on soft reserves. `GET /api/softres/{code}/recap` has its bosses and loot."""

    code: str
    title: str
    raid: str
    raid_name: str
    leader_name: str
    at: datetime = Field(description="When it started: the first drop, or else the sheet's start time.")
    ended: bool = Field(description="False while the leader hasn't ended the raid.")
    reserves_per_player: int
    entry_count: int = Field(description="How many players reserved.")
    bosses_down: int
    boss_count: int
    awarded: int = Field(description="Drops that went to someone.")
    disenchanted: int
    can_manage: bool = Field(description="Whether the viewer may hide it: its creator, a helper or an officer.")


class SoftresRunLoot(SoftresLoot):
    """One drop from any past raid (`GET /api/softres/runs/loot`)."""

    boss: str = Field(description="The boss it drops from, or `Trash`/`Other drops`.")
    code: str = Field(description="The raid's sheet.")
    raid_name: str


class SoftresRunPage(BaseModel):
    """`GET /api/softres/runs`: the guild's past soft-reserve raids, newest first."""

    items: list[SoftresRun]
    hidden: int = Field(description="Raids the viewer could show again. `?hidden=true` lists them.")
    page: int
    page_count: int
    total: int = Field(description="Raids matching the filters, across every page.")


class SoftresAddonCreate(BaseModel):
    """Settings of a sheet the leader started in game, used once if the site doesn't have its code yet."""

    title: str = Field(min_length=1, max_length=SOFTRES_SHEET_TITLE_MAX_LENGTH)
    reserves: int = Field(ge=MIN_RESERVES_PER_PLAYER, le=MAX_RESERVES_PER_PLAYER)
    allow_double: bool = False


class SoftresAddonItem(BaseModel):
    """An item reserved in game that isn't in the raid's loot table."""

    id: int = Field(ge=1, le=2_147_483_647)
    name: str = Field(min_length=1, max_length=100)
    quality: int = Field(default=1, ge=0, le=5)


class SoftresAddonRules(BaseModel):
    """A sheet's late-player and hard-reserve rules, as the addon sends and receives them."""

    late: SoftresLateRule = "full"
    hr_kinds: list[SoftresHardKind] = Field(default_factory=list, max_length=4)


class SoftresAddonUpdate(BaseModel):
    """A decoded `SQR1:` addon-return payload: a GM's offline soft-reserve edits and boss kills, merged back.

    `boss_plan` is only sent when the leader planned a run order; `downed_bosses`/`revived_bosses` merge onto the
    sheet's own as a union-minus-revived, so an older client's replay can never undo a kill the site already has.
    """

    model_config = ConfigDict(populate_by_name=True)

    v: Literal[1]
    code: str = Field(pattern=r"^[a-zA-Z0-9]{8}$")
    raid: str = Field(min_length=1, max_length=60, description="Display name, e.g. `Hyjal Summit`.")
    generated_at: AwareDatetime = Field(description="The timestamp on the original `SQS1:` export.")
    seq: int = Field(ge=1, le=2_147_483_647, description="Edit counter since the original export.")
    entries: list[SoftresAddonEntryIn] = Field(max_length=MAX_SOFTRES_ENTRIES)
    hard_reserves: list[int] = Field(max_length=MAX_ADDON_HARD_RESERVES)
    boss_plan: SoftresBossPlan | None = None
    rules: SoftresAddonRules | None = None
    downed_bosses: list[str] = Field(default_factory=list, max_length=MAX_ADDON_BOSS_NAMES)
    revived_bosses: list[str] = Field(default_factory=list, max_length=MAX_ADDON_BOSS_NAMES)
    loot: list[SoftresAddonLoot] | None = Field(
        default=None, max_length=MAX_ADDON_LOOT, description="The addon's whole loot log for this sheet."
    )
    ended_at: int | None = Field(
        default=None, ge=1_700_000_000, le=4_000_000_000, description="Unix seconds when the leader ended the raid."
    )
    loot_only: bool = Field(default=False, description="Save `loot` and nothing else. Sent without website sync on.")
    create: SoftresAddonCreate | None = None
    items: list[SoftresAddonItem] = Field(default_factory=list, max_length=MAX_EXTRA_ITEMS)
    limits: SoftresLimits | None = Field(
        default=None,
        description='Absent leaves the sheet\'s limits alone; present replaces them (`{"v": 1}` clears them).',
    )


class SoftresAddonUpload(BaseModel):
    """Body for `POST /api/softres/{code}/addon` (manager): the addon's `SQR1:` return string."""

    payload: str = Field(min_length=1, max_length=MAX_ADDON_PAYLOAD_CHARS)


class SoftresAddonApplyResult(BaseModel):
    """Response for `POST /api/softres/{code}/addon`."""

    status: Literal["applied", "unchanged"]
    message: str


class SoftresDiscordRequest(BaseModel):
    """One sheet's pending Discord group request (`GET /api/guilds/{id}/softres/discord-requests`, bot)."""

    code: str
    title: str
    raid_name: str
    raid_size: int
    reserves_per_player: int
    starts_at: datetime | None
    sheet_url: str = Field(description="Absolute sheet link: the site's base URL plus `/softres/sheet/?id=<code>`.")
    requester_discord_id: str = Field(description="The clicking manager's Discord user ID, as a string.")
    requested_at: datetime


class SoftresDiscordAck(BaseModel):
    """Body for `POST /api/guilds/{id}/softres/discord-requests/{code}` (bot): the group creation result."""

    ok: bool
    invite_url: str | None = Field(default=None, description="The group's 24h invite link; set only when `ok`.")
    channel_id: str | None = Field(default=None, description="The group's text channel ID, as a string snowflake.")
    session_id: UUID | None = Field(default=None, description="The `GroupSession` id the bot recorded for the group.")
    error: str | None = Field(default=None, description="Short failure reason, shown to the leader verbatim.")


class SoftresDiscordGroup(BaseModel):
    """A sheet-opened PUG group's listen-in speaker list and link.

    `GET /api/guilds/{id}/softres/discord-groups/{channel_id}` (bot).
    """

    code: str = Field(description="The sheet's public code.")
    title: str = Field(description="The sheet's title.")
    sheet_url: str = Field(description="Absolute sheet link: the site's base URL plus `/softres/sheet/?id=<code>`.")
    speaker_discord_ids: list[str] = Field(
        description=(
            "Discord ids allowed to talk in listen-in mode, deduped and as strings: the sheet's creator and "
            "Discord group requester, entries saved by a signed-in Discord member, and members whose linked "
            "character matches an entry's character, case-insensitively."
        )
    )


class SoftresSheetFromDiscord(BaseModel):
    """Body for `POST /api/guilds/{id}/softres/sheets` (bot): starts a sheet for an already-open PUG raid group.

    Linked ready exactly as if the site had requested and the bot had acked it.
    """

    creator_discord_id: str = Field(description="The group owner's Discord user ID, as a string.")
    raid: str
    title: str = Field(min_length=1, max_length=120)
    reserves_per_player: int = Field(
        default=DEFAULT_RESERVES_PER_PLAYER, ge=MIN_RESERVES_PER_PLAYER, le=MAX_RESERVES_PER_PLAYER
    )
    starts_at: datetime | None = None
    channel_id: str = Field(description="The group's voice channel ID, as a string snowflake.")
    session_id: UUID = Field(description="The group's `GroupSession` id.")
    invite_url: str | None = Field(default=None, description="The group's invite link, if it has one.")

    @model_validator(mode="after")
    def _check_raid(self) -> SoftresSheetFromDiscord:
        _validate_raid_slug(self.raid)
        return self


class SoftresDiscordSheetCreated(BaseModel):
    """Response for `POST /api/guilds/{id}/softres/sheets` (bot): the new sheet's code and link."""

    code: str
    sheet_url: str = Field(description="Absolute sheet link: the site's base URL plus `/softres/sheet/?id=<code>`.")
