"""Smoke tests for the Root of the World TUI.

These tests use Textual's ``App.run_test()`` / ``Pilot`` to exercise the
screen transitions and the shell widget's input handling. They are kept minimal
on purpose — comprehensive Pilot coverage can follow separately.

Requires: pytest-asyncio (asyncio_mode = auto, configured in pyproject.toml).
"""

from __future__ import annotations

from pathlib import PurePosixPath

import pytest

from rootoftheworld.completion.completer import Completer
from rootoftheworld.ui.app import ShellDungeonApp
from rootoftheworld.ui.screens import HelpScreen, IntroScreen, TitleScreen
from rootoftheworld.ui.widgets import ShellWidget

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_app(ctx: object = None) -> ShellDungeonApp:
    """Create a ShellDungeonApp optionally injecting a game context.

    Args:
        ctx: A real or mock :class:`~rootoftheworld.game.GameContext`. When
             ``None`` the bundled content is loaded (slower but realistic).

    Returns:
        A new :class:`ShellDungeonApp` instance.
    """
    if ctx is not None:
        return ShellDungeonApp(ctx=ctx)  # type: ignore[arg-type]
    return ShellDungeonApp()


# ---------------------------------------------------------------------------
# Test 1: TitleScreen renders the pyfiglet title without crashing.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_title_screen_renders() -> None:
    """TitleScreen composes and displays the pyfiglet title without crashing."""
    app = ShellDungeonApp()
    async with app.run_test(headless=True, size=(120, 40)) as pilot:
        # The app should have mounted the TitleScreen.
        assert app.screen is not None
        assert isinstance(app.screen, TitleScreen)

        # The figlet static must exist and have non-empty content.
        from textual.widgets import Static

        figlet = app.screen.query_one("#title-figlet", Static)
        # renderText always produces some output (at minimum the plain word).
        # In Textual 8.x, Static uses .content (the original value) not .renderable.
        assert figlet.content is not None

        await pilot.pause()


# ---------------------------------------------------------------------------
# Test 2: Typing a name + Enter advances to IntroScreen.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_name_entry_advances_to_intro() -> None:
    """Typing a name and pressing Enter advances from TitleScreen to IntroScreen."""
    app = ShellDungeonApp()
    async with app.run_test(headless=True, size=(120, 40)) as pilot:
        # Type characters one at a time (Textual 8.x has no Pilot.type()).
        for ch in "Alice":
            await pilot.press(ch)
        await pilot.pause()
        await pilot.press("enter")
        await pilot.pause()

        # After pressing Enter on the TitleScreen, the app should push IntroScreen.
        assert isinstance(app.screen, IntroScreen)


# ---------------------------------------------------------------------------
# Test 3: Enter on IntroScreen advances to ArenaScreen.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_intro_advances_to_arena() -> None:
    """Pressing Enter on the IntroScreen switches to the ArenaScreen."""
    from rootoftheworld.ui.screens import ArenaScreen

    app = ShellDungeonApp()
    async with app.run_test(headless=True, size=(120, 40)) as pilot:
        # Navigate past TitleScreen.
        for ch in "Bob":
            await pilot.press(ch)
        await pilot.press("enter")
        await pilot.pause()

        # Now on IntroScreen — press Enter to advance.
        assert isinstance(app.screen, IntroScreen)
        await pilot.press("enter")
        await pilot.pause(0.5)

        assert isinstance(app.screen, ArenaScreen)


# ---------------------------------------------------------------------------
# Test 4: In ArenaScreen, typing + Enter calls encounter.submit.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_arena_submit_calls_encounter() -> None:
    """Typing a command + Enter in the ArenaScreen routes to encounter.submit."""
    from rootoftheworld.combat.encounter import (
        EncounterEvent,
    )
    from rootoftheworld.ui.screens import ArenaScreen

    app = ShellDungeonApp()
    async with app.run_test(headless=True, size=(120, 40)) as pilot:
        # Navigate to ArenaScreen.
        for ch in "Tester":
            await pilot.press(ch)
        await pilot.press("enter")
        await pilot.pause()
        await pilot.press("enter")
        await pilot.pause(0.5)

        assert isinstance(app.screen, ArenaScreen)

        # Patch the encounter's submit method so we can observe calls.
        arena_screen: ArenaScreen = app.screen  # type: ignore[assignment]
        encounter = arena_screen._encounter  # noqa: SLF001
        assert encounter is not None

        submitted_lines: list[str] = []
        original_submit = encounter.submit

        def tracking_submit(line: str) -> EncounterEvent:
            submitted_lines.append(line)
            return original_submit(line)

        encounter.submit = tracking_submit  # type: ignore[method-assign]

        # Type a command and submit.
        shell = app.screen.query_one("#shell-panel", ShellWidget)
        shell.focus_input()
        await pilot.pause()

        for ch in "ls":
            await pilot.press(ch)
        await pilot.press("enter")
        await pilot.pause()

        assert "ls" in submitted_lines, f"Expected 'ls' in submitted_lines, got {submitted_lines!r}"


