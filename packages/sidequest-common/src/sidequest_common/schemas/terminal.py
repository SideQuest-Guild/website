"""The trading terminal: a member-hub feature gated on one ``WEB_PRIVATE_APPS`` entry marked ``terminal: true``.

Mirrors the private-apps contract (local://private-apps-contract.md): names, repos and keys never appear in
this schema or anywhere else in this public repo, only in ``WebSettings.PRIVATE_APPS``/the database. The
terminal's own history shards (``terminal.json.gz``, ``terminal-<n>.json.gz``) are opaque gzip JSON bytes, the
server never parses them; this schema only covers the identity/overview response at ``GET /api/terminal``.
"""

from pydantic import BaseModel, Field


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
    gathering: list[TerminalGatherPick] = Field(
        description="Every gatherable material this report knows, one entry per item."
    )
