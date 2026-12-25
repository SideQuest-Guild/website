"""Build a single Discord report from the publisher's terminal data, never a member-supplied embed or file."""

import gzip
import json
import zlib
from asyncio import to_thread
from datetime import UTC, datetime
from io import BytesIO
from time import time
from typing import TYPE_CHECKING, Any
from urllib.parse import urlencode

import httpx
import ijson
from litestar.exceptions import HTTPException
from sqlalchemy import select

from sidequest_api.domain.terminal.chart import DAY, FALL, RISE, Sample, display, money, render
from sidequest_api.lib.discord import DiscordApiError, bot_send_channel_message
from sidequest_common.models import GuildConfig

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from sidequest_api.domain.private_apps.services import PrivateAppsService
    from sidequest_common.schemas.terminal import TerminalShare
    from sidequest_common.settings import WebSettings

_ITEM = ("Recent price", "Lowest ask", "Supply", "Listings", "Est. sold")
_MARKET = ("Market index", "Est. turnover", "Est. sold", "Listings", "Listed value")
_MAX_INDEX = 32 * 1024 * 1024
_LIMIT = 2
_STALE = 7200


async def _reserve(session: AsyncSession, guild: int) -> int:
    # Serialize admission across API workers, releasing the row before rendering or calling Discord.
    config = await session.scalar(select(GuildConfig).where(GuildConfig.guild_id == guild).with_for_update())
    if not config or not config.market_report_channel_id:
        raise HTTPException(status_code=503, detail="Ask an officer to set /marketreport channel in Discord.")
    channel = config.market_report_channel_id
    now = time()
    recent = [stamp for stamp in config.terminal_posts or () if stamp > now - 1]
    if len(recent) >= _LIMIT:
        raise HTTPException(
            status_code=429, detail="Two posts per second. Try again shortly.", headers={"Retry-After": "1"}
        )
    config.terminal_posts = [*recent, now]
    await session.commit()
    return channel


def _catalog(raw: bytes, data: TerminalShare) -> tuple[dict[str, Any], str, int]:
    with gzip.GzipFile(fileobj=BytesIO(raw)) as stream:
        body = stream.read(_MAX_INDEX + 1)
    if len(body) > _MAX_INDEX:
        raise ValueError
    catalog = json.loads(body)
    house = next((h for h in catalog["houses"] if h["id"] == data.house), None)
    if not house or house["at"] != data.at or catalog["version"] != 1:
        raise HTTPException(status_code=409, detail="The snapshot changed. Refresh the terminal before posting.")
    if not data.item:
        return house, "Market overview", 0
    item = catalog["items"].get(str(data.item))
    if item is None:
        raise HTTPException(status_code=422, detail="This item is not in the current snapshot.")
    return house, item[0] or f"Item #{data.item}", data.item % catalog["shards"]


