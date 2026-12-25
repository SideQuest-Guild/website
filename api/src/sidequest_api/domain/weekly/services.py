"""One immutable issue per Central-time Monday, shared by Discord, the site and the game."""

import hashlib
import secrets
from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from litestar.exceptions import ClientException, NotFoundException
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from sidequest_api.domain.weekly.handbook import LESSONS, MACROS
from sidequest_api.domain.weekly.schemas import (
    TAVERN_LIMIT,
    Ack,
    Change,
    Contribution,
    Correction,
    Desk,
    Dispatch,
    Editorial,
    Entry,
    Hunt,
    IndexEntry,
    Issue,
    Line,
    Newspaper,
    Participation,
    Reward,
    Section,
)
from sidequest_api.domain.weekly.stories import stories
from sidequest_common.models import HeraldChange, HeraldEdition, HeraldEntry, Member

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.sql.dml import Insert

CENTRAL = ZoneInfo("America/Chicago")
WEEK = timedelta(days=7)
MAX_HEADLINE = 95
MAX_LOCATION = 90
SUBMISSION_LIMITS = {"spotlight": 240, "quip": 160}


def now() -> datetime:
    """Read the guild clock once per scheduling decision."""
    return datetime.now(CENTRAL)


def deadline(week: date) -> datetime:
    """Use local wall time even on weeks that change daylight saving time."""
    return datetime.combine(week, time(18), CENTRAL)


def current_week() -> date:
    """Return the Monday of the most recent press deadline."""
    local = now()
    monday = local.date() - timedelta(days=local.weekday())
    return monday if local >= deadline(monday) else monday - WEEK


def _open(week: date) -> bool:
    return week == current_week() and now().date() < week + WEEK


def _insert(session: AsyncSession, model: type) -> Insert:
    insert = sqlite_insert if session.get_bind().dialect.name == "sqlite" else pg_insert
    return insert(model).on_conflict_do_nothing()


async def _edition(session: AsyncSession, week: date) -> HeraldEdition:
    """Lock only the issue being prepared, not the roster or event tables."""
    await session.execute(_insert(session, HeraldEdition).values(week=week))
    return (await session.scalars(select(HeraldEdition).where(HeraldEdition.week == week).with_for_update())).one()


async def latest_issue(session: AsyncSession) -> dict[str, Any] | None:
    """Return only a sealed issue to the game export."""
    return await session.scalar(
        select(HeraldEdition.issue)
        .where(HeraldEdition.solution.is_not(None))
        .order_by(HeraldEdition.week.desc())
        .limit(1)
    )


async def read(session: AsyncSession, week: date | None) -> Newspaper:
    """Read the public snapshot without joining drafts or answers."""
    archive = [
        IndexEntry(week=day, headline=headline)
        for day, headline in await session.execute(
            select(HeraldEdition.week, HeraldEdition.issue["headline"].as_string())
            .where(HeraldEdition.solution.is_not(None))
            .order_by(HeraldEdition.week.desc())
        )
    ]
    raw = (
        await latest_issue(session)
        if week is None
        else await session.scalar(
            select(HeraldEdition.issue).where(HeraldEdition.week == week, HeraldEdition.solution.is_not(None))
        )
    )
    if week is not None and not raw:
        msg = "No published issue for this week."
        raise NotFoundException(msg)
    issue = Issue.model_validate(raw) if raw else None
    return Newspaper(
        issue=issue, archive=archive, open_for_entries=bool(issue and _open(issue.week)), library=list(MACROS)
    )


async def ingest(session: AsyncSession, changes: list[Change]) -> None:
    """Keep distinct changes from repeat polls of the same source."""
    if not changes:
        return
    rows = []
    for change in changes:
        key = f"{change.url}\n{change.category}\n{change.text}".encode()
        rows.append(
            {
                "fingerprint": hashlib.sha256(key).hexdigest(),
                "url": str(change.url),
                "category": change.category,
                "text": change.text,
                "published_at": change.published_at,
            }
        )
    await session.execute(_insert(session, HeraldChange).values(rows))


