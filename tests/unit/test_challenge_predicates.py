"""Unit tests for challenges/predicates.py.

Tests every predicate factory, the build_predicate dispatcher (including
combinators), and the process-table predicates.  All goals are checked against
real GoalInput objects so the tests exercise the predicate contract as content
would, not the internal API.
"""

from __future__ import annotations

from pathlib import PurePosixPath

import pytest

from rootoftheworld.challenges.model import GoalInput
from rootoftheworld.challenges.predicates import (
    PREDICATE_FACTORIES,
    all_of,
    any_of,
    archive_contains,
    build_predicate,
    cwd_is,
    dir_contents_equal,
    exit_code_is,
    file_absent,
    file_content_equals,
    file_exists,
    negate,
    no_process_matching,
    node_mode_is,
    process_absent,
    process_alive,
    process_state_is,
    stdout_contains,
    stdout_contains_all,
    stdout_equals,
    stdout_lines_equal,
    stdout_matches,
)
from rootoftheworld.commands.base import ExecResult
from rootoftheworld.procs.model import Process, ProcessState
from rootoftheworld.procs.spec import ProcessTableSpec
from rootoftheworld.procs.table import ProcessTable
from rootoftheworld.vfs.spec import VFSSpec
from rootoftheworld.vfs.vfs import VFS

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_vfs(setup: dict | None = None) -> VFS:
    """Build a VFS from a spec dict, or an empty one."""
    if setup is None:
        return VFS()
    return VFSSpec.from_dict(setup).build()


def _make_procs(entries: list[dict] | None = None) -> ProcessTable:
    """Build a ProcessTable from a list of process dicts."""
    return ProcessTableSpec.from_data(entries or []).build()


def _gi(
    stdout: str = "",
    stderr: str = "",
    exit_code: int = 0,
    new_cwd: str | None = None,
    vfs_before: VFS | None = None,
    vfs_after: VFS | None = None,
    cwd: str = "/home/sojourner",
    procs_before: ProcessTable | None = None,
    procs_after: ProcessTable | None = None,
) -> GoalInput:
    """Construct a GoalInput with sensible defaults."""
    result = ExecResult(
        stdout=stdout,
        stderr=stderr,
        exit_code=exit_code,
        new_cwd=PurePosixPath(new_cwd) if new_cwd else None,
    )
    return GoalInput(
        result=result,
        vfs_before=vfs_before or VFS(),
        vfs_after=vfs_after or VFS(),
        cwd=PurePosixPath(cwd),
        procs_before=procs_before or ProcessTable(),
        procs_after=procs_after or ProcessTable(),
    )


# ---------------------------------------------------------------------------
# stdout_equals
# ---------------------------------------------------------------------------


class TestStdoutEquals:
    def test_exact_match(self) -> None:
        pred = stdout_equals("hello")
        assert pred(_gi(stdout="hello")) is True

    def test_strip_ignores_trailing_newline(self) -> None:
        pred = stdout_equals("hello")
        assert pred(_gi(stdout="hello\n")) is True

    def test_strip_ignores_leading_whitespace(self) -> None:
        pred = stdout_equals("hello")
        assert pred(_gi(stdout="  hello  ")) is True

    def test_no_strip_strict(self) -> None:
        pred = stdout_equals("hello", strip=False)
        assert pred(_gi(stdout="hello")) is True
        assert pred(_gi(stdout="hello\n")) is False

    def test_mismatch(self) -> None:
        pred = stdout_equals("hello")
        assert pred(_gi(stdout="world")) is False

    def test_empty(self) -> None:
        pred = stdout_equals("")
        assert pred(_gi(stdout="")) is True
        assert pred(_gi(stdout="nonempty")) is False


# ---------------------------------------------------------------------------
# stdout_lines_equal
# ---------------------------------------------------------------------------


class TestStdoutLinesEqual:
    def test_ordered_match(self) -> None:
        pred = stdout_lines_equal(["a", "b", "c"])
        assert pred(_gi(stdout="a\nb\nc\n")) is True

    def test_ordered_wrong_order(self) -> None:
        pred = stdout_lines_equal(["a", "b", "c"], ordered=True)
        assert pred(_gi(stdout="c\na\nb\n")) is False

    def test_unordered_match(self) -> None:
        pred = stdout_lines_equal(["a", "b", "c"], ordered=False)
        assert pred(_gi(stdout="c\na\nb\n")) is True

    def test_extra_blank_lines_ignored(self) -> None:
        pred = stdout_lines_equal(["a", "b"])
        # Empty/whitespace-only lines are filtered out.
        assert pred(_gi(stdout="a\n\nb\n")) is True

    def test_missing_line(self) -> None:
        pred = stdout_lines_equal(["a", "b", "c"])
        assert pred(_gi(stdout="a\nb\n")) is False


