"""Completability tests for Regex (regex) procedural templates.

For every template, 50 random seeds are tested:
- The generated challenge has a canonical solution.
- Running the canonical on the synthesised setup satisfies the goal predicate.
"""

from __future__ import annotations

from random import Random

import pytest

from rootoftheworld.challenges.validator import Validator
from rootoftheworld.commands import build_default_registry as build_cmd_registry
from rootoftheworld.curses import CurseBook
from rootoftheworld.generators.regex import (
    _TEMPLATES,
    AwkField,
    GrepExtended,
    SedSubstitute,
)
from rootoftheworld.shell.executor import Executor

# ---------------------------------------------------------------------------
# Module-scoped validator
# ---------------------------------------------------------------------------

_REGISTRY = build_cmd_registry()
_EXECUTOR = Executor(_REGISTRY)
_VALIDATOR = Validator(_EXECUTOR, CurseBook([]))

_N_SEEDS = 50
_SEEDS = list(range(_N_SEEDS))


def _check(template, seed: int) -> None:
    rng = Random(seed)
    challenge = template.generate(rng)
    assert challenge.canonical is not None
    verdict = _VALIDATOR.evaluate(challenge.canonical, challenge)
    stdout = repr(verdict.result.stdout) if verdict.result else "N/A"
    stderr = repr(verdict.result.stderr) if verdict.result else "N/A"
    assert verdict.goal_met, (
        f"{template.id} seed={seed}: canonical {challenge.canonical!r} failed.\n"
        f"  stdout={stdout}\n"
        f"  stderr={stderr}"
    )


# ---------------------------------------------------------------------------
# Completability tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("seed", _SEEDS)
def test_sed_substitute_completable(seed: int) -> None:
    """SedSubstitute: ``cat <file> | sed 's/<old>/<new>/'`` substitutes in stdout."""
    _check(SedSubstitute(), seed)


@pytest.mark.parametrize("seed", _SEEDS)
def test_awk_field_completable(seed: int) -> None:
    """AwkField: ``cat <file> | awk '{print $N}'`` extracts the correct column."""
    _check(AwkField(), seed)


@pytest.mark.parametrize("seed", _SEEDS)
def test_grep_extended_completable(seed: int) -> None:
    """GrepExtended: ``grep -E '<ere>' <file>`` prints matching lines."""
    _check(GrepExtended(), seed)


# ---------------------------------------------------------------------------
# Structural sanity
# ---------------------------------------------------------------------------


def test_all_regex_templates_have_correct_skill() -> None:
    for t in _TEMPLATES:
        assert t.skill == "regex", f"{t.id}: expected skill 'regex', got {t.skill!r}"
        assert t.description


def test_sed_and_awk_require_pipe_token() -> None:
    """SedSubstitute and AwkField must require a pipe in the command."""
    for template in (SedSubstitute(), AwkField()):
        challenge = template.generate(Random(0))
        pipe_rules = [r for r in challenge.required_tokens if r.kind == "pipe"]
        assert pipe_rules, f"{template.id}: must require a pipe token"


def test_grep_extended_requires_E_flag() -> None:
    """GrepExtended must require the -E flag."""
    challenge = GrepExtended().generate(Random(0))
    flag_values = [r.value for r in challenge.required_tokens if r.kind == "flag"]
    assert "-E" in flag_values, "GrepExtended must require the -E flag"
