"""Textual widgets for Root of the World.

Key widgets:

* :class:`TorchWidget` — the burning-torch / shrinking-bar encounter timer.
* :class:`ArenaWidget` — the left panel: enemy ASCII art, HP bars, the English prompt,
  and a small combat log.
* :class:`ShellWidget` — the live right-hand shell: input line with history, colour
  output, and tab-completion wired to :class:`~rootoftheworld.completion.Completer`.

No game rule lives in any widget. They read :class:`EncounterState` and forward
keystrokes to the encounter engine; all judgement is in the headless core.
"""

from __future__ import annotations

from pathlib import PurePosixPath

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.events import Key
from textual.message import Message
from textual.widget import Widget
from textual.widgets import Input, Label, ProgressBar, RichLog, Static

from rootoftheworld.combat.encounter import EncounterState
from rootoftheworld.completion.completer import Completer
from rootoftheworld.vfs.vfs import VFS

__all__ = ["ArenaWidget", "RapidFireWidget", "ShellWidget", "TorchWidget"]

# Maximum number of lines kept in the combat log (keeps the UI responsive).
_LOG_MAX_LINES = 200

# Maximum shell history entries recalled by ↑/↓.
_HISTORY_MAX = 100


class TorchWidget(Widget):
    """A shrinking progress-bar that shows how much torch is left.

    The torch is the encounter timer *and* the player's remaining life (in a
    sense — when it burns out, the player takes damage). The bar changes colour
    as it depletes: warm orange when full, dim red when nearly out.

    It is updated by :class:`~rootoftheworld.ui.screens.ArenaScreen` each time
    ``Encounter.tick()`` returns a new :class:`EncounterState`.
    """

    DEFAULT_CSS = ""

    def compose(self) -> ComposeResult:
        """Compose: a label line and a progress bar."""
        yield Label("", id="torch-label")
        yield ProgressBar(total=100, show_eta=False, show_percentage=False, id="torch-bar")

    def on_mount(self) -> None:
        """Initialise the bar to full on mount."""
        self._refresh_display(1.0)

    def set_torch(self, remaining: float, maximum: float) -> None:
        """Update the torch from raw remaining/maximum seconds.

        Args:
            remaining: Seconds of torch left.
            maximum: Full torch duration in seconds.
        """
        fraction = max(0.0, min(1.0, remaining / maximum)) if maximum > 0 else 0.0
        self._refresh_display(fraction)

    def _refresh_display(self, fraction: float) -> None:
        """Recompute the label text and bar fill.

        Args:
            fraction: Value in [0.0, 1.0] representing torch remaining.
        """
        label = self.query_one("#torch-label", Label)
        bar = self.query_one("#torch-bar", ProgressBar)

        # Fill char conveys urgency without colour (colour handled by CSS).
        # The widget is still named TorchWidget internally — only the on-screen
        # label changes to "INITIATIVE" for a more RPG / tabletop feel.
        fill = "▓" if fraction > 0.25 else ("░" if fraction > 0.05 else " ")
        pct = int(fraction * 100)
        label.update(f"{fill} INITIATIVE  {pct:3d}%")
        bar.update(progress=pct)


