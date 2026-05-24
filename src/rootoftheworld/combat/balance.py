"""Combat balance constants — loaded from ``content/balance.yaml``.

Every tunable combat number lives here (ARCHITECTURE Open Question 6); no balance
value is hard-coded in engine logic. The :class:`Balance` defaults below are the
authoritative starting values — ``balance.yaml`` mirrors them and may override.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Balance:
    """Tunable combat constants.

    Attributes:
        player_max_hp: Starting/maximum player hit points.
        base_damage: Base damage of a correct, fully-armored hit (before multipliers).
        chip_damage: Flat damage of a correct-but-unarmored (missing-token) hit.
        torch_seconds: Per-encounter torch countdown, in seconds (the base, before
            the difficulty profile's ``torch_multiplier`` is applied).
        torch_penalty_wrong: Seconds burned by a wrong or erroring command.
        player_hp_loss_on_torch_out: HP lost each time the torch burns out.
        speed_mult_min: Damage multiplier when solved with no torch to spare.
        speed_mult_max: Damage multiplier when solved instantly.
        elegance_min: Damage multiplier for a non-idiomatic (but correct) solution.
        elegance_max: Damage multiplier for the canonical/idiomatic solution.
        combo_points_per_stage: Combo-meter points gained per pipeline stage.
        finisher_multiplier: Extra damage multiplier when a finisher triggers.
        score_per_hp: Score awarded per point of enemy HP removed.
        score_speed_bonus: Score bonus for clearing a room with torch to spare.
    """

    player_max_hp: float = 100.0
    base_damage: float = 34.0
    chip_damage: float = 6.0
    torch_seconds: float = 45.0
    torch_penalty_wrong: float = 4.0
    player_hp_loss_on_torch_out: float = 25.0
    speed_mult_min: float = 1.0
    speed_mult_max: float = 2.0
    elegance_min: float = 1.0
    elegance_max: float = 1.5
    combo_points_per_stage: int = 1
    finisher_multiplier: float = 3.0
    score_per_hp: float = 10.0
    score_speed_bonus: float = 250.0

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Balance:
        """Build a :class:`Balance`, taking defaults for any key ``data`` omits."""
        defaults = cls()
        return cls(
            player_max_hp=data.get("player_max_hp", defaults.player_max_hp),
            base_damage=data.get("base_damage", defaults.base_damage),
            chip_damage=data.get("chip_damage", defaults.chip_damage),
            torch_seconds=data.get("torch_seconds", defaults.torch_seconds),
            torch_penalty_wrong=data.get("torch_penalty_wrong", defaults.torch_penalty_wrong),
            player_hp_loss_on_torch_out=data.get(
                "player_hp_loss_on_torch_out", defaults.player_hp_loss_on_torch_out
            ),
            speed_mult_min=data.get("speed_mult_min", defaults.speed_mult_min),
            speed_mult_max=data.get("speed_mult_max", defaults.speed_mult_max),
            elegance_min=data.get("elegance_min", defaults.elegance_min),
            elegance_max=data.get("elegance_max", defaults.elegance_max),
            combo_points_per_stage=data.get(
                "combo_points_per_stage", defaults.combo_points_per_stage
            ),
            finisher_multiplier=data.get("finisher_multiplier", defaults.finisher_multiplier),
            score_per_hp=data.get("score_per_hp", defaults.score_per_hp),
            score_speed_bonus=data.get("score_speed_bonus", defaults.score_speed_bonus),
        )

    @classmethod
    def load(cls, path: Path | None = None) -> Balance:
        """Load balance from ``path`` (defaults to the bundled ``balance.yaml``)."""
        import yaml

        resolved = (
            path if path is not None else Path(__file__).parent.parent / "content" / "balance.yaml"
        )
        with resolved.open(encoding="utf-8") as fh:
            data: dict[str, Any] = yaml.safe_load(fh) or {}
        return cls.from_dict(data)
