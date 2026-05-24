"""The composable goal-predicate library — implemented by the challenge-engine agent.

Each factory returns a :data:`GoalPredicate`. Content authors compose challenges
declaratively in YAML; the loader maps a ``{type: ..., ...}`` mapping to one of
these factories via :data:`PREDICATE_FACTORIES`.

Adding a predicate = add a factory here and an entry to :data:`PREDICATE_FACTORIES`
and to the content schema.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from rootoftheworld.challenges.model import GoalInput, GoalPredicate
from rootoftheworld.procs.model import ProcessState


def stdout_equals(text: str, *, strip: bool = True) -> GoalPredicate:
    """Goal: stdout equals ``text`` (trailing whitespace ignored when ``strip``)."""

    def _predicate(gi: GoalInput) -> bool:
        actual = gi.result.stdout.strip() if strip else gi.result.stdout
        expected = text.strip() if strip else text
        return actual == expected

    return _predicate


def stdout_lines_equal(lines: list[str], *, ordered: bool = True) -> GoalPredicate:
    """Goal: stdout's lines equal ``lines`` (as a sequence, or a set if not ``ordered``)."""

    def _predicate(gi: GoalInput) -> bool:
        # Split stdout into non-empty lines for comparison.
        actual_lines = [ln for ln in gi.result.stdout.splitlines() if ln.strip()]
        expected_lines = [ln for ln in lines if ln.strip()]
        if ordered:
            return actual_lines == expected_lines
        return sorted(actual_lines) == sorted(expected_lines)

    return _predicate


def stdout_contains(substring: str) -> GoalPredicate:
    """Goal: stdout contains ``substring``."""

    def _predicate(gi: GoalInput) -> bool:
        return substring in gi.result.stdout

    return _predicate


def stdout_contains_all(items: list[str]) -> GoalPredicate:
    """Goal: stdout contains every string in ``items``."""

    def _predicate(gi: GoalInput) -> bool:
        return all(item in gi.result.stdout for item in items)

    return _predicate


def stdout_matches(pattern: str) -> GoalPredicate:
    """Goal: stdout matches the regular expression ``pattern``."""
    compiled = re.compile(pattern)

    def _predicate(gi: GoalInput) -> bool:
        return bool(compiled.search(gi.result.stdout))

    return _predicate


def exit_code_is(code: int) -> GoalPredicate:
    """Goal: the command exited with ``code``."""

    def _predicate(gi: GoalInput) -> bool:
        return gi.result.exit_code == code

    return _predicate


def file_exists(path: str) -> GoalPredicate:
    """Goal: ``path`` exists in the resulting filesystem."""

    def _predicate(gi: GoalInput) -> bool:
        return gi.vfs_after.exists(path, str(gi.cwd))

    return _predicate


def file_absent(path: str) -> GoalPredicate:
    """Goal: ``path`` does not exist in the resulting filesystem."""

    def _predicate(gi: GoalInput) -> bool:
        return not gi.vfs_after.exists(path, str(gi.cwd))

    return _predicate


def file_content_equals(path: str, content: str) -> GoalPredicate:
    """Goal: the file at ``path`` exists and its content equals ``content``."""

    def _predicate(gi: GoalInput) -> bool:
        node = gi.vfs_after.try_resolve(path, str(gi.cwd))
        if node is None or node.is_dir:
            return False
        return node.content == content

    return _predicate


def dir_contents_equal(path: str, names: list[str]) -> GoalPredicate:
    """Goal: the directory at ``path`` contains exactly ``names``."""
    expected = set(names)

    def _predicate(gi: GoalInput) -> bool:
        node = gi.vfs_after.try_resolve(path, str(gi.cwd))
        if node is None or not node.is_dir:
            return False
        actual = set(node.children.keys())
        return actual == expected

    return _predicate


def node_mode_is(path: str, mode: int) -> GoalPredicate:
    """Goal: the node at ``path`` has permission bits ``mode``."""

    def _predicate(gi: GoalInput) -> bool:
        node = gi.vfs_after.try_resolve(path, str(gi.cwd))
        if node is None:
            return False
        return node.mode == mode

    return _predicate


def archive_contains(path: str, names: list[str]) -> GoalPredicate:
    """Goal: the archive file at ``path`` contains exactly ``names``."""
    expected = set(names)

    def _predicate(gi: GoalInput) -> bool:
        node = gi.vfs_after.try_resolve(path, str(gi.cwd))
        if node is None or not node.is_archive or node.archive is None:
            return False
        actual = set(node.archive.keys())
        return actual == expected

    return _predicate


def cwd_is(path: str) -> GoalPredicate:
    """Goal: the working directory after execution is ``path``."""

    def _predicate(gi: GoalInput) -> bool:
        return str(gi.cwd) == path

    return _predicate


