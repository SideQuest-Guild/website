"""Warcraft Logs percentiles, as the site shows them."""

from typing import Literal

from pydantic import BaseModel, Field


class PullParse(BaseModel):
    """One player on a pull, against everyone of their spec on Warcraft Logs."""

    unit: int = Field(description="Index into the pull's units.")
    slug: str = Field(description="The character's slug. Indexes change from pull to pull, this doesn't.")
    metric: Literal["dps", "hps"]
    url: str = Field(description="The character's page on Warcraft Logs.")
    this_kill: float | None = Field(description="Percentile of this very kill, when it was uploaded there.")
    best: float | None = Field(description="Their best percentile on this boss.")
    kills: int = Field(description="Their ranked kills of this boss.")


class BossParse(BaseModel):
    """A character's record on one boss."""

    encounter_id: int
    name: str
    best: float = Field(description="Their best percentile.")
    median: float | None
    kills: int
    amount: float = Field(description="Damage or healing per second in the best kill.")
    spec: str | None


class RaidParses(BaseModel):
    """A character's record in one raid."""

    name: str
    metric: Literal["dps", "hps"]
    average: float | None
    bosses: list[BossParse]


class CharacterParses(BaseModel):
    """Every raid a character has a ranked kill in."""

    url: str | None = Field(description="Their page on Warcraft Logs, or null if they aren't there.")
    raids: list[RaidParses]
