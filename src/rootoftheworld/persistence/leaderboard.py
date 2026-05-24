"""The local leaderboard — implemented by the persistence agent."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

_LEADERBOARD_FILENAME = "leaderboard.json"


@dataclass(frozen=True)
class ScoreEntry:
    """One leaderboard record.

    Attributes:
        name: The player name.
        score: Final score.
        world_reached: Highest world index reached (1..4).
        timestamp: Unix timestamp of the run.
    """

    name: str
    score: float
    world_reached: int
    timestamp: float


class Leaderboard:
    """A persisted high-score table, ordered by descending score."""

    def __init__(self, entries: list[ScoreEntry] | None = None) -> None:
        """Create a leaderboard, optionally pre-populated with ``entries``."""
        self._entries = sorted(entries or [], key=lambda e: e.score, reverse=True)

    @property
    def entries(self) -> list[ScoreEntry]:
        """All entries, highest score first."""
        return list(self._entries)

    def add(self, entry: ScoreEntry) -> None:
        """Insert ``entry``, keeping the table sorted by descending score."""
        # _entries is sorted highest→lowest. bisect works on ascending lists,
        # so we negate the key to find the insertion point efficiently.
        # Linear insertion is fine given the expected board size (≤ hundreds).
        inserted = False
        for i, existing in enumerate(self._entries):
            if entry.score >= existing.score:
                self._entries.insert(i, entry)
                inserted = True
                break
        if not inserted:
            self._entries.append(entry)

    def top(self, n: int = 10) -> list[ScoreEntry]:
        """Return the ``n`` highest entries."""
        return self._entries[:n]

    @classmethod
    def load(cls, path: Path | None = None) -> Leaderboard:
        """Load the leaderboard from ``path`` (defaults to the save directory)."""
        from rootoftheworld.persistence.profile import default_save_dir

        if path is None:
            path = default_save_dir() / _LEADERBOARD_FILENAME

        if not path.exists():
            return cls()

        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            entries = [
                ScoreEntry(
                    name=str(item["name"]),
                    score=float(item["score"]),
                    world_reached=int(item["world_reached"]),
                    timestamp=float(item["timestamp"]),
                )
                for item in raw
            ]
            return cls(entries)
        except Exception:
            # Corrupt file — return an empty board rather than crashing.
            log.warning("Failed to load leaderboard from %s; starting empty.", path, exc_info=True)
            return cls()

    def save(self, path: Path | None = None) -> None:
        """Persist the leaderboard to ``path`` (defaults to the save directory)."""
        from rootoftheworld.persistence.profile import default_save_dir

        if path is None:
            path = default_save_dir() / _LEADERBOARD_FILENAME

        data = [
            {
                "name": e.name,
                "score": e.score,
                "world_reached": e.world_reached,
                "timestamp": e.timestamp,
            }
            for e in self._entries
        ]
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")
