"""The Gargul export: the string its soft-reserves window imports, and who may copy it."""

import base64
import json
import zlib

from litestar.testing import AsyncTestClient

from tests.unit.api.fake_battlenet import battlenet, forget_battlenet_state
from tests.unit.api.test_softres import (
    DREAMPIERCER,
    SEED_OF_ETERNITY,
    SEED_OF_UNREASON,
    _create_sheet,
    new_softres_app,
    softres_client,
)

__all__ = ("battlenet", "forget_battlenet_state", "new_softres_app", "softres_client")  # fixtures, used by name


def _decode(payload: str) -> dict:
    assert "," not in payload  # Gargul reads anything with a comma as CSV.
    return json.loads(zlib.decompress(base64.b64decode(payload)))


async def test_export_carries_reserves_hard_reserves_and_the_sheet_link(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    sheet = await _create_sheet(
        softres_client, discord_state, discord_id=9701, allow_double=True, hard_reserves=[SEED_OF_ETERNITY]
    )
    path = f"/api/softres/{sheet['code']}"
    for body in (
        {"character": "Thal Windrunner", "wow_class": "hunter", "items": [DREAMPIERCER, DREAMPIERCER], "note": "MM"},
        {"character": "Nox", "wow_class": None, "items": [SEED_OF_UNREASON]},
    ):
        assert (await softres_client.post(f"{path}/entries", json=body)).status_code == 201

    data = _decode((await softres_client.get(f"{path}/gargul")).json()["payload"])

    assert data["metadata"]["id"] == sheet["code"]
    assert data["metadata"]["url"] == f"http://localhost:8000/softres/sheet/?id={sheet['code']}"
    assert data["metadata"]["hidden"] is False
    assert [(e["name"], e["class"], e["note"], [i["id"] for i in e["items"]]) for e in data["softreserves"]] == [
        ("Thal Windrunner", "hunter", "MM", [DREAMPIERCER, DREAMPIERCER]),
        ("Nox", "", "", [SEED_OF_UNREASON]),
    ]
    assert [item["id"] for item in data["hardreserves"]] == [SEED_OF_ETERNITY]


async def test_a_sheet_without_hard_reserves_still_sends_the_list(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9702)
    data = _decode((await softres_client.get(f"/api/softres/{sheet['code']}/gargul")).json()["payload"])
    assert data["hardreserves"] == []
    assert data["softreserves"] == []


async def test_hidden_reserves_reach_other_viewers_only_after_the_lock(
    softres_client: AsyncTestClient, new_softres_app, discord_state: dict
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9703, hide_reserves=True)
    path = f"/api/softres/{sheet['code']}"
    async with AsyncTestClient(app=new_softres_app()) as visitor:
        assert (await visitor.get(f"{path}/gargul")).status_code == 403
        manager = await softres_client.get(f"{path}/gargul")
        assert _decode(manager.json()["payload"])["metadata"]["hidden"] is True
        assert (await softres_client.patch(path, json={"locked": True})).status_code == 200
        assert (await visitor.get(f"{path}/gargul")).status_code == 200


async def test_unknown_sheet_is_404(softres_client: AsyncTestClient) -> None:
    assert (await softres_client.get("/api/softres/nope0000/gargul")).status_code == 404
