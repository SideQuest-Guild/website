"""Names and icons for worn gear and raid drops, from Wowhead once per item and from Postgres ever after.

Battle.net's item data leaves out most WoW: Forever items, so a raid's worth of gear can't be drawn from it.
"""

import asyncio
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import httpx
from advanced_alchemy.exceptions import IntegrityError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError as DatabaseIntegrityError

from sidequest_api.lib.wowhead import ItemTooltip, item_tooltip
from sidequest_common.models import WowheadItem

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

LOOKUP_CONCURRENCY = 8
LOOKUP_SECONDS = 10
ASK_AGAIN_AFTER = timedelta(days=1)
"""How long to believe Wowhead that it has no such item. Items it does know are kept for good."""


async def worn_items(
    session: AsyncSession, wowhead: httpx.AsyncClient, item_ids: set[int], *, seconds: float = LOOKUP_SECONDS
) -> tuple[dict[int, ItemTooltip], bool]:
    """What Wowhead calls each of ``item_ids``, and whether every one of them has been answered.

    An item Wowhead doesn't have is left out but counts as answered. One it couldn't be asked about in time isn't
    stored, so the next call asks again. Read what you need from ``session``'s other rows first: losing a race to store
    the same answers expires them.
    """
    now = datetime.now(UTC)
    rows = {
        row.item_id: row for row in await session.scalars(select(WowheadItem).where(WowheadItem.item_id.in_(item_ids)))
    }
    known = {row.item_id: ItemTooltip(row.name, row.quality, row.icon) for row in rows.values() if row.name is not None}
    current = known.keys() | {row.item_id for row in rows.values() if row.asked_at > now - ASK_AGAIN_AFTER}
    if not (missing := item_ids - current):
        return known, True

    answers: dict[int, ItemTooltip | None] = {}
    slots = asyncio.Semaphore(LOOKUP_CONCURRENCY)
    deadline = asyncio.get_running_loop().time() + seconds

    async def ask(item_id: int) -> None:
        try:
            async with asyncio.timeout_at(deadline), slots:
                answers[item_id] = await item_tooltip(wowhead, item_id)
        except TimeoutError, httpx.HTTPError, ValueError:
            return

    async with asyncio.TaskGroup() as group:
        for item_id in sorted(missing):
            group.create_task(ask(item_id))

    for item_id, tooltip in answers.items():
        row = rows.get(item_id)
        if row is None:
            row = WowheadItem(item_id=item_id)
            session.add(row)
        row.asked_at = now
        if tooltip is not None:
            known[item_id] = tooltip
            row.name, row.quality, row.icon = tooltip
    try:
        await session.commit()
    except IntegrityError, DatabaseIntegrityError:
        # Somebody else opened the same report first and stored the same answers.
        await session.rollback()
    return known, answers.keys() == missing