def all_of(*predicates: GoalPredicate) -> GoalPredicate:
    """Goal: every predicate in ``predicates`` holds."""

    def _predicate(gi: GoalInput) -> bool:
        return all(p(gi) for p in predicates)

    return _predicate


def any_of(*predicates: GoalPredicate) -> GoalPredicate:
    """Goal: at least one predicate in ``predicates`` holds."""

    def _predicate(gi: GoalInput) -> bool:
        return any(p(gi) for p in predicates)

    return _predicate


def negate(predicate: GoalPredicate) -> GoalPredicate:
    """Goal: ``predicate`` does not hold."""

    def _pred(gi: GoalInput) -> bool:
        return not predicate(gi)

    return _pred


# ------------------------------------------------------------------ #
# Process-table predicates (World 4 — the Daemon Grove)
# ------------------------------------------------------------------ #


def process_alive(pid: int) -> GoalPredicate:
    """Goal: PID ``pid`` exists in the post-execution process table (any non-zombie state)."""

    def _predicate(gi: GoalInput) -> bool:
        proc = gi.procs_after.get(pid)
        if proc is None:
            return False
        return proc.state is not ProcessState.ZOMBIE

    return _predicate


def process_absent(pid: int) -> GoalPredicate:
    """Goal: PID ``pid`` does NOT exist in the post-execution process table.

    Used for ``kill -9`` challenges — the dragon must be gone.
    """

    def _predicate(gi: GoalInput) -> bool:
        return gi.procs_after.get(pid) is None

    return _predicate


def process_state_is(pid: int, state: str) -> GoalPredicate:
    """Goal: the process with ``pid`` has state ``state`` (e.g. ``"STOPPED"``)."""
    try:
        target_state = ProcessState[state.upper()]
    except KeyError:
        # Unknown state name — predicate always fails so content errors surface.
        def _bad_predicate(gi: GoalInput) -> bool:
            return False

        return _bad_predicate

    def _predicate(gi: GoalInput) -> bool:
        proc = gi.procs_after.get(pid)
        if proc is None:
            return False
        return proc.state is target_state

    return _predicate


def no_process_matching(pattern: str) -> GoalPredicate:
    """Goal: no process in the post-execution table has a command containing ``pattern``."""

    def _predicate(gi: GoalInput) -> bool:
        return len(gi.procs_after.matching(pattern)) == 0

    return _predicate


#: Maps a content ``type`` string to its factory. The loader uses this to turn a
#: declarative goal spec into a callable. The challenge-engine agent must keep this
#: in sync with the factories above and with the content schema.
PREDICATE_FACTORIES: dict[str, Callable[..., GoalPredicate]] = {
    "stdout_equals": stdout_equals,
    "stdout_lines_equal": stdout_lines_equal,
    "stdout_contains": stdout_contains,
    "stdout_contains_all": stdout_contains_all,
    "stdout_matches": stdout_matches,
    "exit_code_is": exit_code_is,
    "file_exists": file_exists,
    "file_absent": file_absent,
    "file_content_equals": file_content_equals,
    "dir_contents_equal": dir_contents_equal,
    "node_mode_is": node_mode_is,
    "archive_contains": archive_contains,
    "cwd_is": cwd_is,
    "all_of": all_of,
    "any_of": any_of,
    "negate": negate,
    # Process-table predicates
    "process_alive": process_alive,
    "process_absent": process_absent,
    "process_state_is": process_state_is,
    "no_process_matching": no_process_matching,
}


def build_predicate(spec: dict[str, Any]) -> GoalPredicate:
    """Build a goal predicate from a declarative ``{type: ..., ...}`` mapping.

    Combinators (``all_of``/``any_of``/``negate``) recurse into nested specs.
    Implemented by the challenge-engine agent.
    """
    spec = dict(spec)  # shallow copy so we can pop without mutating caller's dict
    goal_type = spec.pop("type", None)
    if goal_type is None:
        raise ValueError("goal spec missing required 'type' key")

    factory = PREDICATE_FACTORIES.get(goal_type)
    if factory is None:
        raise ValueError(f"unknown goal predicate type: {goal_type!r}")

    # Combinators take nested goal specs rather than flat parameters.
    if goal_type == "all_of":
        sub_specs: list[dict[str, Any]] = spec.get("goals", [])
        sub_preds = [build_predicate(s) for s in sub_specs]
        return all_of(*sub_preds)

    if goal_type == "any_of":
        sub_specs = spec.get("goals", [])
        sub_preds = [build_predicate(s) for s in sub_specs]
        return any_of(*sub_preds)

    if goal_type == "negate":
        inner_spec: dict[str, Any] = spec.get("goal", {})
        return negate(build_predicate(inner_spec))

    # All other predicates are called with the remaining spec keys as kwargs.
    return factory(**spec)
