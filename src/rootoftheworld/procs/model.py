"""The process model: states, signals, and the :class:`Process` record.

Provided complete by the architect — these small, deterministic types are the
frozen vocabulary the process table, the process commands, and content all share.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from enum import Enum

DEFAULT_OWNER = "sojourner"


class ProcessState(Enum):
    """The lifecycle state of a process (the letter mirrors ``ps`` output)."""

    RUNNING = "R"
    SLEEPING = "S"
    STOPPED = "T"  # job-control stopped (SIGSTOP); resumed by SIGCONT
    ZOMBIE = "Z"  # terminated, not yet reaped


class Signal(Enum):
    """The signals the game models.

    ``SIGKILL`` and ``SIGSTOP`` are unblockable — a process can never list them in
    :attr:`Process.ignores`. Every other signal can be warded against.
    """

    SIGHUP = 1
    SIGINT = 2
    SIGKILL = 9
    SIGTERM = 15
    SIGCONT = 18
    SIGSTOP = 19

    @property
    def unblockable(self) -> bool:
        """True for signals that can never be ignored (``SIGKILL``, ``SIGSTOP``)."""
        return self in (Signal.SIGKILL, Signal.SIGSTOP)

    @classmethod
    def parse(cls, token: str) -> Signal | None:
        """Parse a ``kill`` signal argument into a :class:`Signal`.

        Accepts ``-9``, ``9``, ``KILL``, ``SIGKILL``, ``-SIGTERM``, ``-TERM`` …
        Returns ``None`` if the token names no known signal.
        """
        text = token.strip()
        if text.startswith("-"):
            text = text[1:]
        if not text:
            return None
        if text.isdigit():
            number = int(text)
            return next((s for s in cls if s.value == number), None)
        name = text.upper()
        if not name.startswith("SIG"):
            name = "SIG" + name
        try:
            return cls[name]
        except KeyError:
            return None


@dataclass
class Process:
    """One running process in the virtual process table.

    Attributes:
        pid: Process identifier (unique within a table).
        command: The command line — the process's "true name".
        owner: Owning username.
        state: Lifecycle state.
        nice: Scheduling niceness, ``-20`` (highest priority) to ``19``.
        background: True for a job started with ``&`` or moved by ``bg``.
        ignores: Signal *names* this process ignores (e.g. ``{"SIGTERM"}``).
            Unblockable signals are honoured even if listed here.
        ppid: Parent PID (cosmetic; defaults to 1, the init-like Root).
    """

    pid: int
    command: str
    owner: str = DEFAULT_OWNER
    state: ProcessState = ProcessState.RUNNING
    nice: int = 0
    background: bool = False
    ignores: frozenset[str] = frozenset()
    ppid: int = 1

    def clone(self) -> Process:
        """Return an independent copy (the process table is cloned per attempt)."""
        return dataclasses.replace(self)

    def ignores_signal(self, signal: Signal) -> bool:
        """True if this process would ignore ``signal`` (never for unblockable ones)."""
        return not signal.unblockable and signal.name in self.ignores
