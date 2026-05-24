"""Textual screens for Root of the World.

Screens (push/pop on the Textual screen stack):

* :class:`TitleScreen` — title word (pyfiglet), name entry, difficulty pick.
* :class:`IntroScreen` — the one-time starting message after name entry.
* :class:`WorldTransitionScreen` — chapter break between campaign worlds.
* :class:`ArenaScreen` — the two-panel duel (ArenaWidget + ShellWidget).
* :class:`HelpScreen` — modal; pause the torch while open.
* :class:`SpellbookScreen` — every command cast this run; opened via ``spellbook``/``book``.
* :class:`DeathScreen` — lore curse death, ``[R]``/``[T]`` actions.
* :class:`NormalEndingScreen` / :class:`TrueEndingScreen` — campaign end screens.
* :class:`LeaderboardScreen` — local high-score table.
* :class:`CategoryPickerScreen` — Rapid Fire category selection.
* :class:`RapidFireArenaScreen` — the Rapid Fire play screen.
* :class:`RapidFireSummaryScreen` — Rapid Fire session summary.

No game rule lives in any screen. Screens read EncounterEvent/EncounterState
and forward actions to the engine; all judgement is in the headless core.
"""

from __future__ import annotations

import random
import time
from collections.abc import Callable
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

import pyfiglet
import yaml
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Container
from textual.events import Key
from textual.screen import ModalScreen, Screen
from textual.widgets import Button, Input, Static

from rootoftheworld.combat.difficulty import Difficulty
from rootoftheworld.combat.encounter import (
    Encounter,
    EncounterEventKind,
    EncounterStatus,
)
from rootoftheworld.combat.enemy import EncounterResolution
from rootoftheworld.curses import Curse
from rootoftheworld.meta import MetaCommand, MetaInvocation, match_meta
from rootoftheworld.ui.widgets import ArenaWidget, RapidFireWidget, ShellWidget

if TYPE_CHECKING:
    from rootoftheworld.challenges.model import Challenge
    from rootoftheworld.commands.base import ExecContext
    from rootoftheworld.game import GameContext
    from rootoftheworld.generators.pool import ChallengePool
    from rootoftheworld.worlds.model import World

__all__ = [
    "TitleScreen",
    "IntroScreen",
    "WorldTransitionScreen",
    "ArenaScreen",
    "HelpScreen",
    "SpellbookScreen",
    "DeathScreen",
    "NormalEndingScreen",
    "TrueEndingScreen",
    "LeaderboardScreen",
    "CategoryPickerScreen",
    "RapidFireArenaScreen",
    "RapidFireSummaryScreen",
]

# ---------------------------------------------------------------------------
# Content loading helpers
# ---------------------------------------------------------------------------

_CONTENT_ROOT = Path(__file__).resolve().parent.parent / "content"


def _load_yaml(filename: str) -> dict:  # type: ignore[type-arg]
    """Load a YAML file from the bundled content directory."""
    with (_CONTENT_ROOT / filename).open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)  # type: ignore[no-any-return]


# Persistent reminder shown on every screen. Ctrl+Q is wired as a priority
# app-level binding (see app.py) so it always works; `?` is intercepted by
# the screens that have an in-game help concept.
_FOOTER_HINT = "?  help     Ctrl+Q  quit"


def _footer() -> Static:
    """Return the small dim reminder line shown at the bottom of every screen."""
    return Static(_FOOTER_HINT, classes="screen-footer")


# ---------------------------------------------------------------------------
# pyfiglet helper
# ---------------------------------------------------------------------------

# Font preference order: try progressively smaller fonts until the rendered
# text fits within the terminal (or we fall back to plain text).
_FIGLET_FONTS = ["ansi_shadow", "standard", "small", "mini"]
# Guard width — if a font's output exceeds this many columns we try the next.
_FIGLET_MAX_WIDTH = 80


def _render_figlet(word: str) -> str:
    """Render ``word`` via pyfiglet, falling back to a smaller font if needed.

    If no font fits within :data:`_FIGLET_MAX_WIDTH` columns, return the plain
    uppercase word.

    Args:
        word: The word to render.

    Returns:
        A multi-line ASCII art string, or the plain word if all fonts are too wide.
    """
    for font in _FIGLET_FONTS:
        try:
            figlet = pyfiglet.Figlet(font=font)
            rendered = figlet.renderText(word)
            # Strip trailing blank lines but keep interior structure.
            lines = rendered.rstrip("\n").split("\n")
            max_width = max((len(line) for line in lines), default=0)
            if max_width <= _FIGLET_MAX_WIDTH:
                return "\n".join(lines)
        except Exception:
            continue
    # Plain-text fallback.
    return word.upper()


# ---------------------------------------------------------------------------
# TitleScreen
# ---------------------------------------------------------------------------


