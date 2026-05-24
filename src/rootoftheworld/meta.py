"""Meta-commands — the words that are not spells.

``help``, ``?``, ``man``, ``look``, ``quit``, and ``spellbook`` are intercepted
**before** the shell parser. They never touch the VFS, never count as a cast, and
**pause the torch** — so consulting them is always free (this is what makes it
"cost you nothing"). They are reachable from the title screen, the idle prompt,
and mid-duel.

This module is provided complete by the architect: it is the recognition seam that
the UI and the :class:`~rootoftheworld.combat.encounter.Encounter` both call.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class MetaCommand(Enum):
    """A word that is not a spell."""

    HELP = "help"  # the help screen (also reached via "?")
    MAN = "man"  # a stylised man page for a command
    LOOK = "look"  # re-describe the current room and its foe
    QUIT = "quit"  # leave the World (progress is kept)
    SPELLBOOK = "spellbook"  # view every command cast this run


@dataclass(frozen=True)
class MetaInvocation:
    """A recognised meta-command and its argument.

    Attributes:
        command: Which meta-command was typed.
        argument: The remainder of the line (e.g. ``"ls"`` for ``man ls``); ``""``
            when the meta-command takes no argument.
    """

    command: MetaCommand
    argument: str = ""


#: First-token spellings that map to a :class:`MetaCommand`.
_VERBS: dict[str, MetaCommand] = {
    "help": MetaCommand.HELP,
    "?": MetaCommand.HELP,
    "man": MetaCommand.MAN,
    "look": MetaCommand.LOOK,
    "quit": MetaCommand.QUIT,
    "exit": MetaCommand.QUIT,
    "spellbook": MetaCommand.SPELLBOOK,
    "book": MetaCommand.SPELLBOOK,
}

#: Every recognised meta-command verb.
META_COMMANDS: frozenset[str] = frozenset(_VERBS)


def match_meta(line: str) -> MetaInvocation | None:
    """Recognise a meta-command at the start of ``line``.

    Args:
        line: A raw input line.

    Returns:
        A :class:`MetaInvocation` when the first whitespace-delimited token is a
        known meta verb, otherwise ``None`` (the line is an ordinary command).
    """
    stripped = line.strip()
    if not stripped:
        return None
    parts = stripped.split(None, 1)
    command = _VERBS.get(parts[0].lower())
    if command is None:
        return None
    argument = parts[1].strip() if len(parts) > 1 else ""
    return MetaInvocation(command=command, argument=argument)
