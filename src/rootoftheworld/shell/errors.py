"""Shell-layer error types."""

from __future__ import annotations


class ShellError(Exception):
    """Base class for errors raised by the shell layer."""


class ParseError(ShellError):
    """The tokenizer or parser rejected malformed input.

    A :class:`ParseError` is never fatal to the game: the executor catches it and
    turns it into an :class:`~rootoftheworld.commands.base.ExecResult` with a
    shell-style ``stderr`` message and a non-zero exit code (2).
    """