def _rows(data: TerminalShare, house: dict[str, Any], history: bytes | None) -> list[list[Any]]:
    start = (data.at // DAY - data.days + 1) * DAY if data.daily else data.at - data.days * DAY
    if history is None:
        return [row for row in house["history"] if start <= row[0] <= data.at]
    interval = "daily" if data.daily else "hourly"
    # A shard can contain millions of unrelated points. Materialize only the requested series.
    with gzip.GzipFile(fileobj=BytesIO(history)) as stream:
        points = ijson.items(stream, f"series.{data.item}.{data.house}.{interval}.item", use_float=True)
        return [row for row in points if start <= row[0] <= data.at]


def _volume(data: TerminalShare, rows: list[list[Any]]) -> int:
    supply, listings, sold = 3, 4, 5
    if data.metric == supply:
        return listings
    if data.item and data.metric != sold and any(row[sold] is not None for row in rows):
        return sold
    return supply


def _samples(data: TerminalShare, rows: list[list[Any]], volume: int) -> list[Sample]:
    result = []
    for row in rows:
        value = row[data.metric]
        if data.item:
            if data.metric in (1, 2) and not value:
                value = None
        elif not row[4] or (data.metric == 1 and not value):
            value = None
        result.append(Sample(row[0], value, row[volume]))
    return result


def _facts(data: TerminalShare, house: dict[str, Any]) -> dict[str, str]:
    if data.item:
        quote = house["quotes"].get(str(data.item))
        if not quote:
            return {"Current listings": "Not listed"}
        ask, market, supply, listings, sold, sale, _ = quote
        return {
            "Recent price" if ask else "Last price": money(market) if market else "—",
            "Lowest ask": money(ask) if ask else "Not listed",
            "Est. sale": money(sale) if sale else "—",
            "Supply": f"{supply:,}",
            "Listings": f"{listings:,}",
            "Est. sold / day": display(sold, "number"),
        }
    day = [row for row in house["history"] if data.at - DAY < row[0] <= data.at]
    latest = next((row for row in reversed(house["history"]) if row[4]), None)
    return {
        "Listings": f"{latest[4]:,}" if latest else "—",
        "Est. sold · 24h": display(sum(row[3] for row in day), "number") if day else "—",
        "Est. turnover · 24h": display(sum(row[2] for row in day), "gold") if day else "—",
    }


def _report(
    data: TerminalShare, house: dict[str, Any], history: bytes | None, title: str
) -> tuple[dict[str, Any], bytes]:
    rows = _rows(data, house, history)
    volume = _volume(data, rows)
    samples = _samples(data, rows, volume)
    values = [p.value for p in samples if p.value is not None]
    if not values:
        raise HTTPException(status_code=422, detail="No observations for that chart. Try another range or metric.")
    labels = _ITEM if data.item else _MARKET
    label = "Daily price" if data.item and data.daily and data.metric == 1 else labels[data.metric - 1]
    unit = (
        "price"
        if data.item and data.metric in (1, 2)
        else "gold"
        if not data.item and data.metric in (2, 5)
        else "number"
    )
    color = FALL if values[-1] < values[0] else RISE
    png = render(
        samples, label=label, unit=unit, volume=labels[volume - 1], days=data.days, average=data.average, color=color
    )
    change = f"{(values[-1] / values[0] - 1):+.1%}" if values[0] and len(values) > 1 else "—"
    period = "24h" if data.days == 1 else f"{data.days}d"
    name = house["name"].removesuffix(" Auction House")
    stale = "Stale snapshot · " if time() - data.at > _STALE else ""
    embed = {
        "title": f"{title} · {name} #{data.house}",
        "description": (
            f"**{label} · {period}**   {change}   ·   Low {display(min(values), unit)}"
            f"   ·   High {display(max(values), unit)}\n{stale}Snapshot <t:{data.at}:R>"
        ),
        "color": int(color[1:], 16),
        "fields": [{"name": k, "value": v, "inline": True} for k, v in _facts(data, house).items()],
        "image": {"url": "attachment://chart.png"},
        "timestamp": datetime.fromtimestamp(data.at, UTC).isoformat(),
    }
    return embed, png


async def _shard(service: PrivateAppsService, slug: str, name: str) -> bytes:
    row = await service.get_shared(slug, name)
    if row is None:
        raise HTTPException(status_code=409, detail="Chart unavailable. Refresh the terminal before posting.")
    return row.data


async def share_chart(
    session: AsyncSession,
    service: PrivateAppsService,
    client: httpx.AsyncClient,
    settings: WebSettings,
    *,
    token: str | None,
    slug: str,
    author: str,
    data: TerminalShare,
) -> str:
    """Reserve a guild post and send the signed-in member's chart. Never retry an ambiguous send."""
    if not token:
        raise HTTPException(status_code=503, detail="Discord posting is not configured on the site.")
    channel = await _reserve(session, settings.GUILD_ID)
    try:
        index = await _shard(service, slug, "terminal.json.gz")
        house, title, part = await to_thread(_catalog, index, data)
        history = await _shard(service, slug, f"terminal-{part}.json.gz") if data.item else None
        embed, png = await to_thread(_report, data, house, history, title)
    except (
        OSError,
        EOFError,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        ZeroDivisionError,
        zlib.error,
        ijson.JSONError,
    ) as exc:
        raise HTTPException(status_code=502, detail="The published chart data could not be read.") from exc
    params = {"house": data.house, "days": data.days, "metric": data.metric, "ma7": int(data.average)}
    if data.item:
        params["item"] = data.item
    embed["url"] = f"{settings.BASE_URL.rstrip('/')}/terminal/?{urlencode(params)}"
    embed["footer"] = {"text": f"Posted by {author}"}
    try:
        message = await bot_send_channel_message(client, token, channel, embed=embed, chart=png)
    except DiscordApiError as exc:
        if exc.status_code == httpx.codes.TOO_MANY_REQUESTS:
            raise HTTPException(status_code=429, detail="Discord is busy. Wait a moment before posting again.") from exc
        raise HTTPException(
            status_code=502, detail="Discord rejected the post. Check the bot's channel permissions."
        ) from exc
    except httpx.RequestError as exc:
        raise HTTPException(status_code=502, detail="No confirmation. Check Discord before posting again.") from exc
    return f"https://discord.com/channels/{settings.GUILD_ID}/{channel}/{message['id']}"