class TitleScreen(Screen):  # type: ignore[type-arg]
    """The title / menu screen.

    Renders ``content/title.yaml``: the pyfiglet title word, subtitle, body
    torch art, prompts, a name-input field, and Beginner / Medium / Hard
    difficulty buttons.

    When the player submits a name, the screen pushes :class:`IntroScreen`.
    """

    def __init__(self, ctx: GameContext) -> None:
        """Create the title screen.

        Args:
            ctx: The fully-wired game context (passed through to the arena).
        """
        super().__init__()
        self._ctx = ctx
        self._difficulty: Difficulty = Difficulty.MEDIUM
        data = _load_yaml("title.yaml")
        self._title_word: str = str(data.get("title_word", "ROOT"))
        self._subtitle: str = str(data.get("subtitle", ""))
        self._body_lines: list[str] = [str(item) for item in data.get("body", [])]
        self._prompts: list[str] = [str(p) for p in data.get("prompts", [])]

    def compose(self) -> ComposeResult:
        """Compose the title screen widgets."""
        figlet_text = _render_figlet(self._title_word)
        yield Static(figlet_text, id="title-figlet")
        yield Static(self._subtitle, id="title-subtitle")
        yield Static("\n".join(self._body_lines), id="title-body")
        for i, prompt in enumerate(self._prompts):
            yield Static(prompt, id=f"title-prompt-{i}", classes="title-prompt")
        yield Input(placeholder="your name, Sojourner", id="name-input")
        # Rapid Fire sits ABOVE the difficulty row — it's the no-commitment way
        # in (no lore, just challenges) and most likely what a returning player
        # wants. The campaign difficulty buttons follow underneath.
        yield Container(
            Button("Rapid Fire", id="btn-rapid-fire", classes="rapid-fire-btn"),
            id="rapid-fire-row",
        )
        yield Container(
            Button("Beginner", id="btn-beginner", classes="difficulty-btn"),
            Button("Medium", id="btn-medium", classes="difficulty-btn -selected"),
            Button("Hard", id="btn-hard", classes="difficulty-btn"),
            id="difficulty-row",
        )
        yield _footer()

    def on_mount(self) -> None:
        """Focus the name input on mount."""
        self.query_one("#name-input", Input).focus()

    # ------------------------------------------------------------------
    # Difficulty buttons
    # ------------------------------------------------------------------

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Handle difficulty button presses and the Rapid Fire button.

        A button "press" fires from either a mouse click or a keyboard
        Tab → Enter. In both cases we set the chosen difficulty AND launch the
        game with whatever name the player has already typed (default
        "Sojourner") — so the keyboard path "type name, Tab to Beginner, Enter"
        works without the player having to Tab all the way back to the input.
        """
        btn_id = event.button.id
        name = self.query_one("#name-input", Input).value.strip() or "Sojourner"

        if btn_id == "btn-rapid-fire":
            # Push the category picker for Rapid Fire mode.
            self.app.push_screen(CategoryPickerScreen(ctx=self._ctx, name=name))
            return

        if btn_id == "btn-beginner":
            self._difficulty = Difficulty.BEGINNER
        elif btn_id == "btn-medium":
            self._difficulty = Difficulty.MEDIUM
        elif btn_id == "btn-hard":
            self._difficulty = Difficulty.HARD
        else:
            return
        # Update the visual selection state (briefly visible before the push).
        for btn in self.query(".difficulty-btn"):
            btn.remove_class("-selected")
        event.button.add_class("-selected")
        # Begin a fresh run — clear any spellbook entries from the previous run.
        self.app.reset_spellbook()  # type: ignore[attr-defined]
        # Launch with the name as it currently stands in the input.
        self.app.push_screen(IntroScreen(name=name, difficulty=self._difficulty, ctx=self._ctx))

    # ------------------------------------------------------------------
    # Name submission
    # ------------------------------------------------------------------

    def on_input_submitted(self, event: Input.Submitted) -> None:
        """Advance to IntroScreen when the player submits a name."""
        name = event.value.strip() or "Sojourner"
        # Begin a fresh run — clear any spellbook entries from the previous run.
        self.app.reset_spellbook()  # type: ignore[attr-defined]
        self.app.push_screen(IntroScreen(name=name, difficulty=self._difficulty, ctx=self._ctx))

    # ------------------------------------------------------------------
    # Key handling — meta-commands from the title screen
    # ------------------------------------------------------------------

    def on_key(self, event: Key) -> None:
        """Recognise ``help`` / ``?`` typed in the name box from title."""
        # We only intercept when the user typed help/? as standalone input.
        # The Input widget hasn't submitted yet, so we peek at its value.
        inp = self.query_one("#name-input", Input)
        stripped = inp.value.strip().lower()
        if event.key == "enter" and stripped in ("help", "?"):
            event.stop()
            inp.value = ""
            self.app.push_screen(HelpScreen(encounter=None))


# ---------------------------------------------------------------------------
# IntroScreen
# ---------------------------------------------------------------------------


class IntroScreen(Screen):  # type: ignore[type-arg]
    """The one-time starting message shown after name entry.

    Renders ``content/intro.yaml``'s ``starting_message`` with the player's
    name interpolated. Press Enter to advance to the arena.
    """

    def __init__(self, name: str, difficulty: Difficulty, ctx: GameContext) -> None:
        """Create the intro screen.

        Args:
            name: The player name entered on the title screen.
            difficulty: The chosen difficulty level.
            ctx: The game context (forwarded to the arena).
        """
        super().__init__()
        self._player_name = name
        self._difficulty = difficulty
        self._ctx = ctx
        data = _load_yaml("intro.yaml")
        raw_msg: str = str(data.get("starting_message", ""))
        self._message = raw_msg.format(name=name)

    def compose(self) -> ComposeResult:
        """Compose: the starting message in a centred container."""
        yield Static(self._message, id="intro-text")
        yield _footer()

    def on_key(self, event: Key) -> None:
        """Press Enter to advance to the arena."""
        if event.key == "enter":
            event.stop()
            # Replace this screen (don't push) so the player can't go back.
            self.app.switch_screen(
                ArenaScreen(name=self._player_name, difficulty=self._difficulty, ctx=self._ctx)
            )


# ---------------------------------------------------------------------------
# WorldTransitionScreen
# ---------------------------------------------------------------------------


class WorldTransitionScreen(Screen):  # type: ignore[type-arg]
    """The chapter break between two campaign worlds.

    Shows the outro of the world just cleared and the intro of the world
    ahead. Pressing Enter (or the action button) hands control back to the
    arena to begin the next world. The encounter underneath is paused for the
    duration — this is a narrative beat, not a combat screen.
    """

    BINDINGS = [
        Binding("enter", "descend", "Descend", show=False),
        Binding("escape", "descend", show=False),
        Binding("q", "descend", show=False),
        Binding("right", "focus_next", show=False),
        Binding("down", "focus_next", show=False),
        Binding("up", "focus_previous", show=False),
        Binding("left", "focus_previous", show=False),
    ]

    def __init__(
        self,
        *,
        finished_world: World,
        next_world: World,
        on_continue: Callable[[], None],
    ) -> None:
        """Create the world-transition screen.

        Args:
            finished_world: The world the player just cleared. Its
                ``outro_text`` is displayed if non-empty.
            next_world: The world the player is about to enter. Its
                ``intro_text`` is always displayed.
            on_continue: Zero-argument callback invoked (after popping this
                screen) to advance the arena to the next world.
        """
        super().__init__()
        self._finished_world = finished_world
        self._next_world = next_world
        self._on_continue = on_continue

    def compose(self) -> ComposeResult:
        """Compose the transition screen: outro, divider, intro, and Descend."""
        with Container(id="world-transition-container"):
            # -- Finished world --
            outro = (self._finished_world.outro_text or "").strip()
            if outro:
                finished_banner = f"── {self._finished_world.name} — held ──"
                yield Static(finished_banner, classes="world-transition-title")
                yield Static(outro, classes="world-transition-body")
                yield Static("── ── ── ── ── ──", classes="world-transition-divider")

            # -- Next world --
            next_banner = f"── {self._next_world.name} ──"
            yield Static(next_banner, classes="world-transition-title")
            yield Static(
                (self._next_world.intro_text or "").strip(),
                classes="world-transition-body",
            )

            with Container(classes="actions-row"):
                yield Button(
                    "Descend",
                    id="btn-world-transition-descend",
                    classes="action-btn",
                )
        yield _footer()

    def on_mount(self) -> None:
        """Focus the Descend button so pressing Enter just works."""
        try:
            self.query_one("#btn-world-transition-descend", Button).focus()
        except Exception:
            pass

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Descend button — pop this screen then advance the arena."""
        if event.button.id == "btn-world-transition-descend":
            self.action_descend()

    def action_descend(self) -> None:
        """Pop the transition screen and invoke the arena continuation callback."""
        self.app.pop_screen()
        self._on_continue()

    def action_focus_next(self) -> None:
        """Bind for ``right`` / ``down``."""
        self.focus_next()

    def action_focus_previous(self) -> None:
        """Bind for ``up`` / ``left``."""
        self.focus_previous()


# ---------------------------------------------------------------------------
# ArenaScreen
# ---------------------------------------------------------------------------


