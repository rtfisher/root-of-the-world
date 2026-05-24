"""Completability tests for Basic Commands (core) procedural templates.

For every template, 50 random seeds are tested:
- The generated challenge has a canonical solution.
- Running the canonical on the synthesised setup satisfies the goal predicate.

Self-consistency is guaranteed by construction: every name in the prompt comes
from a parameter used both in the setup and in the goal predicate.
"""

from __future__ import annotations

from random import Random

import pytest

from rootoftheworld.challenges.validator import Validator
from rootoftheworld.commands import build_default_registry as build_cmd_registry
from rootoftheworld.curses import CurseBook
from rootoftheworld.generators.core import (
    _TEMPLATES,
    CopyToSubdir,
    ListWithHidden,
    MakeDirectory,
    NestedMkdir,
    PrintFile,
    RecursiveRemove,
    RenameFile,
)
from rootoftheworld.shell.executor import Executor

# ---------------------------------------------------------------------------
# Module-scoped fixtures (built once, reused across all 50×7 = 350 tests)
# ---------------------------------------------------------------------------

_REGISTRY = build_cmd_registry()
_EXECUTOR = Executor(_REGISTRY)
_VALIDATOR = Validator(_EXECUTOR, CurseBook([]))

_N_SEEDS = 50
_SEEDS = list(range(_N_SEEDS))


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _check_completability(template, seed: int) -> None:
    """Assert that ``template.generate(Random(seed)).canonical`` satisfies the goal."""
    rng = Random(seed)
    challenge = template.generate(rng)
    assert challenge.canonical is not None, f"{template.id} seed={seed}: no canonical"
    verdict = _VALIDATOR.evaluate(challenge.canonical, challenge)
    stdout = repr(verdict.result.stdout) if verdict.result else "N/A"
    stderr = repr(verdict.result.stderr) if verdict.result else "N/A"
    exit_code = verdict.result.exit_code if verdict.result else "N/A"
    assert verdict.goal_met, (
        f"{template.id} seed={seed}: canonical {challenge.canonical!r} did not satisfy goal.\n"
        f"  stdout={stdout}\n"
        f"  stderr={stderr}\n"
        f"  exit_code={exit_code}"
    )


# ---------------------------------------------------------------------------
# Per-template parametrised completability tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("seed", _SEEDS)
def test_list_with_hidden_completable(seed: int) -> None:
    """ListWithHidden: ``ls -a`` reveals both the regular and hidden file."""
    _check_completability(ListWithHidden(), seed)


@pytest.mark.parametrize("seed", _SEEDS)
def test_make_directory_completable(seed: int) -> None:
    """MakeDirectory: ``mkdir <name>`` creates the directory."""
    _check_completability(MakeDirectory(), seed)


@pytest.mark.parametrize("seed", _SEEDS)
def test_print_file_completable(seed: int) -> None:
    """PrintFile: ``cat <file>`` prints the file's content to stdout."""
    _check_completability(PrintFile(), seed)


@pytest.mark.parametrize("seed", _SEEDS)
def test_copy_to_subdir_completable(seed: int) -> None:
    """CopyToSubdir: ``cp <src> <dst>/`` leaves original and creates copy."""
    _check_completability(CopyToSubdir(), seed)


@pytest.mark.parametrize("seed", _SEEDS)
def test_nested_mkdir_completable(seed: int) -> None:
    """NestedMkdir: ``mkdir -p <a>/<b>/<c>`` creates the deep path."""
    _check_completability(NestedMkdir(), seed)


@pytest.mark.parametrize("seed", _SEEDS)
def test_recursive_remove_completable(seed: int) -> None:
    """RecursiveRemove: ``rm -r <dir>`` removes the directory tree."""
    _check_completability(RecursiveRemove(), seed)


@pytest.mark.parametrize("seed", _SEEDS)
def test_rename_completable(seed: int) -> None:
    """RenameFile: ``mv <a> <b>`` renames the file, old name absent."""
    _check_completability(RenameFile(), seed)


# ---------------------------------------------------------------------------
# Structural sanity checks
# ---------------------------------------------------------------------------


def test_all_core_templates_have_ids() -> None:
    """Every core template must have a non-empty id and skill == 'core'."""
    for template in _TEMPLATES:
        assert template.id, f"Template {template!r} has empty id"
        assert template.skill == "core", f"{template.id}: skill must be 'core'"
        assert template.description, f"{template.id}: description must be non-empty"


def test_templates_generate_unique_ids_across_seeds() -> None:
    """Each template must produce distinct challenge ids for different seeds."""
    for template in _TEMPLATES:
        ids = [template.generate(Random(s)).id for s in range(20)]
        assert len(set(ids)) > 1, f"{template.id}: all 20 seeds produced the same challenge id"
