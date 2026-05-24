"""Smoke tests for the Rapid Fire mode.

Uses Textual's ``App.run_test()`` / ``Pilot`` to exercise the new screens:
* :class:`~rootoftheworld.ui.screens.CategoryPickerScreen`
* :class:`~rootoftheworld.ui.screens.RapidFireArenaScreen`
* :class:`~rootoftheworld.ui.screens.RapidFireSummaryScreen`

Requires: pytest-asyncio (asyncio_mode = auto, configured in pyproject.toml).
"""

from __future__ import annotations

from typing import Any

import pytest

from rootoftheworld.ui.app import ShellDungeonApp
from rootoftheworld.ui.screens import (
    CategoryPickerScreen,
    RapidFireArenaScreen,
    RapidFireSummaryScreen,
    TitleScreen,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _app() -> ShellDungeonApp:
    """Build a ShellDungeonApp with the bundled content (realistic)."""
    return ShellDungeonApp()


async def _navigate_to_category_picker(pilot: Any, app: ShellDungeonApp) -> None:
    """Navigate from TitleScreen to CategoryPickerScreen via the Rapid Fire button."""
    assert isinstance(app.screen, TitleScreen)
    # Click the Rapid Fire button.
    await pilot.click("#btn-rapid-fire")
    await pilot.pause(0.3)


# ---------------------------------------------------------------------------
# Test 1: "Rapid Fire" button on TitleScreen pushes CategoryPickerScreen.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_rapid_fire_button_pushes_category_picker() -> None:
    """Pressing the 'Rapid Fire' button on TitleScreen pushes CategoryPickerScreen."""
    app = _app()
    async with app.run_test(headless=True, size=(120, 40)) as pilot:
        assert isinstance(app.screen, TitleScreen)
        await _navigate_to_category_picker(pilot, app)
        assert isinstance(
            app.screen, CategoryPickerScreen
        ), f"Expected CategoryPickerScreen, got {type(app.screen).__name__}"


# ---------------------------------------------------------------------------
# Test 2: Picking a category pushes RapidFireArenaScreen with correct pool.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_category_pick_pushes_arena_with_pool() -> None:
    """Picking 'Basic Commands' pushes RapidFireArenaScreen with a non-empty pool."""
    app = _app()
    async with app.run_test(headless=True, size=(120, 40)) as pilot:
        await _navigate_to_category_picker(pilot, app)
        assert isinstance(app.screen, CategoryPickerScreen)

        # Click the "Basic Commands" button (world1).
        await pilot.click("#btn-cat-world1")
        await pilot.pause(0.3)

        assert isinstance(
            app.screen, RapidFireArenaScreen
        ), f"Expected RapidFireArenaScreen, got {type(app.screen).__name__}"

        arena: RapidFireArenaScreen = app.screen  # type: ignore[assignment]
        # World 1 has rooms with challenges — pool must be non-empty.
        assert (
            len(arena._pool) > 0
        ), "Expected a non-empty challenge pool for world1"  # noqa: SLF001


# ---------------------------------------------------------------------------
# Test 3: Submitting the canonical solution increments streak and advances task.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_correct_submission_increments_streak_and_advances() -> None:
    """Submitting the canonical solution increments streak and shows a new TASK."""
    app = _app()
    async with app.run_test(headless=True, size=(120, 40)) as pilot:
        await _navigate_to_category_picker(pilot, app)
        await pilot.click("#btn-cat-world1")
        await pilot.pause(0.3)

        assert isinstance(app.screen, RapidFireArenaScreen)
        arena: RapidFireArenaScreen = app.screen  # type: ignore[assignment]

        # Capture the first challenge id and canonical solution.
        first_challenge = arena._current_challenge  # noqa: SLF001
        canonical = first_challenge.canonical
        assert canonical is not None, "Expected world1 challenges to have a canonical solution"

        initial_solved = arena._tasks_solved  # noqa: SLF001

        # Submit the canonical solution via the shell widget.
        from rootoftheworld.ui.widgets import ShellWidget

        shell = app.screen.query_one("#shell-panel", ShellWidget)
        shell.focus_input()
        await pilot.pause()

        for ch in canonical:
            await pilot.press(ch)
        await pilot.press("enter")
        await pilot.pause(0.3)

        # tasks_solved must have incremented.
        assert (
            arena._tasks_solved == initial_solved + 1
        ), (  # noqa: SLF001
            f"Expected tasks_solved={initial_solved + 1}, got {arena._tasks_solved}"  # noqa: SLF001
        )
        # Streak should be 1 (or higher if somehow already non-zero, which should not happen).
        assert arena._streak >= 1, f"Expected streak >= 1, got {arena._streak}"  # noqa: SLF001
        # The current challenge should have advanced.
        assert (
            arena._current_challenge.id != first_challenge.id  # noqa: SLF001
        ), "Expected challenge to advance after correct submission"


# ---------------------------------------------------------------------------
# Test 4: Submitting a wrong solution does NOT advance and logs feedback.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_wrong_submission_does_not_advance() -> None:
    """Submitting a wrong command keeps the same task and resets streak."""
    app = _app()
    async with app.run_test(headless=True, size=(120, 40)) as pilot:
        await _navigate_to_category_picker(pilot, app)
        await pilot.click("#btn-cat-world1")
        await pilot.pause(0.3)

        assert isinstance(app.screen, RapidFireArenaScreen)
        arena: RapidFireArenaScreen = app.screen  # type: ignore[assignment]

        first_challenge = arena._current_challenge  # noqa: SLF001
        initial_solved = arena._tasks_solved  # noqa: SLF001

        # Force a wrong submission: 'pwd' will not satisfy the ls/mkdir goals.
        from rootoftheworld.ui.widgets import ShellWidget

        shell = app.screen.query_one("#shell-panel", ShellWidget)
        shell.focus_input()
        await pilot.pause()

        for ch in "pwd":
            await pilot.press(ch)
        await pilot.press("enter")
        await pilot.pause(0.3)

        # tasks_solved must NOT have changed.
        assert (
            arena._tasks_solved == initial_solved
        ), (  # noqa: SLF001
            f"Expected tasks_solved={initial_solved}, got {arena._tasks_solved}"  # noqa: SLF001
        )
        # The current challenge must be unchanged.
        assert (
            arena._current_challenge.id == first_challenge.id
        ), "Expected challenge to stay the same after wrong submission"  # noqa: SLF001
        # Streak must be 0 after a miss.
        assert (
            arena._streak == 0
        ), f"Expected streak=0 after miss, got {arena._streak}"  # noqa: SLF001


# ---------------------------------------------------------------------------
# Test 5: Escaping CategoryPickerScreen returns to TitleScreen.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_escape_from_category_picker_returns_to_title() -> None:
    """Pressing Escape on CategoryPickerScreen pops back to TitleScreen."""
    app = _app()
    async with app.run_test(headless=True, size=(120, 40)) as pilot:
        await _navigate_to_category_picker(pilot, app)
        assert isinstance(app.screen, CategoryPickerScreen)

        await pilot.press("escape")
        await pilot.pause(0.3)

        assert isinstance(
            app.screen, TitleScreen
        ), f"Expected TitleScreen after Escape, got {type(app.screen).__name__}"


# ---------------------------------------------------------------------------
# Test 6: Session ends and switches to RapidFireSummaryScreen when tasks reach max.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_session_ends_after_max_tasks() -> None:
    """After solving _RF_MAX_TASKS tasks the screen switches to RapidFireSummaryScreen."""
    from rootoftheworld.ui.screens import _RF_MAX_TASKS  # noqa: PLC2701

    app = _app()
    async with app.run_test(headless=True, size=(120, 40)) as pilot:
        await _navigate_to_category_picker(pilot, app)
        await pilot.click("#btn-cat-world1")
        await pilot.pause(0.3)

        assert isinstance(app.screen, RapidFireArenaScreen)
        arena: RapidFireArenaScreen = app.screen  # type: ignore[assignment]

        from rootoftheworld.ui.widgets import ShellWidget

        shell = app.screen.query_one("#shell-panel", ShellWidget)

        # Solve _RF_MAX_TASKS tasks by always submitting the canonical solution.
        for _ in range(_RF_MAX_TASKS):
            if isinstance(app.screen, RapidFireSummaryScreen):
                break
            # Re-query arena in case screen changed.
            if not isinstance(app.screen, RapidFireArenaScreen):
                break
            arena = app.screen  # type: ignore[assignment]
            challenge = arena._current_challenge  # noqa: SLF001
            canonical = challenge.canonical
            if canonical is None:
                # If this challenge has no canonical, try pwd as a harmless command
                # and accept that the test may not advance — guard and break.
                break

            shell = app.screen.query_one("#shell-panel", ShellWidget)
            shell.focus_input()
            await pilot.pause()
            for ch in canonical:
                await pilot.press(ch)
            await pilot.press("enter")
            await pilot.pause(0.3)

        # After solving all tasks, the screen should be RapidFireSummaryScreen.
        assert isinstance(
            app.screen, RapidFireSummaryScreen
        ), f"Expected RapidFireSummaryScreen after {_RF_MAX_TASKS} tasks, got {type(app.screen).__name__}"
