"""DI providers for the after-pull review (pulls) domain."""

from advanced_alchemy.extensions.litestar.providers import create_service_provider

from sidequest_api.domain.pulls.services import PullsService

provide_pulls_service = create_service_provider(PullsService)
