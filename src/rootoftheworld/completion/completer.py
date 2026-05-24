"""The tab-completion engine — implemented by the completion-engine agent.

Completes three things depending on cursor position:

* the **command name** when the cursor is on the first token;
* a **VFS path** when the token looks like a path operand (directory-aware,
  honouring the current working directory);
* a **flag** otherwise, by delegating to the relevant
  :meth:`CommandHandler.complete`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import PurePosixPath

from rootoftheworld.commands.base import CommandRegistry, ExecContext
from rootoftheworld.vfs.vfs import VFS


@dataclass
class CompletionResult:
    """The outcome of a completion request.

    Attributes:
        candidates: All matching completions for the token under the cursor.
        insert: Text to splice in at the cursor — the longest common prefix of
            the candidates beyond what the user already typed. Empty when there
            is nothing unambiguous to add.
    """

    candidates: list[str] = field(default_factory=list)
    insert: str = ""

    @property
    def is_unique(self) -> bool:
        """True when exactly one candidate matched."""
        return len(self.candidates) == 1


def _lcp(strings: list[str]) -> str:
    """Return the longest common prefix of all strings in the list.

    Returns an empty string when ``strings`` is empty.
    """
    if not strings:
        return ""
    prefix = strings[0]
    for s in strings[1:]:
        # Shorten prefix until it matches the start of s.
        while not s.startswith(prefix):
            prefix = prefix[:-1]
            if not prefix:
                return ""
    return prefix


def _tokenize_simple(text: str) -> list[str]:
    """Split ``text`` into shell-like tokens (space-separated, no quoting).

    This is a lightweight splitter used only to determine cursor position for
    completion purposes. It deliberately ignores quoting and operators — a
    full parse is not needed here and the shell parser handles the real case.
    """
    return text.split()


def _token_at_cursor(line: str, cursor: int) -> tuple[int, str]:
    """Return ``(token_index, partial_token)`` for the token under the cursor.

    ``token_index`` is the 0-based position of the token in the word list.
    ``partial_token`` is the text of that token up to (but not including) the
    cursor.  When the cursor is on whitespace between tokens, the result is an
    empty string at the *next* token index position.
    """
    # Only consider text to the left of the cursor for partial-token logic.
    before = line[:cursor]

    tokens = _tokenize_simple(before)

    # If the text before the cursor ends with whitespace (or is empty), the
    # cursor is positioned *between* tokens — the partial is empty and the
    # index is one past the last completed token.
    if not before or before[-1].isspace():
        return len(tokens), ""

    # Otherwise, the last token in ``tokens`` is the partial token.
    partial = tokens[-1] if tokens else ""
    index = len(tokens) - 1 if tokens else 0
    return index, partial


def _looks_like_path(token: str) -> bool:
    """Return True when ``token`` should be treated as a VFS path operand.

    A token looks like a path when it:
    - starts with ``/`` (absolute path), or
    - starts with ``./`` or ``../`` (explicit relative path), or
    - contains a ``/`` anywhere (e.g. ``dir/sub``).

    This deliberately excludes bare words like ``notes`` (no slash) and flags
    like ``-l``.  Bare words that don't look like paths or flags are completed
    as paths when they appear in a non-first-token position — see the main
    dispatch in :meth:`Completer.complete`.
    """
    return "/" in token or token in (".", "..")


def _complete_paths(partial: str, vfs: VFS, cwd: PurePosixPath) -> list[str]:
    """Return VFS path completions for ``partial``.

    Resolves the directory portion of ``partial`` against ``cwd``, lists its
    children, filters by the partial basename, and appends ``/`` to directory
    matches so the user can keep tabbing into subdirectories.
    """
    # Split the partial into a directory prefix and a basename prefix.
    if "/" in partial:
        dir_part, name_prefix = partial.rsplit("/", 1)
        # Preserve the trailing slash situation: "foo/" → dir="foo", name=""
        # dir_part may be "" (when partial starts with "/") or a path segment.
        dir_str = dir_part if dir_part else "/"
    else:
        # No slash at all — complete against cwd.
        dir_str = "."
        name_prefix = partial

    # Resolve the directory; if it doesn't exist, return nothing.
    try:
        children = vfs.list_dir(dir_str, cwd)
    except Exception:
        return []

    # Filter children whose names start with ``name_prefix``.
    results: list[str] = []
    for node in children:
        if not node.name.startswith(name_prefix):
            continue
        # Build the completion string — keep the dir prefix so the result is
        # a full path fragment that can be spliced in place of the partial.
        if "/" in partial:
            completion = dir_part + "/" + node.name
        else:
            completion = node.name
        # Append a trailing slash for directories so the user knows to keep going.
        if node.is_dir:
            completion += "/"
        results.append(completion)

    return sorted(results)


class Completer:
    """Computes tab completions for a line of shell input."""

    def __init__(self, registry: CommandRegistry) -> None:
        """Create a completer backed by the command ``registry``."""
        self._registry = registry

    def complete(self, line: str, cursor: int, vfs: VFS, cwd: PurePosixPath) -> CompletionResult:
        """Compute completions for ``line`` with the cursor at index ``cursor``.

        Dispatch rules (evaluated in order):

        1. Cursor on the first token → complete command names.
        2. Token looks like a path operand (contains ``/``, or is ``"."`` /
           ``".."``) → complete VFS paths.
        3. Token starts with ``-`` → FLAG mode: delegate to the command
           handler's ``complete(partial, ctx)`` method.
        4. Otherwise (bare word in non-first-token position) → treat as a
           VFS path operand and complete VFS paths.

        Args:
            line: The current input line.
            cursor: Cursor offset into ``line``.
            vfs: The filesystem to resolve path completions against.
            cwd: The working directory for relative path completion.
        """
        # Clamp cursor to valid range.
        cursor = max(0, min(cursor, len(line)))

        token_index, partial = _token_at_cursor(line, cursor)

        # ------------------------------------------------------------------ #
        # 1. Command-name completion (first token position)
        # ------------------------------------------------------------------ #
        if token_index == 0:
            all_names = self._registry.names()
            candidates = [n for n in all_names if n.startswith(partial)]
            insert = _lcp(candidates)[len(partial) :]
            return CompletionResult(candidates=candidates, insert=insert)

        # ------------------------------------------------------------------ #
        # 2 & 4. VFS path completion
        # ------------------------------------------------------------------ #
        if _looks_like_path(partial) or not partial.startswith("-"):
            candidates = _complete_paths(partial, vfs, cwd)
            insert = _lcp(candidates)[len(partial) :]
            return CompletionResult(candidates=candidates, insert=insert)

        # ------------------------------------------------------------------ #
        # 3. Flag completion — delegate to the command handler
        # ------------------------------------------------------------------ #
        # Determine the command name from the first token in the full line.
        first_tokens = _tokenize_simple(line)
        command_name = first_tokens[0] if first_tokens else ""
        handler = self._registry.get(command_name)

        if handler is None:
            return CompletionResult()

        # Build a minimal ExecContext so the handler can inspect it.
        ctx = ExecContext(vfs=vfs, cwd=cwd)
        flag_candidates = handler.complete(partial, ctx)
        # Filter by the partial prefix (handlers may return all flags and rely
        # on the caller to filter, or they may pre-filter — we normalise here).
        candidates = [f for f in flag_candidates if f.startswith(partial)]
        insert = _lcp(candidates)[len(partial) :]
        return CompletionResult(candidates=candidates, insert=insert)
