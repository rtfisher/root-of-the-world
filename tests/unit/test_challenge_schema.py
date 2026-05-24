"""Unit tests for the content-schema validators (schema.py).

Tests every validate_* function for both happy paths and the most important
failure modes (missing keys, wrong types, unknown predicate types, etc.).
"""

from __future__ import annotations

from typing import Any

import pytest

from rootoftheworld.challenges.schema import (  # noqa: E402
    SchemaError,
    validate_balance,
    validate_challenge,
    validate_curses,
    validate_difficulty,
    validate_world,
)

# ---------------------------------------------------------------------------
# Helpers — minimal valid documents
# ---------------------------------------------------------------------------


def _valid_balance() -> dict[str, Any]:
    return {
        "player_max_hp": 100.0,
        "base_damage": 34.0,
        "chip_damage": 6.0,
        "torch_seconds": 45.0,
        "torch_penalty_wrong": 4.0,
        "player_hp_loss_on_torch_out": 25.0,
        "speed_mult_min": 1.0,
        "speed_mult_max": 2.0,
        "elegance_min": 1.0,
        "elegance_max": 1.5,
        "combo_points_per_stage": 1,
        "finisher_multiplier": 3.0,
        "score_per_hp": 10.0,
        "score_speed_bonus": 250.0,
    }


def _valid_challenge() -> dict[str, Any]:
    return {
        "id": "w1r1c1",
        "prompt_en": "List hidden files.",
        "difficulty": 1,
        "start_cwd": "/home/sojourner",
        "canonical": "ls -a",
        "hint": "Use -a.",
        "required_tokens": [{"kind": "flag", "value": "-a", "description": "use -a"}],
        "setup": {"/": {"home": {"sojourner": {"notes.txt": "hi", ".secret": "hush"}}}},
        "goal": {"type": "stdout_contains_all", "items": [".secret", "notes.txt"]},
    }


def _valid_world() -> dict[str, Any]:
    return {
        "id": "world1",
        "index": 1,
        "name": "The Hamlet of Home",
        "intro_text": "Welcome.",
        "theme": "cozy",
        "rooms": [
            {
                "id": "w1r1",
                "name": "The Crooked Cottage",
                "description": "A cottage.",
                "enemy": {
                    "id": "dust_mote",
                    "name": "The Dust-Mote",
                    "max_hp": 100,
                    "is_boss": False,
                    "ascii_art": "(~)",
                    "intro_text": "A mote stirs.",
                    "defeat_text": "The dust settles.",
                    "taunts": ["You cannot see me."],
                    "challenges": [_valid_challenge()],
                },
            }
        ],
    }


def _valid_curses() -> dict[str, Any]:
    return {
        "curses": [
            {"id": "fork_bomb", "pattern": r":\(\)\{", "name": "Spawn", "kind": "curse"},
        ]
    }


def _valid_difficulty() -> dict[str, Any]:
    return {
        "beginner": {
            "torch_multiplier": 1.5,
            "enemy_hp_multiplier": 0.75,
            "player_damage_multiplier": 0.6,
            "hint_after_chips": 1,
            "verbose_feedback": True,
        },
        "medium": {
            "torch_multiplier": 1.0,
            "enemy_hp_multiplier": 1.0,
            "player_damage_multiplier": 1.0,
            "hint_after_chips": 2,
            "verbose_feedback": True,
        },
        "hard": {
            "torch_multiplier": 0.7,
            "enemy_hp_multiplier": 1.25,
            "player_damage_multiplier": 1.4,
            "hint_after_chips": 4,
            "verbose_feedback": False,
        },
    }


# ---------------------------------------------------------------------------
# validate_balance
# ---------------------------------------------------------------------------


class TestValidateBalance:
    def test_valid_balance_passes(self) -> None:
        validate_balance(_valid_balance())  # must not raise

    def test_missing_key_raises(self) -> None:
        data = _valid_balance()
        del data["base_damage"]
        with pytest.raises(SchemaError, match="base_damage"):
            validate_balance(data)

    def test_wrong_type_raises(self) -> None:
        data = _valid_balance()
        data["torch_seconds"] = "not a number"  # type: ignore[assignment]
        with pytest.raises(SchemaError, match="torch_seconds"):
            validate_balance(data)

    def test_elegance_min_exceeds_max_raises(self) -> None:
        data = _valid_balance()
        data["elegance_min"] = 2.0
        data["elegance_max"] = 1.0
        with pytest.raises(SchemaError, match="elegance"):
            validate_balance(data)

    def test_speed_mult_min_exceeds_max_raises(self) -> None:
        data = _valid_balance()
        data["speed_mult_min"] = 3.0
        data["speed_mult_max"] = 2.0
        with pytest.raises(SchemaError, match="speed_mult"):
            validate_balance(data)

    def test_zero_base_damage_raises(self) -> None:
        data = _valid_balance()
        data["base_damage"] = 0.0
        with pytest.raises(SchemaError, match="base_damage"):
            validate_balance(data)

    def test_not_a_dict_raises(self) -> None:
        with pytest.raises(SchemaError):
            validate_balance([])  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# validate_curses