async def _changes(session: AsyncSession, start: datetime, end: datetime) -> list[Section]:
    notes: dict[str, list[Line]] = defaultdict(list)
    rows = await session.scalars(
        select(HeraldChange)
        .where(HeraldChange.published_at >= start, HeraldChange.published_at < end)
        .order_by(HeraldChange.published_at.desc(), HeraldChange.id)
    )
    for row in rows:
        notes[row.category].append(Line(text=row.text, url=row.url))
    return [
        Section(title=name, lines=notes[name])
        for name in ("Professions", "Classes", "Raids", "Dungeons", "Blue posts")
        if notes[name]
    ]


async def _contributions(session: AsyncSession, week: date) -> list[Contribution]:
    rows = await session.execute(
        select(HeraldEntry, Member)
        .join(Member)
        .where(
            HeraldEntry.week == week - WEEK,
            HeraldEntry.featured.is_(False),
            HeraldEntry.kind.in_(["photo", "spotlight", "quip"]),
            Member.is_guild_member.is_(True),
            Member.roster_removed_at.is_(None),
        )
        .order_by(HeraldEntry.id)
    )
    return [Contribution(id=e.id, kind=e.kind, author=m.display_name, value=e.value) for e, m in rows]


async def _results(session: AsyncSession, week: date) -> list[Line]:
    previous = await session.scalar(select(HeraldEdition).where(HeraldEdition.week == week - WEEK))
    if not previous or not previous.issue:
        return []
    lines = []
    contest = "hunt" if previous.issue["hunt"] else "quiz"
    if contest == "hunt":
        lines.append(Line(text=f"Last week's mystery location: {previous.draft['answer']}."))
    if previous.issue["prize"] and not previous.issue["hunt"]:
        contest = "giveaway"
    rows = (
        await session.execute(
            select(HeraldEntry, Member)
            .join(Member)
            .where(
                HeraldEntry.week == previous.week,
                HeraldEntry.kind == contest,
                HeraldEntry.correct.is_(True),
                Member.is_guild_member.is_(True),
                Member.roster_removed_at.is_(None),
            )
        )
    ).all()
    if rows:
        entry, member = secrets.choice(rows)
        entry.featured = True
        prize = previous.issue["prize"]
        label = {"quiz": "Trivia", "giveaway": "Prize draw", "hunt": "Lost in Azeroth"}[contest]
        lines.append(
            Line(
                text=f"{label}: {member.display_name} won {prize}."
                if prize
                else f"{label}: {member.display_name} won this week."
            )
        )
    return lines


async def _compose(
    session: AsyncSession, guild_id: int, draft: Editorial, submissions: list[Contribution], *, publish: bool
) -> tuple[Issue, int]:
    week = draft.week
    end = deadline(week)
    start = end - WEEK
    until = min(end, now()).astimezone(UTC)
    sections = await stories(session, start.astimezone(UTC), until, guild_id)
    number = (
        await session.scalar(
            select(func.count())
            .select_from(HeraldEdition)
            .where(HeraldEdition.solution.is_not(None), HeraldEdition.week < week)
        )
        or 0
    ) + 1
    index = draft.lesson_index if draft.lesson_index is not None else (number - 1) % len(LESSONS)
    lesson, quiz, solution = LESSONS[index]
    # Rotate the answer positions without changing the saved key on a retry.
    offset = number % len(quiz.choices)
    quiz = quiz.model_copy(update={"choices": quiz.choices[offset:] + quiz.choices[:offset]})
    solution = (solution - offset) % len(quiz.choices)
    general = [m for m in MACROS if m.wow_class == "General"]
    classes = [m for m in MACROS if m.wow_class != "General"]
    macros = [general[(number - 1) % len(general)], classes[(number - 1) % len(classes)]]
    cover, caption = draft.cover, draft.caption
    letters = await _results(session, week) if publish else []
    quips = []
    for item in submissions:
        if item.kind == "photo" and draft.photo_id == item.id:
            cover, caption = item.value, f"Photo by {item.author}"
        elif item.kind == "spotlight" and draft.spotlight_id == item.id:
            letters.append(Line(text=f"{item.author} writes: {item.value}"))
        elif (
            item.kind == "quip"
            and not draft.skip_tavern
            and len(quips) < TAVERN_LIMIT
            and (not draft.quip_ids or item.id in draft.quip_ids)
        ):
            # Plain text in all three readers, including WoW's pipe markup.
            text = f"{item.value} — {item.author}".replace("|", "¦").replace("@", "@\u200b")
            quips.append(Line(text=text))
        else:
            continue
        if publish:
            row = await session.get(HeraldEntry, item.id)
            if row:
                row.featured = True
    if quips:
        sections.insert(0, Section(title="Overheard at the Tavern", lines=quips))
    if letters:
        sections.append(Section(title="Readers' corner", lines=letters))
    lead = next(
        (
            s.lines[0].text
            for title in ("Boss Kills", "Milestones", "Standout Loot", "Closest Wipe")
            for s in sections
            if s.title == title and s.lines and len(s.lines[0].text) <= MAX_HEADLINE
        ),
        lesson.title,
    )
    sections.extend(await _changes(session, start.astimezone(UTC), until))
    return Issue(
        week=week,
        number=number,
        headline=draft.headline or lead,
        intro=draft.intro,
        sections=sections,
        lesson=lesson,
        macros=macros,
        quiz=quiz,
        cover=cover,
        caption=caption,
        hunt=Hunt(image=draft.image, clue=draft.clue) if draft.image else None,
        prize=draft.prize,
    ), solution


