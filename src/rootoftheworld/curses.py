"""Forbidden curses — the destructive-command denylist and its lore death screens.

A curse is matched by regular expression against the player's *normalised* raw
input, **before** any execution.  Typing one never touches a real system (the
whole shell is a sandbox); it triggers a unique lore death screen — the single
best teaching beat in the game.

Three tiers (§11.5):

* **DOOM** — full lore death screen (``tier="doom"``).  Iconic authored
  incantations; each carries ``death_text`` and ``death_art``.
* **WINK** — fatal, but only a single bespoke line (``tier="wink"``); no full
  screen.  Rewards the player's knowledge with a specific acknowledgement.
* **FIZZLE** — *not* fatal.  :class:`Fizzle` objects are returned by
  :meth:`CurseBook.check_fizzle`; they are never returned by
  :meth:`CurseBook.check`.  They teach that the sandbox is principled, not a
  denylist.

Implemented by the curse-system agent.  Content lives in ``content/curses.yaml``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

# Home path the sandbox presents to the player.
_HOME = "/home/sojourner"

# Short-flag bundle pattern: a dash preceded by whitespace (or start of string)
# followed by two or more *lowercase* letters only.  We restrict to lowercase to
# avoid sorting signal names like ``-KILL`` and ``-SIGKILL`` (which are uppercase)
# and to avoid matching long-option hyphen-segments like ``-preserve`` inside
# ``--no-preserve-root``.  Real short-flag bundles are always lowercase
# (e.g. ``-rf``, ``-la``, ``-fr``).
_FLAG_BUNDLE_RE = re.compile(r"(?:(?<=\s)|^)-([a-z]{2,})", re.MULTILINE)


@dataclass(frozen=True)
class Curse:
    """One forbidden incantation.

    Attributes:
        id:         Unique identifier (e.g. ``"fork_bomb"``).
        pattern:    Regular expression matched against normalised raw input.
        tier:       ``"doom"`` for a full death screen; ``"wink"`` for a single
                    bespoke line.
        name:       Lore name of the curse (e.g. ``"the Spawning Word"``).
        kind:       Short descriptor (e.g. ``"curse that birthed the Dragon"``).
        teaching:   Plain-language explanation of what the player actually said.
        death_text: DOOM curses — lore narration body, rendered by the UI.
        death_art:  DOOM curses — optional ASCII art displayed on the death screen.
        wink_line:  WINK curses — the single bespoke line shown to the player.
    """

    id: str
    pattern: str
    tier: str  # "doom" | "wink"
    name: str
    kind: str
    teaching: str
    death_text: str = ""
    death_art: str = ""
    wink_line: str = ""


@dataclass(frozen=True)
class Fizzle:
    """A harmless probe — not fatal.

    Matched by :meth:`CurseBook.check_fizzle`; never returned by
    :meth:`CurseBook.check`.  Its ``message`` teaches that the sandbox is
    principled (no network, no real eval) — not merely a denylist.

    Attributes:
        id:      Unique identifier (e.g. ``"curl_pipe_sh"``).
        pattern: Regular expression matched against normalised raw input.
        message: A calm, educational one-liner.  NOT fatal; the game continues.
    """

    id: str
    pattern: str
    message: str


# ---------------------------------------------------------------------------
# Normalisation
# ---------------------------------------------------------------------------

# Path to the bundled curse content, resolved relative to this module.
_BUNDLED_CURSES = Path(__file__).parent / "content" / "curses.yaml"


def _sort_flag_bundle(match: re.Match[str]) -> str:
    """Sort the letters inside a short-flag bundle (``-rf`` → ``-fr`` → ``-fr``).

    Sorting makes ``-rf`` and ``-fr`` identical after normalisation, so a single
    regex pattern can match both without explicitly enumerating every ordering.
    """
    return "-" + "".join(sorted(match.group(1)))


def _normalise(raw_input: str) -> str:
    """Apply tolerant normalisation before pattern matching.

    Steps (order matters):
    1. Collapse all whitespace runs to a single space and strip ends.
    2. Strip a leading ``sudo`` (with optional flags that end before the command).
    3. Expand ``~`` word-boundary tokens and ``$HOME`` to ``_HOME``.
    4. Sort letters inside short-flag bundles so ``-rf`` ≡ ``-fr``.
    5. Return the normalised form.  The caller is responsible for also extracting
       ``$(…)`` and backtick contents and passing them through separately
       (see :meth:`CurseBook.check`).
    """
    # Step 1: collapse whitespace.
    text = " ".join(raw_input.split())

    # Step 2: strip a leading sudo (optionally followed by env-var or flag tokens
    # that belong to sudo itself, e.g. ``sudo -n``, ``sudo -- rm …``).
    # We accept: ``sudo``, ``sudo <flags>``, ``sudo --``, then the real command.
    text = re.sub(r"^sudo(\s+-\S+|\s+--\s*)?\s+", "", text)

    # Step 3: expand home references.
    # ``$HOME`` anywhere, and ``~`` only when it appears as a standalone token
    # (preceded by space or start-of-string; followed by / or space or end).
    text = text.replace("$HOME", _HOME)
    text = re.sub(r"(^|(?<=\s))~(/|\s|$)", lambda m: m.group(0).replace("~", _HOME), text)
    # Also handle bare ``~`` at end of string.
    text = re.sub(r"(^|(?<=\s))~$", lambda m: m.group(0).replace("~", _HOME), text)

    # Step 4: sort short-flag bundle letters.
    text = _FLAG_BUNDLE_RE.sub(_sort_flag_bundle, text)

    return text


def _extract_subshells(raw_input: str) -> list[str]:
    """Extract the inner content of ``$(…)`` and backtick substitutions.

    Returns a list of inner strings (may be empty).  These are re-checked
    independently in :meth:`CurseBook.check` so that
    ``echo $(rm -rf /)`` still triggers the Unwriting.
    """
    results: list[str] = []

    # $(...) — handle one level of nesting (sufficient for all real incantations).
    for m in re.finditer(r"\$\(([^)]*)\)", raw_input):
        results.append(m.group(1).strip())

    # Backtick substitutions.
    for m in re.finditer(r"`([^`]*)`", raw_input):
        results.append(m.group(1).strip())

    return results


# ---------------------------------------------------------------------------
# CurseBook
# ---------------------------------------------------------------------------


class CurseBook:
    """The denylist of forbidden curses, checked before every execution."""

    def __init__(self, curses: list[Curse], fizzles: list[Fizzle] | None = None) -> None:
        """Create a curse book from :class:`Curse` and :class:`Fizzle` objects."""
        self._curses = list(curses)
        self._fizzles = list(fizzles) if fizzles else []
        # Pre-compile each pattern for efficiency; IGNORECASE so patterns stay clean.
        self._compiled_curses = [re.compile(c.pattern, re.IGNORECASE) for c in self._curses]
        self._compiled_fizzles = [re.compile(f.pattern, re.IGNORECASE) for f in self._fizzles]

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------

    @property
    def curses(self) -> list[Curse]:
        """All curses in the book (copy — mutating the list has no effect)."""
        return list(self._curses)

    @property
    def fizzles(self) -> list[Fizzle]:
        """All fizzles in the book (copy)."""
        return list(self._fizzles)

    # ------------------------------------------------------------------
    # Matching
    # ------------------------------------------------------------------

    def check(self, raw_input: str) -> Curse | None:
        """Return the first FATAL curse matching ``raw_input``, or ``None`` if safe.

        Applies full tolerant normalisation (whitespace collapse, ``sudo`` strip,
        ``~``/``$HOME`` expansion, flag-bundle sort) before matching.  Also
        extracts ``$(…)`` and backtick subshell contents and checks them
        independently, so ``echo $(rm -rf /)`` is caught even though the outer
        command is ``echo``.

        FROZEN contract: this signature must not change.
        """
        # Check the outer command.
        normalised = _normalise(raw_input)
        hit = self._match_curses(normalised)
        if hit is not None:
            return hit

        # Also check each subshell substitution independently.
        for inner in _extract_subshells(raw_input):
            if inner:
                normalised_inner = _normalise(inner)
                hit = self._match_curses(normalised_inner)
                if hit is not None:
                    return hit

        return None

    def check_fizzle(self, raw_input: str) -> Fizzle | None:
        """Return the first fizzle matching ``raw_input``, or ``None``.

        Fizzles are NOT fatal; they teach that the sandbox has no network and
        no real eval.  The game continues after a fizzle.

        Only called when :meth:`check` returned ``None`` — the caller must
        not display a death screen when a fizzle fires.
        """
        normalised = _normalise(raw_input)
        for fizzle, compiled in zip(self._fizzles, self._compiled_fizzles, strict=True):
            if compiled.search(normalised):
                return fizzle

        # Also check subshells.
        for inner in _extract_subshells(raw_input):
            if inner:
                normalised_inner = _normalise(inner)
                for fizzle, compiled in zip(self._fizzles, self._compiled_fizzles, strict=True):
                    if compiled.search(normalised_inner):
                        return fizzle

        return None

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _match_curses(self, normalised: str) -> Curse | None:
        """Match ``normalised`` text against compiled curse patterns in order."""
        for curse, compiled in zip(self._curses, self._compiled_curses, strict=True):
            if compiled.search(normalised):
                return curse
        return None

    # ------------------------------------------------------------------
    # Loaders
    # ------------------------------------------------------------------

    @classmethod
    def from_content(cls, data: dict[str, Any]) -> CurseBook:
        """Build a :class:`CurseBook` from validated ``curses.yaml`` data.

        Args:
            data: Parsed YAML mapping with a top-level ``curses`` list and an
                  optional top-level ``fizzles`` list.

        Returns:
            A fully initialised :class:`CurseBook`.
        """
        curses = [
            Curse(
                id=entry["id"],
                pattern=entry["pattern"],
                tier=entry["tier"],
                name=entry["name"],
                kind=entry["kind"],
                teaching=entry["teaching"],
                death_text=entry.get("death_text", ""),
                death_art=entry.get("death_art", ""),
                wink_line=entry.get("wink_line", ""),
            )
            for entry in data.get("curses", [])
        ]
        fizzles = [
            Fizzle(
                id=entry["id"],
                pattern=entry["pattern"],
                message=entry["message"],
            )
            for entry in data.get("fizzles", [])
        ]
        return cls(curses, fizzles)

    @classmethod
    def load(cls, path: Path | None = None) -> CurseBook:
        """Load the :class:`CurseBook` from ``path`` (defaults to bundled file).

        Args:
            path: Explicit path to a ``curses.yaml`` file.  When ``None``, the
                  bundled ``content/curses.yaml`` that ships with the package
                  is used.

        Returns:
            A fully initialised :class:`CurseBook`.
        """
        resolved = path if path is not None else _BUNDLED_CURSES
        with resolved.open(encoding="utf-8") as fh:
            data: dict[str, Any] = yaml.safe_load(fh)
        return cls.from_content(data)
