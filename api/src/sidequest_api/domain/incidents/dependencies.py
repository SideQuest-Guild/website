"""DI providers for the incidents domain."""

from advanced_alchemy.extensions.litestar.providers import create_service_provider

from sidequest_api.domain.incidents.services import IncidentsService

provide_incidents_service = create_service_provider(IncidentsService)