class ArenaScreen(Screen):  # type: ignore[type-arg]
    """The main two-panel duel screen.

    Left panel: :class:`~rootoftheworld.ui.widgets.ArenaWidget` — enemy, HP
    bars, challenge prompt, combat log.
    Right panel: :class:`~rootoftheworld.ui.widgets.ShellWidget` — live shell
    with history and tab-completion.

    Drives a Textual ``set_interval(0.1)`` that calls ``Encounter.tick()`` and
    refreshes widgets. All game judgement is in the headless encounter engine.
    """

    def __init__(self, name: str, difficulty: Difficulty, ctx: GameContext) -> None:
        """Create the arena screen.

        Args:
            name: The player name (for profile and display).
            difficulty: The chosen difficulty level.
            ctx: The game context wiring the headless core.
        """
        super().__init__()
        self._player_name = name
        self._difficulty = difficulty
        self._ctx = ctx
        self._encounter: Encounter | None = None

        # Campaign position: (world_index, room_index) both 0-based within their list.
        self._world_index: int = 0
        self._room_index: int = 0

        # Score and time tracking for the ending screens.
        self._total_score: float = 0.0
        self._start_time: float = time.monotonic()

    def compose(self) -> ComposeResult:
        """Compose: left arena panel and right shell panel."""
        from rootoftheworld.completion.completer import Completer

        completer = Completer(self._ctx.registry)
        yield ArenaWidget(id="arena-panel")
        yield ShellWidget(completer=completer, id="shell-panel")
        yield _footer()

    def on_mount(self) -> None:
        """Start the first encounter when the screen mounts."""
        self._start_encounter()
        # Drive the torch by polling the engine every 100 ms.
        self.set_interval(0.1, self._on_tick)

    # ------------------------------------------------------------------
    # Encounter lifecycle
    # ------------------------------------------------------------------

    def _current_world(self) -> object:
        """Return the current :class:`~rootoftheworld.worlds.model.World`."""
        return self._ctx.campaign.campaign_worlds[self._world_index]

    def _current_room(self) -> object:
        """Return the current :class:`~rootoftheworld.worlds.model.Room`."""
        world = self._current_world()
        return world.rooms[self._room_index]  # type: ignore[attr-defined]

    def _start_encounter(self) -> None:
        """Build and begin a new encounter for the current room."""
        from rootoftheworld.combat.clock import RealClock
        from rootoftheworld.game import make_encounter

        room = self._current_room()
        enemy = room.enemy  # type: ignore[attr-defined]

        # Carry player HP across encounters (not reset per room).
        player_hp: float | None = None
        if self._encounter is not None:
            player_hp = self._encounter.state.player_hp

        clock = RealClock()
        self._encounter = make_encounter(
            context=self._ctx,
            enemy=enemy,
            clock=clock,
            difficulty=self._difficulty,
            player_hp=player_hp,
        )
        self._encounter.begin()

        # Tab-completion reads the encounter's LIVE execution context so the
        # shell's view of the world stays in sync with the player's mutations
        # (a `mkdir foo` is visible to a later `ls`). The encounter owns the
        # persistent VFS + procs for the active phase.
        challenge = self._encounter.current_challenge
        live_ctx = self._encounter.exec_context
        assert live_ctx is not None  # begin() always builds it
        vfs = live_ctx.vfs
        cwd = live_ctx.cwd

        arena = self.query_one("#arena-panel", ArenaWidget)
        arena.initialise(
            enemy_name=enemy.name,
            ascii_art=enemy.ascii_art,
            challenge_prompt=challenge.prompt_en,
        )
        arena.update_state(self._encounter.state)

        shell = self.query_one("#shell-panel", ShellWidget)
        shell.set_vfs_context(vfs, cwd)
        shell.focus_input()

        # Keep the log lean — TASK is already at the top from initialise(); we
        # add at most one short intro line so the player isn't reading through
        # paragraphs of lore before the first command.
        intro = (enemy.intro_text or "").strip()
        if intro:
            # Use only the first sentence/line.
            first_line = intro.splitlines()[0]
            arena.log_message(first_line)

    # ------------------------------------------------------------------
    # Tick handler (called every 0.1 s by the interval timer)
    # ------------------------------------------------------------------

    def _on_tick(self) -> None:
        """Poll ``Encounter.tick()`` and update the UI if anything changed."""
        if self._encounter is None:
            return
        event = self._encounter.tick()
        if event is None:
            return

        arena = self.query_one("#arena-panel", ArenaWidget)
        arena.update_state(event.state)

        if event.kind == EncounterEventKind.TORCH_OUT:
            arena.log_message("  The torch has burned out.")
        elif event.kind == EncounterEventKind.PLAYER_DEFEATED:
            arena.log_message("  The torch dies. So do you.")
            self._handle_player_defeated()

    # ------------------------------------------------------------------
    # Shell widget message handler
    # ------------------------------------------------------------------

    def on_shell_widget_command_submitted(self, message: ShellWidget.CommandSubmitted) -> None:
        """Route a player submission to the encounter engine.

        Handles all :class:`~rootoftheworld.combat.encounter.EncounterEventKind`
        values returned by ``Encounter.submit()``.
        """
        if self._encounter is None:
            return

        line = message.line
        arena = self.query_one("#arena-panel", ArenaWidget)

        # --- Validate encounter status before submitting. ---
        if self._encounter.state.status != EncounterStatus.ONGOING:
            return

        event = self._encounter.submit(line)
        arena.update_state(event.state)

        # --- Show the command's stdout / stderr in the shell pane, like a real
        # shell would. The engine has already mutated the VFS / procs by here. ---
        shell = self.query_one("#shell-panel", ShellWidget)
        if event.verdict is not None and event.verdict.result is not None:
            stdout = event.verdict.result.stdout
            stderr = event.verdict.result.stderr
            if stdout:
                shell.print_output(stdout.rstrip("\n"))
            if stderr:
                shell.print_output(stderr.rstrip("\n"))

        # Re-sync the shell's tab-completion view with the live cwd — `cd` may
        # have changed it. The VFS object is shared in place so mutations
        # already show; only cwd needs explicit refresh.
        live_ctx = self._encounter.exec_context
        if live_ctx is not None:
            shell.set_vfs_context(live_ctx.vfs, live_ctx.cwd)

        # --- Route on event kind. ---
        if event.kind == EncounterEventKind.META:
            self._handle_meta(event.meta)

        elif event.kind == EncounterEventKind.FIZZLE:
            # Non-fatal; show the message inline without pausing.
            arena.log_message(f"  {event.message}")

        elif event.kind == EncounterEventKind.CURSE:
            # Fatal curse — push the death screen.
            curse_id = event.verdict.curse_id if event.verdict else None
            curse: Curse | None = None
            if curse_id is not None:
                for c in self._ctx.curse_book.curses:
                    if c.id == curse_id:
                        curse = c
                        break
            self.app.push_screen(DeathScreen(line=line, curse=curse, arena_screen=self))

        elif event.kind == EncounterEventKind.ENEMY_DEFEATED:
            self._total_score += event.state.score
            arena.log_message(f"  {self._encounter.enemy.defeat_text}")
            arena.log_message("  Victory!  Phase cleared.")
            self._advance_or_end()

        elif event.kind == EncounterEventKind.PHASE_CLEARED:
            # Advance to the next challenge phase within the same encounter.
            # set_challenge_prompt writes the "── new task ──" divider + TASK
            # line into the combat log itself — no separate prompt box.
            challenge = self._encounter.current_challenge
            arena.set_challenge_prompt(challenge.prompt_en)
            # The encounter has already rebuilt its execution context for the
            # new phase; re-bind the shell's tab-completion view to it.
            live_ctx = self._encounter.exec_context
            assert live_ctx is not None
            shell.set_vfs_context(live_ctx.vfs, live_ctx.cwd)

        elif event.kind == EncounterEventKind.FINISHER:
            self._total_score += event.state.score
            arena.log_message(f"  FINISHER! {event.message or ''}")
            # Record the successful cast in the spellbook.
            if event.verdict and event.verdict.raw_input:
                world_id = getattr(self._current_world(), "id", "unknown")
                self.app.spellbook.record(  # type: ignore[attr-defined]
                    event.verdict.raw_input,
                    world_id=world_id,
                    phase=event.state.phase,
                )
            # The engine sets ENEMY_DEFEATED on finisher + phase clear; we get
            # ENEMY_DEFEATED as the kind when all HP is gone — check via state.
            if event.state.status == EncounterStatus.WON:
                arena.log_message(f"  {self._encounter.enemy.defeat_text}")
                self._advance_or_end()

        elif event.kind in (EncounterEventKind.HIT, EncounterEventKind.CHIP):
            # Record the successful cast in the spellbook.
            if event.verdict and event.verdict.raw_input:
                world_id = getattr(self._current_world(), "id", "unknown")
                self.app.spellbook.record(  # type: ignore[attr-defined]
                    event.verdict.raw_input,
                    world_id=world_id,
                    phase=event.state.phase,
                )
            # Normal hit or chip — show feedback and check for phase-clear.
            damage_str = f"  [{event.kind.value.upper()}] dmg {int(event.damage)}"
            if event.message:
                damage_str += f"  — {event.message}"
            arena.log_message(damage_str)
            for hint in event.hints:
                arena.log_message(f"  Hint: {hint}")
            if event.state.status == EncounterStatus.WON:
                self._advance_or_end()

        elif event.kind == EncounterEventKind.MISS:
            arena.log_message(f"  [MISS]  {event.message}")

    # ------------------------------------------------------------------
    # Meta-command handler
    # ------------------------------------------------------------------

    def _handle_meta(self, meta: MetaInvocation | None) -> None:
        """Dispatch a meta-command (help / man / look / quit) from the arena.

        The encounter is already paused by the engine when a META event fires.
        We open the relevant screen; :meth:`_on_screen_closed` resumes the torch.
        """
        if meta is None:
            return

        if meta.command == MetaCommand.HELP:
            self.app.push_screen(
                HelpScreen(encounter=self._encounter),
                callback=self._on_help_closed,
            )

        elif meta.command == MetaCommand.MAN:
            cmd_name = meta.argument
            text = self._ctx.manpages.get(cmd_name, f"No manual entry for '{cmd_name}'.")
            # Show the man page inline in the combat log (torch stays paused
            # for as long as the arena is showing, but we resume immediately
            # since we're not pushing a new screen for a man lookup).
            arena = self.query_one("#arena-panel", ArenaWidget)
            arena.log_message(f"  man {cmd_name}")
            for line in text.split("\n"):
                arena.log_message(f"  {line}")
            # Resume the torch now.
            if self._encounter:
                self._encounter.resume()

        elif meta.command == MetaCommand.LOOK:
            room = self._current_room()
            arena = self.query_one("#arena-panel", ArenaWidget)
            arena.log_message(f"  {getattr(room, 'description', '')}")
            if self._encounter:
                arena.log_message(f"  {self._encounter.enemy.intro_text}")
                self._encounter.resume()

        elif meta.command == MetaCommand.SPELLBOOK:
            self.app.push_screen(
                SpellbookScreen(),
                callback=self._on_spellbook_closed,
            )

        elif meta.command == MetaCommand.QUIT:
            self.app.exit()

    def _on_help_closed(self, _: object) -> None:
        """Resume the torch when the HelpScreen closes."""
        if self._encounter is not None:
            self._encounter.resume()

    def _on_spellbook_closed(self, _: object) -> None:
        """Resume the torch when the SpellbookScreen closes."""
        if self._encounter is not None:
            self._encounter.resume()

    # ------------------------------------------------------------------
    # Advance / end-game routing
    # ------------------------------------------------------------------

    def _advance_or_end(self) -> None:
        """Move to the next room, or show an ending screen if the campaign is done."""
        worlds = self._ctx.campaign.campaign_worlds
        current_world = worlds[self._world_index]

        # Check whether the defeated enemy is the First Wizard (true ending).
        if self._encounter is not None:
            enemy = self._encounter.enemy
            if enemy.resolution == EncounterResolution.REDEMPTION:
                elapsed = int(time.monotonic() - self._start_time)
                self.app.switch_screen(
                    TrueEndingScreen(score=self._total_score, elapsed_seconds=elapsed)
                )
                return

        # Advance within the world.
        if self._room_index < len(current_world.rooms) - 1:
            self._room_index += 1
            self._start_encounter()
            return

        # Last room of the world — show the chapter-break splash, then advance.
        if self._world_index < len(worlds) - 1:
            finished = current_world
            next_world = worlds[self._world_index + 1]
            # Pause initiative so the encounter doesn't tick under the splash.
            if self._encounter is not None:
                self._encounter.pause()
            self.app.push_screen(
                WorldTransitionScreen(
                    finished_world=finished,
                    next_world=next_world,
                    on_continue=self._advance_into_next_world,
                )
            )
            return

        # All campaign worlds cleared — show the normal ending.
        elapsed = int(time.monotonic() - self._start_time)
        self.app.switch_screen(
            NormalEndingScreen(
                score=self._total_score,
                elapsed_seconds=elapsed,
                ctx=self._ctx,
                player_name=self._player_name,
                difficulty=self._difficulty,
            )
        )

    def _advance_into_next_world(self) -> None:
        """Called from WorldTransitionScreen when the player presses Descend.

        Increments the world index and starts the first encounter of the new
        world. The paused encounter from the previous world is discarded —
        ``_start_encounter`` always creates a fresh one.
        """
        self._world_index += 1
        self._room_index = 0
        self._start_encounter()

    # ------------------------------------------------------------------
    # Player defeat
    # ------------------------------------------------------------------

    def _handle_player_defeated(self) -> None:
        """The player's HP reached zero — pop back to the title screen."""
        arena = self.query_one("#arena-panel", ArenaWidget)
        arena.log_message("  You have been defeated. The torch has gone out.")
        # Give a moment's pause then return to title.
        self.set_timer(
            2.0,
            lambda: self.app.switch_screen(TitleScreen(ctx=self._ctx)),
        )

    # ------------------------------------------------------------------
    # Death screen resume (called by DeathScreen when [R] is chosen)
    # ------------------------------------------------------------------

    def resume_after_death(self) -> None:
        """Resume the encounter after a curse death (torch re-lit; same room)."""
        # Start the same room fresh with the player's current HP.
        self._start_encounter()


