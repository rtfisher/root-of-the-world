"""The shell: tokenizer, parser, and executor over the virtual filesystem.

Public API::

    from rootoftheworld.shell import tokenize, parse, Executor, ShellSession
    from rootoftheworld.shell import Pipeline, Stage, Redirect
"""

from __future__ import annotations

from rootoftheworld.shell.ast import Pipeline, Redirect, RedirectKind, Stage
from rootoftheworld.shell.errors import ParseError, ShellError
from rootoftheworld.shell.executor import Executor, ShellSession
from rootoftheworld.shell.parser import parse
from rootoftheworld.shell.tokenizer import Token, TokenKind, tokenize

__all__ = [
    "tokenize",
    "Token",
    "TokenKind",
    "parse",
    "Pipeline",
    "Stage",
    "Redirect",
    "RedirectKind",
    "Executor",
    "ShellSession",
    "ShellError",
    "ParseError",
]
