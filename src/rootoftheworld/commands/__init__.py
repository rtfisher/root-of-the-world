"""Shell commands — one module per command family, all sharing :mod:`base`.

The five command modules are independent and implemented in parallel; each exposes
a ``register(registry)`` function. :func:`build_default_registry` wires them all.
"""

from __future__ import annotations

from rootoftheworld.commands.base import (
    BaseCommand,
    CommandHandler,
    CommandRegistry,
    ExecContext,
    ExecResult,
)

__all__ = [
    "BaseCommand",
    "CommandHandler",
    "CommandRegistry",
    "ExecContext",
    "ExecResult",
    "build_default_registry",
]


def build_default_registry() -> CommandRegistry:
    """Construct a registry populated with every game command."""
    from rootoftheworld.commands import archive, core, filters, process, regex

    registry = CommandRegistry()
    for module in (core, filters, archive, process, regex):
        module.register(registry)
    return registry
