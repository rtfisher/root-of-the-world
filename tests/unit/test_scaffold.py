"""Tier-0 scaffold checks.

These verify that every module imports cleanly and that the fully-implemented
foundation (clock, registry, shared command utilities, balance defaults) behaves.
They give the build a green baseline before any implementor agent starts; they
must keep passing as the rest of the game is filled in.
"""

from __future__ import annotations

import importlib

import pytest

from rootoftheworld.combat.balance import Balance
from rootoftheworld.combat.clock import ManualClock, RealClock
from rootoftheworld.commands import build_default_registry
from rootoftheworld.commands._regex import to_python_regex
from rootoftheworld.commands._util import lines_of, parse_args
from rootoftheworld.commands.base import CommandRegistry, ExecResult

ALL_MODULES = [
    "rootoftheworld",
    "rootoftheworld.vfs",
    "rootoftheworld.vfs.node",
    "rootoftheworld.vfs.vfs",
    "rootoftheworld.vfs.spec",
    "rootoftheworld.vfs.errors",
    "rootoftheworld.procs",
    "rootoftheworld.procs.model",
    "rootoftheworld.procs.table",
    "rootoftheworld.procs.spec",
    "rootoftheworld.meta",
    "rootoftheworld.shell",
    "rootoftheworld.shell.tokenizer",
    "rootoftheworld.shell.parser",
    "rootoftheworld.shell.executor",
    "rootoftheworld.commands",
    "rootoftheworld.commands.base",
    "rootoftheworld.commands.core",
    "rootoftheworld.commands.filters",
    "rootoftheworld.commands.archive",
    "rootoftheworld.commands.process",
    "rootoftheworld.commands.regex",
    "rootoftheworld.completion",
    "rootoftheworld.completion.completer",
    "rootoftheworld.challenges",
    "rootoftheworld.challenges.model",
    "rootoftheworld.challenges.predicates",
    "rootoftheworld.challenges.validator",
    "rootoftheworld.challenges.schema",
    "rootoftheworld.challenges.loader",
    "rootoftheworld.curses",
    "rootoftheworld.combat",
    "rootoftheworld.combat.clock",
    "rootoftheworld.combat.balance",
    "rootoftheworld.combat.difficulty",
    "rootoftheworld.combat.enemy",
    "rootoftheworld.combat.encounter",
    "rootoftheworld.worlds",
    "rootoftheworld.worlds.model",
    "rootoftheworld.worlds.loader",
    "rootoftheworld.persistence",
    "rootoftheworld.persistence.profile",
    "rootoftheworld.persistence.leaderboard",
    "rootoftheworld.game",
    "rootoftheworld.ui",
    "rootoftheworld.ui.app",
]

CORE_COMMANDS = {"pwd", "ls", "cd", "mkdir", "touch", "cat", "cp", "mv", "rm"}
FILTER_COMMANDS = {"grep", "wc", "sort", "uniq", "head", "tail", "cut", "echo"}
ARCHIVE_COMMANDS = {"tar", "gzip", "gunzip", "find", "chmod", "du", "ln"}
PROCESS_COMMANDS = {"ps", "kill", "pgrep"}
REGEX_COMMANDS = {"sed", "awk", "xargs"}


@pytest.mark.parametrize("module_name", ALL_MODULES)
def test_module_imports(module_name: str) -> None:
    assert importlib.import_module(module_name) is not None


def test_manual_clock_is_deterministic() -> None:
    clock = ManualClock()
    assert clock.now() == 0.0
    clock.advance(2.5)
    assert clock.now() == 2.5
    with pytest.raises(ValueError):
        clock.advance(-1.0)


def test_real_clock_is_monotonic() -> None:
    clock = RealClock()
    assert clock.now() <= clock.now()


def test_exec_result_ok() -> None:
    assert ExecResult().ok is True
    assert ExecResult(exit_code=1).ok is False


def test_registry_registers_every_command() -> None:
    registry = build_default_registry()
    assert isinstance(registry, CommandRegistry)
    expected = (
        CORE_COMMANDS | FILTER_COMMANDS | ARCHIVE_COMMANDS | PROCESS_COMMANDS | REGEX_COMMANDS
    )
    assert expected.issubset(set(registry.names()))


def test_parse_args_unbundles_short_flags() -> None:
    parsed = parse_args(["-lah", "notes.txt"])
    assert parsed.flags == {"l", "a", "h"}
    assert parsed.positionals == ["notes.txt"]


def test_parse_args_collects_option_values() -> None:
    parsed = parse_args(["-n", "5", "file"], value_flags=frozenset({"n"}))
    assert parsed.values == {"n": "5"}
    assert parsed.positionals == ["file"]
    assert parse_args(["--name=x", "."], value_flags=frozenset({"name"})).values == {"name": "x"}


def test_lines_of_drops_single_trailing_newline() -> None:
    assert lines_of("a\nb\n") == ["a", "b"]
    assert lines_of("") == []


def test_bre_metacharacter_convention() -> None:
    # In a BRE, a bare paren is literal and an escaped paren is a group.
    assert to_python_regex("(", extended=False) == r"\("
    assert to_python_regex(r"\(", extended=False) == "("
    # ERE passes through unchanged.
    assert to_python_regex("(a|b)", extended=True) == "(a|b)"


def test_balance_defaults_present() -> None:
    balance = Balance()
    assert balance.player_max_hp == 100.0
    assert balance.base_damage > balance.chip_damage
    assert balance.elegance_max >= balance.elegance_min