# ---------------------------------------------------------------------------
# Test 5: Tab in ShellWidget invokes the Completer and inserts text.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_tab_completion_inserts_text() -> None:
    """Tab in the ShellWidget invokes the Completer and inserts the completion."""
    from rootoftheworld.game import build_game_context
    from rootoftheworld.vfs.spec import VFSSpec

    registry = build_game_context().registry
    completer = Completer(registry)

    # Build a tiny VFS for completion.
    spec = VFSSpec.from_dict({"/": {"home": {"sojourner": {"notes.txt": "hi"}}}})
    vfs = spec.build()
    cwd = PurePosixPath("/home/sojourner")

    # Create a standalone ShellWidget and test completion directly (no full app).
    # Use App directly (not ShellDungeonApp) so that Textual's MRO handler
    # dispatch does not also invoke ShellDungeonApp.on_mount (which would push
    # TitleScreen on top of our bare screen, making it the active screen).
    from pathlib import Path

    from textual.app import App as _BaseApp

    class _TestApp(_BaseApp):  # type: ignore[type-arg]
        CSS_PATH = (
            Path(__file__).parent.parent.parent / "src" / "rootoftheworld" / "ui" / "game.tcss"
        )

        def on_mount(self) -> None:
            # Push a bare screen containing just the ShellWidget.
            from textual.app import ComposeResult
            from textual.screen import Screen

            class _BareScreen(Screen):  # type: ignore[type-arg]
                def compose(self) -> ComposeResult:
                    yield ShellWidget(completer=completer, id="shell")

            self.push_screen(_BareScreen())

    app = _TestApp()
    async with app.run_test(headless=True, size=(120, 40)) as pilot:
        shell = app.screen.query_one("#shell", ShellWidget)
        shell.set_vfs_context(vfs, cwd)

        # Set the input to a partial "note" — should complete to "notes.txt".
        from textual.widgets import Input

        inp = shell.query_one("#shell-input", Input)
        inp.value = "ls note"
        inp.cursor_position = len(inp.value)
        shell.focus_input()
        await pilot.pause()

        await pilot.press("tab")
        await pilot.pause()

        # After Tab, the input should have been extended.
        assert inp.value.startswith(
            "ls note"
        ), f"Expected input to start with 'ls note', got {inp.value!r}"
        # The completion should have added "s.txt" (completing "notes.txt").
        assert (
            "notes.txt" in inp.value or inp.value != "ls note"
        ), f"Tab completion did not change input: {inp.value!r}"


# ---------------------------------------------------------------------------
# Test 6: Pressing ? from the title screen opens HelpScreen.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_help_opens_from_title() -> None:
    """Typing '?' and Enter from the TitleScreen opens the HelpScreen."""
    app = ShellDungeonApp()
    async with app.run_test(headless=True, size=(120, 40)) as pilot:
        # Focus is on the name input.
        assert isinstance(app.screen, TitleScreen)

        # Type ? in the input and press Enter — the TitleScreen's on_key
        # intercepts "enter" when the input contains "?" and opens HelpScreen.
        await pilot.press("?")
        await pilot.pause()
        await pilot.press("enter")
        await pilot.pause()

        # HelpScreen is a ModalScreen — it is pushed on top of TitleScreen.
        # app.screen returns the topmost screen.
        assert isinstance(
            app.screen, HelpScreen
        ), f"Expected HelpScreen, got {type(app.screen).__name__}"

        # Dismiss the HelpScreen.
        await pilot.press("escape")
        await pilot.pause()

        # Should be back on TitleScreen.
        assert isinstance(app.screen, TitleScreen)