# ---------------------------------------------------------------------------
# stdout_contains
# ---------------------------------------------------------------------------


class TestStdoutContains:
    def test_present(self) -> None:
        assert stdout_contains("foo")(_gi(stdout="foo bar")) is True

    def test_absent(self) -> None:
        assert stdout_contains("foo")(_gi(stdout="bar baz")) is False

    def test_substring_match(self) -> None:
        assert stdout_contains("oo")(_gi(stdout="foo")) is True


# ---------------------------------------------------------------------------
# stdout_contains_all
# ---------------------------------------------------------------------------


class TestStdoutContainsAll:
    def test_all_present(self) -> None:
        pred = stdout_contains_all(["alpha", "beta"])
        assert pred(_gi(stdout="alpha beta gamma")) is True

    def test_one_missing(self) -> None:
        pred = stdout_contains_all(["alpha", "delta"])
        assert pred(_gi(stdout="alpha beta gamma")) is False

    def test_empty_list(self) -> None:
        pred = stdout_contains_all([])
        assert pred(_gi(stdout="anything")) is True


# ---------------------------------------------------------------------------
# stdout_matches
# ---------------------------------------------------------------------------


class TestStdoutMatches:
    def test_pattern_matches(self) -> None:
        assert stdout_matches(r"\d+")(_gi(stdout="abc 123")) is True

    def test_pattern_no_match(self) -> None:
        assert stdout_matches(r"\d+")(_gi(stdout="abc")) is False

    def test_anchored_match(self) -> None:
        assert stdout_matches(r"^hello")(_gi(stdout="hello world")) is True

    def test_anchored_no_match(self) -> None:
        assert stdout_matches(r"^world")(_gi(stdout="hello world")) is False


# ---------------------------------------------------------------------------
# exit_code_is
# ---------------------------------------------------------------------------


class TestExitCodeIs:
    def test_match_zero(self) -> None:
        assert exit_code_is(0)(_gi(exit_code=0)) is True

    def test_match_nonzero(self) -> None:
        assert exit_code_is(1)(_gi(exit_code=1)) is True

    def test_mismatch(self) -> None:
        assert exit_code_is(0)(_gi(exit_code=1)) is False


# ---------------------------------------------------------------------------
# file_exists / file_absent
# ---------------------------------------------------------------------------


class TestFileExistsAbsent:
    def test_file_exists_found(self) -> None:
        vfs = _make_vfs({"/": {"home": {"sojourner": {"notes.txt": "hi"}}}})
        pred = file_exists("/home/sojourner/notes.txt")
        assert pred(_gi(vfs_after=vfs)) is True

    def test_file_exists_not_found(self) -> None:
        vfs = VFS()
        pred = file_exists("/no/such/file.txt")
        assert pred(_gi(vfs_after=vfs)) is False

    def test_file_absent_not_found(self) -> None:
        vfs = VFS()
        pred = file_absent("/no/such/file.txt")
        assert pred(_gi(vfs_after=vfs)) is True

    def test_file_absent_present(self) -> None:
        vfs = _make_vfs({"/": {"home": {"sojourner": {"notes.txt": "hi"}}}})
        pred = file_absent("/home/sojourner/notes.txt")
        assert pred(_gi(vfs_after=vfs)) is False


# ---------------------------------------------------------------------------
# file_content_equals
# ---------------------------------------------------------------------------


class TestFileContentEquals:
    def test_exact_content(self) -> None:
        vfs = _make_vfs({"/": {"home": {"sojourner": {"file.txt": "exact"}}}})
        pred = file_content_equals("/home/sojourner/file.txt", "exact")
        assert pred(_gi(vfs_after=vfs)) is True

    def test_wrong_content(self) -> None:
        vfs = _make_vfs({"/": {"home": {"sojourner": {"file.txt": "wrong"}}}})
        pred = file_content_equals("/home/sojourner/file.txt", "exact")
        assert pred(_gi(vfs_after=vfs)) is False

    def test_missing_file(self) -> None:
        pred = file_content_equals("/nonexistent.txt", "content")
        assert pred(_gi(vfs_after=VFS())) is False

    def test_directory_not_file(self) -> None:
        vfs = _make_vfs({"/": {"home": {"sojourner": {}}}})
        pred = file_content_equals("/home/sojourner", "")
        assert pred(_gi(vfs_after=vfs)) is False


