"""Difficulty levels — Beginner, Medium, Hard.

A :class:`DifficultyProfile` bends three things: how fast the torch burns, how
steep the stakes are, and how much help the game volunteers (hints and the
detail of incorrect-command feedback). Profiles are data — ``content/difficulty.
yaml`` — and :data:`DEFAULT_PROFILES` below holds the authoritative defaults.

The player picks a difficulty on the title screen, before the campaign begins.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any


class Difficulty(Enum):
    """The three difficulty levels."""

    BEGINNER = "beginner"
    MEDIUM = "medium"
    HARD = "hard"


@dataclass(frozen=True)
class DifficultyProfile:
    """How one difficulty level bends the game.

    Attributes:
        level: Which difficulty this profile configures.
        torch_multiplier: ``balance.torch_seconds`` is multiplied by this — the
            flame burns *slower* on Beginner (> 1) and faster on Hard (< 1).
        enemy_hp_multiplier: Scales enemy max HP — easier on Beginner (< 1).
        player_damage_multiplier: Scales HP the player loses — gentler on Beginner.
        hint_after_chips: How many chip hits before a flag hint is surfaced; lower
            is more generous, a large value effectively disables hints.
        verbose_feedback: When True, incorrect-command feedback is detailed; when
            False it is terse. (Feedback is *always* given — see ARCHITECTURE §5.)
    """

    level: Difficulty
    torch_multiplier: float
    enemy_hp_multiplier: float
    player_damage_multiplier: float
    hint_after_chips: int
    verbose_feedback: bool

    @classmethod
    def from_dict(cls, level: Difficulty, data: dict[str, Any]) -> DifficultyProfile:
        """Build a profile from a ``difficulty.yaml`` entry, defaulting omitted keys.

        Any key absent from ``data`` falls back to the value in
        :data:`DEFAULT_PROFILES` for that level, so partial overrides work.
        """
        default = DEFAULT_PROFILES[level]
        return cls(
            level=level,
            torch_multiplier=data.get("torch_multiplier", default.torch_multiplier),
            enemy_hp_multiplier=data.get("enemy_hp_multiplier", default.enemy_hp_multiplier),
            player_damage_multiplier=data.get(
                "player_damage_multiplier", default.player_damage_multiplier
            ),
            hint_after_chips=data.get("hint_after_chips", default.hint_after_chips),
            verbose_feedback=data.get("verbose_feedback", default.verbose_feedback),
        )


#: Authoritative default profiles; ``content/difficulty.yaml`` mirrors and may
#: override these.
DEFAULT_PROFILES: dict[Difficulty, DifficultyProfile] = {
    Difficulty.BEGINNER: DifficultyProfile(
        level=Difficulty.BEGINNER,
        torch_multiplier=1.5,
        enemy_hp_multiplier=0.75,
        player_damage_multiplier=0.6,
        hint_after_chips=1,
        verbose_feedback=True,
    ),
    Difficulty.MEDIUM: DifficultyProfile(
        level=Difficulty.MEDIUM,
        torch_multiplier=1.0,
        enemy_hp_multiplier=1.0,
        player_damage_multiplier=1.0,
        hint_after_chips=2,
        verbose_feedback=True,
    ),
    Difficulty.HARD: DifficultyProfile(
        level=Difficulty.HARD,
        torch_multiplier=0.7,
        enemy_hp_multiplier=1.25,
        player_damage_multiplier=1.4,
        hint_after_chips=4,
        verbose_feedback=False,
    ),
}


def load_profiles(path: Path | None = None) -> dict[Difficulty, DifficultyProfile]:
    """Load the three difficulty profiles from ``difficulty.yaml``.

    Falls back to :data:`DEFAULT_PROFILES` for any level the file omits. ``path``
    defaults to the bundled ``content/difficulty.yaml``.
    """
    import yaml

    resolved = (
        path if path is not None else Path(__file__).parent.parent / "content" / "difficulty.yaml"
    )
    raw: dict[str, Any] = {}
    if resolved.exists():
        with resolved.open(encoding="utf-8") as fh:
            raw = yaml.safe_load(fh) or {}

    # Key mapping from YAML level names to Difficulty enum values.
    _yaml_key: dict[Difficulty, str] = {
        Difficulty.BEGINNER: "beginner",
        Difficulty.MEDIUM: "medium",
        Difficulty.HARD: "hard",
    }

    result: dict[Difficulty, DifficultyProfile] = {}
    for level in Difficulty:
        yaml_key = _yaml_key[level]
        entry = raw.get(yaml_key, {})
        result[level] = DifficultyProfile.from_dict(level, entry)
    return result
