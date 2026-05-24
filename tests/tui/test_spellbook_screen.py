"""Smoke tests for the SpellbookScreen TUI.

Uses Textual's ``App.run_test()`` / ``Pilot`` to verify that:
* The SpellbookScreen mounts and shows its content.
* The empty-state message appears when the spellbook is empty.
* The entry list appears when the spellbook has entries.
* The screen can be closed via Enter and Escape.

Requires: pytest-asyncio (asyncio_mode = auto, configured in pyproject.toml).
"""

from __future__ import annotations

import pytest

from rootoftheworld.ui.app import ShellDungeonApp
from rootoftheworld.ui.screens import SpellbookScreen, TitleScreen

# ---------------------------------------------------------------------------
# Test 1: SpellbookScreen mounts and shows the empty-state message.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_spellbook_screen_empty_state() -> None:
    """SpellbookScreen shows the 'no spells cast' message when the book is empty."""
    app = ShellDungeonApp()
    async with app.run_test(headless=True, size=(120, 40)) as pilot:
        # Start on TitleScreen (app.on_mount pushes it).
        assert isinstance(app.screen, TitleScreen)

        # The spellbook starts empty.
        assert len(app.spellbook) == 0

        # Push SpellbookScreen directly — simulates the meta-command path.
        app.push_screen(SpellbookScreen())
        await pilot.pause()

        assert isinstance(app.screen, SpellbookScreen)

        # The empty-state Static must exist and carry the right message.
        from textual.widgets import Static

        empty_widget = app.screen.query_one("#spellbook-empty", Static)
        assert "not yet cast" in str(empty_widget.content).lower()

        # Close via Enter.
        await pilot.press("enter")
        await pilot.pause()

        # Should be back on TitleScreen.
        assert isinstance(app.screen, TitleScreen)


# ---------------------------------------------------------------------------
# Test 2: SpellbookScreen shows recorded commands.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_spellbook_screen_shows_entries() -> None:
    """SpellbookScreen lists the commands that have been recorded."""
    app = ShellDungeonApp()
    async with app.run_test(headless=True, size=(120, 40)) as pilot:
        assert isinstance(app.screen, TitleScreen)

        # Seed the spellbook with a couple of commands.
        app.spellbook.record("ls -a", world_id="world1", phase=0)
        app.spellbook.record("grep foo bar | sort", world_id="world1", phase=0)
        assert len(app.spellbook) == 3  # ls, grep, sort

        app.push_screen(SpellbookScreen())
        await pilot.pause()

        assert isinstance(app.screen, SpellbookScreen)

        # The list Static must exist.
        from textual.widgets import Static

        list_widget = app.screen.query_one("#spellbook-list", Static)
        content = str(list_widget.content)

        # All three commands should appear in the rendered content.
        assert "grep" in content
        assert "ls" in content
        assert "sort" in content

        # Close via Escape.
        await pilot.press("escape")
        await pilot.pause()

        assert isinstance(app.screen, TitleScreen)


# ---------------------------------------------------------------------------
# Test 3: SpellbookScreen closes via the Close button.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_spellbook_screen_close_button() -> None:
    """Pressing the Close button dismisses the SpellbookScreen."""
    app = ShellDungeonApp()
    async with app.run_test(headless=True, size=(120, 40)) as pilot:
        assert isinstance(app.screen, TitleScreen)

        app.push_screen(SpellbookScreen())
        await pilot.pause()

        assert isinstance(app.screen, SpellbookScreen)

        # Click the Close button.
        await pilot.click("#btn-spellbook-close")
        await pilot.pause()

        assert isinstance(app.screen, TitleScreen)


# ---------------------------------------------------------------------------
# Test 4: SpellbookScreen closes via 'q'.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_spellbook_screen_q_key() -> None:
    """Pressing 'q' dismisses the SpellbookScreen."""
    app = ShellDungeonApp()
    async with app.run_test(headless=True, size=(120, 40)) as pilot:
        assert isinstance(app.screen, TitleScreen)

        app.push_screen(SpellbookScreen())
        await pilot.pause()

        assert isinstance(app.screen, SpellbookScreen)

        await pilot.press("q")
        await pilot.pause()

        assert isinstance(app.screen, TitleScreen)
