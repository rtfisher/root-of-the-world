"""Combat: the headless, deterministic encounter engine.

All time flows through an injectable :class:`Clock`, so tests advance a
:class:`ManualClock` explicitly and never touch the wall clock.
"""

from __future__ import annotations

from rootoftheworld.combat.clock import Clock, ManualClock, RealClock
from rootoftheworld.combat.difficulty import DEFAULT_PROFILES, Difficulty, DifficultyProfile
from rootoftheworld.combat.encounter import (
    Encounter,
    EncounterEvent,
    EncounterEventKind,
    EncounterState,
    EncounterStatus,
)
from rootoftheworld.combat.enemy import EncounterResolution, Enemy

__all__ = [
    "Clock",
    "ManualClock",
    "RealClock",
    "Difficulty",
    "DifficultyProfile",
    "DEFAULT_PROFILES",
    "Enemy",
    "EncounterResolution",
    "Encounter",
    "EncounterState",
    "EncounterEvent",
    "EncounterEventKind",
    "EncounterStatus",
]
