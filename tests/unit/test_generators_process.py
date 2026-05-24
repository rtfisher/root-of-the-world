"""Completability tests for Processes (process) procedural templates.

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
from rootoftheworld.generators.process import (
    _TEMPLATES,
    KillPid,
    NiceSet,
    PgrepMatch,
    PkillMatch,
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
def test_kill_pid_completable(seed: int) -> None:
    """KillPid: ``kill -9 <pid>`` removes a SIGTERM-warded process."""
    _check(KillPid(), seed)


@pytest.mark.parametrize("seed", _SEEDS)
def test_pgrep_match_completable(seed: int) -> None:
    """PgrepMatch: ``pgrep <pattern>`` prints the PIDs of matching processes."""
    _check(PgrepMatch(), seed)


@pytest.mark.parametrize("seed", _SEEDS)
def test_pkill_match_completable(seed: int) -> None:
    """PkillMatch: ``pkill <pattern>`` removes all matching processes."""
    _check(PkillMatch(), seed)


@pytest.mark.parametrize("seed", _SEEDS)
def test_nice_set_completable(seed: int) -> None:
    """NiceSet: ``nice -n <N> <pid>`` sets the process niceness."""
    _check(NiceSet(), seed)


# ---------------------------------------------------------------------------
# Structural sanity
# ---------------------------------------------------------------------------


def test_all_process_templates_have_correct_skill() -> None:
    for t in _TEMPLATES:
        assert t.skill == "process", f"{t.id}: expected skill 'process', got {t.skill!r}"
        assert t.description


def test_kill_pid_has_sigkill_token() -> None:
    """KillPid challenges must require the -9 flag."""
    template = KillPid()
    challenge = template.generate(Random(0))
    flag_values = [r.value for r in challenge.required_tokens if r.kind == "flag"]
    assert "-9" in flag_values, "KillPid challenge must require the -9 flag"


def test_proc_setup_populated_for_process_templates() -> None:
    """All process templates must populate proc_setup with at least one process."""
    for template in _TEMPLATES:
        challenge = template.generate(Random(0))
        assert (
            len(challenge.proc_setup.processes) >= 1
        ), f"{template.id}: proc_setup must have at least one process"
