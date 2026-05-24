"""Persistence: the player profile and the local leaderboard.

This is the *only* package, besides content loading, that touches the real disk —
and only inside the app's own save directory.
"""

from __future__ import annotations

from rootoftheworld.persistence.leaderboard import Leaderboard, ScoreEntry
from rootoftheworld.persistence.profile import Profile, default_save_dir, load_profile, save_profile

__all__ = [
    "Profile",
    "load_profile",
    "save_profile",
    "default_save_dir",
    "Leaderboard",
    "ScoreEntry",
]
