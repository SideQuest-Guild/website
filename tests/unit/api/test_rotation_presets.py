"""WoWSims alternatives must fit the live tree and work with the player's rotation."""

from sidequest_api.domain.pulls.rotation_presets import talent_presets
from sidequest_common.schemas import ClassTalents, TalentNode, TalentTreeSchema, WowClass


def test_same_tree_presets_accept_missing_final_tree_and_reject_stale_builds(tmp_path):
    trees = [
        TalentTreeSchema(
            spec_id=i,
            name=name,
            icon_url=None,
            nodes=[
                TalentNode(
                    id=100 * i + j,
                    row=1 + j // 4,
                    col=j % 4 + 1,
                    max_rank=5,
                    talent_id=j,
                    name=f"Node {j}",
                    ranks=[],
                    requires=None,
                )
                for j in range(8)
            ],
        )
        for i, name in enumerate(("Assassination", "Combat", "Subtlety"), start=1)
    ]
    catalog = ClassTalents(wow_class=WowClass("rogue"), trees=trees)
    (tmp_path / "presets.ts").write_text(
        """
        {name: 'Opener', data: SavedTalents.create({talentsString: '5555-5555551'})};
        makePresetTalents('Different spec', SavedTalents.create({ talentsString: '5555551-5555' }));
        makePresetTalents('Unspent', SavedTalents.create({ talentsString: '5555-555555' }));
        makePresetTalents('Overrank', SavedTalents.create({ talentsString: '5555-655555' }));
        makePresetTalents('Tied', SavedTalents.create({ talentsString: '55555-55555-1' }));
        makePresetTalents('Race Skyborne', SavedTalents.create({ talentsString: '555-55555551' }));
        """
    )
    (tmp_path / "builds").mkdir()
    (tmp_path / "builds" / "swords.siml").write_text('siml 1\ntalents "5551-5555555"\n')
    assert talent_presets(tmp_path, catalog, trees[1], "555500-5555551-") == [
        ("WoWSims: Opener", "5555-5555551-"),
        ("WoWSims: Swords", "5551-5555555-"),
    ]
