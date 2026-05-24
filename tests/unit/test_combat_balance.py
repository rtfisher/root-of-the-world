"""Unit tests for combat/balance.py — Balance.from_dict and Balance.load."""

from __future__ import annotations

from pathlib import Path

import pytest

from rootoftheworld.combat.balance import Balance

# ---------------------------------------------------------------------------
# Balance.from_dict
# ---------------------------------------------------------------------------


class TestBalanceFromDict:
    def test_empty_dict_gives_all_defaults(self) -> None:
        b = Balance.from_dict({})
        defaults = Balance()
        assert b == defaults

    def test_override_single_field(self) -> None:
        b = Balance.from_dict({"base_damage": 50.0})
        assert b.base_damage == 50.0
        # All other fields remain at defaults.
        defaults = Balance()
        assert b.player_max_hp == defaults.player_max_hp
        assert b.chip_damage == defaults.chip_damage

    def test_override_all_fields(self) -> None:
        data = {
            "player_max_hp": 200.0,
            "base_damage": 40.0,
            "chip_damage": 8.0,
            "torch_seconds": 60.0,
            "torch_penalty_wrong": 5.0,
            "player_hp_loss_on_torch_out": 30.0,
            "speed_mult_min": 0.8,
            "speed_mult_max": 2.5,
            "elegance_min": 0.9,
            "elegance_max": 2.0,
            "combo_points_per_stage": 2,
            "finisher_multiplier": 4.0,
            "score_per_hp": 15.0,
            "score_speed_bonus": 500.0,
        }
        b = Balance.from_dict(data)
        assert b.player_max_hp == 200.0
        assert b.base_damage == 40.0
        assert b.chip_damage == 8.0
        assert b.torch_seconds == 60.0
        assert b.torch_penalty_wrong == 5.0
        assert b.player_hp_loss_on_torch_out == 30.0
        assert b.speed_mult_min == 0.8
        assert b.speed_mult_max == 2.5
        assert b.elegance_min == 0.9
        assert b.elegance_max == 2.0
        assert b.combo_points_per_stage == 2
        assert b.finisher_multiplier == 4.0
        assert b.score_per_hp == 15.0
        assert b.score_speed_bonus == 500.0

    def test_unknown_keys_are_ignored(self) -> None:
        """Extra keys in the dict must not cause errors."""
        b = Balance.from_dict({"base_damage": 99.0, "future_key": "whatever"})
        assert b.base_damage == 99.0

    def test_returns_balance_instance(self) -> None:
        assert isinstance(Balance.from_dict({}), Balance)

    def test_result_is_frozen(self) -> None:
        b = Balance.from_dict({})
        with pytest.raises((AttributeError, TypeError)):
            b.base_damage = 0.0  # type: ignore[misc]


# ---------------------------------------------------------------------------
# Balance.load
# ---------------------------------------------------------------------------


class TestBalanceLoad:
    def test_load_bundled_file_succeeds(self) -> None:
        b = Balance.load()
        assert isinstance(b, Balance)

    def test_load_bundled_matches_defaults(self) -> None:
        """The bundled balance.yaml mirrors the dataclass defaults exactly."""
        b = Balance.load()
        defaults = Balance()
        assert b == defaults

    def test_load_from_custom_path(self, tmp_path: Path) -> None:
        custom = tmp_path / "balance.yaml"
        custom.write_text("base_damage: 77.0\n", encoding="utf-8")
        b = Balance.load(custom)
        assert b.base_damage == 77.0
        # Unset fields fall back to defaults.
        assert b.player_max_hp == Balance().player_max_hp

    def test_load_empty_yaml_gives_defaults(self, tmp_path: Path) -> None:
        empty = tmp_path / "balance.yaml"
        empty.write_text("", encoding="utf-8")
        b = Balance.load(empty)
        assert b == Balance()
