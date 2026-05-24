"""Completability tests for Archives & Permissions (archive) procedural templates.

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
from rootoftheworld.generators.archive import (
    _TEMPLATES,
    ChmodOctal,
    ChmodSymbolic,
    FindByName,
    TarCreate,
    TarExtract,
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
def test_tar_create_completable(seed: int) -> None:
    """TarCreate: ``tar -czf <archive> <dir>`` creates archive with expected members."""
    _check(TarCreate(), seed)


@pytest.mark.parametrize("seed", _SEEDS)
def test_tar_extract_completable(seed: int) -> None:
    """TarExtract: ``tar -xzf <archive>`` extracts files to the expected paths."""
    _check(TarExtract(), seed)


@pytest.mark.parametrize("seed", _SEEDS)
def test_chmod_octal_completable(seed: int) -> None:
    """ChmodOctal: ``chmod <mode> <file>`` sets the file to the expected permission mode."""
    _check(ChmodOctal(), seed)


@pytest.mark.parametrize("seed", _SEEDS)
def test_chmod_symbolic_completable(seed: int) -> None:
    """ChmodSymbolic: ``chmod +x <file>`` makes the file executable (0o755)."""
    _check(ChmodSymbolic(), seed)


@pytest.mark.parametrize("seed", _SEEDS)
def test_find_by_name_completable(seed: int) -> None:
    """FindByName: ``find <dir> -name '<glob>'`` finds only matching files."""
    _check(FindByName(), seed)


# ---------------------------------------------------------------------------
# Structural sanity
# ---------------------------------------------------------------------------


def test_all_archive_templates_have_correct_skill() -> None:
    for t in _TEMPLATES:
        assert t.skill == "archive", f"{t.id}: expected skill 'archive', got {t.skill!r}"
        assert t.description


def test_tar_extract_prebuilt_vfs_cloned_independently() -> None:
    """Each call to TarExtract.generate() must return an independently-built VFS."""
    template = TarExtract()
    c1 = template.generate(Random(0))
    c2 = template.generate(Random(0))
    vfs1 = c1.setup.build()
    vfs2 = c2.setup.build()
    # Mutating vfs1 must not affect vfs2.
    sojourner1 = vfs1.root.children["home"].children["sojourner"]
    sojourner2 = vfs2.root.children["home"].children["sojourner"]
    # Both should have the archive; they are independent clones.
    assert sojourner1.children.keys() == sojourner2.children.keys()
    # Add a node to vfs1 and verify it doesn't appear in vfs2.
    vfs1.create_file("probe.txt", "/home/sojourner")
    assert not vfs2.exists("/home/sojourner/probe.txt", "/")
