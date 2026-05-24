"""Smoke tests for the WorldTransitionScreen TUI.

Uses Textual's ``App.run_test()`` / ``Pilot`` to verify that:
* The WorldTransitionScreen mounts and shows outro + intro text.
* Pressing Enter dismisses the screen and calls the on_continue callback.
* Clicking the Descend button also calls the callback.
* An empty outro_text does not crash — only the next world's intro appears.

Requires: pytest-asyncio (asyncio_mode = auto, configured in pyproject.toml).
"""

from __future__ import annotations

import pytest

from rootoftheworld.combat.enemy import Enemy
from rootoftheworld.ui.app import ShellDungeonApp
from rootoftheworld.ui.screens import TitleScreen, WorldTransitionScreen
from rootoftheworld.worlds.model import Room, World

# ---------------------------------------------------------------------------
# Stub world factory
# ---------------------------------------------------------------------------


def _stub_enemy() -> Enemy:
    """A minimal Enemy that satisfies the dataclass without real challenges."""
    return Enemy(
        id="stub_enemy",
        name="Stub",
        max_hp=10.0,
        challenges=[],
    )


def _stub_room(room_id: str) -> Room:
    """A minimal Room."""
    return Room(id=room_id, name="Stub Room", enemy=_stub_enemy())


def _stub_world(
    world_id: str,
    index: int,
    name: str,
    intro_text: str = "",
    outro_text: str = "",
) -> World:
    """Build a minimal World with one stub room."""
    return World(
        id=world_id,
        index=index,
        name=name,
        theme="stub",
        intro_text=intro_text,
        outro_text=outro_text,
        rooms=[_stub_room(f"{world_id}_r1")],
    )


# ---------------------------------------------------------------------------
# Test 1: Screen mounts and both texts are visible.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_world_transition_screen_shows_outro_and_intro() -> None:
    """Both the finished world's outro and the next world's intro are rendered."""
    continue_called: list[bool] = []

    app = ShellDungeonApp()
    async with app.run_test(headless=True, size=(120, 40)) as pilot:
        assert isinstance(app.screen, TitleScreen)

        finished = _stub_world(
            "world1",
            1,
            "The Hamlet of Home",
            intro_text="Welcome to the hamlet.",
            outro_text="The hamlet is held.",
        )
        nxt = _stub_world(
            "world2",
            2,
            "The Tangled Forest",
            intro_text="The forest awaits.",
        )

        app.push_screen(
            WorldTransitionScreen(
                finished_world=finished,
                next_world=nxt,
                on_continue=lambda: continue_called.append(True),
            )
        )
        await pilot.pause()

        assert isinstance(app.screen, WorldTransitionScreen)

        # Both text blocks must be present in the rendered DOM.

        bodies = app.screen.query(".world-transition-body")
        all_text = " ".join(str(w.content) for w in bodies)
        assert "hamlet is held" in all_text.lower()
        assert "forest awaits" in all_text.lower()


# ---------------------------------------------------------------------------
# Test 2: Pressing Enter dismisses the screen and fires on_continue.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_world_transition_enter_calls_on_continue() -> None:
    """Pressing Enter pops the screen and invokes on_continue."""
    continue_called: list[bool] = []

    finished = _stub_world("world1", 1, "World One", outro_text="World one done.")
    nxt = _stub_world("world2", 2, "World Two", intro_text="World two ahead.")

    app = ShellDungeonApp()
    async with app.run_test(headless=True, size=(120, 40)) as pilot:
        assert isinstance(app.screen, TitleScreen)

        app.push_screen(
            WorldTransitionScreen(
                finished_world=finished,
                next_world=nxt,
                on_continue=lambda: continue_called.append(True),
            )
        )
        await pilot.pause()
        assert isinstance(app.screen, WorldTransitionScreen)

        await pilot.press("enter")
        await pilot.pause()

        # Screen popped — back to TitleScreen.
        assert isinstance(app.screen, TitleScreen)
        # Callback was called exactly once.
        assert continue_called == [True]


# ---------------------------------------------------------------------------
# Test 3: Clicking Descend also fires on_continue.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_world_transition_descend_button_calls_on_continue() -> None:
    """Clicking the Descend button pops the screen and calls on_continue."""
    continue_called: list[bool] = []

    finished = _stub_world("world1", 1, "World One", outro_text="Done.")
    nxt = _stub_world("world2", 2, "World Two", intro_text="Ahead.")

    app = ShellDungeonApp()
    async with app.run_test(headless=True, size=(120, 40)) as pilot:
        assert isinstance(app.screen, TitleScreen)

        app.push_screen(
            WorldTransitionScreen(
                finished_world=finished,
                next_world=nxt,
                on_continue=lambda: continue_called.append(True),
            )
        )
        await pilot.pause()
        assert isinstance(app.screen, WorldTransitionScreen)

        await pilot.click("#btn-world-transition-descend")
        await pilot.pause()

        assert isinstance(app.screen, TitleScreen)
        assert continue_called == [True]


# ---------------------------------------------------------------------------
# Test 4: Empty outro_text — no crash, only intro of next world is shown.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_world_transition_empty_outro_does_not_crash() -> None:
    """When finished_world.outro_text is empty, the screen still mounts cleanly."""
    continue_called: list[bool] = []

    # outro_text defaults to "" — no outro block should be rendered.
    finished = _stub_world("world1", 1, "World One", outro_text="")
    nxt = _stub_world("world2", 2, "World Two", intro_text="The next world beckons.")

    app = ShellDungeonApp()
    async with app.run_test(headless=True, size=(120, 40)) as pilot:
        assert isinstance(app.screen, TitleScreen)

        app.push_screen(
            WorldTransitionScreen(
                finished_world=finished,
                next_world=nxt,
                on_continue=lambda: continue_called.append(True),
            )
        )
        await pilot.pause()

        # Mount must succeed.
        assert isinstance(app.screen, WorldTransitionScreen)

        bodies = app.screen.query(".world-transition-body")
        all_text = " ".join(str(w.content) for w in bodies)

        # Only the next world's intro should be present (no outro).
        assert "next world beckons" in all_text.lower()

        # Dismiss cleanly.
        await pilot.press("enter")
        await pilot.pause()
        assert isinstance(app.screen, TitleScreen)
        assert continue_called == [True]
