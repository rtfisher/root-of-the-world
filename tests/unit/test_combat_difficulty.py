"""Unit tests for combat/difficulty.py — DifficultyProfile.from_dict and load_profiles."""

from __future__ import annotations

from pathlib import Path

import pytest

from rootoftheworld.combat.difficulty import (
    DEFAULT_PROFILES,
    Difficulty,
    DifficultyProfile,
    load_profiles,
)

# ---------------------------------------------------------------------------
# DifficultyProfile.from_dict
# ---------------------------------------------------------------------------


class TestDifficultyProfileFromDict:
    def test_empty_dict_gives_defaults(self) -> None:
        for level in Difficulty:
            profile = DifficultyProfile.from_dict(level, {})
            assert profile == DEFAULT_PROFILES[level]

    def test_override_torch_multiplier(self) -> None:
        profile = DifficultyProfile.from_dict(Difficulty.MEDIUM, {"torch_multiplier": 3.0})
        assert profile.torch_multiplier == 3.0
        # Other fields fall back to Medium defaults.
        defaults = DEFAULT_PROFILES[Difficulty.MEDIUM]
        assert profile.enemy_hp_multiplier == defaults.enemy_hp_multiplier

    def test_override_all_fields(self) -> None:
        data = {
            "torch_multiplier": 2.0,
            "enemy_hp_multiplier": 0.5,
            "player_damage_multiplier": 0.3,
            "hint_after_chips": 0,
            "verbose_feedback": False,
        }
        profile = DifficultyProfile.from_dict(Difficulty.BEGINNER, data)
        assert profile.level == Difficulty.BEGINNER
        assert profile.torch_multiplier == 2.0
        assert profile.enemy_hp_multiplier == 0.5
        assert profile.player_damage_multiplier == 0.3
        assert profile.hint_after_chips == 0
        assert profile.verbose_feedback is False

    def test_level_field_is_set_correctly(self) -> None:
        for level in Difficulty:
            profile = DifficultyProfile.from_dict(level, {})
            assert profile.level == level

    def test_result_is_frozen(self) -> None:
        profile = DifficultyProfile.from_dict(Difficulty.MEDIUM, {})
        with pytest.raises((AttributeError, TypeError)):
            profile.torch_multiplier = 99.0  # type: ignore[misc]

    def test_returns_difficulty_profile_instance(self) -> None:
        assert isinstance(DifficultyProfile.from_dict(Difficulty.MEDIUM, {}), DifficultyProfile)


# ---------------------------------------------------------------------------
# load_profiles
# ---------------------------------------------------------------------------


class TestLoadProfiles:
    def test_load_bundled_returns_all_three_levels(self) -> None:
        profiles = load_profiles()
        assert set(profiles.keys()) == {Difficulty.BEGINNER, Difficulty.MEDIUM, Difficulty.HARD}

    def test_load_bundled_matches_defaults(self) -> None:
        """The bundled difficulty.yaml mirrors the DEFAULT_PROFILES exactly."""
        profiles = load_profiles()
        for level in Difficulty:
            assert (
                profiles[level] == DEFAULT_PROFILES[level]
            ), f"Mismatch for {level}: {profiles[level]} != {DEFAULT_PROFILES[level]}"

    def test_load_from_custom_path(self, tmp_path: Path) -> None:
        custom = tmp_path / "difficulty.yaml"
        custom.write_text(
            "beginner:\n  torch_multiplier: 3.0\n",
            encoding="utf-8",
        )
        profiles = load_profiles(custom)
        assert profiles[Difficulty.BEGINNER].torch_multiplier == 3.0
        # Omitted fields within the beginner block fall back to default.
        assert (
            profiles[Difficulty.BEGINNER].enemy_hp_multiplier
            == DEFAULT_PROFILES[Difficulty.BEGINNER].enemy_hp_multiplier
        )

    def test_load_partial_yaml_falls_back_for_missing_levels(self, tmp_path: Path) -> None:
        """If a YAML file omits a level entirely, defaults are used for that level."""
        custom = tmp_path / "difficulty.yaml"
        # Only define hard; medium and beginner should use defaults.
        custom.write_text(
            "hard:\n  torch_multiplier: 0.5\n",
            encoding="utf-8",
        )
        profiles = load_profiles(custom)
        assert profiles[Difficulty.HARD].torch_multiplier == 0.5
        assert profiles[Difficulty.MEDIUM] == DEFAULT_PROFILES[Difficulty.MEDIUM]
        assert profiles[Difficulty.BEGINNER] == DEFAULT_PROFILES[Difficulty.BEGINNER]

    def test_load_empty_yaml_gives_all_defaults(self, tmp_path: Path) -> None:
        empty = tmp_path / "difficulty.yaml"
        empty.write_text("", encoding="utf-8")
        profiles = load_profiles(empty)
        for level in Difficulty:
            assert profiles[level] == DEFAULT_PROFILES[level]

    def test_default_profiles_beginner_slower_torch(self) -> None:
        assert DEFAULT_PROFILES[Difficulty.BEGINNER].torch_multiplier > 1.0

    def test_default_profiles_hard_faster_torch(self) -> None:
        assert DEFAULT_PROFILES[Difficulty.HARD].torch_multiplier < 1.0

    def test_default_profiles_verbose_feedback_beginner(self) -> None:
        assert DEFAULT_PROFILES[Difficulty.BEGINNER].verbose_feedback is True

    def test_default_profiles_terse_feedback_hard(self) -> None:
        assert DEFAULT_PROFILES[Difficulty.HARD].verbose_feedback is False