async def desk(session: AsyncSession, guild_id: int, edit: Editorial | None = None) -> Desk:
    """Preview or update next week's paper without drawing winners."""
    week = current_week() + WEEK
    if edit and (edit.week != week or (edit.lesson_index is not None and edit.lesson_index >= len(LESSONS))):
        msg = "Refresh the editor before you save."
        raise ClientException(msg)
    submissions = await _contributions(session, week)
    if edit:
        available = {s.id: s.kind for s in submissions}
        selected = [("photo", edit.photo_id), ("spotlight", edit.spotlight_id)]
        selected.extend(("quip", key) for key in edit.quip_ids)
        if any(key is not None and available.get(key) != kind for kind, key in selected):
            msg = "That entry is no longer available."
            raise ClientException(msg)
        row = await _edition(session, week)
        if row.solution is not None:
            msg = "This paper has already gone to press."
            raise ClientException(msg)
        row.draft = edit.model_dump(mode="json")
        draft = edit
    else:
        raw = await session.scalar(select(HeraldEdition.draft).where(HeraldEdition.week == week))
        draft = Editorial.model_validate(raw or {"week": week})
    preview, _ = await _compose(session, guild_id, draft, submissions, publish=False)
    return Desk(
        draft=draft, preview=preview, contributions=submissions, lessons=[lesson.title for lesson, _, _ in LESSONS]
    )


async def dispatch(session: AsyncSession, guild_id: int) -> Dispatch:
    """Seal a due issue once and return all unacknowledged deliveries."""
    week = current_week()
    # Launch immediately into the current issue, even midweek. Its Monday key
    # stays fixed across retries, restarts and the next scheduled rollover.
    issue = None
    receipt = await session.scalar(select(HeraldEdition.message_id).where(HeraldEdition.week == week))
    if not receipt:
        row = await _edition(session, week)
        if row.solution is None:
            draft = Editorial.model_validate(row.draft or {"week": week})
            issue, row.solution = await _compose(
                session, guild_id, draft, await _contributions(session, week), publish=True
            )
            row.issue = issue.model_dump(mode="json")
            await session.flush()
        elif not row.message_id:
            issue = Issue.model_validate(row.issue)
    preview = None
    if now() >= deadline(week + WEEK) - timedelta(days=1):
        upcoming = await _edition(session, week + WEEK)
        if not upcoming.preview_id:
            preview = (await desk(session, guild_id)).preview
    pending = (
        await session.execute(
            select(HeraldEdition.message_id, HeraldEdition.issue)
            .where(
                HeraldEdition.message_id.is_not(None),
                HeraldEdition.issue["revision"].as_integer() > HeraldEdition.news_revision,
            )
            .order_by(HeraldEdition.week.desc())
            .limit(1)
        )
    ).first()
    correction = Correction(message_id=pending[0], issue=Issue.model_validate(pending[1])) if pending else None
    return Dispatch(issue=issue, preview=preview, rewards=await _rewards(session), correction=correction)