# ---------------------------------------------------------------------------
# HelpScreen
# ---------------------------------------------------------------------------


class HelpScreen(ModalScreen):  # type: ignore[type-arg]
    """The help screen — modal, reachable from title, idle, and mid-encounter.

    When opened mid-encounter the torch is already paused by the engine
    (``Encounter.submit`` pauses on META; the arena's ``_handle_meta`` calls
    ``pause()``). The arena resumes via its ``_on_help_closed`` callback.
    """

    def __init__(self, encounter: Encounter | None) -> None:
        """Create the help screen.

        Args:
            encounter: The active encounter (may be None from the title screen).
                       Used to call pause/resume correctly.
        """
        super().__init__()
        self._encounter = encounter
        data = _load_yaml("help.yaml")
        self._help_text: str = str(data.get("help_screen", ""))

    def compose(self) -> ComposeResult:
        """Compose the help modal."""
        with Container(id="help-container"):
            yield Static(self._help_text, id="help-text")
            yield Static("press Enter or Esc to return", id="help-close-hint")

    # BINDINGS instead of on_key — fires regardless of which widget held focus
    # before the modal was pushed (matches every other action screen).
    BINDINGS = [
        Binding("enter", "close", "Close"),
        Binding("escape", "close", show=False),
        Binding("q", "close", show=False),
    ]

    def action_close(self) -> None:
        """Close the modal — Enter / Esc / q."""
        self.dismiss()


# ---------------------------------------------------------------------------
# SpellbookScreen
# ---------------------------------------------------------------------------


class SpellbookScreen(Screen):  # type: ignore[type-arg]
    """The Spellbook screen — every command the player has cast this run.

    Pushed by typing ``spellbook`` or ``book`` mid-encounter (a meta-command
    that costs nothing). Also reachable from the death/ending screens via a
    dedicated button.

    The torch is already paused by the engine when this screen is opened from
    the arena; the arena's callback resumes it on pop.
    """

    BINDINGS = [
        Binding("enter", "close", "Close"),
        Binding("escape", "close", show=False),
        Binding("q", "close", show=False),
        Binding("c", "close", show=False),
        Binding("up", "focus_previous", show=False),
        Binding("down", "focus_next", show=False),
        Binding("left", "focus_previous", show=False),
        Binding("right", "focus_next", show=False),
    ]

    def compose(self) -> ComposeResult:
        """Compose the spellbook modal."""
        with Container(id="spellbook-container"):
            yield Static("Your Spellbook", id="spellbook-title")
            entries = self.app.spellbook.entries()  # type: ignore[attr-defined]
            if not entries:
                yield Static(
                    "  You have not yet cast a spell.",
                    id="spellbook-empty",
                )
            else:
                lines = [f"  {e.command:<20s}  × {e.times_used}" for e in entries]
                yield Static("\n".join(lines), id="spellbook-list")
            with Container(id="spellbook-btn-row", classes="actions-row"):
                yield Button("Close", id="btn-spellbook-close", classes="action-btn")
            yield Static("press Enter or Esc to return", id="spellbook-close-hint")

    def on_mount(self) -> None:
        """Focus the Close button on mount."""
        try:
            self.query_one("#btn-spellbook-close", Button).focus()
        except Exception:
            pass

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Close button → pop the screen."""
        if event.button.id == "btn-spellbook-close":
            self.action_close()

    def action_close(self) -> None:
        """Pop this screen — Enter / Esc / q / c."""
        self.app.pop_screen()

    def action_focus_next(self) -> None:
        """Bind for ``down`` / ``right``."""
        self.focus_next()

    def action_focus_previous(self) -> None:
        """Bind for ``up`` / ``left``."""
        self.focus_previous()


# ---------------------------------------------------------------------------
# DeathScreen
# ---------------------------------------------------------------------------


class DeathScreen(Screen):  # type: ignore[type-arg]
    """The lore curse death screen.

    Universal chrome: ``⚠ A FORBIDDEN WORD ⚠``, "you spoke: <input>", then
    per-curse art / text / teaching, then ``── you wake ──`` reassurance, then
    ``[R] try again`` / ``[T] title``.

    WINK curses show only the bespoke wink line; DOOM curses show full art + text.
    """

    def __init__(
        self,
        line: str,
        curse: Curse | None,
        arena_screen: ArenaScreen | RapidFireArenaScreen,
    ) -> None:
        """Create the death screen.

        Args:
            line: The raw input that triggered the curse.
            curse: The matched :class:`~rootoftheworld.curses.Curse`, or None
                   if the curse could not be looked up.
            arena_screen: The arena screen to resume when [R] is chosen.
                          Accepts both :class:`ArenaScreen` and
                          :class:`RapidFireArenaScreen` — both implement
                          :meth:`resume_after_death` and expose ``._ctx``.
        """
        super().__init__()
        self._line = line
        self._curse = curse
        self._arena: ArenaScreen | RapidFireArenaScreen = arena_screen

    def compose(self) -> ComposeResult:
        """Compose the death screen."""
        curse = self._curse

        # Textual requires unique widget IDs per screen — use distinct ids for
        # the top header and the name-divider chrome.
        yield Static("⚠  A FORBIDDEN WORD  ⚠", id="death-header")
        yield Static(f'you spoke:  "{self._line}"', id="death-spoke")

        if curse is not None and curse.tier == "wink":
            # WINK — just one bespoke line.
            yield Static(curse.wink_line, id="death-text")
        else:
            # DOOM — full art + lore text + teaching.
            if curse is not None and curse.death_art:
                yield Static(curse.death_art, id="death-art")
            name_line = f"── {curse.name} ──" if curse else "── the Word unmakes you ──"
            yield Static(name_line, id="death-name")
            if curse is not None and curse.death_text:
                yield Static(curse.death_text, id="death-text")
            if curse is not None and curse.teaching:
                yield Static(curse.teaching, id="death-teaching")

        yield Static("── you wake ──  the World was always a dream", id="death-reset")
        with Container(id="death-actions-row", classes="actions-row"):
            yield Button("Try again", id="btn-death-retry", classes="action-btn")
            if len(self.app.spellbook) > 0:  # type: ignore[attr-defined]
                yield Button("Spellbook", id="btn-death-spellbook", classes="action-btn")
            yield Button("Return to title", id="btn-death-title", classes="action-btn")
        yield _footer()

    # Arrow keys move focus between the action buttons; Enter activates the
    # focused button (Textual's default Button behaviour). Letter shortcuts
    # stay as hidden accelerators for muscle memory.
    BINDINGS = [
        Binding("r", "try_again", show=False),
        Binding("R", "try_again", show=False),
        Binding("t", "to_title", show=False),
        Binding("T", "to_title", show=False),
        Binding("escape", "to_title", show=False),
        Binding("q", "to_title", show=False),
        Binding("left", "focus_previous", show=False),
        Binding("right", "focus_next", show=False),
        Binding("up", "focus_previous", show=False),
        Binding("down", "focus_next", show=False),
    ]

    def on_mount(self) -> None:
        """Focus the primary action so arrow-keys + Enter just work."""
        try:
            self.query_one("#btn-death-retry", Button).focus()
        except Exception:
            pass

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Click or Enter on a button → dispatch to the matching action."""
        if event.button.id == "btn-death-retry":
            self.action_try_again()
        elif event.button.id == "btn-death-spellbook":
            self.app.push_screen(SpellbookScreen())
        elif event.button.id == "btn-death-title":
            self.action_to_title()

    def action_focus_next(self) -> None:
        """Bind for ``right`` / ``down``."""
        self.focus_next()

    def action_focus_previous(self) -> None:
        """Bind for ``left`` / ``up``."""
        self.focus_previous()

    def action_try_again(self) -> None:
        """Pop the death screen, restart the same room."""
        # ``Screen.dismiss()`` is a ModalScreen-only API; we use
        # ``app.pop_screen()`` instead so a regular Screen actually leaves the
        # stack.
        self.app.pop_screen()
        self._arena.resume_after_death()

    def action_to_title(self) -> None:
        """Pop death + replace the arena screen with the title."""
        ctx = self._arena._ctx  # noqa: SLF001
        self.app.pop_screen()
        self.app.switch_screen(TitleScreen(ctx=ctx))