# ---------------------------------------------------------------------------
# dir_contents_equal
# ---------------------------------------------------------------------------


class TestDirContentsEqual:
    def test_exact_match(self) -> None:
        vfs = _make_vfs({"/": {"home": {"sojourner": {"a.txt": "1", "b.txt": "2"}}}})
        pred = dir_contents_equal("/home/sojourner", ["a.txt", "b.txt"])
        assert pred(_gi(vfs_after=vfs)) is True

    def test_order_irrelevant(self) -> None:
        vfs = _make_vfs({"/": {"home": {"sojourner": {"a.txt": "1", "b.txt": "2"}}}})
        pred = dir_contents_equal("/home/sojourner", ["b.txt", "a.txt"])
        assert pred(_gi(vfs_after=vfs)) is True

    def test_extra_file(self) -> None:
        vfs = _make_vfs({"/": {"home": {"sojourner": {"a.txt": "1", "b.txt": "2", "c.txt": "3"}}}})
        pred = dir_contents_equal("/home/sojourner", ["a.txt", "b.txt"])
        assert pred(_gi(vfs_after=vfs)) is False

    def test_missing_file(self) -> None:
        vfs = _make_vfs({"/": {"home": {"sojourner": {"a.txt": "1"}}}})
        pred = dir_contents_equal("/home/sojourner", ["a.txt", "b.txt"])
        assert pred(_gi(vfs_after=vfs)) is False

    def test_not_a_directory(self) -> None:
        vfs = _make_vfs({"/": {"home": {"sojourner": {"file.txt": "hi"}}}})
        pred = dir_contents_equal("/home/sojourner/file.txt", [])
        assert pred(_gi(vfs_after=vfs)) is False


# ---------------------------------------------------------------------------
# node_mode_is
# ---------------------------------------------------------------------------


class TestNodeModeIs:
    def test_correct_mode(self) -> None:
        vfs = _make_vfs(
            {"/": {"home": {"sojourner": {".secret": {"content": "h", "mode": 0o600}}}}}
        )
        pred = node_mode_is("/home/sojourner/.secret", 0o600)
        assert pred(_gi(vfs_after=vfs)) is True

    def test_wrong_mode(self) -> None:
        vfs = _make_vfs(
            {"/": {"home": {"sojourner": {".secret": {"content": "h", "mode": 0o644}}}}}
        )
        pred = node_mode_is("/home/sojourner/.secret", 0o600)
        assert pred(_gi(vfs_after=vfs)) is False

    def test_missing_node(self) -> None:
        pred = node_mode_is("/nonexistent", 0o644)
        assert pred(_gi(vfs_after=VFS())) is False


# ---------------------------------------------------------------------------
# archive_contains
# ---------------------------------------------------------------------------


class TestArchiveContains:
    def test_archive_matches(self) -> None:
        from rootoftheworld.vfs.node import Node

        vfs = VFS()
        # Create an archive node manually.
        archive_node = Node.new_file("backup.tar")
        archive_node.archive = {
            "file1.txt": Node.new_file("file1.txt", "a"),
            "file2.txt": Node.new_file("file2.txt", "b"),
        }
        vfs.root.children["backup.tar"] = archive_node

        pred = archive_contains("/backup.tar", ["file1.txt", "file2.txt"])
        assert pred(_gi(vfs_after=vfs)) is True

    def test_archive_wrong_contents(self) -> None:
        from rootoftheworld.vfs.node import Node

        vfs = VFS()
        archive_node = Node.new_file("backup.tar")
        archive_node.archive = {"file1.txt": Node.new_file("file1.txt", "a")}
        vfs.root.children["backup.tar"] = archive_node

        pred = archive_contains("/backup.tar", ["file1.txt", "file2.txt"])
        assert pred(_gi(vfs_after=vfs)) is False

    def test_not_archive_fails(self) -> None:
        vfs = _make_vfs({"/": {"notarchive.txt": "hello"}})
        pred = archive_contains("/notarchive.txt", [])
        assert pred(_gi(vfs_after=vfs)) is False

    def test_missing_path_fails(self) -> None:
        pred = archive_contains("/missing.tar", [])
        assert pred(_gi(vfs_after=VFS())) is False


# ---------------------------------------------------------------------------
# cwd_is
# ---------------------------------------------------------------------------


class TestCwdIs:
    def test_match(self) -> None:
        pred = cwd_is("/home/sojourner")
        assert pred(_gi(cwd="/home/sojourner")) is True

    def test_mismatch(self) -> None:
        pred = cwd_is("/home/sojourner")
        assert pred(_gi(cwd="/tmp")) is False


