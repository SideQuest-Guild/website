"""DI providers for the raid signups domain."""

from advanced_alchemy.extensions.litestar.providers import create_service_provider

from sidequest_api.domain.raid_signups.services import DiscordServersService, RaidSignupsService

provide_discord_servers_service = create_service_provider(DiscordServersService)
provide_raid_signups_service = create_service_provider(RaidSignupsService)
