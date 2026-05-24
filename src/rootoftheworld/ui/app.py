"""The Textual application — the entry point for the Root of the World TUI.

:class:`ShellDungeonApp` is a :class:`textual.app.App`. It owns a single
:class:`~rootoftheworld.game.GameContext` (the fully-wired headless core),
the player's chosen :class:`~rootoftheworld.combat.difficulty.Difficulty`, a
:class:`~rootoftheworld.persistence.profile.Profile` (loaded from disk on
startup and saved on exit), and the current
:class:`~rootoftheworld.combat.encounter.Encounter` (managed by
:class:`~rootoftheworld.ui.screens.ArenaScreen`).

The torch is driven by a Textual interval timer in the arena screen; all game
rules stay in the headless core. This module is a thin wiring layer only.
"""

from __future__ import annotations

from pathlib import Path

from textual.app import App
from textual.binding import Binding

from rootoftheworld.game import GameContext, build_game_context
from rootoftheworld.persistence.profile import Profile, load_profile
from rootoftheworld.spellbook import Spellbook
from rootoftheworld.ui.screens import TitleScreen


class ShellDungeonApp(App):  # type: ignore[type-arg]
    """The Root of the World Textual application.

    Owns the game context and player profile; delegates all screen logic to
    the Screen subclasses in :mod:`rootoftheworld.ui.screens`.

    Attributes:
        ctx: The fully-wired headless game context.
        profile: The player's persisted profile (loaded on startup).
        spellbook: The per-run record of every command the player has cast.
    """

    # Point Textual at the stylesheet bundled with the package.
    CSS_PATH = Path(__file__).parent / "game.tcss"

    TITLE = "Root of the World"

    # App-level bindings — priority=True so they fire on every screen
    # regardless of which widget currently has keyboard focus.
    BINDINGS = [
        Binding("ctrl+q", "quit", "Quit", priority=True, show=False),
    ]

    def __init__(self, ctx: GameContext | None = None) -> None:
        """Create the application.

        Args:
            ctx: An already-constructed :class:`GameContext`; built from
                 bundled content when ``None``. Passing one in is useful for
                 tests that want to inject a lightweight context.
        """
        super().__init__()
        self.ctx: GameContext = ctx if ctx is not None else build_game_context()
        self.profile: Profile = load_profile() or Profile.new("Sojourner")
        self.spellbook: Spellbook = Spellbook()

    def reset_spellbook(self) -> None:
        """Reset the spellbook at the start of a new run.

        Re-allocates so that any UI that held a reference to the old instance
        stays internally consistent while the new run accumulates fresh entries.
        """
        self.spellbook = Spellbook()

    def on_mount(self) -> None:
        """Push the title screen as the first screen when the app starts."""
        self.push_screen(TitleScreen(ctx=self.ctx))

    def on_unmount(self) -> None:
        """Persist the player profile when the application exits."""
        try:
            from rootoftheworld.persistence.profile import save_profile

            save_profile(self.profile)
        except Exception:
            # Never let a save failure crash the exit path.
            pass


def run_game() -> None:
    """Build the game context and run the Textual app until the player exits.

    This is the sole public entry point for the game.  It is called by
    ``python -m rootoftheworld`` and by the ``rootoftheworld`` console-script
    entry point defined in ``pyproject.toml``.
    """
    ShellDungeonApp().run()
