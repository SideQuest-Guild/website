"""DI helpers for the terminal domain: locating the configured terminal app and gating session access to it.

Mirrors ``private_apps.dependencies``' "identical 404" rule: an unconfigured terminal and a configured one the
caller can't access raise the same ``NotFoundException``, so a member can never learn which is true.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from litestar.exceptions import NotFoundException

from sidequest_api.domain.private_apps.dependencies import NO_SUCH_APP, require_member_access

if TYPE_CHECKING:
    from sidequest_common.models import Member
    from sidequest_common.settings import PrivateAppConfig, WebSettings


def require_terminal_app(web_settings: WebSettings) -> PrivateAppConfig:
    """The one ``PrivateAppConfig`` marked ``terminal: true``. 404 if none is configured."""
    app = next((app for app in web_settings.PRIVATE_APPS if app.terminal), None)
    if app is None:
        raise NotFoundException(NO_SUCH_APP)
    return app


def require_terminal_access(member: Member, web_settings: WebSettings) -> PrivateAppConfig:
    """The terminal app, 404 unless ``member``'s synced Discord roles intersect its ``role_ids``.

    Not an officer bypass: an officer without the configured role is refused exactly like any other member.
    """
    app = require_terminal_app(web_settings)
    require_member_access(member, app)
    return app