class ArenaWidget(Widget):
    """The left arena panel: enemy, HP bars, challenge prompt, and combat log.

    Updated by :class:`~rootoftheworld.ui.screens.ArenaScreen` on every tick
    and submit event. The widget is *purely presentational* — it never calls
    any engine method itself.
    """

    DEFAULT_CSS = ""

    def __init__(self, **kwargs: object) -> None:
        """Create the widget with empty initial state."""
        super().__init__(**kwargs)  # type: ignore[arg-type]
        self._enemy_name: str = ""

    def compose(self) -> ComposeResult:
        """Compose the left panel layout.

        Vertical stack — top to bottom:

        * enemy name (one line)
        * HP bars (enemy + player)
        * torch widget
        * **pinned challenge prompt** — a small bordered Static that holds the
          current TASK so it stays visible while the log below scrolls
        * scrolling combat log for feedback
        """
        with Vertical():
            yield Static("", id="enemy-name")
            with Vertical(id="hp-bars"):
                yield Label("", id="enemy-hp-label")
                yield ProgressBar(
                    total=100, show_eta=False, show_percentage=False, id="enemy-hp-bar"
                )
                yield Label("", id="player-hp-label")
                yield ProgressBar(
                    total=100, show_eta=False, show_percentage=False, id="player-hp-bar"
                )
            yield TorchWidget(id="torch-widget")
            yield Static("", id="challenge-prompt")
            yield RichLog(max_lines=_LOG_MAX_LINES, markup=False, wrap=True, id="combat-log")

    def initialise(self, enemy_name: str, ascii_art: str, challenge_prompt: str) -> None:
        """Reset the panel and pin the opening task at the top.

        Sets the enemy name, pins the TASK in the dedicated prompt Static (so it
        never scrolls out of view), and clears the combat log for fresh feedback.
        The ``ascii_art`` parameter is accepted for back-compat but ignored.
        """
        del ascii_art
        self._enemy_name = enemy_name
        self.query_one("#enemy-name", Static).update(enemy_name)
        self.query_one("#challenge-prompt", Static).update(f"TASK:  {challenge_prompt.strip()}")
        self.query_one("#combat-log", RichLog).clear()

    def update_state(self, state: EncounterState) -> None:
        """Refresh all reactive elements from the given encounter snapshot.

        Args:
            state: A fresh :class:`EncounterState` from the engine.
        """
        # Enemy HP.
        enemy_pct = int(state.enemy_hp / state.enemy_max_hp * 100) if state.enemy_max_hp else 0
        self.query_one("#enemy-hp-label", Label).update(
            f"  {self._enemy_name}  HP: {int(state.enemy_hp)}/{int(state.enemy_max_hp)}"
        )
        self.query_one("#enemy-hp-bar", ProgressBar).update(progress=enemy_pct)

        # Player HP.
        player_pct = int(state.player_hp / state.player_max_hp * 100) if state.player_max_hp else 0
        self.query_one("#player-hp-label", Label).update(
            f"  You  HP: {int(state.player_hp)}/{int(state.player_max_hp)}"
        )
        self.query_one("#player-hp-bar", ProgressBar).update(progress=player_pct)

        # Torch.
        self.query_one("#torch-widget", TorchWidget).set_torch(
            state.torch_remaining, state.torch_max
        )

    def set_challenge_prompt(self, prompt: str) -> None:
        """Pin a new TASK at the top and log a brief transition line.

        Updates the dedicated prompt Static so the new TASK is always visible,
        and drops a short divider into the combat log so the player sees the
        moment of phase advance in their feedback history.
        """
        self.query_one("#challenge-prompt", Static).update(f"TASK:  {prompt.strip()}")
        log = self.query_one("#combat-log", RichLog)
        log.write("── new task ──")

    def log_message(self, message: str) -> None:
        """Append a line to the combat log.

        Args:
            message: Plain-text line to display.
        """
        if message:
            self.query_one("#combat-log", RichLog).write(message)