# ---------------------------------------------------------------------------
# all_of / any_of / negate
# ---------------------------------------------------------------------------


class TestCompositePredicates:
    def test_all_of_all_true(self) -> None:
        pred = all_of(exit_code_is(0), stdout_contains("hello"))
        assert pred(_gi(stdout="hello", exit_code=0)) is True

    def test_all_of_one_false(self) -> None:
        pred = all_of(exit_code_is(0), stdout_contains("missing"))
        assert pred(_gi(stdout="hello", exit_code=0)) is False

    def test_all_of_empty(self) -> None:
        pred = all_of()
        assert pred(_gi()) is True

    def test_any_of_one_true(self) -> None:
        pred = any_of(exit_code_is(1), stdout_contains("hello"))
        assert pred(_gi(stdout="hello", exit_code=0)) is True

    def test_any_of_all_false(self) -> None:
        pred = any_of(exit_code_is(1), stdout_contains("missing"))
        assert pred(_gi(stdout="hello", exit_code=0)) is False

    def test_any_of_empty(self) -> None:
        pred = any_of()
        assert pred(_gi()) is False

    def test_negate_true(self) -> None:
        pred = negate(exit_code_is(1))
        assert pred(_gi(exit_code=0)) is True

    def test_negate_false(self) -> None:
        pred = negate(exit_code_is(0))
        assert pred(_gi(exit_code=0)) is False


# ---------------------------------------------------------------------------
# Process-table predicates
# ---------------------------------------------------------------------------


def _make_process(
    pid: int,
    command: str = "sleep 100",
    state: ProcessState = ProcessState.RUNNING,
    ignores: frozenset[str] = frozenset(),
) -> Process:
    return Process(pid=pid, command=command, state=state, ignores=ignores)


class TestProcessAlive:
    def test_running_process_is_alive(self) -> None:
        procs = ProcessTable([_make_process(42)])
        pred = process_alive(42)
        assert pred(_gi(procs_after=procs)) is True

    def test_absent_process_not_alive(self) -> None:
        pred = process_alive(999)
        assert pred(_gi(procs_after=ProcessTable())) is False

    def test_zombie_not_alive(self) -> None:
        procs = ProcessTable([_make_process(42, state=ProcessState.ZOMBIE)])
        pred = process_alive(42)
        assert pred(_gi(procs_after=procs)) is False

    def test_sleeping_is_alive(self) -> None:
        procs = ProcessTable([_make_process(42, state=ProcessState.SLEEPING)])
        pred = process_alive(42)
        assert pred(_gi(procs_after=procs)) is True

    def test_stopped_is_alive(self) -> None:
        procs = ProcessTable([_make_process(42, state=ProcessState.STOPPED)])
        pred = process_alive(42)
        assert pred(_gi(procs_after=procs)) is True


class TestProcessAbsent:
    def test_absent_from_table(self) -> None:
        pred = process_absent(42)
        assert pred(_gi(procs_after=ProcessTable())) is True

    def test_present_in_table(self) -> None:
        procs = ProcessTable([_make_process(42)])
        pred = process_absent(42)
        assert pred(_gi(procs_after=procs)) is False


class TestProcessStateIs:
    def test_running(self) -> None:
        procs = ProcessTable([_make_process(10, state=ProcessState.RUNNING)])
        pred = process_state_is(10, "RUNNING")
        assert pred(_gi(procs_after=procs)) is True

    def test_stopped(self) -> None:
        procs = ProcessTable([_make_process(10, state=ProcessState.STOPPED)])
        pred = process_state_is(10, "STOPPED")
        assert pred(_gi(procs_after=procs)) is True

    def test_wrong_state(self) -> None:
        procs = ProcessTable([_make_process(10, state=ProcessState.RUNNING)])
        pred = process_state_is(10, "STOPPED")
        assert pred(_gi(procs_after=procs)) is False

    def test_absent_pid(self) -> None:
        pred = process_state_is(999, "RUNNING")
        assert pred(_gi(procs_after=ProcessTable())) is False

    def test_unknown_state_always_false(self) -> None:
        procs = ProcessTable([_make_process(10)])
        pred = process_state_is(10, "NOTASTATE")
        assert pred(_gi(procs_after=procs)) is False


class TestNoProcessMatching:
    def test_no_match(self) -> None:
        procs = ProcessTable([_make_process(10, command="nginx")])
        pred = no_process_matching("dragon")
        assert pred(_gi(procs_after=procs)) is True

    def test_match_present(self) -> None:
        procs = ProcessTable([_make_process(10, command="daemon-dragon --spawn")])
        pred = no_process_matching("dragon")
        assert pred(_gi(procs_after=procs)) is False

    def test_empty_table(self) -> None:
        pred = no_process_matching("anything")
        assert pred(_gi(procs_after=ProcessTable())) is True


