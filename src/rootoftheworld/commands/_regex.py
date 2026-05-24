"""Shared POSIX-regex translation, used by ``grep``, ``sed``, and ``awk``.

The game's regex fidelity is deliberately pragmatic (see ARCHITECTURE Open
Question 5 area): patterns are translated to Python :mod:`re` syntax. Extended
regular expressions (ERE) map almost directly; basic regular expressions (BRE)
need the escaped/unescaped metacharacter convention swapped.
"""

from __future__ import annotations

import re

_BRE_TOGGLE = "(){}"
_BRE_LITERAL_WHEN_BARE = "+?|"


def to_python_regex(pattern: str, *, extended: bool) -> str:
    """Translate a POSIX BRE/ERE ``pattern`` into Python :mod:`re` syntax.

    Args:
        pattern: The user-supplied pattern.
        extended: True for ERE (``grep -E``, ``awk``), False for BRE (``grep``, ``sed``).

    Returns:
        A pattern string suitable for :func:`re.compile`.
    """
    if extended:
        return pattern
    out: list[str] = []
    i = 0
    while i < len(pattern):
        char = pattern[i]
        if char == "\\" and i + 1 < len(pattern):
            nxt = pattern[i + 1]
            # In BRE, \( \) \{ \} are the *special* forms.
            out.append(nxt if nxt in _BRE_TOGGLE else "\\" + nxt)
            i += 2
            continue
        if char in _BRE_TOGGLE or char in _BRE_LITERAL_WHEN_BARE:
            # In BRE these are literal characters.
            out.append("\\" + char)
            i += 1
            continue
        out.append(char)
        i += 1
    return "".join(out)


def compile_regex(pattern: str, *, extended: bool, ignore_case: bool = False) -> re.Pattern[str]:
    """Compile a POSIX ``pattern`` to a Python regex object."""
    flags = re.IGNORECASE if ignore_case else 0
    return re.compile(to_python_regex(pattern, extended=extended), flags)