class RapidFireWidget(Widget):
    """The left panel for Rapid Fire mode.

    Displays a single-line header with streak / score / time and a scrolling
    feedback log below it.  No HP bars, no torch — just the score state.

    Updated by :class:`~rootoftheworld.ui.screens.RapidFireArenaScreen` every
    second (time) and after every submission (streak / score / task).
    """

    DEFAULT_CSS = ""

    def compose(self) -> ComposeResult:
        """Compose: header Static + pinned task Static + scrolling RichLog.

        The pinned task stays visible while feedback piles up in the log below.
        """
        yield Static("", id="rf-header")
        yield Static("", id="rf-task")
        yield RichLog(max_lines=_LOG_MAX_LINES, markup=False, wrap=True, id="rf-log")

    def update_header(self, streak: int, score: int, elapsed_s: int, total_s: int) -> None:
        """Refresh the header line with current game state.

        Args:
            streak: Current consecutive-correct-answer streak.
            score: Total accumulated score this session.
            elapsed_s: Seconds elapsed in this session.
            total_s: Session time limit in seconds.
        """
        remaining = max(0, total_s - elapsed_s)
        mins_rem, secs_rem = divmod(remaining, 60)
        time_str = f"{mins_rem}:{secs_rem:02d} / {total_s // 60}:00"
        self.query_one("#rf-header", Static).update(
            f"STREAK: {streak}    SCORE: {score}    TIME: {time_str}"
        )

    def set_task(self, prompt: str) -> None:
        """Pin a new TASK at the top and drop a short divider into the log.

        Args:
            prompt: The challenge's ``prompt_en`` text.
        """
        self.query_one("#rf-task", Static).update(f"TASK:  {prompt.strip()}")
        self.query_one("#rf-log", RichLog).write("── next ──")

    def initialise(self, prompt: str) -> None:
        """Pin the first TASK and clear the log.

        Args:
            prompt: The first challenge's ``prompt_en`` text.
        """
        self.query_one("#rf-task", Static).update(f"TASK:  {prompt.strip()}")
        self.query_one("#rf-log", RichLog).clear()

    def log_message(self, message: str) -> None:
        """Append a line to the feedback log.

        Args:
            message: Plain-text line to display.
        """
        if message:
            self.query_one("#rf-log", RichLog).write(message)