# ---------------------------------------------------------------------------
# build_predicate — dispatcher
# ---------------------------------------------------------------------------


class TestBuildPredicate:
    def test_stdout_equals(self) -> None:
        pred = build_predicate({"type": "stdout_equals", "text": "hello"})
        assert pred(_gi(stdout="hello")) is True

    def test_stdout_contains(self) -> None:
        pred = build_predicate({"type": "stdout_contains", "substring": "llo"})
        assert pred(_gi(stdout="hello")) is True

    def test_stdout_contains_all(self) -> None:
        pred = build_predicate({"type": "stdout_contains_all", "items": ["a", "b"]})
        assert pred(_gi(stdout="a b c")) is True

    def test_exit_code_is(self) -> None:
        pred = build_predicate({"type": "exit_code_is", "code": 0})
        assert pred(_gi(exit_code=0)) is True

    def test_file_exists(self) -> None:
        vfs = _make_vfs({"/": {"home": {"sojourner": {"f.txt": "x"}}}})
        pred = build_predicate({"type": "file_exists", "path": "/home/sojourner/f.txt"})
        assert pred(_gi(vfs_after=vfs)) is True

    def test_file_absent(self) -> None:
        pred = build_predicate({"type": "file_absent", "path": "/missing.txt"})
        assert pred(_gi(vfs_after=VFS())) is True

    def test_cwd_is(self) -> None:
        pred = build_predicate({"type": "cwd_is", "path": "/tmp"})
        assert pred(_gi(cwd="/tmp")) is True

    def test_all_of(self) -> None:
        spec = {
            "type": "all_of",
            "goals": [
                {"type": "exit_code_is", "code": 0},
                {"type": "stdout_contains", "substring": "hi"},
            ],
        }
        pred = build_predicate(spec)
        assert pred(_gi(stdout="hi there", exit_code=0)) is True
        assert pred(_gi(stdout="hi there", exit_code=1)) is False

    def test_any_of(self) -> None:
        spec = {
            "type": "any_of",
            "goals": [
                {"type": "exit_code_is", "code": 1},
                {"type": "stdout_contains", "substring": "hi"},
            ],
        }
        pred = build_predicate(spec)
        assert pred(_gi(stdout="hi", exit_code=0)) is True

    def test_negate(self) -> None:
        spec = {
            "type": "negate",
            "goal": {"type": "exit_code_is", "code": 1},
        }
        pred = build_predicate(spec)
        assert pred(_gi(exit_code=0)) is True
        assert pred(_gi(exit_code=1)) is False

    def test_process_absent(self) -> None:
        spec = {"type": "process_absent", "pid": 42}
        pred = build_predicate(spec)
        assert pred(_gi(procs_after=ProcessTable())) is True
        procs = ProcessTable([_make_process(42)])
        assert pred(_gi(procs_after=procs)) is False

    def test_missing_type_raises(self) -> None:
        with pytest.raises(ValueError, match="missing required 'type'"):
            build_predicate({})

    def test_unknown_type_raises(self) -> None:
        with pytest.raises(ValueError, match="unknown goal predicate type"):
            build_predicate({"type": "not_a_real_type"})

    def test_spec_not_mutated(self) -> None:
        """build_predicate must not mutate the caller's spec dict."""
        spec = {"type": "stdout_equals", "text": "hello"}
        original = dict(spec)
        build_predicate(spec)
        assert spec == original


# ---------------------------------------------------------------------------
# PREDICATE_FACTORIES — registry completeness
# ---------------------------------------------------------------------------


class TestPredicateFactoriesRegistry:
    EXPECTED_TYPES = {
        "stdout_equals",
        "stdout_lines_equal",
        "stdout_contains",
        "stdout_contains_all",
        "stdout_matches",
        "exit_code_is",
        "file_exists",
        "file_absent",
        "file_content_equals",
        "dir_contents_equal",
        "node_mode_is",
        "archive_contains",
        "cwd_is",
        "all_of",
        "any_of",
        "negate",
        "process_alive",
        "process_absent",
        "process_state_is",
        "no_process_matching",
    }

    def test_all_expected_types_registered(self) -> None:
        assert self.EXPECTED_TYPES.issubset(set(PREDICATE_FACTORIES))

    def test_all_factories_callable(self) -> None:
        for name, factory in PREDICATE_FACTORIES.items():
            assert callable(factory), f"PREDICATE_FACTORIES[{name!r}] is not callable"