# ---------------------------------------------------------------------------
# NormalEndingScreen
# ---------------------------------------------------------------------------


class NormalEndingScreen(Screen):  # type: ignore[type-arg]
    """The normal campaign-completion ending screen.

    Shown after the Daemon-Dragon is defeated. Offers the option to descend to
    the Sundered Sanctum (if the optional world exists) or rest (title).
    """

    def __init__(
        self,
        score: float,
        elapsed_seconds: int,
        ctx: GameContext,
        player_name: str,
        difficulty: Difficulty,
    ) -> None:
        """Create the ending screen.

        Args:
            score: The player's accumulated score.
            elapsed_seconds: Total elapsed seconds for the run.
            ctx: The game context (for optional Sundered Sanctum world).
            player_name: The player name.
            difficulty: The chosen difficulty.
        """
        super().__init__()
        self._score = score
        self._elapsed = elapsed_seconds
        self._ctx = ctx
        self._player_name = player_name
        self._difficulty = difficulty
        data = _load_yaml("endings.yaml")
        self._ending_data = data.get("normal_ending", {})

    def compose(self) -> ComposeResult:
        """Compose the ending screen."""
        title = str(self._ending_data.get("title", "THE FEVER BREAKS"))
        screen_text = str(self._ending_data.get("screen", ""))

        # Format elapsed time as mm:ss.
        mins, secs = divmod(self._elapsed, 60)
        time_str = f"{mins}m{secs:02d}s"
        score_str = f"{int(self._score)}"
        screen_text = screen_text.format(score=score_str, time=time_str)

        yield Static(title, id="ending-title")
        yield Static(screen_text, id="ending-text")

        # Offer Sundered Sanctum only when the optional world is unlocked.
        optional = self._ctx.campaign.optional_worlds
        with Container(id="normal-ending-actions-row", classes="actions-row"):
            if optional:
                yield Button(
                    "Sundered Sanctum", id="btn-normal-ending-sanctum", classes="action-btn"
                )
            yield Button("Spellbook", id="btn-normal-ending-spellbook", classes="action-btn")
            yield Button("Rest (title)", id="btn-normal-ending-title", classes="action-btn")

        yield _footer()

    # Arrow keys move focus between the action buttons; Enter activates the
    # focused button (Textual's default Button behaviour). Letter shortcuts
    # stay as hidden accelerators for muscle memory.
    BINDINGS = [
        Binding("r", "to_title", show=False),
        Binding("R", "to_title", show=False),
        Binding("escape", "to_title", show=False),
        Binding("s", "to_sanctum", show=False),
        Binding("S", "to_sanctum", show=False),
        Binding("left", "focus_previous", show=False),
        Binding("right", "focus_next", show=False),
        Binding("up", "focus_previous", show=False),
        Binding("down", "focus_next", show=False),
    ]

    def on_mount(self) -> None:
        """Focus the primary action so arrow-keys + Enter just work."""
        try:
            # Prefer Sanctum button if visible; fall back to Rest.
            optional = self._ctx.campaign.optional_worlds
            if optional:
                self.query_one("#btn-normal-ending-sanctum", Button).focus()
            else:
                self.query_one("#btn-normal-ending-title", Button).focus()
        except Exception:
            pass

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Click or Enter on a button → dispatch to the matching action."""
        if event.button.id == "btn-normal-ending-sanctum":
            self.action_to_sanctum()
        elif event.button.id == "btn-normal-ending-spellbook":
            self.app.push_screen(SpellbookScreen())
        elif event.button.id == "btn-normal-ending-title":
            self.action_to_title()

    def action_focus_next(self) -> None:
        """Bind for ``right`` / ``down``."""
        self.focus_next()

    def action_focus_previous(self) -> None:
        """Bind for ``left`` / ``up``."""
        self.focus_previous()

    def action_to_title(self) -> None:
        """``[R]`` — return to the title screen."""
        self.app.switch_screen(TitleScreen(ctx=self._ctx))

    def action_to_sanctum(self) -> None:
        """``[S]`` — descend to the optional Sundered Sanctum if it exists."""
        optional = self._ctx.campaign.optional_worlds
        if optional:
            self.app.switch_screen(
                _SanctumsArenaScreen(
                    name=self._player_name,
                    difficulty=self._difficulty,
                    ctx=self._ctx,
                )
            )


# ---------------------------------------------------------------------------
# TrueEndingScreen
# ---------------------------------------------------------------------------


class TrueEndingScreen(Screen):  # type: ignore[type-arg]
    """The true ending screen — shown after redeeming the First Wizard."""

    def __init__(self, score: float, elapsed_seconds: int) -> None:
        """Create the true ending screen.

        Args:
            score: The player's accumulated score.
            elapsed_seconds: Total elapsed seconds for the run.
        """
        super().__init__()
        self._score = score
        self._elapsed = elapsed_seconds
        data = _load_yaml("endings.yaml")
        self._ending_data = data.get("true_ending", {})

    def compose(self) -> ComposeResult:
        """Compose the true ending screen."""
        title = str(self._ending_data.get("title", "THE FIRST WORD, SPOKEN RIGHT"))
        screen_text = str(self._ending_data.get("screen", ""))

        yield Static(title, id="ending-title")
        yield Static(screen_text, id="ending-text")
        with Container(id="true-ending-actions-row", classes="actions-row"):
            yield Button("Spellbook", id="btn-true-ending-spellbook", classes="action-btn")
            yield Button("Rest (title)", id="btn-true-ending-rest", classes="action-btn")
        yield _footer()

    # Arrow keys move focus between the action buttons; Enter activates the
    # focused button (Textual's default Button behaviour). Letter shortcuts
    # stay as hidden accelerators for muscle memory.
    BINDINGS = [
        Binding("r", "exit_game", show=False),
        Binding("R", "exit_game", show=False),
        Binding("escape", "exit_game", show=False),
        Binding("q", "exit_game", show=False),
        Binding("left", "focus_previous", show=False),
        Binding("right", "focus_next", show=False),
        Binding("up", "focus_previous", show=False),
        Binding("down", "focus_next", show=False),
    ]

    def on_mount(self) -> None:
        """Focus the primary action so arrow-keys + Enter just work."""
        try:
            self.query_one("#btn-true-ending-rest", Button).focus()
        except Exception:
            pass

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Click or Enter on a button → dispatch to the matching action."""
        if event.button.id == "btn-true-ending-spellbook":
            self.app.push_screen(SpellbookScreen())
        elif event.button.id == "btn-true-ending-rest":
            self.action_exit_game()

    def action_focus_next(self) -> None:
        """Bind for ``right`` / ``down``."""
        self.focus_next()

    def action_focus_previous(self) -> None:
        """Bind for ``left`` / ``up``."""
        self.focus_previous()

    def action_exit_game(self) -> None:
        """``[R]`` / Enter — leave the World. The 100%-archmage gets to rest."""
        self.app.exit()


# ---------------------------------------------------------------------------
# LeaderboardScreen
# ---------------------------------------------------------------------------


