"""The enemy model — a knot of corruption the player duels.

An enemy is a sequence of :class:`Challenge` *phases*. Ordinary enemies have one
phase; bosses have several, and a boss's final phase is typically a finisher
challenge (:attr:`Challenge.is_finisher`).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from rootoftheworld.challenges.model import Challenge


class EncounterResolution(Enum):
    """How *winning* an encounter is framed (ARCHITECTURE §5).

    Redemption is a skin, not a system: a redemption enemy reuses the ordinary
    boss/finisher machinery unchanged. The flag only tells the UI which ending to
    show and to suppress the defeat framing.
    """

    DEFEAT = "defeat"  # the enemy is slain — the normal outcome
    REDEMPTION = "redemption"  # the enemy is redeemed — the First Wizard / true ending


@dataclass
class Enemy:
    """A duelling opponent.

    Attributes:
        id: Unique identifier.
        name: Display name (e.g. "The Daemon-Dragon").
        ascii_art: Multi-line ASCII art for the arena panel.
        max_hp: Total hit points across all phases.
        is_boss: True for world bosses (drives finisher rules and presentation).
        challenges: The phase challenges, in order; never empty.
        intro_text: Lore shown when the enemy appears.
        defeat_text: Lore shown when the enemy is defeated.
        resolution: Whether winning means defeat (normal) or redemption (the
            First Wizard — selects the true ending and suppresses defeat framing).
    """

    id: str
    name: str
    max_hp: float
    challenges: list[Challenge]
    ascii_art: str = ""
    is_boss: bool = False
    intro_text: str = ""
    defeat_text: str = ""
    taunts: list[str] = field(default_factory=list)
    resolution: EncounterResolution = EncounterResolution.DEFEAT

    @property
    def phase_count(self) -> int:
        """Number of phases (challenges) this enemy fights through."""
        return len(self.challenges)
