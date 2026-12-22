"""The Herald's public edition never includes entry keys or unpublished contributions."""

from datetime import date
from typing import Literal, Self

from pydantic import AwareDatetime, BaseModel, Field, HttpUrl, field_validator, model_validator

TAVERN_LIMIT = 4


class Line(BaseModel):
    """A short news item with an optional source."""

    text: str
    url: str = ""


class Section(BaseModel):
    """One column of related stories."""

    title: str
    lines: list[Line]


class Lesson(BaseModel):
    """This week's practical lesson and a tip."""

    title: str
    body: list[str]
    tip: str


class Macro(BaseModel):
    """A general or class-specific macro with instructions."""

    wow_class: str
    title: str
    code: str
    detail: str


class Quiz(BaseModel):
    """Question and choices without the solution."""

    question: str
    choices: list[str]


class Hunt(BaseModel):
    """A mystery location to identify from the picture."""

    image: str
    clue: str


class Issue(BaseModel):
    """A single edition, suitable for public distribution."""

    week: date
    number: int
    revision: int = 1
    headline: str
    intro: str
    sections: list[Section]
    lesson: Lesson
    macros: list[Macro]
    quiz: Quiz
    hunt: Hunt | None = None
    prize: str = ""
    cover: str = ""
    caption: str = ""


class IndexEntry(BaseModel):
    """A link to an archived paper."""

    week: date
    headline: str


class Newspaper(BaseModel):
    """The selected issue, published archive and macro library."""

    issue: Issue | None
    archive: list[IndexEntry]
    open_for_entries: bool
    library: list[Macro]


class Change(BaseModel):
    """A dated change from the Forever feed."""

    category: Literal["Professions", "Classes", "Raids", "Dungeons", "Blue posts"]
    text: str = Field(min_length=1, max_length=300)
    url: HttpUrl
    published_at: AwareDatetime

    @field_validator("url")
    @classmethod
    def require_https(cls, value: HttpUrl) -> HttpUrl:
        """Accept only secure links without embedded credentials."""
        if value.scheme != "https" or value.username or value.password:
            msg = "Use an HTTPS source."
            raise ValueError(msg)
        return value


class Changes(BaseModel):
    """One batch of source notes from the Discord bot."""

    changes: list[Change] = Field(max_length=500)


class Ack(BaseModel):
    """Delivery receipt for a Discord post."""

    week: date
    preview: bool
    message_id: str = Field(pattern=r"^\d{1,20}$")
    revision: int = Field(default=1, ge=1)


class Reward(BaseModel):
    """A member's earned cosmetic title."""

    discord_id: str
    title: str


class Correction(BaseModel):
    """Edit an existing announcement, never send a second copy."""

    message_id: str
    issue: Issue


class Dispatch(BaseModel):
    """The pending News post, officer preview and reader titles."""

    issue: Issue | None
    preview: Issue | None
    rewards: list[Reward]
    correction: Correction | None = None


class Editorial(BaseModel, str_strip_whitespace=True):
    """Officer choices and private hunt solution for next Monday."""

    week: date
    headline: str = Field(default="", max_length=95)
    intro: str = Field(default="", max_length=320)
    lesson_index: int | None = Field(default=None, ge=0)
    cover: str = Field(default="", max_length=600)
    caption: str = Field(default="", max_length=120)
    image: str = Field(default="", max_length=600)
    clue: str = Field(default="", max_length=150)
    answer: str = Field(default="", max_length=90)
    prize: str = Field(default="", max_length=100)
    spotlight_id: int | None = None
    photo_id: int | None = None
    quip_ids: list[int] = Field(default_factory=list, max_length=TAVERN_LIMIT)
    skip_tavern: bool = False

    @field_validator("cover", "image")
    @classmethod
    def check_image(cls, value: str) -> str:
        """Check a submitted photo before an officer can feature it."""
        if value:
            return str(Change.require_https(HttpUrl(value)))
        return value

    @model_validator(mode="after")
    def complete_hunt(self) -> Self:
        """Require all three parts or omit the hunt entirely."""
        if any((self.image, self.clue, self.answer)) and not all((self.image, self.clue, self.answer)):
            msg = "Include a photo, clue and answer for the hunt."
            raise ValueError(msg)
        return self


class Entry(BaseModel, str_strip_whitespace=True):
    """A member's answer, contribution or read receipt."""

    week: date
    kind: Literal["read", "quiz", "hunt", "spotlight", "photo", "giveaway", "quip"]
    value: str = Field(default="", max_length=600)

    @field_validator("value")
    @classmethod
    def clean_value(cls, value: str) -> str:
        """Normalize whitespace in answers and letters."""
        return " ".join(value.split())


class Participation(BaseModel):
    """Activities, results and titles for the signed-in member."""

    entered: list[str]
    correct: list[str]
    titles: list[str]


class Contribution(BaseModel):
    """A reader submission for officer review."""

    id: int
    kind: str
    author: str
    value: str


class Desk(BaseModel):
    """Private draft, preview, lesson choices and reader submissions."""

    draft: Editorial
    preview: Issue
    contributions: list[Contribution]
    lessons: list[str]