# ---------------------------------------------------------------------------


class TestValidateCurses:
    def test_valid_curses_passes(self) -> None:
        validate_curses(_valid_curses())

    def test_missing_top_level_key_raises(self) -> None:
        with pytest.raises(SchemaError, match="curses"):
            validate_curses({})

    def test_curses_not_list_raises(self) -> None:
        with pytest.raises(SchemaError):
            validate_curses({"curses": "not a list"})

    def test_entry_missing_id_raises(self) -> None:
        data = {"curses": [{"pattern": ".*"}]}
        with pytest.raises(SchemaError, match="id"):
            validate_curses(data)

    def test_entry_missing_pattern_raises(self) -> None:
        data = {"curses": [{"id": "c1"}]}
        with pytest.raises(SchemaError, match="pattern"):
            validate_curses(data)

    def test_multiple_curses_all_checked(self) -> None:
        data: dict[str, Any] = {
            "curses": [
                {"id": "c1", "pattern": ".*"},
                {"id": "c2"},  # missing pattern
            ]
        }
        with pytest.raises(SchemaError, match="pattern"):
            validate_curses(data)


# ---------------------------------------------------------------------------
# validate_challenge
# ---------------------------------------------------------------------------


class TestValidateChallenge:
    def test_valid_challenge_passes(self) -> None:
        validate_challenge(_valid_challenge())

    def test_missing_id_raises(self) -> None:
        data = _valid_challenge()
        del data["id"]
        with pytest.raises(SchemaError, match="id"):
            validate_challenge(data)

    def test_missing_prompt_raises(self) -> None:
        data = _valid_challenge()
        del data["prompt_en"]
        with pytest.raises(SchemaError, match="prompt_en"):
            validate_challenge(data)

    def test_missing_goal_raises(self) -> None:
        data = _valid_challenge()
        del data["goal"]
        with pytest.raises(SchemaError, match="goal"):
            validate_challenge(data)

    def test_missing_setup_raises(self) -> None:
        data = _valid_challenge()
        del data["setup"]
        with pytest.raises(SchemaError, match="setup"):
            validate_challenge(data)

    def test_bad_difficulty_raises(self) -> None:
        data = _valid_challenge()
        data["difficulty"] = 6
        with pytest.raises(SchemaError, match="difficulty"):
            validate_challenge(data)

    def test_difficulty_zero_raises(self) -> None:
        data = _valid_challenge()
        data["difficulty"] = 0
        with pytest.raises(SchemaError, match="difficulty"):
            validate_challenge(data)

    def test_unknown_goal_type_raises(self) -> None:
        data = _valid_challenge()
        data["goal"] = {"type": "not_real"}
        with pytest.raises(SchemaError, match="not_real"):
            validate_challenge(data)

    def test_goal_missing_type_raises(self) -> None:
        data = _valid_challenge()
        data["goal"] = {"items": ["x"]}
        with pytest.raises(SchemaError, match="type"):
            validate_challenge(data)

    def test_bad_token_kind_raises(self) -> None:
        data = _valid_challenge()
        data["required_tokens"] = [{"kind": "invalid_kind"}]
        with pytest.raises(SchemaError, match="token kind"):
            validate_challenge(data)

    @pytest.mark.parametrize("kind", ["flag", "pipe", "min_stages", "command", "substring"])
    def test_all_valid_token_kinds_pass(self, kind: str) -> None:
        data = _valid_challenge()
        data["required_tokens"] = [{"kind": kind, "value": "x", "description": "ok"}]
        validate_challenge(data)  # must not raise

    def test_all_of_combinator_validated(self) -> None:
        data = _valid_challenge()
        data["goal"] = {
            "type": "all_of",
            "goals": [
                {"type": "exit_code_is", "code": 0},
                {"type": "stdout_contains", "substring": "x"},
            ],
        }
        validate_challenge(data)

    def test_all_of_missing_goals_raises(self) -> None:
        data = _valid_challenge()
        data["goal"] = {"type": "all_of"}
        with pytest.raises(SchemaError, match="goals"):
            validate_challenge(data)

    def test_negate_combinator_validated(self) -> None:
        data = _valid_challenge()
        data["goal"] = {"type": "negate", "goal": {"type": "exit_code_is", "code": 1}}
        validate_challenge(data)

    def test_negate_missing_goal_raises(self) -> None:
        data = _valid_challenge()
        data["goal"] = {"type": "negate"}
        with pytest.raises(SchemaError, match="goal"):
            validate_challenge(data)

    def test_nested_unknown_goal_type_raises(self) -> None:
        data = _valid_challenge()
        data["goal"] = {
            "type": "all_of",
            "goals": [{"type": "bogus_type"}],
        }
        with pytest.raises(SchemaError, match="bogus_type"):
            validate_challenge(data)

    def test_is_finisher_accepted(self) -> None:
        data = _valid_challenge()
        data["is_finisher"] = True
        data["finisher_min_stages"] = 3
        validate_challenge(data)

    def test_symlink_setup_accepted(self) -> None:
        data = _valid_challenge()
        data["setup"] = {
            "/": {
                "home": {
                    "sojourner": {
                        "link": {"type": "symlink", "target": "notes.txt"},
                        "notes.txt": "hello",
                    }
                }
            }
        }
        validate_challenge(data)

    def test_process_setup_accepted(self) -> None:
        data = _valid_challenge()
        data["setup"] = {
            "/": {
                "proc": {
                    "4912": {
                        "type": "process",
                        "pid": 4912,
                        "command": "daemon-dragon",
                    }
                }
            }
        }
        validate_challenge(data)