class LeaderboardScreen(Screen):  # type: ignore[type-arg]
    """The local leaderboard screen.

    Loaded from the persistence layer; shows the top 10 entries.
    """

    def __init__(self, ctx: GameContext) -> None:
        """Create the leaderboard screen.

        Args:
            ctx: The game context (used to get back to the title on exit).
        """
        super().__init__()
        self._ctx = ctx

    def compose(self) -> ComposeResult:
        """Compose the leaderboard screen."""
        from rootoftheworld.persistence.leaderboard import Leaderboard

        board = Leaderboard.load()
        entries = board.top(10)

        yield Static("HIGH SCORES", id="leaderboard-title")

        if not entries:
            body = "  No scores yet. Go play!"
        else:
            lines = []
            for i, entry in enumerate(entries, start=1):
                lines.append(
                    f"  {i:2d}.  {entry.name:<20s}  {int(entry.score):>8}  "
                    f"world {entry.world_reached}"
                )
            body = "\n".join(lines)

        yield Static(body, id="leaderboard-body")
        with Container(id="leaderboard-actions-row", classes="actions-row"):
            yield Button("Back", id="btn-leaderboard-back", classes="action-btn")
        yield _footer()

    # Arrow keys move focus between the action buttons; Enter activates the
    # focused button (Textual's default Button behaviour). Letter shortcuts
    # stay as hidden accelerators for muscle memory.
    BINDINGS = [
        Binding("escape", "to_title", show=False),
        Binding("q", "to_title", show=False),
        Binding("left", "focus_previous", show=False),
        Binding("right", "focus_next", show=False),
        Binding("up", "focus_previous", show=False),
        Binding("down", "focus_next", show=False),
    ]

    def on_mount(self) -> None:
        """Focus the primary action so arrow-keys + Enter just work."""
        try:
            self.query_one("#btn-leaderboard-back", Button).focus()
        except Exception:
            pass

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Click or Enter on a button → dispatch to the matching action."""
        if event.button.id == "btn-leaderboard-back":
            self.action_to_title()

    def action_focus_next(self) -> None:
        """Bind for ``right`` / ``down``."""
        self.focus_next()

    def action_focus_previous(self) -> None:
        """Bind for ``left`` / ``up``."""
        self.focus_previous()

    def action_to_title(self) -> None:
        """Enter / Esc — return to the title screen."""
        self.app.switch_screen(TitleScreen(ctx=self._ctx))


# ---------------------------------------------------------------------------
# CategoryPickerScreen
# ---------------------------------------------------------------------------

#: Maps world id strings to human-readable category names (plain Unix speak).
_RAPID_FIRE_CATEGORIES: list[tuple[str, str]] = [
    ("world1", "Basic Commands"),
    ("world2", "Streams & Pipes"),
    ("world3", "Archives & Permissions"),
    ("world4", "Processes"),
    ("sundered_sanctum", "Regex"),
]


class CategoryPickerScreen(Screen):  # type: ignore[type-arg]
    """Rapid Fire category picker.

    Displays five plain-Unix-speak category buttons. Pressing one pushes
    :class:`RapidFireArenaScreen` with the matching world's challenge pool.
    """

    def __init__(self, ctx: GameContext, name: str) -> None:
        """Create the category picker.

        Args:
            ctx: The fully-wired game context.
            name: The player name (carried through to the summary screen).
        """
        super().__init__()
        self._ctx: GameContext = ctx
        self._name: str = name

    def compose(self) -> ComposeResult:
        """Compose the picker: title, subtitle, five category buttons."""
        yield Static("RAPID FIRE", id="category-title")
        yield Static("Choose a skill category:", id="category-subtitle")
        with Container(id="category-btn-row"):
            for world_id, label in _RAPID_FIRE_CATEGORIES:
                yield Button(label, id=f"btn-cat-{world_id}", classes="category-btn")
        yield _footer()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Launch Rapid Fire for the chosen category.

        When procedural templates are registered for the chosen skill, a
        :class:`~rootoftheworld.generators.pool.ProceduralPool` is built and
        passed to :class:`RapidFireArenaScreen`.  Otherwise the arena falls
        back to the existing fixed world-content pool.
        """
        btn_id = event.button.id or ""
        if not btn_id.startswith("btn-cat-"):
            return
        source_world = btn_id[len("btn-cat-") :]

        # Skill identifier for template lookup (maps world id → skill name).
        _WORLD_TO_SKILL: dict[str, str] = {
            "world1": "core",
            "world2": "filters",
            "world3": "archive",
            "world4": "process",
            "sundered_sanctum": "regex",
        }
        pool: ChallengePool | None = None
        skill = _WORLD_TO_SKILL.get(source_world)
        if skill is not None:
            try:
                from rootoftheworld.generators import build_default_registry
                from rootoftheworld.generators.pool import ProceduralPool

                gen_registry = build_default_registry()
                templates = gen_registry.for_skill(skill)
                if templates:
                    # Find the human-readable category label.
                    label = next(
                        (lbl for wid, lbl in _RAPID_FIRE_CATEGORIES if wid == source_world),
                        skill,
                    )
                    pool = ProceduralPool(templates, label)
            except Exception:
                # If the generators package fails to load for any reason,
                # fall back gracefully to the fixed pool.
                pool = None

        self.app.push_screen(
            RapidFireArenaScreen(
                ctx=self._ctx,
                name=self._name,
                source_world=source_world,
                pool=pool,
            )
        )

    def on_key(self, event: Key) -> None:
        """Escape returns to the title screen."""
        if event.key == "escape":
            event.stop()
            self.app.pop_screen()


# ---------------------------------------------------------------------------
# Rapid Fire constants
# ---------------------------------------------------------------------------

#: Maximum number of successfully solved tasks before the session ends.
_RF_MAX_TASKS = 10
#: Session time limit in seconds (5 minutes).
_RF_SESSION_SECONDS = 300
#: Score points awarded per successfully solved task.
_RF_POINTS_PER_TASK = 10


# ---------------------------------------------------------------------------
# RapidFireArenaScreen
# ---------------------------------------------------------------------------