class ShellWidget(Widget):
    """The right shell panel: history-aware input with tab-completion.

    Manages:

    * A scrolling output pane (:class:`~textual.widgets.RichLog`) showing the
      player's previous commands and their results.
    * A prompt line (``❯ ``) with a plain :class:`~textual.widgets.Input` widget.
    * ↑ / ↓ key navigation through command history.
    * Tab-completion via :class:`~rootoftheworld.completion.Completer`.

    The widget posts a :class:`ShellWidget.CommandSubmitted` message to the
    screen when Enter is pressed; the screen routes the submission to the engine.

    No game rule lives here. The widget does not know whether a command is correct.
    """

    # ------------------------------------------------------------------
    # Message posted to the parent screen
    # ------------------------------------------------------------------

    class CommandSubmitted(Message):
        """Emitted when the player presses Enter in the shell input.

        Attributes:
            line: The raw input text (stripped).
        """

        def __init__(self, line: str) -> None:
            super().__init__()
            self.line = line

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------

    DEFAULT_CSS = ""

    def __init__(self, completer: Completer, **kwargs: object) -> None:
        """Create the shell widget.

        Args:
            completer: The completion engine to use for Tab completions.
        """
        super().__init__(**kwargs)  # type: ignore[arg-type]
        self._completer = completer
        self._history: list[str] = []
        self._history_pos: int = -1  # -1 means "at the live line"
        self._live_line: str = ""  # stashed current line when browsing history
        self._vfs: VFS | None = None
        self._cwd: PurePosixPath = PurePosixPath("/")

    def compose(self) -> ComposeResult:
        """Compose: output pane + prompt row."""
        # wrap=True so long command output (and shell errors) flow onto the
        # next line instead of being clipped behind a horizontal scrollbar.
        yield RichLog(max_lines=_LOG_MAX_LINES, markup=False, wrap=True, id="shell-output")
        with Horizontal(id="shell-input-row"):
            yield Label("❯ ", id="shell-prompt-label")
            yield Input(placeholder="", id="shell-input")

    def on_mount(self) -> None:
        """Focus the input on mount so the player can type immediately."""
        self.query_one("#shell-input", Input).focus()

    # ------------------------------------------------------------------
    # Public API used by ArenaScreen
    # ------------------------------------------------------------------

    def set_vfs_context(self, vfs: VFS, cwd: PurePosixPath) -> None:
        """Update the VFS + cwd used for tab-completion.

        Args:
            vfs: The challenge's setup VFS.
            cwd: The challenge's start working directory.
        """
        self._vfs = vfs
        self._cwd = cwd

    def print_output(self, text: str) -> None:
        """Write a line to the output pane.

        Args:
            text: Plain text to display (no Rich markup).
        """
        if text:
            self.query_one("#shell-output", RichLog).write(text)

    def clear_input(self) -> None:
        """Clear the input field after a submission."""
        self.query_one("#shell-input", Input).value = ""

    def focus_input(self) -> None:
        """Return keyboard focus to the input field."""
        self.query_one("#shell-input", Input).focus()

    # ------------------------------------------------------------------
    # Key event handlers
    # ------------------------------------------------------------------

    def on_key(self, event: Key) -> None:
        """Intercept ↑, ↓, Tab, and Ctrl-C before Textual's default handling."""
        inp = self.query_one("#shell-input", Input)

        if event.key == "up":
            event.stop()
            self._history_up(inp)
        elif event.key == "down":
            event.stop()
            self._history_down(inp)
        elif event.key == "tab":
            event.stop()
            self._do_tab_complete(inp)
        elif event.key == "ctrl+c":
            event.stop()
            self._live_line = ""
            self._history_pos = -1
            inp.value = ""

    def on_input_submitted(self, event: Input.Submitted) -> None:
        """Handle Enter in the input field.

        Adds the line to history and posts :class:`CommandSubmitted`.
        """
        line = event.value.strip()
        event.stop()

        # Reset history-browsing position.
        self._history_pos = -1
        self._live_line = ""

        # Clear the input immediately.
        self.query_one("#shell-input", Input).value = ""

        if line:
            # Avoid duplicating the most-recent history entry.
            if not self._history or self._history[-1] != line:
                self._history.append(line)
                if len(self._history) > _HISTORY_MAX:
                    self._history = self._history[-_HISTORY_MAX:]

        # Echo the submitted command in the output pane.
        self.query_one("#shell-output", RichLog).write(f"❯ {line}")

        # Notify the parent screen so it can route to the engine.
        self.post_message(self.CommandSubmitted(line))

    # ------------------------------------------------------------------
    # History navigation helpers
    # ------------------------------------------------------------------

    def _history_up(self, inp: Input) -> None:
        """Move one step backwards through command history."""
        if not self._history:
            return
        if self._history_pos == -1:
            # Stash whatever the player is currently typing.
            self._live_line = inp.value
            self._history_pos = len(self._history) - 1
        elif self._history_pos > 0:
            self._history_pos -= 1
        inp.value = self._history[self._history_pos]
        # Move cursor to end of the recalled line.
        inp.cursor_position = len(inp.value)

    def _history_down(self, inp: Input) -> None:
        """Move one step forwards in history (towards the live line)."""
        if self._history_pos == -1:
            return
        if self._history_pos < len(self._history) - 1:
            self._history_pos += 1
            inp.value = self._history[self._history_pos]
        else:
            # Scrolled past the end — restore the stashed live line.
            self._history_pos = -1
            inp.value = self._live_line
        inp.cursor_position = len(inp.value)

    # ------------------------------------------------------------------
    # Tab completion
    # ------------------------------------------------------------------

    def _do_tab_complete(self, inp: Input) -> None:
        """Perform tab completion on the current input line.

        Uses the :class:`~rootoftheworld.completion.Completer` with the current
        VFS and cwd. Inserts the unambiguous suffix; shows candidates in the
        output pane when there are multiple matches.
        """
        if self._vfs is None:
            return

        line = inp.value
        cursor = inp.cursor_position

        result = self._completer.complete(line, cursor, self._vfs, self._cwd)

        if result.insert:
            # Splice the common suffix in at the cursor position.
            new_value = line[:cursor] + result.insert + line[cursor:]
            inp.value = new_value
            inp.cursor_position = cursor + len(result.insert)

        if len(result.candidates) > 1:
            # Multiple matches — show them so the player can see their options.
            self.query_one("#shell-output", RichLog).write("  ".join(result.candidates))
        elif len(result.candidates) == 1 and not result.insert:
            # Unique match but nothing to insert (already complete) — confirm it.
            self.query_one("#shell-output", RichLog).write(result.candidates[0])
