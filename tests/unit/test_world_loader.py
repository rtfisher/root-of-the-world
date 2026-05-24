"""Unit tests for worlds/loader.py.

All tests use synthetic YAML written to ``tmp_path``; the bundled
``content/worlds/`` directory is never touched (the content-author agent owns
it and it may not exist yet at test time).
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from rootoftheworld.challenges.schema import SchemaError
from rootoftheworld.combat.enemy import EncounterResolution, Enemy
from rootoftheworld.worlds.loader import content_dir, load_campaign
from rootoftheworld.worlds.model import Campaign, Room, World

# ---------------------------------------------------------------------------
# YAML helpers
# ---------------------------------------------------------------------------

# A minimal valid challenge block reused across all world fixtures.
_MINIMAL_CHALLENGE: dict = {
    "id": "c1",
    "prompt_en": "List the files.",
    "difficulty": 1,
    "start_cwd": "/home/sojourner",
    "canonical": "ls",
    "setup": {"/": {"home": {"sojourner": {"notes.txt": "hi"}}}},
    "goal": {"type": "exit_code_is", "code": 0},
}

# A minimal valid enemy block.
_MINIMAL_ENEMY: dict = {
    "id": "dust_mote",
    "name": "The Dust-Mote",
    "max_hp": 50,
    "is_boss": False,
    "ascii_art": "(~)",
    "intro_text": "A grey corruption stirs.",
    "defeat_text": "Dust settles.",
    "taunts": ["You cannot see me."],
    "challenges": [_MINIMAL_CHALLENGE],
}

# A minimal valid room block.
_MINIMAL_ROOM: dict = {
    "id": "w1r1",
    "name": "The Crooked Cottage",
    "description": "A cottage of dust.",
    "enemy": _MINIMAL_ENEMY,
}


def _make_world_data(
    *,
    world_id: str = "world1",
    index: int = 1,
    name: str = "The Hamlet of Home",
    theme: str = "cozy",
    intro_text: str = "Welcome.",
    outro_text: str | None = None,
    rooms: list[dict] | None = None,
    optional: bool = False,
    unlock_after: str | None = None,
) -> dict:
    """Build a minimal world data mapping for use in YAML fixtures."""
    import copy

    data: dict = {
        "id": world_id,
        "index": index,
        "name": name,
        "theme": theme,
        "intro_text": intro_text,
        "rooms": copy.deepcopy(rooms) if rooms is not None else [dict(_MINIMAL_ROOM)],
    }
    if outro_text is not None:
        data["outro_text"] = outro_text
    if optional:
        data["optional"] = optional
    if unlock_after is not None:
        data["unlock_after"] = unlock_after
    return data


def _write_world(tmp_path: Path, filename: str, data: dict) -> Path:
    """Serialise ``data`` to a YAML file under ``tmp_path`` and return the path."""
    p = tmp_path / filename
    p.write_text(yaml.dump(data), encoding="utf-8")
    return p


# ---------------------------------------------------------------------------
# 1. Minimal one-world / one-room load
# ---------------------------------------------------------------------------


class TestMinimalLoad:
    def test_returns_campaign_instance(self, tmp_path: Path) -> None:
        _write_world(tmp_path, "world1.yaml", _make_world_data())
        campaign = load_campaign(tmp_path)
        assert isinstance(campaign, Campaign)

    def test_one_world_in_campaign(self, tmp_path: Path) -> None:
        _write_world(tmp_path, "world1.yaml", _make_world_data())
        campaign = load_campaign(tmp_path)
        assert len(campaign.worlds) == 1

    def test_world_fields(self, tmp_path: Path) -> None:
        _write_world(tmp_path, "world1.yaml", _make_world_data())
        campaign = load_campaign(tmp_path)
        world = campaign.worlds[0]
        assert isinstance(world, World)
        assert world.id == "world1"
        assert world.index == 1
        assert world.name == "The Hamlet of Home"
        assert world.theme == "cozy"
        assert world.intro_text == "Welcome."

    def test_room_fields(self, tmp_path: Path) -> None:
        _write_world(tmp_path, "world1.yaml", _make_world_data())
        campaign = load_campaign(tmp_path)
        room = campaign.worlds[0].rooms[0]
        assert isinstance(room, Room)
        assert room.id == "w1r1"
        assert room.name == "The Crooked Cottage"
        assert room.description == "A cottage of dust."

    def test_enemy_fields(self, tmp_path: Path) -> None:
        _write_world(tmp_path, "world1.yaml", _make_world_data())
        campaign = load_campaign(tmp_path)
        enemy = campaign.worlds[0].rooms[0].enemy
        assert isinstance(enemy, Enemy)
        assert enemy.id == "dust_mote"
        assert enemy.name == "The Dust-Mote"
        assert enemy.max_hp == 50.0

    def test_single_room_becomes_boss_room_by_convention(self, tmp_path: Path) -> None:
        """The sole room of a world must be treated as the boss room by convention."""
        _write_world(tmp_path, "world1.yaml", _make_world_data())
        campaign = load_campaign(tmp_path)
        assert campaign.worlds[0].rooms[-1].is_boss_room is True

    def test_challenge_loaded_in_enemy(self, tmp_path: Path) -> None:
        _write_world(tmp_path, "world1.yaml", _make_world_data())
        campaign = load_campaign(tmp_path)
        challenges = campaign.worlds[0].rooms[0].enemy.challenges
        assert len(challenges) == 1
        assert challenges[0].id == "c1"
        assert challenges[0].prompt_en == "List the files."

    def test_empty_worlds_dir_produces_empty_campaign(self, tmp_path: Path) -> None:
        """A directory with no YAML files produces a Campaign with no worlds."""
        campaign = load_campaign(tmp_path)
        assert campaign.worlds == []


# ---------------------------------------------------------------------------
# 2. Multiple worlds sorted by index
# ---------------------------------------------------------------------------


class TestWorldSorting:
    def test_two_worlds_sorted_by_index(self, tmp_path: Path) -> None:
        # Write second world first (lexically) to confirm sort is by index, not filename.
        _write_world(tmp_path, "world2.yaml", _make_world_data(world_id="world2", index=2))
        _write_world(tmp_path, "world1.yaml", _make_world_data(world_id="world1", index=1))
        campaign = load_campaign(tmp_path)
        assert campaign.worlds[0].id == "world1"
        assert campaign.worlds[1].id == "world2"

    def test_four_worlds_sorted(self, tmp_path: Path) -> None:
        for i in [3, 1, 4, 2]:
            _write_world(
                tmp_path,
                f"world{i}.yaml",
                _make_world_data(world_id=f"world{i}", index=i),
            )
        campaign = load_campaign(tmp_path)
        assert [w.index for w in campaign.worlds] == [1, 2, 3, 4]

    def test_world_method_returns_by_1_based_index(self, tmp_path: Path) -> None:
        for i in [2, 1]:
            _write_world(
                tmp_path,
                f"world{i}.yaml",
                _make_world_data(world_id=f"world{i}", index=i),
            )
        campaign = load_campaign(tmp_path)
        assert campaign.world(1).id == "world1"
        assert campaign.world(2).id == "world2"


# ---------------------------------------------------------------------------
# 3. Optional worlds / campaign_worlds / optional_worlds
# ---------------------------------------------------------------------------


class TestOptionalWorlds:
    def _write_campaign_plus_optional(self, tmp_path: Path) -> Campaign:
        """Helper: write two campaign worlds and one optional post-game world."""
        for i in [1, 2]:
            _write_world(
                tmp_path,
                f"world{i}.yaml",
                _make_world_data(world_id=f"world{i}", index=i),
            )
        _write_world(
            tmp_path,
            "sundered_sanctum.yaml",
            _make_world_data(
                world_id="sundered_sanctum",
                index=5,
                name="The Sundered Sanctum",
                optional=True,
                unlock_after="world2",
            ),
        )
        return load_campaign(tmp_path)

    def test_optional_world_in_optional_worlds(self, tmp_path: Path) -> None:
        campaign = self._write_campaign_plus_optional(tmp_path)
        optional = campaign.optional_worlds
        assert len(optional) == 1
        assert optional[0].id == "sundered_sanctum"

    def test_optional_world_excluded_from_campaign_worlds(self, tmp_path: Path) -> None:
        campaign = self._write_campaign_plus_optional(tmp_path)
        ids = [w.id for w in campaign.campaign_worlds]
        assert "sundered_sanctum" not in ids

    def test_campaign_worlds_contains_non_optional(self, tmp_path: Path) -> None:
        campaign = self._write_campaign_plus_optional(tmp_path)
        assert len(campaign.campaign_worlds) == 2

    def test_optional_flag_set_on_world(self, tmp_path: Path) -> None:
        campaign = self._write_campaign_plus_optional(tmp_path)
        sanctum = campaign.optional_worlds[0]
        assert sanctum.optional is True

    def test_unlock_after_set_on_optional_world(self, tmp_path: Path) -> None:
        campaign = self._write_campaign_plus_optional(tmp_path)
        sanctum = campaign.optional_worlds[0]
        assert sanctum.unlock_after == "world2"

    def test_non_optional_world_has_none_unlock_after(self, tmp_path: Path) -> None:
        campaign = self._write_campaign_plus_optional(tmp_path)
        world1 = campaign.campaign_worlds[0]
        assert world1.optional is False
        assert world1.unlock_after is None


# ---------------------------------------------------------------------------
# 4. EncounterResolution parsing
# ---------------------------------------------------------------------------


class TestEncounterResolution:
    def test_default_resolution_is_defeat(self, tmp_path: Path) -> None:
        """An enemy without an explicit resolution defaults to DEFEAT."""
        _write_world(tmp_path, "world1.yaml", _make_world_data())
        campaign = load_campaign(tmp_path)
        enemy = campaign.worlds[0].rooms[0].enemy
        assert enemy.resolution is EncounterResolution.DEFEAT

    def test_explicit_defeat_resolution(self, tmp_path: Path) -> None:
        import copy

        enemy_data = copy.deepcopy(_MINIMAL_ENEMY)
        enemy_data["resolution"] = "defeat"
        room_data = {"id": "w1r1", "name": "Room", "enemy": enemy_data}
        _write_world(tmp_path, "world1.yaml", _make_world_data(rooms=[room_data]))
        campaign = load_campaign(tmp_path)
        assert campaign.worlds[0].rooms[0].enemy.resolution is EncounterResolution.DEFEAT

    def test_redemption_resolution(self, tmp_path: Path) -> None:
        """``resolution: redemption`` in YAML must yield ``EncounterResolution.REDEMPTION``."""
        import copy

        enemy_data = copy.deepcopy(_MINIMAL_ENEMY)
        enemy_data["resolution"] = "redemption"
        room_data = {"id": "w1r1", "name": "The Sanctum", "enemy": enemy_data}
        _write_world(
            tmp_path,
            "sundered_sanctum.yaml",
            _make_world_data(
                world_id="sundered_sanctum",
                index=5,
                optional=True,
                unlock_after="world4",
                rooms=[room_data],
            ),
        )
        campaign = load_campaign(tmp_path)
        enemy = campaign.optional_worlds[0].rooms[0].enemy
        assert enemy.resolution is EncounterResolution.REDEMPTION


# ---------------------------------------------------------------------------
# 5. proc_setup builds a non-empty ProcessTable
# ---------------------------------------------------------------------------


class TestProcSetup:
    def test_proc_setup_builds_non_empty_table(self, tmp_path: Path) -> None:
        """A challenge with ``proc_setup`` must produce a non-empty ProcessTable."""
        import copy

        challenge_with_procs = copy.deepcopy(_MINIMAL_CHALLENGE)
        challenge_with_procs["id"] = "c_proc"
        challenge_with_procs["proc_setup"] = [
            {"pid": 4912, "command": "daemon-dragon --spawn", "ignores": ["SIGTERM", "SIGINT"]},
            {"pid": 1031, "command": "torch-keeper"},
        ]

        enemy_data = copy.deepcopy(_MINIMAL_ENEMY)
        enemy_data["challenges"] = [challenge_with_procs]
        room_data = {"id": "w4r1", "name": "The Grove", "enemy": enemy_data}
        _write_world(
            tmp_path,
            "world4.yaml",
            _make_world_data(world_id="world4", index=4, rooms=[room_data]),
        )

        campaign = load_campaign(tmp_path)
        challenge = campaign.worlds[0].rooms[0].enemy.challenges[0]
        table = challenge.proc_setup.build()
        # Must be non-empty and contain the expected process.
        assert len(table) == 2
        dragon = table.get(4912)
        assert dragon is not None
        assert dragon.command == "daemon-dragon --spawn"

    def test_proc_setup_table_is_independent_across_builds(self, tmp_path: Path) -> None:
        """Two calls to ``proc_setup.build()`` must yield independent tables."""
        import copy

        from rootoftheworld.procs.model import Signal

        challenge_with_procs = copy.deepcopy(_MINIMAL_CHALLENGE)
        challenge_with_procs["id"] = "c_proc2"
        challenge_with_procs["proc_setup"] = [{"pid": 42, "command": "sentinel"}]

        enemy_data = copy.deepcopy(_MINIMAL_ENEMY)
        enemy_data["challenges"] = [challenge_with_procs]
        room_data = {"id": "w1r1", "name": "Room", "enemy": enemy_data}
        _write_world(tmp_path, "world1.yaml", _make_world_data(rooms=[room_data]))

        campaign = load_campaign(tmp_path)
        challenge = campaign.worlds[0].rooms[0].enemy.challenges[0]
        t1 = challenge.proc_setup.build()
        t2 = challenge.proc_setup.build()
        # Killing in t1 must not affect t2.
        t1.signal(42, Signal.SIGKILL)
        assert t2.get(42) is not None


# ---------------------------------------------------------------------------
# 6. is_boss_room: explicit vs. convention
# ---------------------------------------------------------------------------


class TestBossRoom:
    def test_explicit_is_boss_room_true(self, tmp_path: Path) -> None:
        import copy

        rooms = [
            dict(_MINIMAL_ROOM),
            {
                "id": "w1r2",
                "name": "The Boss Chamber",
                "description": "Dark.",
                "is_boss_room": True,
                "enemy": copy.deepcopy(_MINIMAL_ENEMY),
            },
        ]
        _write_world(tmp_path, "world1.yaml", _make_world_data(rooms=rooms))
        campaign = load_campaign(tmp_path)
        assert campaign.worlds[0].rooms[0].is_boss_room is False
        assert campaign.worlds[0].rooms[1].is_boss_room is True

    def test_convention_makes_last_room_boss(self, tmp_path: Path) -> None:
        """When no room has ``is_boss_room: true``, the final room is designated by convention."""
        import copy

        rooms = [
            dict(_MINIMAL_ROOM),
            {"id": "w1r2", "name": "Room 2", "enemy": copy.deepcopy(_MINIMAL_ENEMY)},
        ]
        _write_world(tmp_path, "world1.yaml", _make_world_data(rooms=rooms))
        campaign = load_campaign(tmp_path)
        world = campaign.worlds[0]
        assert world.rooms[0].is_boss_room is False
        assert world.rooms[1].is_boss_room is True

    def test_boss_room_property_returns_last_room(self, tmp_path: Path) -> None:
        _write_world(tmp_path, "world1.yaml", _make_world_data())
        campaign = load_campaign(tmp_path)
        world = campaign.worlds[0]
        assert world.boss_room is world.rooms[-1]


# ---------------------------------------------------------------------------
# 7. Schema validation failures
# ---------------------------------------------------------------------------


class TestSchemaErrors:
    def test_missing_world_id_raises(self, tmp_path: Path) -> None:
        data = _make_world_data()
        del data["id"]
        _write_world(tmp_path, "bad.yaml", data)
        with pytest.raises(SchemaError):
            load_campaign(tmp_path)

    def test_missing_world_index_raises(self, tmp_path: Path) -> None:
        data = _make_world_data()
        del data["index"]
        _write_world(tmp_path, "bad.yaml", data)
        with pytest.raises(SchemaError):
            load_campaign(tmp_path)

    def test_missing_world_name_raises(self, tmp_path: Path) -> None:
        data = _make_world_data()
        del data["name"]
        _write_world(tmp_path, "bad.yaml", data)
        with pytest.raises(SchemaError):
            load_campaign(tmp_path)

    def test_missing_world_rooms_raises(self, tmp_path: Path) -> None:
        data = _make_world_data()
        del data["rooms"]
        _write_world(tmp_path, "bad.yaml", data)
        with pytest.raises(SchemaError):
            load_campaign(tmp_path)

    def test_wrong_index_type_raises(self, tmp_path: Path) -> None:
        data = _make_world_data()
        data["index"] = "not-an-int"
        _write_world(tmp_path, "bad.yaml", data)
        with pytest.raises(SchemaError):
            load_campaign(tmp_path)

    def test_missing_enemy_max_hp_raises(self, tmp_path: Path) -> None:
        import copy

        enemy_data = copy.deepcopy(_MINIMAL_ENEMY)
        del enemy_data["max_hp"]
        room_data = {"id": "r1", "name": "Room", "enemy": enemy_data}
        data = _make_world_data(rooms=[room_data])
        _write_world(tmp_path, "bad.yaml", data)
        with pytest.raises(SchemaError):
            load_campaign(tmp_path)

    def test_missing_challenge_prompt_raises(self, tmp_path: Path) -> None:
        import copy

        challenge_data = copy.deepcopy(_MINIMAL_CHALLENGE)
        del challenge_data["prompt_en"]
        enemy_data = copy.deepcopy(_MINIMAL_ENEMY)
        enemy_data["challenges"] = [challenge_data]
        room_data = {"id": "r1", "name": "Room", "enemy": enemy_data}
        data = _make_world_data(rooms=[room_data])
        _write_world(tmp_path, "bad.yaml", data)
        with pytest.raises(SchemaError):
            load_campaign(tmp_path)

    def test_unknown_goal_type_raises(self, tmp_path: Path) -> None:
        """An unknown goal ``type`` must raise ``SchemaError`` (not KeyError)."""
        import copy

        challenge_data = copy.deepcopy(_MINIMAL_CHALLENGE)
        challenge_data["goal"] = {"type": "does_not_exist"}
        enemy_data = copy.deepcopy(_MINIMAL_ENEMY)
        enemy_data["challenges"] = [challenge_data]
        room_data = {"id": "r1", "name": "Room", "enemy": enemy_data}
        data = _make_world_data(rooms=[room_data])
        _write_world(tmp_path, "bad.yaml", data)
        with pytest.raises(SchemaError):
            load_campaign(tmp_path)

    def test_invalid_token_kind_raises(self, tmp_path: Path) -> None:
        import copy

        challenge_data = copy.deepcopy(_MINIMAL_CHALLENGE)
        challenge_data["required_tokens"] = [{"kind": "invented_kind"}]
        enemy_data = copy.deepcopy(_MINIMAL_ENEMY)
        enemy_data["challenges"] = [challenge_data]
        room_data = {"id": "r1", "name": "Room", "enemy": enemy_data}
        data = _make_world_data(rooms=[room_data])
        _write_world(tmp_path, "bad.yaml", data)
        with pytest.raises(SchemaError):
            load_campaign(tmp_path)

    def test_non_mapping_yaml_raises(self, tmp_path: Path) -> None:
        """A YAML file whose top level is not a mapping must raise ``SchemaError``."""
        p = tmp_path / "bad.yaml"
        p.write_text("- this\n- is\n- a list\n", encoding="utf-8")
        with pytest.raises(SchemaError):
            load_campaign(tmp_path)

    def test_schema_error_contains_filename(self, tmp_path: Path) -> None:
        """The error message must include the offending filename for diagnosis."""
        data = _make_world_data()
        del data["id"]
        _write_world(tmp_path, "broken_world.yaml", data)
        with pytest.raises(SchemaError, match="broken_world.yaml"):
            load_campaign(tmp_path)


# ---------------------------------------------------------------------------
# 8. Multi-challenge enemies (multiple phases)
# ---------------------------------------------------------------------------


class TestMultiPhaseEnemy:
    def test_multiple_challenges_preserved_in_order(self, tmp_path: Path) -> None:
        import copy

        c1 = copy.deepcopy(_MINIMAL_CHALLENGE)
        c1["id"] = "phase1"
        c1["prompt_en"] = "Phase one."

        c2 = copy.deepcopy(_MINIMAL_CHALLENGE)
        c2["id"] = "phase2"
        c2["prompt_en"] = "Phase two."
        c2["is_finisher"] = True
        c2["finisher_min_stages"] = 2

        enemy_data = copy.deepcopy(_MINIMAL_ENEMY)
        enemy_data["is_boss"] = True
        enemy_data["challenges"] = [c1, c2]
        room_data = {"id": "boss_room", "name": "Boss", "is_boss_room": True, "enemy": enemy_data}
        _write_world(tmp_path, "world1.yaml", _make_world_data(rooms=[room_data]))

        campaign = load_campaign(tmp_path)
        challenges = campaign.worlds[0].rooms[0].enemy.challenges
        assert len(challenges) == 2
        assert challenges[0].id == "phase1"
        assert challenges[1].id == "phase2"
        assert challenges[1].is_finisher is True
        assert challenges[1].finisher_min_stages == 2


# ---------------------------------------------------------------------------
# 9. outro_text loading
# ---------------------------------------------------------------------------


class TestOutroText:
    def test_outro_text_loaded_from_yaml(self, tmp_path: Path) -> None:
        """outro_text present in YAML is read onto the World dataclass."""
        _write_world(
            tmp_path,
            "world1.yaml",
            _make_world_data(outro_text="The dust settles."),
        )
        campaign = load_campaign(tmp_path)
        assert campaign.worlds[0].outro_text == "The dust settles."

    def test_missing_outro_text_defaults_to_empty(self, tmp_path: Path) -> None:
        """Worlds without outro_text in YAML produce an empty string, not an error."""
        _write_world(tmp_path, "world1.yaml", _make_world_data())
        campaign = load_campaign(tmp_path)
        # _make_world_data does NOT include outro_text key → defaults to "".
        assert campaign.worlds[0].outro_text == ""

    def test_campaign_worlds_1_2_3_have_nonempty_outro_text(self) -> None:
        """Each of world1, world2, world3 in the bundled content has a non-empty outro_text."""
        worlds_dir = content_dir() / "worlds"
        if not worlds_dir.exists():
            pytest.skip("Bundled content/worlds not present in this environment")
        campaign = load_campaign(worlds_dir)
        campaign_worlds = campaign.campaign_worlds
        # Worlds are sorted by index; campaign worlds 1–3 are the first three.
        ids_with_expected_outro = {"world1", "world2", "world3"}
        found = {w.id: w.outro_text for w in campaign_worlds if w.id in ids_with_expected_outro}
        for world_id, outro in found.items():
            assert (
                outro.strip()
            ), f"{world_id}.yaml has an empty outro_text — populate it in the YAML"
