"""The trading terminal: a member-hub feature gated on one ``WEB_PRIVATE_APPS`` entry marked ``terminal: true``.

Mirrors the private-apps contract (local://private-apps-contract.md): names, repos and keys never appear in
this schema or anywhere else in this public repo, only in ``WebSettings.PRIVATE_APPS``/the database. The
terminal serves opaque shards on GET. Sharing resolves a specific chart server-side.
"""

from typing import Literal, Self

from pydantic import BaseModel, Field, model_validator


class TerminalShare(BaseModel, extra="forbid", strict=True):
    """Select an existing terminal chart. Prices, destination and attribution are server-owned."""

    house: int = Field(gt=0, description="Auction house ID.")
    item: int | None = Field(gt=0, description="Item ID, or null for the market overview.")
    at: int = Field(gt=0, description="Snapshot timestamp in Unix seconds.")
    days: Literal[1, 7, 30, 90] = Field(description="Chart window in days.")
    metric: int = Field(ge=1, le=5, description="One-based metric column in the selected history.")
    average: bool = Field(description="Draw the seven-observation moving average.")

    @property
    def daily(self) -> bool:
        """Longer windows use the publisher's daily series."""
        return self.days in (30, 90)

    @model_validator(mode="after")
    def check_period(self) -> Self:
        """House-wide history has no daily series."""
        if self.daily and self.item is None:
            msg = "Market overview supports only 24h or 7d."
            raise ValueError(msg)
        return self


class TerminalPost(BaseModel):
    """A confirmed Discord message."""

    url: str = Field(description="Link to the bot's message in the guild market channel.")


class TerminalGatherPick(BaseModel):
    """One gatherable material's profession, skill, and zones, for the terminal's default market overview."""

    item_id: int = Field(description="The gatherable item's id.")
    profession: str = Field(description="The gathering profession: Herbalism, Mining, Skinning, Fishing, or Cloth.")
    skill: int = Field(ge=0, le=300, description="The gathering skill needed, 1-300 (0 for Cloth).")
    zones: list[str] = Field(description="Where it's gathered, most nodes first.")


class TerminalIdentity(BaseModel):
    """``GET /api/terminal``: the entitled session's identity and the default market gathering overview."""

    name: str = Field(description="The terminal app's display name.")
    member_id: int = Field(description="The signed-in member's id.")
    detected_house: int | None = Field(default=None, description="The faction house detected in your own shared scan.")
    report_house: int | None = Field(default=None, description="The house covered by the latest guild market report.")
    gathering: list[TerminalGatherPick] = Field(
        description="Every gatherable material this report knows, one entry per item."
    )
