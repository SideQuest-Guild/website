"""Route registry.

``guild_controllers`` serve the Discord bot. ``create_app`` mounts them under ``/api/guilds/{guild_id}`` behind the
``X-API-Key`` guard. ``public_routes`` (health, website/member hub routes) have no service-key auth.
"""

from sidequest_api.domain.addons.controllers import AddonsController
from sidequest_api.domain.attendance.controllers import AttendanceController, AttendanceVoiceController
from sidequest_api.domain.auctions.controllers import (
    AuctionBotWatchesController,
    AuctionPricesController,
    AuctionsSyncController,
    AuctionWatchesController,
)
from sidequest_api.domain.auth.controllers import AuthController
from sidequest_api.domain.away.controllers import AwayController, AwayNowController
from sidequest_api.domain.badges.controllers import BadgesController
from sidequest_api.domain.battlenet.controllers import BattleNetController
from sidequest_api.domain.beasts.controllers import BeastsController
from sidequest_api.domain.calendar.controllers import CalendarFeedController, CalendarLinkController
from sidequest_api.domain.cases.controllers import CasesController
from sidequest_api.domain.characters.controllers import (
    CharactersController,
    ModelViewerController,
    RaidReadinessController,
    RosterSyncController,
)
from sidequest_api.domain.discord_live.controllers import DiscordLiveController, DiscordLivePublicController
from sidequest_api.domain.discord_online.controllers import DiscordOnlineController
from sidequest_api.domain.discord_signups.controllers import DiscordSignupsController
from sidequest_api.domain.epgp.controllers import EpgpController, LootCouncilController, MyCharactersController
from sidequest_api.domain.event_series.controllers import EventSeriesController
from sidequest_api.domain.event_sync.controllers import EventSyncController
from sidequest_api.domain.events.controllers import EventsController
from sidequest_api.domain.game_reference.controllers import (
    GameClassesController,
    ProfessionsController,
    RecipesController,
)
from sidequest_api.domain.gm.controllers import GmController
from sidequest_api.domain.groups.controllers import GroupStatsController, GroupVoiceController
from sidequest_api.domain.guild_hub.controllers import (
    EpgpMemberNotesController,
    EpgpRecruitsController,
    GuildAnnouncementsBotController,
    GuildCraftersBotController,
    GuildHubController,
)
from sidequest_api.domain.guild_roles.controllers import GuildRolesController
from sidequest_api.domain.guilds.controllers import GuildConfigController
from sidequest_api.domain.heroes.controllers import HeroesController
from sidequest_api.domain.incidents.controllers import IncidentsController
from sidequest_api.domain.items.controllers import ItemsController, ItemWishersController, MyWishlistController
from sidequest_api.domain.levels.controllers import LevelsController
from sidequest_api.domain.market.controllers import (
    MarketFeedController,
    MarketReportBotController,
    MarketReportController,
)
from sidequest_api.domain.mcp.controllers import McpTokensController
from sidequest_api.domain.member_links.controllers import MemberLinksController
from sidequest_api.domain.member_profiles.controllers import MemberProfilesController
from sidequest_api.domain.members.controllers import MembersController
from sidequest_api.domain.private_apps.controllers import (
    PrivateAppContributionsController,
    PrivateAppReleaseController,
    PrivateAppsController,
    PrivateAppSharedController,
)
from sidequest_api.domain.pulls.controllers import PullsBotController, PullsController
from sidequest_api.domain.pvp.controllers import PvpController
from sidequest_api.domain.raid_signups.controllers import (
    DiscordServerBotController,
    DiscordServersController,
    RaidSignupsBotController,
    RaidSignupsController,
)
from sidequest_api.domain.recruiting.controllers import RecruitingController
from sidequest_api.domain.recruitment.controllers import RecruitmentController
from sidequest_api.domain.reference.controllers import AchievementsController, QuestsController
from sidequest_api.domain.role_menus.controllers import RoleMenusController
from sidequest_api.domain.role_resets.controllers import RoleResetsController
from sidequest_api.domain.signup_notices.controllers import SignupNoticesController
from sidequest_api.domain.sims.controllers import SimsController
from sidequest_api.domain.softres.controllers import SoftresController, SoftresDiscordController
from sidequest_api.domain.stats.controllers import StatsController
from sidequest_api.domain.system.controllers import HealthController
from sidequest_api.domain.talents.controllers import MyTalentBuildsController, TalentBuildsController, TalentsController
from sidequest_api.domain.terminal.controllers import TerminalController
from sidequest_api.domain.vault.controllers import VaultFileController, VaultFilesController
from sidequest_api.domain.weekly.controllers import HeraldBotController, HeraldController
from sidequest_api.domain.weekly_board.controllers import WeeklyBoardController

GUILD_API_PATH = "/api/guilds/{guild_id:int}"

guild_controllers = [
    GuildConfigController,
    LevelsController,
    CasesController,
    IncidentsController,
    RoleMenusController,
    EventSyncController,
    DiscordLiveController,
    MemberLinksController,
    MemberProfilesController,
    GuildRolesController,
    RoleResetsController,
    SignupNoticesController,
    HeraldBotController,
    WeeklyBoardController,
    DiscordSignupsController,
    AwayNowController,
    AttendanceVoiceController,
    BadgesController,
    GroupVoiceController,
    GuildAnnouncementsBotController,
    GuildCraftersBotController,
    RosterSyncController,
    AuctionsSyncController,
    AuctionBotWatchesController,
    LootCouncilController,
    SimsController,
    SoftresDiscordController,
    MarketReportBotController,
    PullsBotController,
    DiscordServerBotController,
    RaidSignupsBotController,
]

public_routes = [
    HealthController,
    HeraldController,
    AuthController,
    BattleNetController,
    MembersController,
    EventsController,
    EventSeriesController,
    AddonsController,
    DiscordLivePublicController,
    DiscordOnlineController,
    GmController,
    RecruitingController,
    RecruitmentController,
    CalendarLinkController,
    CalendarFeedController,
    AwayController,
    AttendanceController,
    HeroesController,
    EpgpController,
    MyCharactersController,
    GuildHubController,
    EpgpRecruitsController,
    McpTokensController,
    EpgpMemberNotesController,
    GroupStatsController,
    StatsController,
    ItemsController,
    MyWishlistController,
    ItemWishersController,
    CharactersController,
    ModelViewerController,
    RaidReadinessController,
    QuestsController,
    AchievementsController,
    BeastsController,
    PvpController,
    TalentsController,
    TalentBuildsController,
    MyTalentBuildsController,
    ProfessionsController,
    RecipesController,
    GameClassesController,
    AuctionPricesController,
    AuctionWatchesController,
    MarketFeedController,
    MarketReportController,
    VaultFilesController,
    VaultFileController,
    PrivateAppsController,
    PrivateAppReleaseController,
    PrivateAppSharedController,
    PrivateAppContributionsController,
    TerminalController,
    SoftresController,
    PullsController,
    DiscordServersController,
    RaidSignupsController,
]