class RapidFireArenaScreen(Screen):  # type: ignore[type-arg]
    """The Rapid Fire play screen.

    Left panel: :class:`~rootoftheworld.ui.widgets.RapidFireWidget` — header
    with streak / score / time and a scrolling feedback log.
    Right panel: :class:`~rootoftheworld.ui.widgets.ShellWidget` — the live
    shell, exactly as in the campaign arena.

    The player works through a shuffled stream of challenges drawn from all
    rooms of the chosen world.  Solving a task advances to the next; failing
    resets the streak but keeps the same task.  After
    :data:`_RF_MAX_TASKS` solved tasks **or** :data:`_RF_SESSION_SECONDS`
    elapsed (whichever comes first) the screen switches to
    :class:`RapidFireSummaryScreen`.

    Meta-commands are intercepted:

    * ``help`` / ``?`` → push :class:`HelpScreen`; session timer paused while
      the help screen is open.
    * ``man <cmd>`` → log the man page inline; timer not paused.
    * ``look`` → re-log the current TASK line; timer not paused.
    * ``quit`` → exit the app.

    Forbidden curses push :class:`DeathScreen` exactly as the campaign arena
    does; :meth:`resume_after_death` advances to the next task on ``[R]``.
    """

    def __init__(
        self,
        ctx: GameContext,
        name: str,
        source_world: str,
        *,
        rng: random.Random | None = None,
        pool: ChallengePool | None = None,
    ) -> None:
        """Create the Rapid Fire arena.

        Args:
            ctx: The fully-wired game context.
            name: The player name (shown on the summary screen).
            source_world: The world id whose challenges form the pool.
            rng: Optional seeded ``random.Random`` for deterministic tests.
                 A fresh unseeded instance is created when ``None``.
            pool: Optional :class:`~rootoftheworld.generators.pool.ChallengePool`
                to draw challenges from.  When provided, ``_next_challenge()``
                delegates to ``pool.next(rng)`` instead of the built-in fixed
                list.  When ``None`` (the default), the existing behaviour of
                collecting challenges from the source world's rooms is used.
        """
        super().__init__()
        self._ctx: GameContext = ctx
        self._name: str = name
        self._source_world: str = source_world
        self._rng = rng if rng is not None else random.Random()
        # Optional pluggable pool; when set, takes priority over _pool list.
        self._challenge_pool: ChallengePool | None = pool

        # --- Scoring / timing state ---
        self._streak: int = 0
        self._score: int = 0
        self._tasks_attempted: int = 0
        self._tasks_solved: int = 0
        self._session_start: float = time.monotonic()
        # Cumulative elapsed seconds *before* the current un-paused segment.
        # While paused, new wall-clock time should not count against the player.
        self._elapsed_offset: float = 0.0
        # Wall-clock time when the current un-paused segment started.
        self._segment_start: float = time.monotonic()
        self._paused: bool = False

        # --- Challenge pool (legacy list-based path) ---
        # When self._challenge_pool is set, the list-based path is not used for
        # iteration.  However we keep _pool as a non-empty sentinel containing
        # the first generated challenge so that code (including tests) that checks
        # ``len(self._pool) > 0`` to determine whether challenges are available
        # continues to work correctly in both the fixed and procedural paths.
        self._pool: list[Challenge] = [] if pool is not None else self._build_pool()
        self._pool_iter_index: int = 0
        self._last_challenge_id: str | None = None

        # --- Current challenge and its persistent ExecContext ---
        self._current_challenge: Challenge = self._next_challenge()
        # After generating the first challenge via the pluggable pool, populate
        # _pool with it as a sentinel so ``len(self._pool) > 0`` is True.
        if pool is not None:
            self._pool = [self._current_challenge]
        self._current_ctx: ExecContext = self._build_exec_ctx(self._current_challenge)

        # --- Misc ---
        self._session_ended: bool = False

    # ------------------------------------------------------------------
    # Challenge pool helpers
    # ------------------------------------------------------------------

    def _build_pool(self) -> list[Challenge]:
        """Collect every challenge from all rooms of the source world.

        Falls back to an empty list if the world is not found; the arena will
        gracefully end the session immediately with a 0-score summary.

        Returns:
            A shuffled list of :class:`~rootoftheworld.challenges.model.Challenge`
            objects drawn from every room of the chosen world.
        """
        all_worlds = self._ctx.campaign.worlds
        matching = [w for w in all_worlds if w.id == self._source_world]
        if not matching:
            return []

        world = matching[0]
        challenges: list[Challenge] = []
        for room in world.rooms:
            challenges.extend(room.enemy.challenges)

        self._rng.shuffle(challenges)
        return challenges

    def _next_challenge(self) -> Challenge:
        """Return the next challenge from the pool, reshuffling when exhausted.

        When a pluggable :class:`~rootoftheworld.generators.pool.ChallengePool`
        was supplied at construction time, delegates to its ``next()`` method.
        Otherwise uses the built-in list-based path with no-immediate-repeat
        shuffling.

        Returns:
            The next :class:`~rootoftheworld.challenges.model.Challenge`.
        """
        # --- Pluggable pool path ---
        if self._challenge_pool is not None:
            return self._challenge_pool.next(self._rng)

        # --- Legacy list-based path ---
        if not self._pool:
            # Pool is empty (world not found) — return a sentinel that will
            # never be reached because on_mount ends the session immediately.
            raise RuntimeError("challenge pool is empty")

        challenge = self._pool[self._pool_iter_index]
        self._pool_iter_index += 1

        # When we exhaust the pool, reshuffle for the next pass.
        if self._pool_iter_index >= len(self._pool):
            self._rng.shuffle(self._pool)
            self._pool_iter_index = 0
            # Avoid immediate repeat with the last challenge of the old pass.
            if len(self._pool) > 1 and self._pool[0].id == self._last_challenge_id:
                self._pool[0], self._pool[1] = self._pool[1], self._pool[0]

        self._last_challenge_id = challenge.id
        return challenge

    def _build_exec_ctx(self, challenge: Challenge) -> ExecContext:
        """Build a fresh :class:`~rootoftheworld.commands.base.ExecContext` for a challenge.

        Args:
            challenge: The challenge whose setup VFS and process table to use.

        Returns:
            A new :class:`~rootoftheworld.commands.base.ExecContext` ready for
            the first submission on this task.
        """
        from rootoftheworld.commands.base import ExecContext

        vfs = challenge.setup.build()
        procs = challenge.proc_setup.build()
        procs.sync_into(vfs)
        return ExecContext(
            vfs=vfs,
            cwd=PurePosixPath(challenge.start_cwd),
            procs=procs,
        )

    # ------------------------------------------------------------------
    # Elapsed time helpers (pause-aware)
    # ------------------------------------------------------------------

    def _elapsed_seconds(self) -> int:
        """Return the total elapsed session seconds, excluding paused periods.

        Returns:
            Integer seconds elapsed during active (unpaused) play.
        """
        if self._paused:
            return int(self._elapsed_offset)
        return int(self._elapsed_offset + (time.monotonic() - self._segment_start))

    def _pause_timer(self) -> None:
        """Freeze the elapsed-time accumulator (called when opening a modal)."""
        if not self._paused:
            self._elapsed_offset += time.monotonic() - self._segment_start
            self._paused = True

    def _resume_timer(self) -> None:
        """Resume the elapsed-time accumulator (called when closing a modal)."""
        if self._paused:
            self._segment_start = time.monotonic()
            self._paused = False

    # ------------------------------------------------------------------
    # Textual lifecycle
    # ------------------------------------------------------------------

    def compose(self) -> ComposeResult:
        """Compose: left Rapid Fire panel and right shell panel."""
        from rootoftheworld.completion.completer import Completer

        completer = Completer(self._ctx.registry)
        yield RapidFireWidget(id="rf-panel")
        yield ShellWidget(completer=completer, id="shell-panel")
        yield _footer()

    def on_mount(self) -> None:
        """Initialise the UI and start the session timer."""
        # Guard: if using the legacy list path and the pool is empty, end now.
        # When a pluggable pool is active (_challenge_pool is not None), _pool
        # is intentionally empty so we skip this guard.
        if self._challenge_pool is None and not self._pool:
            # No challenges found — end immediately.
            self._end_session()
            return

        rf = self.query_one("#rf-panel", RapidFireWidget)
        rf.update_header(self._streak, self._score, 0, _RF_SESSION_SECONDS)
        rf.initialise(self._current_challenge.prompt_en)

        shell = self.query_one("#shell-panel", ShellWidget)
        shell.set_vfs_context(self._current_ctx.vfs, self._current_ctx.cwd)
        shell.focus_input()

        # Tick every second to update the time display and check session end.
        self.set_interval(1.0, self._on_second_tick)

    # ------------------------------------------------------------------
    # Timer tick
    # ------------------------------------------------------------------

    def _on_second_tick(self) -> None:
        """Update the header every second; end the session when time expires."""
        if self._session_ended:
            return
        elapsed = self._elapsed_seconds()
        rf = self.query_one("#rf-panel", RapidFireWidget)
        rf.update_header(self._streak, self._score, elapsed, _RF_SESSION_SECONDS)

        if elapsed >= _RF_SESSION_SECONDS:
            self._end_session()

    # ------------------------------------------------------------------
    # Shell widget message handler
    # ------------------------------------------------------------------

    def on_shell_widget_command_submitted(self, message: ShellWidget.CommandSubmitted) -> None:
        """Route a player submission through meta-check then validation.

        Meta-commands are intercepted first.  All other input goes to the
        validator with the current task's persistent :class:`ExecContext`.
        """
        if self._session_ended:
            return

        line = message.line
        if not line:
            return

        rf = self.query_one("#rf-panel", RapidFireWidget)
        shell = self.query_one("#shell-panel", ShellWidget)

        # --- Meta-command intercept ---
        meta_inv = match_meta(line)
        if meta_inv is not None:
            self._handle_meta(meta_inv, rf)
            return

        # --- Validate against the current challenge ---
        verdict = self._ctx.validator.evaluate(line, self._current_challenge, ctx=self._current_ctx)

        # Show stdout / stderr in the shell pane (mirrors campaign arena).
        if verdict.result is not None:
            if verdict.result.stdout:
                shell.print_output(verdict.result.stdout.rstrip("\n"))
            if verdict.result.stderr:
                shell.print_output(verdict.result.stderr.rstrip("\n"))

        # Re-sync the shell's tab-completion view with the live cwd.
        shell.set_vfs_context(self._current_ctx.vfs, self._current_ctx.cwd)

        # --- Forbidden curse ---
        if verdict.is_curse:
            curse_id = verdict.curse_id
            curse: Curse | None = None
            if curse_id is not None:
                for c in self._ctx.curse_book.curses:
                    if c.id == curse_id:
                        curse = c
                        break
            self.app.push_screen(DeathScreen(line=line, curse=curse, arena_screen=self))
            return

        # --- Parse error ---
        if not verdict.parsed:
            rf.log_message(f"  [error]  {verdict.parse_error or 'parse error'}")
            self._streak = 0
            self._tasks_attempted += 1
            return

        # --- Unknown command (exit 127) ---
        if verdict.result is not None and verdict.result.exit_code == 127:
            rf.log_message("  [error]  command not found")
            self._streak = 0
            self._tasks_attempted += 1
            return

        # --- Goal met → advance ---
        if verdict.goal_met:
            self._streak += 1
            self._score += _RF_POINTS_PER_TASK
            self._tasks_solved += 1
            self._tasks_attempted += 1
            # Record the successful cast in the spellbook.
            self.app.spellbook.record(  # type: ignore[attr-defined]
                line,
                world_id=self._source_world,
                phase=self._tasks_solved - 1,
            )
            rf.log_message(f"  [correct]  +{_RF_POINTS_PER_TASK}  streak {self._streak}")
            elapsed = self._elapsed_seconds()
            rf.update_header(self._streak, self._score, elapsed, _RF_SESSION_SECONDS)

            if self._tasks_solved >= _RF_MAX_TASKS:
                self._end_session()
                return

            # Advance to the next challenge.
            self._current_challenge = self._next_challenge()
            self._current_ctx = self._build_exec_ctx(self._current_challenge)
            rf.set_task(self._current_challenge.prompt_en)
            shell.set_vfs_context(self._current_ctx.vfs, self._current_ctx.cwd)
            return

        # --- Goal not met → miss feedback ---
        self._streak = 0
        self._tasks_attempted += 1

        # Produce a brief, diagnostic miss message (mirrors campaign arena style).
        if verdict.missing_tokens:
            descriptions = [t.description for t in verdict.missing_tokens if t.description]
            if descriptions:
                rf.log_message(f"  [miss]  {'; '.join(descriptions)}")
            else:
                rf.log_message("  [miss]  ran but goal not met — try again")
        else:
            rf.log_message("  [miss]  ran but goal not met — try again")

    # ------------------------------------------------------------------
    # Meta-command handler
    # ------------------------------------------------------------------

    def _handle_meta(self, meta: MetaInvocation, rf: RapidFireWidget) -> None:
        """Dispatch a Rapid Fire meta-command.

        ``help`` / ``?`` pause the session timer while the help modal is open.
        ``man`` logs the page inline without pausing.  ``look`` re-logs the
        current task.  ``quit`` exits the app.

        Args:
            meta: The recognised meta invocation.
            rf: The Rapid Fire widget for inline log output.
        """
        if meta.command == MetaCommand.HELP:
            self._pause_timer()
            self.app.push_screen(
                HelpScreen(encounter=None),
                callback=self._on_help_closed,
            )

        elif meta.command == MetaCommand.SPELLBOOK:
            self._pause_timer()
            self.app.push_screen(
                SpellbookScreen(),
                callback=self._on_spellbook_closed,
            )

        elif meta.command == MetaCommand.MAN:
            cmd_name = meta.argument
            text = self._ctx.manpages.get(cmd_name, f"No manual entry for '{cmd_name}'.")
            rf.log_message(f"  man {cmd_name}")
            for ln in text.split("\n"):
                rf.log_message(f"  {ln}")

        elif meta.command == MetaCommand.LOOK:
            rf.log_message(f"  TASK:  {self._current_challenge.prompt_en.strip()}")

        elif meta.command == MetaCommand.QUIT:
            self.app.exit()

    def _on_help_closed(self, _: object) -> None:
        """Resume the session timer when the HelpScreen closes."""
        self._resume_timer()

    def _on_spellbook_closed(self, _: object) -> None:
        """Resume the session timer when the SpellbookScreen closes."""
        self._resume_timer()

    # ------------------------------------------------------------------
    # Session end
    # ------------------------------------------------------------------

    def _end_session(self) -> None:
        """Transition to the summary screen.

        Idempotent — safe to call multiple times (guards with
        :attr:`_session_ended`).
        """
        if self._session_ended:
            return
        self._session_ended = True
        elapsed = self._elapsed_seconds()
        self.app.switch_screen(
            RapidFireSummaryScreen(
                ctx=self._ctx,
                name=self._name,
                score=self._score,
                streak=self._streak,
                tasks_attempted=self._tasks_attempted,
                tasks_solved=self._tasks_solved,
                elapsed_seconds=elapsed,
                source_world=self._source_world,
            )
        )

    # ------------------------------------------------------------------
    # Death-screen resume (curse path — mirrors campaign arena)
    # ------------------------------------------------------------------

    def resume_after_death(self) -> None:
        """Advance to the next task after a curse death (``[R]`` key).

        The player served their "death" — we move on rather than replaying
        the same task that triggered the curse.
        """
        if self._session_ended:
            return
        # Advance to the next challenge (do not penalise the streak further —
        # the curse already cost the player by resetting it to 0).
        self._streak = 0
        self._tasks_attempted += 1
        self._current_challenge = self._next_challenge()
        self._current_ctx = self._build_exec_ctx(self._current_challenge)

        rf = self.query_one("#rf-panel", RapidFireWidget)
        shell = self.query_one("#shell-panel", ShellWidget)
        rf.set_task(self._current_challenge.prompt_en)
        shell.set_vfs_context(self._current_ctx.vfs, self._current_ctx.cwd)
        shell.focus_input()


