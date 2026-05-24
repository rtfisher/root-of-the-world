"""The Textual TUI — a thin presentation layer over the fully-tested game core.

No game *rule* lives here: widgets render :class:`EncounterState` and forward
keystrokes to the core. Implemented by the tui-engineer.
"""

from __future__ import annotations

__all__ = ["run_game"]


def run_game() -> None:
    """Launch the Root of the World application."""
    from rootoftheworld.ui.app import run_game as _run

    _run()
