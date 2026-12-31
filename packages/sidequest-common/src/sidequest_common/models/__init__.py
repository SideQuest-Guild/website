"""ORM models. Importing this package registers every table on ``UUIDAuditBase.metadata``."""

from sidequest_common.models.activity import MemberActivityHour
from sidequest_common.models.addons import Addon
from sidequest_common.models.auctions import (
    AuctionAlert,
    AuctionDailyHistory,
    AuctionHousePriceRow,
    AuctionHouseState,
    AuctionWatch,
)
from sidequest_common.models.audit import OfficerAudit
from sidequest_common.models.away import MemberAwayRange
from sidequest_common.models.badges import MemberBadge
from sidequest_common.models.characters import BattlenetCharacter, CharacterMilestone, WclRanking
from sidequest_common.models.directory import (
    CharacterDirectoryChar,
    CharacterDirectoryCooldowns,
    CharacterDirectoryMarket,
    CharacterDirectorySection,
    CharacterDirectoryStock,
    ItemName,
)
from sidequest_common.models.discord_live import DiscordLiveStatus
from sidequest_common.models.epgp import (
    Encounter,
    EpgpDeviceAuthorization,
    EpgpImportAudit,
    EpgpLedgerEntry,
    EpgpSyncToken,
    LootAward,
    RaidSession,
    SessionCharacterPresence,
    WowCharacter,
)
from sidequest_common.models.events import (
    DiscordEventTombstone,
    EventDiscordInterest,
    EventSeries,
    EventSignup,
    EventSignupActivity,
    EventVoicePresence,
    GuildEvent,
)
from sidequest_common.models.groups import GroupSession, GroupSessionMember, GroupSessionPair, GroupSessionTranscript
from sidequest_common.models.guild import GuildConfig
from sidequest_common.models.guild_hub import (
    CharacterProfession,
    CharacterRecipeLink,
    GuildAnnouncement,
    GuildBankLogEntry,
    GuildNewsEvent,
    GuildRank,
    GuildRecruit,
    GuildRosterSnapshot,
    MemberNote,
    ProfessionRecipe,
    RecruitVote,
)
from sidequest_common.models.guild_roles import GuildRole
from sidequest_common.models.herald import HeraldChange, HeraldEdition, HeraldEntry
from sidequest_common.models.items import BattlenetItem, ItemWish, WowheadItem
from sidequest_common.models.levels import LevelRole, MemberLevel, XPGrant
from sidequest_common.models.market import MarketFeedState, MarketItem, MarketRecipe
from sidequest_common.models.mcp import McpToken
from sidequest_common.models.members import Member
from sidequest_common.models.moderation import ModCase, ModCaseAttachment, ModCaseMessage, ModIncident
from sidequest_common.models.private_apps import PrivateAppFile
from sidequest_common.models.pulls import Pull, PullParticipant, PullUploadAttempt
from sidequest_common.models.pvp import BattlegroundMatch, BattlegroundScore
from sidequest_common.models.raid_signups import (
    DiscordServer,
    RaidSignup,
    RaidSignupAssistant,
    RaidSignupEntry,
    RaidSignupPull,
)
from sidequest_common.models.recruiting import RecruitingNeeds
from sidequest_common.models.recruitment import GuildLogEntry, RecruitmentRecruit
from sidequest_common.models.role_menus import RoleMenu, RoleMenuOption
from sidequest_common.models.role_resets import MemberRoleReset
from sidequest_common.models.sims import SimJob
from sidequest_common.models.softres import SoftresChange, SoftresEntry, SoftresHelper, SoftresSheet
from sidequest_common.models.talents import TalentBuild
from sidequest_common.models.vault import VaultFile

__all__ = (
    "Addon",
    "AuctionAlert",
    "AuctionDailyHistory",
    "AuctionHousePriceRow",
    "AuctionHouseState",
    "AuctionWatch",
    "BattlegroundMatch",
    "BattlegroundScore",
    "BattlenetCharacter",
    "BattlenetItem",
    "CharacterDirectoryChar",
    "CharacterDirectoryCooldowns",
    "CharacterDirectoryMarket",
    "CharacterDirectorySection",
    "CharacterDirectoryStock",
    "CharacterMilestone",
    "CharacterProfession",
    "CharacterRecipeLink",
    "DiscordEventTombstone",
    "DiscordLiveStatus",
    "DiscordServer",
    "Encounter",
    "EpgpDeviceAuthorization",
    "EpgpImportAudit",
    "EpgpLedgerEntry",
    "EpgpSyncToken",
    "EventDiscordInterest",
    "EventSeries",
    "EventSignup",
    "EventSignupActivity",
    "EventVoicePresence",
    "GroupSession",
    "GroupSessionMember",
    "GroupSessionPair",
    "GroupSessionTranscript",
    "GuildAnnouncement",
    "GuildBankLogEntry",
    "GuildConfig",
    "GuildEvent",
    "GuildLogEntry",
    "GuildNewsEvent",
    "GuildRank",
    "GuildRecruit",
    "GuildRole",
    "GuildRosterSnapshot",
    "HeraldChange",
    "HeraldEdition",
    "HeraldEntry",
    "ItemName",
    "ItemWish",
    "LevelRole",
    "LootAward",
    "MarketFeedState",
    "MarketItem",
    "MarketRecipe",
    "McpToken",
    "Member",
    "MemberActivityHour",
    "MemberAwayRange",
    "MemberBadge",
    "MemberLevel",
    "MemberNote",
    "MemberRoleReset",
    "ModCase",
    "ModCaseAttachment",
    "ModCaseMessage",
    "ModIncident",
    "OfficerAudit",
    "PrivateAppFile",
    "ProfessionRecipe",
    "Pull",
    "PullParticipant",
    "PullUploadAttempt",
    "RaidSession",
    "RaidSignup",
    "RaidSignupAssistant",
    "RaidSignupEntry",
    "RaidSignupPull",
    "RecruitVote",
    "RecruitingNeeds",
    "RecruitmentRecruit",
    "RoleMenu",
    "RoleMenuOption",
    "SessionCharacterPresence",
    "SimJob",
    "SoftresChange",
    "SoftresEntry",
    "SoftresHelper",
    "SoftresSheet",
    "TalentBuild",
    "VaultFile",
    "WclRanking",
    "WowCharacter",
    "WowheadItem",
    "XPGrant",
)
