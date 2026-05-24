"""Completability tests for Streams & Pipes (filters) procedural templates.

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
from rootoftheworld.generators.filters import (
    _TEMPLATES,
    CountLines,
    CutField,
    GrepPattern,
    HeadN,
    SortUnique,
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
def test_count_lines_completable(seed: int) -> None:
    """CountLines: ``wc -l <file>`` stdout contains the line count."""
    _check(CountLines(), seed)


@pytest.mark.parametrize("seed", _SEEDS)
def test_grep_pattern_completable(seed: int) -> None:
    """GrepPattern: ``grep '^<letter>' <file>`` prints matching lines."""
    _check(GrepPattern(), seed)


@pytest.mark.parametrize("seed", _SEEDS)
def test_sort_unique_completable(seed: int) -> None:
    """SortUnique: ``sort -u <file>`` produces sorted unique lines."""
    _check(SortUnique(), seed)


@pytest.mark.parametrize("seed", _SEEDS)
def test_head_n_completable(seed: int) -> None:
    """HeadN: ``head -n <N> <file>`` produces the first N lines."""
    _check(HeadN(), seed)


@pytest.mark.parametrize("seed", _SEEDS)
def test_cut_field_completable(seed: int) -> None:
    """CutField: ``cut -d <delim> -f <N> <file>`` extracts the right column."""
    _check(CutField(), seed)


# ---------------------------------------------------------------------------
# Structural sanity
# ---------------------------------------------------------------------------


def test_all_filters_templates_have_correct_skill() -> None:
    for t in _TEMPLATES:
        assert t.skill == "filters", f"{t.id}: expected skill 'filters', got {t.skill!r}"
        assert t.description


def test_grep_pattern_does_not_mutate_global_pools() -> None:
    """GrepPattern must not mutate module-level word-group lists across calls."""
    from rootoftheworld.generators import filters as fmod

    original = [list(g) for g in fmod._WORD_GROUPS]
    for seed in range(30):
        GrepPattern().generate(Random(seed))
    after = fmod._WORD_GROUPS
    for orig, curr in zip(original, after, strict=True):
        assert orig == curr, "GrepPattern mutated a module-level word group!"