# ---------------------------------------------------------------------------
# validate_difficulty
# ---------------------------------------------------------------------------


class TestValidateDifficulty:
    def test_valid_difficulty_passes(self) -> None:
        validate_difficulty(_valid_difficulty())

    def test_missing_level_raises(self) -> None:
        data = _valid_difficulty()
        del data["beginner"]
        with pytest.raises(SchemaError, match="beginner"):
            validate_difficulty(data)

    def test_missing_profile_key_raises(self) -> None:
        data = _valid_difficulty()
        del data["medium"]["torch_multiplier"]
        with pytest.raises(SchemaError, match="torch_multiplier"):
            validate_difficulty(data)

    def test_not_a_dict_raises(self) -> None:
        with pytest.raises(SchemaError):
            validate_difficulty("not a dict")  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# validate_world
# ---------------------------------------------------------------------------


class TestValidateWorld:
    def test_valid_world_passes(self) -> None:
        validate_world(_valid_world())

    def test_missing_id_raises(self) -> None:
        data = _valid_world()
        del data["id"]
        with pytest.raises(SchemaError, match="id"):
            validate_world(data)

    def test_missing_rooms_raises(self) -> None:
        data = _valid_world()
        del data["rooms"]
        with pytest.raises(SchemaError, match="rooms"):
            validate_world(data)

    def test_missing_index_raises(self) -> None:
        data = _valid_world()
        del data["index"]
        with pytest.raises(SchemaError, match="index"):
            validate_world(data)

    def test_rooms_not_list_raises(self) -> None:
        data = _valid_world()
        data["rooms"] = "not a list"
        with pytest.raises(SchemaError):
            validate_world(data)

    def test_room_missing_enemy_raises(self) -> None:
        data = _valid_world()
        del data["rooms"][0]["enemy"]
        with pytest.raises(SchemaError, match="enemy"):
            validate_world(data)

    def test_enemy_bad_challenge_raises(self) -> None:
        data = _valid_world()
        bad_challenge = _valid_challenge()
        del bad_challenge["goal"]
        data["rooms"][0]["enemy"]["challenges"] = [bad_challenge]
        with pytest.raises(SchemaError, match="goal"):
            validate_world(data)

    def test_optional_world_keys_accepted(self) -> None:
        data = _valid_world()
        data["optional"] = True
        data["unlock_after"] = "world4"
        validate_world(data)

    def test_valid_resolution_accepted(self) -> None:
        data = _valid_world()
        data["rooms"][0]["enemy"]["resolution"] = "redemption"
        validate_world(data)

    def test_invalid_resolution_raises(self) -> None:
        data = _valid_world()
        data["rooms"][0]["enemy"]["resolution"] = "invalid_value"
        with pytest.raises(SchemaError, match="resolution"):
            validate_world(data)

    def test_enemy_missing_max_hp_raises(self) -> None:
        data = _valid_world()
        del data["rooms"][0]["enemy"]["max_hp"]
        with pytest.raises(SchemaError, match="max_hp"):
            validate_world(data)
