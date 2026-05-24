"""The game-context facade — the public engine API.

:class:`GameContext` wires the whole headless core together (registry, executor,
validator, balance, campaign, curses). The TUI and the integration tests both
build a context and create encounters through it, so a full playthrough can be
driven with no Textual involved.

Assembled by the architect during integration.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from rootoftheworld.challenges.validator import Validator
from rootoftheworld.combat.balance import Balance
from rootoftheworld.combat.clock import Clock
from rootoftheworld.combat.difficulty import (
    DEFAULT_PROFILES,
    Difficulty,
    DifficultyProfile,
    load_profiles,
)
from rootoftheworld.combat.encounter import Encounter
from rootoftheworld.combat.enemy import Enemy
from rootoftheworld.commands import build_default_registry
from rootoftheworld.commands.base import CommandRegistry
from rootoftheworld.curses import CurseBook
from rootoftheworld.shell.executor import Executor
from rootoftheworld.worlds.loader import load_campaign
from rootoftheworld.worlds.model import Campaign


@dataclass
class GameContext:
    """The fully-wired headless game core.

    Attributes:
        registry: Every command, registered.
        executor: Pipeline executor over :attr:`registry`.
        curse_book: The forbidden-curse denylist.
        validator: Effect-based challenge validator.
        balance: Combat tuning constants.
        campaign: The loaded campaign (worlds + the optional Sundered Sanctum).
        difficulty_profiles: The Beginner/Medium/Hard profiles, keyed by level.
        manpages: In-game ``man`` help text, keyed by command name.
    """

    registry: CommandRegistry
    executor: Executor
    curse_book: CurseBook
    validator: Validator
    balance: Balance
    campaign: Campaign
    difficulty_profiles: dict[Difficulty, DifficultyProfile] = field(
        default_factory=lambda: dict(DEFAULT_PROFILES)
    )
    manpages: dict[str, str] = field(default_factory=dict)


def _bundled_content() -> Path:
    """Return the bundled ``content/`` directory packaged with the game."""
    return Path(__file__).resolve().parent / "content"


def _load_manpages(content_root: Path) -> dict[str, str]:
    """Load ``manpages.yaml`` into a ``{command: text}`` mapping; empty if absent."""
    path = content_root / "manpages.yaml"
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as fh:
        data: dict[str, Any] | None = yaml.safe_load(fh)
    if not isinstance(data, dict):
        return {}
    return {str(name): str(text) for name, text in data.items()}


def build_game_context(content_root: Path | None = None) -> GameContext:
    """Construct a :class:`GameContext` from bundled (or supplied) content.

    Wires registry, executor, curse book, validator, balance, difficulty profiles,
    campaign, and manpages. ``content_root`` defaults to the package's bundled
    ``content/`` directory.
    """
    root = content_root if content_root is not None else _bundled_content()

    registry = build_default_registry()
    executor = Executor(registry)
    curse_book = CurseBook.load(root / "curses.yaml")
    validator = Validator(executor=executor, curse_book=curse_book)
    balance = Balance.load(root / "balance.yaml")
    difficulty_profiles = load_profiles(root / "difficulty.yaml")
    campaign = load_campaign(root / "worlds")
    manpages = _load_manpages(root)

    return GameContext(
        registry=registry,
        executor=executor,
        curse_book=curse_book,
        validator=validator,
        balance=balance,
        campaign=campaign,
        difficulty_profiles=difficulty_profiles,
        manpages=manpages,
    )


def make_encounter(
    context: GameContext,
    enemy: Enemy,
    clock: Clock,
    *,
    difficulty: Difficulty = Difficulty.MEDIUM,
    player_hp: float | None = None,
) -> Encounter:
    """Create an :class:`Encounter` for ``enemy`` at ``difficulty``.

    Wires the encounter to ``context``'s validator, ``curse_book``, and the
    matching :class:`DifficultyProfile`.
    """
    profile = context.difficulty_profiles.get(difficulty, DEFAULT_PROFILES[difficulty])
    return Encounter(
        enemy=enemy,
        validator=context.validator,
        balance=context.balance,
        clock=clock,
        curse_book=context.curse_book,
        difficulty=profile,
        player_hp=player_hp,
    )
