"""The injectable clock — the single source of time for combat.

Game logic never calls :func:`time.monotonic` directly. The TUI uses a
:class:`RealClock`; tests use a :class:`ManualClock` whose time only moves when
:meth:`ManualClock.advance` is called, making every combat test deterministic.

This module is provided complete by the architect: the contract *is* the
implementation.
"""

from __future__ import annotations

import time
from typing import Protocol, runtime_checkable


@runtime_checkable
class Clock(Protocol):
    """A source of monotonically non-decreasing time, in seconds."""

    def now(self) -> float:
        """Return the current time in seconds."""
        ...


class RealClock:
    """A clock backed by :func:`time.monotonic` — used by the running game."""

    def now(self) -> float:
        """Return the current monotonic time in seconds."""
        return time.monotonic()


class ManualClock:
    """A test clock. Time advances only via :meth:`advance` or :meth:`set`."""

    def __init__(self, start: float = 0.0) -> None:
        """Create a manual clock reading ``start`` seconds."""
        self._t = start

    def now(self) -> float:
        """Return the current (manually controlled) time."""
        return self._t

    def advance(self, seconds: float) -> None:
        """Move time forward by ``seconds`` (must be non-negative)."""
        if seconds < 0:
            raise ValueError("cannot advance the clock backwards")
        self._t += seconds

    def set(self, seconds: float) -> None:
        """Set the clock to an absolute time."""
        self._t = seconds
