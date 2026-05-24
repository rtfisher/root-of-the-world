"""Completability tests for all world YAML files under content/worlds/.

For every challenge in every world file:
- validate_world passes
- load_challenge succeeds
- running the canonical solution through Executor.run_line satisfies the challenge's goal

This proves that every challenge is solvable with the canonical solution, as
required by the CONTENT.md completability rule.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from rootoftheworld.challenges.loader import load_challenge
from rootoftheworld.challenges.model import GoalInput
from rootoftheworld.challenges.schema import validate_world
from rootoftheworld.commands import build_default_registry
from rootoftheworld.commands.base import ExecContext
from rootoftheworld.shell.executor import Executor

# ---------------------------------------------------------------------------
# Locate content
# ---------------------------------------------------------------------------


def _content_worlds_dir() -> Path:
    """Return the absolute path to src/rootoftheworld/content/worlds/."""
    import rootoftheworld

    return Path(rootoftheworld.__file__).resolve().parent / "content" / "worlds"


def _all_world_files() -> list[Path]:
    worlds_dir = _content_worlds_dir()
    return sorted(worlds_dir.glob("*.yaml"))


def _collect_challenges() -> list[tuple[str, str, dict]]:
    """Collect (world_id, challenge_id, challenge_data) triples from all worlds."""
    triples: list[tuple[str, str, dict]] = []
    for world_file in _all_world_files():
        with world_file.open() as f:
            world_data = yaml.safe_load(f)
        world_id = world_data.get("id", world_file.stem)
        for room in world_data.get("rooms", []):
            enemy = room.get("enemy", {})
            for challenge in enemy.get("challenges", []):
                triples.append((world_id, str(challenge.get("id", "?")), challenge))
    return triples


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def executor() -> Executor:
    """A shared Executor backed by the full default command registry."""
    registry = build_default_registry()
    return Executor(registry)


# ---------------------------------------------------------------------------
# Schema validation tests — one per world file
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("world_file", _all_world_files(), ids=lambda p: p.stem)
def test_world_schema_validates(world_file: Path) -> None:
    """Every world YAML file must pass validate_world without error."""
    with world_file.open() as f:
        data = yaml.safe_load(f)
    # This raises SchemaError on any violation.
    validate_world(data)


# ---------------------------------------------------------------------------
# Completability tests — one per challenge
# ---------------------------------------------------------------------------


def _challenge_id(triple: tuple[str, str, dict]) -> str:
    world_id, challenge_id, _ = triple
    return f"{world_id}::{challenge_id}"


@pytest.mark.parametrize(
    "world_id,challenge_id,challenge_data",
    _collect_challenges(),
    ids=lambda t: t if isinstance(t, str) else None,
)
def test_canonical_satisfies_goal(
    world_id: str,
    challenge_id: str,
    challenge_data: dict,
    executor: Executor,
) -> None:
    """The canonical solution for every challenge must satisfy its goal predicate.

    This test:
    1. Loads the challenge via load_challenge().
    2. Builds a fresh VFS from the challenge setup spec.
    3. Builds a fresh ProcessTable from proc_setup (if any).
    4. Runs the canonical solution through Executor.run_line().
    5. Constructs GoalInput and asserts challenge.goal(goal_input) is True.
    """
    canonical = challenge_data.get("canonical")
    if canonical is None:
        pytest.skip(f"challenge {challenge_id!r} has no canonical solution")

    # Load the challenge (builds goal predicate, setup spec, proc_setup spec).
    challenge = load_challenge(challenge_data)

    # Build fresh VFS and process table.
    vfs = challenge.setup.build()
    vfs_before = vfs.clone()

    procs = challenge.proc_setup.build()
    procs_before = procs.clone()

    # Project the process table into the VFS so /proc paths exist.
    procs.sync_into(vfs)
    procs_before.sync_into(vfs_before)

    # Build execution context.
    from pathlib import PurePosixPath

    ctx = ExecContext(
        vfs=vfs,
        cwd=PurePosixPath(challenge.start_cwd),
        procs=procs,
    )

    # Execute the canonical solution.
    result = executor.run_line(canonical, ctx)

    # Re-sync /proc after any process mutations.
    procs.sync_into(vfs)

    # Determine working directory after execution.
    cwd_after = result.new_cwd if result.new_cwd is not None else PurePosixPath(challenge.start_cwd)

    # Build GoalInput.
    goal_input = GoalInput(
        result=result,
        vfs_before=vfs_before,
        vfs_after=vfs,
        cwd=cwd_after,
        procs_before=procs_before,
        procs_after=procs,
    )

    # Assert the goal is met.
    goal_met = challenge.goal(goal_input)
    assert goal_met, (
        f"Challenge {challenge_id!r} in world {world_id!r}: "
        f"canonical {canonical!r} did not satisfy the goal.\n"
        f"  stdout: {result.stdout!r}\n"
        f"  stderr: {result.stderr!r}\n"
        f"  exit_code: {result.exit_code}\n"
        f"  cwd_after: {cwd_after}"
    )