async def ack(session: AsyncSession, data: Ack) -> None:
    """Keep the first receipt when the bot retries a delivery."""
    row = await session.scalar(select(HeraldEdition).where(HeraldEdition.week == data.week).with_for_update())
    if not row or (not data.preview and row.solution is None):
        raise NotFoundException
    if data.preview:
        row.preview_id = row.preview_id or data.message_id
    else:
        row.message_id = row.message_id or data.message_id
        if row.message_id == data.message_id and row.issue and data.revision == row.issue.get("revision", 1):
            row.news_revision = data.revision


def _titles(counts: dict[str, int]) -> list[str]:
    thresholds = (
        ("read", 3, "Subscriber"),
        ("read", 10, "Regular Reader"),
        ("read", 25, "Loremaster"),
        ("quiz", 5, "Scholar"),
        ("hunt", 1, "Cartographer"),
        ("spotlight", 1, "Correspondent"),
        ("photo", 1, "Guild Photographer"),
    )
    return [
        name
        for key, minimum, name in thresholds
        if counts.get(key, 0) >= minimum or (key == "spotlight" and counts.get("quip"))
    ]


async def _rewards(session: AsyncSession) -> list[Reward]:
    counts: dict[int, dict[str, int]] = defaultdict(dict)
    rows = await session.execute(
        select(Member.discord_id, HeraldEntry.kind, func.count())
        .join_from(HeraldEntry, Member)
        .where(
            Member.is_guild_member.is_(True),
            Member.roster_removed_at.is_(None),
            (HeraldEntry.kind == "read") | ((HeraldEntry.kind == "quiz") & HeraldEntry.correct) | HeraldEntry.featured,
        )
        .group_by(Member.discord_id, HeraldEntry.kind)
    )
    for discord_id, kind, total in rows:
        counts[discord_id][kind] = total
    return [Reward(discord_id=str(uid), title=title) for uid, values in counts.items() for title in _titles(values)]


async def participation(session: AsyncSession, member_id: int, week: date) -> Participation:
    """Show one member's activities and lifetime titles."""
    rows = await session.scalars(select(HeraldEntry).where(HeraldEntry.member_id == member_id))
    counts: dict[str, int] = defaultdict(int)
    entered, correct = [], []
    for row in rows:
        if row.week == week:
            entered.append(row.kind)
            if row.correct:
                correct.append(row.kind)
        if row.kind == "read" or (row.kind == "quiz" and row.correct) or row.featured:
            counts[row.kind] += 1
    return Participation(entered=entered, correct=correct, titles=_titles(counts))


async def enter(session: AsyncSession, member_id: int, entry: Entry) -> Participation:
    """Accept the first valid answer per activity, even on simultaneous requests."""
    row = await session.scalar(select(HeraldEdition).where(HeraldEdition.week == entry.week))
    if not row or not row.issue or not _open(row.week):
        msg = "This edition has closed."
        raise ClientException(msg)
    value, kind = entry.value, entry.kind
    correct = False
    if kind == "quiz":
        if value not in {str(i) for i in range(len(row.issue["quiz"]["choices"]))}:
            msg = "Select an answer."
            raise ClientException(msg)
        correct = value == str(row.solution)
    elif kind == "hunt":
        if not row.issue["hunt"] or not value or len(value) > MAX_LOCATION:
            msg = "Enter this week's mystery location."
            raise ClientException(msg)
        correct = value.casefold() == " ".join(row.draft["answer"].split()).casefold()
    elif kind == "giveaway":
        if not row.issue["prize"] or row.issue["hunt"]:
            msg = "No separate prize draw this week."
            raise ClientException(msg)
        correct = True
    elif kind == "photo":
        try:
            value = Editorial.check_image(value)
        except ValueError as error:
            msg = "Use an HTTPS image link."
            raise ClientException(msg) from error
        if not value:
            msg = "Include a photo link."
            raise ClientException(msg)
    elif kind in SUBMISSION_LIMITS and not 1 <= len(value) <= SUBMISSION_LIMITS[kind]:
        msg = f"Write 1 to {SUBMISSION_LIMITS[kind]} characters."
        raise ClientException(msg)
    await session.execute(
        _insert(session, HeraldEntry).values(
            week=row.week,
            member_id=member_id,
            kind=kind,
            value=value if kind not in {"read", "giveaway"} else "",
            correct=correct,
        )
    )
    return await participation(session, member_id, entry.week)
