"""Shared helpers for command implementations.

Every command package imports the flag parser from here so that short-flag
bundling (``-lah``), long flags, ``--``, and option values are handled identically
everywhere. This module is provided complete by the architect to keep the four
parallel command packages consistent.
"""

from __future__ import annotations

from dataclasses import dataclass, field


class OptionError(Exception):
    """Raised on a malformed option (renders as a usage error in the command)."""


@dataclass
class ParsedArgs:
    """The result of :func:`parse_args`.

    Attributes:
        flags: Set of flags seen, normalised to their canonical spelling. Short
            flags are stored as single letters (``"a"``); long flags with their
            name (``"all"``).
        values: Mapping of option name -> its value, for options declared in
            ``value_flags``.
        positionals: Non-option arguments, in order.
    """

    flags: set[str] = field(default_factory=set)
    values: dict[str, str] = field(default_factory=dict)
    positionals: list[str] = field(default_factory=list)

    def has(self, *names: str) -> bool:
        """True if any of ``names`` is present in :attr:`flags`."""
        return any(n in self.flags for n in names)


def parse_args(
    args: list[str],
    *,
    value_flags: frozenset[str] = frozenset(),
    aliases: dict[str, str] | None = None,
) -> ParsedArgs:
    """Parse coreutils-style arguments.

    Args:
        args: The argument list (already excludes the command name).
        value_flags: Short letters / long names that consume the next token (or
            an ``=`` value) as their value, e.g. ``frozenset({"f", "name"})``.
        aliases: Optional map normalising one flag spelling to another, e.g.
            ``{"all": "a"}`` so ``--all`` and ``-a`` collapse together.

    Returns:
        A :class:`ParsedArgs`. Bundled short flags (``-lah``) are split into
        individual letters. Everything after a bare ``--`` is positional.

    Raises:
        OptionError: A value-taking option is missing its value.
    """
    aliases = aliases or {}
    out = ParsedArgs()
    i = 0
    only_positional = False

    def canon(name: str) -> str:
        return aliases.get(name, name)

    while i < len(args):
        tok = args[i]
        if only_positional or tok == "-" or not tok.startswith("-"):
            out.positionals.append(tok)
            i += 1
            continue
        if tok == "--":
            only_positional = True
            i += 1
            continue
        if tok.startswith("--"):
            body = tok[2:]
            name, eq, inline = body.partition("=")
            cname = canon(name)
            if cname in value_flags or name in value_flags:
                if eq:
                    out.values[cname] = inline
                else:
                    if i + 1 >= len(args):
                        raise OptionError(f"option '--{name}' requires an argument")
                    out.values[cname] = args[i + 1]
                    i += 1
                out.flags.add(cname)
            else:
                out.flags.add(cname)
            i += 1
            continue
        # short flag cluster, e.g. -lah or -n5
        cluster = tok[1:]
        j = 0
        while j < len(cluster):
            letter = cluster[j]
            cletter = canon(letter)
            if cletter in value_flags or letter in value_flags:
                rest = cluster[j + 1 :]
                if rest:
                    out.values[cletter] = rest
                else:
                    if i + 1 >= len(args):
                        raise OptionError(f"option '-{letter}' requires an argument")
                    out.values[cletter] = args[i + 1]
                    i += 1
                out.flags.add(cletter)
                break
            out.flags.add(cletter)
            j += 1
        i += 1
    return out


def lines_of(text: str) -> list[str]:
    """Split ``text`` into lines, dropping a single trailing newline.

    This is the canonical way commands turn ``stdin``/file content into lines so
    that a trailing ``"\\n"`` does not create a spurious empty final line.
    """
    if text == "":
        return []
    if text.endswith("\n"):
        text = text[:-1]
    return text.split("\n")


def as_output(lines: list[str]) -> str:
    """Join ``lines`` into command output with a trailing newline (``""`` stays ``""``)."""
    if not lines:
        return ""
    return "\n".join(lines) + "\n"
