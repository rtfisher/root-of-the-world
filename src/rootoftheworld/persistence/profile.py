"""The player profile — save/load — implemented by the persistence agent.

Saves live in the app's own directory (see :func:`default_save_dir`); the game
never writes anywhere else.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)

_SAVE_FILENAME = "profile.json"


def default_save_dir() -> Path:
    """Return the app's save directory (``~/.rootoftheworld``), creating it if absent."""
    save_dir = Path.home() / ".rootoftheworld"
    save_dir.mkdir(parents=True, exist_ok=True)
    return save_dir


@dataclass
class Profile:
    """A persisted player profile.

    Attributes:
        player_name: The free-form name entered at the start (never assumed).
        worlds_unlocked: Highest world index unlocked (1..4).
        total_score: Cumulative best score.
        best_scores: Best score per world id.
        runs_completed: Number of full campaign completions.
    """

    player_name: str = "Sojourner"
    worlds_unlocked: int = 1
    total_score: float = 0.0
    best_scores: dict[str, float] = field(default_factory=dict)
    runs_completed: int = 0

    @classmethod
    def new(cls, player_name: str) -> Profile:
        """Create a fresh profile for a new player."""
        return cls(player_name=player_name)


def save_profile(profile: Profile, path: Path | None = None) -> None:
    """Write ``profile`` to ``path`` (defaults to the save directory) as JSON."""
    if path is None:
        path = default_save_dir() / _SAVE_FILENAME

    data = {
        "player_name": profile.player_name,
        "worlds_unlocked": profile.worlds_unlocked,
        "total_score": profile.total_score,
        "best_scores": profile.best_scores,
        "runs_completed": profile.runs_completed,
    }
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def load_profile(path: Path | None = None) -> Profile | None:
    """Load a profile from ``path``; return ``None`` if no save exists."""
    if path is None:
        path = default_save_dir() / _SAVE_FILENAME

    if not path.exists():
        return None

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return Profile(
            player_name=str(data.get("player_name", "Sojourner")),
            worlds_unlocked=int(data.get("worlds_unlocked", 1)),
            total_score=float(data.get("total_score", 0.0)),
            best_scores={str(k): float(v) for k, v in data.get("best_scores", {}).items()},
            runs_completed=int(data.get("runs_completed", 0)),
        )
    except Exception:
        # Corrupt or unrecognisable save file — return None so the caller can
        # start fresh rather than crashing.
        log.warning("Failed to load profile from %s; treating as missing.", path, exc_info=True)
        return None
