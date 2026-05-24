"""Shared pytest fixtures for the whole suite.

Fixtures here are deliberately minimal and headless. Combat tests get a
:class:`ManualClock` so time is fully controlled; nothing in the suite touches
the wall clock or the real filesystem outside ``tmp_path``.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from rootoftheworld.combat.clock import ManualClock
from rootoftheworld.commands import build_default_registry
from rootoftheworld.commands.base import CommandRegistry


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Auto-mark the procedural-challenge generator suites as ``slow``.

    Each ``tests/unit/test_generators_*.py`` file fans out ~50 seeds per
    template, producing ~1200+ cases that take ~15 min to run. Per-commit CI
    runs ``pytest -m "not slow"`` to stay snappy; the nightly workflow runs
    the full suite. Marking by filename keeps the test files themselves clean
    (no marker boilerplate at the top of every generator module).
    """
    slow = pytest.mark.slow
    for item in items:
        if "test_generators_" in item.nodeid.split("::", 1)[0]:
            item.add_marker(slow)


@pytest.fixture
def manual_clock() -> ManualClock:
    """A deterministic clock starting at t=0."""
    return ManualClock()


@pytest.fixture
def registry() -> CommandRegistry:
    """A command registry populated with every game command."""
    return build_default_registry()


@pytest.fixture
def content_root() -> Path:
    """Path to the bundled content directory."""
    import rootoftheworld

    return Path(rootoftheworld.__file__).resolve().parent / "content"
