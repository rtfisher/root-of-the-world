"""The command-handler protocol — the linchpin contract of the whole game.

Every shell command is a :class:`CommandHandler`. Because all handlers share this
one tiny interface, the commands packages can be implemented fully in parallel.

CONTRACT (frozen): :class:`ExecContext`, :class:`ExecResult`, the
:class:`CommandHandler` protocol, and :class:`CommandRegistry` are the seam between
the executor and every command. Do not change a signature here without architect
sign-off.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Protocol, runtime_checkable

from rootoftheworld.procs.table import ProcessTable
from rootoftheworld.vfs.vfs import VFS

#: Conventional exit codes (coreutils-flavoured).
EXIT_SUCCESS = 0
EXIT_GENERAL_ERROR = 1
EXIT_USAGE_ERROR = 2
EXIT_COMMAND_NOT_FOUND = 127


@dataclass
class ExecContext:
    """Everything a command needs to run.

    Attributes:
        vfs: The filesystem the command reads and (in place) mutates.
        procs: The virtual process table — the second piece of sandbox state,
            mutated in place by ``kill``/``pkill``/``nice``/``&``. Cloned per
            challenge attempt exactly like ``vfs``.
        cwd: Absolute current working directory for resolving relative paths.
        env: Environment variables (e.g. ``HOME``, ``PWD``, ``USER``).
        stdin: Text piped in from the previous pipeline stage (``""`` if none).
    """

    vfs: VFS
    cwd: PurePosixPath
    procs: ProcessTable = field(default_factory=ProcessTable)
    env: dict[str, str] = field(default_factory=dict)
    stdin: str = ""

    def with_stdin(self, stdin: str) -> ExecContext:
        """Return a shallow copy with ``stdin`` replaced.

        The executor uses this to feed one stage's output into the next; ``vfs``
        and ``procs`` are intentionally shared so mutations thread through the
        whole pipeline.
        """
        return ExecContext(vfs=self.vfs, cwd=self.cwd, procs=self.procs, env=self.env, stdin=stdin)


@dataclass
class ExecResult:
    """The outcome of running a command or pipeline.

    The VFS is mutated in place on :attr:`ExecContext.vfs`; there is no separate
    mutations channel. ``new_cwd`` is the *sole* exception — ``cd`` cannot mutate
    the VFS to express a directory change, so it reports the new cwd here and the
    executor / shell session applies it.

    Attributes:
        stdout: Standard output text.
        stderr: Standard error text.
        exit_code: 0 on success, non-zero on failure.
        new_cwd: Set only by ``cd`` to request a working-directory change.
    """

    stdout: str = ""
    stderr: str = ""
    exit_code: int = EXIT_SUCCESS
    new_cwd: PurePosixPath | None = None

    @property
    def ok(self) -> bool:
        """True when the command exited successfully."""
        return self.exit_code == EXIT_SUCCESS


@runtime_checkable
class CommandHandler(Protocol):
    """The interface every command implements.

    Attributes:
        name: The command name as typed (e.g. ``"ls"``).
    """

    name: str

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
        """Execute the command. ``args`` excludes ``argv[0]`` (the command name)."""
        ...

    def complete(self, partial: str, ctx: ExecContext) -> list[str]:
        """Return flag/argument completions for the token ``partial``.

        Path and command-name completion is handled centrally by the completion
        engine; this method supplies command-specific flag suggestions only.
        """
        ...


class BaseCommand:
    """Convenience base class for command handlers.

    Subclasses set :attr:`name` and implement :meth:`run`. :meth:`complete`
    defaults to no suggestions; commands with flags should override it.
    """

    name: str = ""

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:  # pragma: no cover - abstract
        """Execute the command. Must be overridden."""
        raise NotImplementedError

    def complete(self, partial: str, ctx: ExecContext) -> list[str]:
        """Return flag completions for ``partial`` (default: none)."""
        return []


class CommandRegistry:
    """A lookup table mapping command names to their handlers."""

    def __init__(self) -> None:
        self._handlers: dict[str, CommandHandler] = {}

    def register(self, handler: CommandHandler) -> None:
        """Add ``handler`` to the registry, keyed by ``handler.name``."""
        if not handler.name:
            raise ValueError("command handler has no name")
        self._handlers[handler.name] = handler

    def get(self, name: str) -> CommandHandler | None:
        """Return the handler for ``name``, or ``None`` if unregistered."""
        return self._handlers.get(name)

    def names(self) -> list[str]:
        """Return all registered command names, sorted."""
        return sorted(self._handlers)

    def __contains__(self, name: object) -> bool:
        return name in self._handlers

    def __len__(self) -> int:
        return len(self._handlers)
