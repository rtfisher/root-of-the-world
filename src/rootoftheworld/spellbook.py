"""Per-run record of every command the player has cast and learned.

The intro screen promises an "empty spellbook" that fills "by surviving" —
this module is that promise. Every successful submission (HIT, CHIP, or
FINISHER — anything where the shell ran and at least chipped the enemy)
adds the command names used in that pipeline to the run's :class:`Spellbook`.

The Spellbook is purely additive within a run and is reset when the player
returns to the title screen. It is a *teaching* artefact, not a scoring
input — it never affects damage or Initiative.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from rootoftheworld.meta import META_COMMANDS


def _extract_command_names(raw_input: str) -> list[str]:
    """Extract the command name (argv[0]) of each pipeline stage in *raw_input*.

    Uses the shell parser when possible; falls back to a whitespace-based
    split on ``|`` if the parser raises.  Either way the result is:

    * The first whitespace token of each ``|``-separated segment.
    * Empty strings are discarded.
    * Meta-command verbs (help, ?, man, look, quit, exit, …) are skipped
      because they are not "spells learned".

    Args:
        raw_input: The raw line the player typed and successfully cast.

    Returns:
        Deduplicated list of command names in pipeline order, meta verbs
        removed.  May be empty.
    """
    if not raw_input or not raw_input.strip():
        return []

    # Attempt the real parser first (handles &&-chains too).
    try:
        from rootoftheworld.shell.parser import parse_command_list

        cmd_list = parse_command_list(raw_input)
        names: list[str] = []
        seen: set[str] = set()
        for pipeline in cmd_list.pipelines:
            for stage in pipeline.stages:
                if stage.argv:
                    cmd = stage.argv[0]
                    if cmd and cmd not in META_COMMANDS and cmd not in seen:
                        names.append(cmd)
                        seen.add(cmd)
        return names
    except Exception:
        pass

    # Fallback: split on | and && then take first whitespace token per segment.
    # This intentionally errs on the side of capturing something useful even
    # when the parser rejects the input.
    import re

    segments = re.split(r"\|{1,2}|&&", raw_input)
    names_fb: list[str] = []
    seen_fb: set[str] = set()
    for segment in segments:
        tokens = segment.split()
        if tokens:
            cmd = tokens[0]
            if cmd and cmd not in META_COMMANDS and cmd not in seen_fb:
                names_fb.append(cmd)
                seen_fb.add(cmd)
    return names_fb


@dataclass
class SpellbookEntry:
    """One command that the player has successfully cast this run.

    Attributes:
        command: The command name (argv[0] of the relevant pipeline stage).
        times_used: How many times this command has appeared in a successful
            cast since the run began.
        first_world: The world id in which this command was first cast.
        first_phase: The encounter phase (0-based) when this command first appeared.
    """

    command: str
    times_used: int
    first_world: str
    first_phase: int


class Spellbook:
    """Accumulates every command the player has successfully used this run.

    Purely additive and in-memory; never written to disk. Cleared by
    :meth:`reset` when a new run begins.
    """

    def __init__(self) -> None:
        self._entries: dict[str, SpellbookEntry] = {}

    # ------------------------------------------------------------------
    # Mutation
    # ------------------------------------------------------------------

    def record(
        self,
        raw_input: str,
        *,
        world_id: str,
        phase: int,
    ) -> list[str]:
        """Record a successful cast, returning the list of newly-added commands.

        Extracts command names from *raw_input* via :func:`_extract_command_names`,
        increments ``times_used`` for commands already in the book, and adds a
        fresh :class:`SpellbookEntry` for commands seen for the first time.

        Args:
            raw_input: The raw line the player typed (the verdict's raw_input).
            world_id: Identifier of the current world (e.g. ``"world1"``).
            phase: The encounter phase index (0-based) at the time of the cast.

        Returns:
            List of command names that were **newly added** this call (not
            previously in the book).  Empty when all commands were already known.
        """
        commands = _extract_command_names(raw_input)
        newly_added: list[str] = []
        for cmd in commands:
            if cmd in self._entries:
                self._entries[cmd].times_used += 1
            else:
                self._entries[cmd] = SpellbookEntry(
                    command=cmd,
                    times_used=1,
                    first_world=world_id,
                    first_phase=phase,
                )
                newly_added.append(cmd)
        return newly_added

    def reset(self) -> None:
        """Clear all entries — called at the start of each new run."""
        self._entries.clear()

    # ------------------------------------------------------------------
    # Read access
    # ------------------------------------------------------------------

    def entries(self) -> list[SpellbookEntry]:
        """Return all entries sorted alphabetically by command name."""
        return sorted(self._entries.values(), key=lambda e: e.command)

    # ------------------------------------------------------------------
    # Collection protocol helpers
    # ------------------------------------------------------------------

    def __len__(self) -> int:
        return len(self._entries)

    def __contains__(self, item: object) -> bool:
        return item in self._entries

    def __iter__(self) -> Iterator[SpellbookEntry]:
        return iter(self.entries())