# ---------------------------------------------------------------------------
# RapidFireSummaryScreen
# ---------------------------------------------------------------------------


class RapidFireSummaryScreen(Screen):  # type: ignore[type-arg]
    """The Rapid Fire session summary screen.

    Shown after the session ends (time up or 10 tasks solved). Displays the
    final score, peak streak, tasks attempted vs. solved, and elapsed time.
    Offers ``[Play again]`` (same category) and ``[Title]`` actions.
    """

    def __init__(
        self,
        ctx: GameContext,
        name: str,
        score: int,
        streak: int,
        tasks_attempted: int,
        tasks_solved: int,
        elapsed_seconds: int,
        source_world: str,
    ) -> None:
        """Create the summary screen.

        Args:
            ctx: The game context.
            name: The player name.
            score: Final accumulated score.
            streak: The peak streak at the moment the session ended.
            tasks_attempted: Total tasks attempted (including misses).
            tasks_solved: Tasks correctly solved.
            elapsed_seconds: Total active seconds this session.
            source_world: The world id played (used for "play again").
        """
        super().__init__()
        self._ctx: GameContext = ctx
        self._name: str = name
        self._score: int = score
        self._streak: int = streak
        self._tasks_attempted: int = tasks_attempted
        self._tasks_solved: int = tasks_solved
        self._elapsed: int = elapsed_seconds
        self._source_world: str = source_world

    def compose(self) -> ComposeResult:
        """Compose the summary screen."""
        mins, secs = divmod(self._elapsed, 60)
        time_str = f"{mins}:{secs:02d}"

        body_lines = [
            f"  Player:          {self._name}",
            f"  Score:           {self._score}",
            f"  Streak:          {self._streak}",
            f"  Tasks solved:    {self._tasks_solved} / {self._tasks_attempted}",
            f"  Time:            {time_str}",
        ]
        body = "\n".join(body_lines)

        yield Static("RAPID FIRE — SESSION OVER", id="rf-summary-title")
        yield Static(body, id="rf-summary-body")
        with Container(id="rf-summary-actions-row", classes="actions-row"):
            yield Button("Play again", id="btn-rf-summary-play-again", classes="action-btn")
            yield Button("Title", id="btn-rf-summary-title", classes="action-btn")
        yield _footer()

    # Arrow keys move focus between the action buttons; Enter activates the
    # focused button (Textual's default Button behaviour). Letter shortcuts
    # stay as hidden accelerators for muscle memory.
    BINDINGS = [
        Binding("p", "play_again", show=False),
        Binding("P", "play_again", show=False),
        Binding("t", "to_title", show=False),
        Binding("T", "to_title", show=False),
        Binding("escape", "to_title", show=False),
        Binding("q", "to_title", show=False),
        Binding("left", "focus_previous", show=False),
        Binding("right", "focus_next", show=False),
        Binding("up", "focus_previous", show=False),
        Binding("down", "focus_next", show=False),
    ]

    def on_mount(self) -> None:
        """Focus the primary action so arrow-keys + Enter just work."""
        try:
            self.query_one("#btn-rf-summary-play-again", Button).focus()
        except Exception:
            pass

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Click or Enter on a button → dispatch to the matching action."""
        if event.button.id == "btn-rf-summary-play-again":
            self.action_play_again()
        elif event.button.id == "btn-rf-summary-title":
            self.action_to_title()

    def action_focus_next(self) -> None:
        """Bind for ``right`` / ``down``."""
        self.focus_next()

    def action_focus_previous(self) -> None:
        """Bind for ``left`` / ``up``."""
        self.focus_previous()

    def action_play_again(self) -> None:
        """``[P]`` — start a new Rapid Fire session in the same category."""
        self.app.switch_screen(
            RapidFireArenaScreen(
                ctx=self._ctx,
                name=self._name,
                source_world=self._source_world,
            )
        )

    def action_to_title(self) -> None:
        """``[T]`` / Enter / Esc — return to the title screen."""
        self.app.switch_screen(TitleScreen(ctx=self._ctx))


# ---------------------------------------------------------------------------
# Private: Sundered Sanctum arena (reuses ArenaScreen logic for optional world)
# ---------------------------------------------------------------------------


class _SanctumsArenaScreen(ArenaScreen):
    """An arena screen that begins in the optional Sundered Sanctum world.

    Inherits all arena logic from :class:`ArenaScreen`; just overrides
    ``_start_encounter`` to pull rooms from the optional worlds list instead
    of the campaign list.
    """

    def __init__(self, name: str, difficulty: Difficulty, ctx: GameContext) -> None:
        super().__init__(name=name, difficulty=difficulty, ctx=ctx)
        self._sanctum_room_index: int = 0

    def _current_world(self) -> object:
        """Return the first optional world (the Sundered Sanctum)."""
        optional = self._ctx.campaign.optional_worlds
        if not optional:
            # Fallback — should not happen.
            return self._ctx.campaign.campaign_worlds[0]
        return optional[0]

    def _current_room(self) -> object:
        """Return the current Sanctum room."""
        world = self._current_world()
        return world.rooms[self._sanctum_room_index]  # type: ignore[attr-defined]

    def _advance_or_end(self) -> None:
        """Advance within the Sanctum or show the true ending."""
        world = self._current_world()
        rooms = world.rooms  # type: ignore[attr-defined]

        # Check for true ending (First Wizard with redemption resolution).
        if self._encounter is not None:
            enemy = self._encounter.enemy
            if enemy.resolution == EncounterResolution.REDEMPTION:
                elapsed = int(time.monotonic() - self._start_time)
                self.app.switch_screen(
                    TrueEndingScreen(score=self._total_score, elapsed_seconds=elapsed)
                )
                return

        if self._sanctum_room_index < len(rooms) - 1:
            self._sanctum_room_index += 1
            self._start_encounter()
        else:
            # End of Sanctum without hitting the true ending condition.
            elapsed = int(time.monotonic() - self._start_time)
            self.app.switch_screen(
                TrueEndingScreen(score=self._total_score, elapsed_seconds=elapsed)
            )
