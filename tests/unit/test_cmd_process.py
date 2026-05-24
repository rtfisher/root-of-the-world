"""Unit tests for commands/process.py — ps kill pgrep pkill nice jobs fg bg.

Coverage requirements:
- Golden output for each command and its key flags.
- The Daemon-Dragon mechanic: a process with ignores={"SIGTERM","SIGINT"} survives
  ``kill <pid>`` and ``kill -2 <pid>`` but is removed by ``kill -9 <pid>``.
- ``/proc`` reflects the table state after every mutating command.
- Error paths return the expected stderr and non-zero exit codes.
"""

from __future__ import annotations

from pathlib import PurePosixPath

from rootoftheworld.commands.base import (
    EXIT_GENERAL_ERROR,
    EXIT_SUCCESS,
    EXIT_USAGE_ERROR,
    ExecContext,
)
from rootoftheworld.commands.process import Bg, Fg, Jobs, Kill, Nice, Pgrep, Pkill, Ps
from rootoftheworld.procs.model import Process, ProcessState
from rootoftheworld.procs.table import ProcessTable
from rootoftheworld.vfs.vfs import VFS

# ------------------------------------------------------------------ #
# Helpers
# ------------------------------------------------------------------ #

_CWD = PurePosixPath("/")


def _proc(
    pid: int,
    command: str = "dummy",
    *,
    state: ProcessState = ProcessState.RUNNING,
    ignores: frozenset[str] = frozenset(),
    nice: int = 0,
    background: bool = False,
) -> Process:
    return Process(
        pid=pid,
        command=command,
        state=state,
        ignores=ignores,
        nice=nice,
        background=background,
    )


def _ctx(*procs: Process) -> ExecContext:
    """Build an ExecContext with a fresh VFS and the given processes.

    sync_into is called once so /proc is populated before the command runs.
    """
    table = ProcessTable(list(procs))
    vfs = VFS()
    table.sync_into(vfs)
    return ExecContext(vfs=vfs, cwd=_CWD, procs=table)


# ------------------------------------------------------------------ #
# ps — golden output
# ------------------------------------------------------------------ #


def test_ps_header_in_output() -> None:
    ctx = _ctx(_proc(42, "bash"))
    result = Ps().run([], ctx)
    assert result.exit_code == EXIT_SUCCESS
    assert "PID" in result.stdout
    assert "CMD" in result.stdout


def test_ps_shows_pid_and_command() -> None:
    ctx = _ctx(_proc(100, "nginx"))
    result = Ps().run([], ctx)
    assert "100" in result.stdout
    assert "nginx" in result.stdout


def test_ps_shows_state_letter() -> None:
    ctx = _ctx(_proc(5, "idle", state=ProcessState.SLEEPING))
    result = Ps().run([], ctx)
    # ProcessState.SLEEPING has value "S"
    assert "S" in result.stdout


def test_ps_shows_nice_value() -> None:
    ctx = _ctx(_proc(7, "polite", nice=10))
    result = Ps().run([], ctx)
    assert "10" in result.stdout


def test_ps_shows_all_processes() -> None:
    ctx = _ctx(_proc(1, "init"), _proc(2, "bash"), _proc(3, "vim"))
    result = Ps().run([], ctx)
    assert "init" in result.stdout
    assert "bash" in result.stdout
    assert "vim" in result.stdout


def test_ps_e_flag_accepted() -> None:
    ctx = _ctx(_proc(1, "init"))
    result = Ps().run(["-e"], ctx)
    assert result.exit_code == EXIT_SUCCESS
    assert "init" in result.stdout


def test_ps_aux_flags_accepted() -> None:
    ctx = _ctx(_proc(1, "init"))
    result = Ps().run(["aux"], ctx)
    assert result.exit_code == EXIT_SUCCESS


def test_ps_empty_table_shows_header_only() -> None:
    ctx = _ctx()
    result = Ps().run([], ctx)
    assert result.exit_code == EXIT_SUCCESS
    # Header line present, no process lines
    lines = [line for line in result.stdout.splitlines() if line.strip()]
    assert len(lines) == 1  # just the header


def test_ps_includes_stopped_processes() -> None:
    ctx = _ctx(_proc(9, "paused", state=ProcessState.STOPPED))
    result = Ps().run([], ctx)
    assert "paused" in result.stdout
    assert "T" in result.stdout  # STOPPED state value


def test_ps_includes_zombie_processes() -> None:
    ctx = _ctx(_proc(11, "zombie", state=ProcessState.ZOMBIE))
    result = Ps().run([], ctx)
    assert "zombie" in result.stdout
    assert "Z" in result.stdout


# ------------------------------------------------------------------ #
# kill — default SIGTERM, explicit signals, error paths
# ------------------------------------------------------------------ #


def test_kill_no_args_returns_usage_error() -> None:
    ctx = _ctx()
    result = Kill().run([], ctx)
    assert result.exit_code == EXIT_USAGE_ERROR
    assert result.stderr


def test_kill_removes_process_by_default_sigterm() -> None:
    ctx = _ctx(_proc(42, "worker"))
    result = Kill().run(["42"], ctx)
    assert result.exit_code == EXIT_SUCCESS
    assert 42 not in ctx.procs


def test_kill_explicit_sigterm_removes_process() -> None:
    ctx = _ctx(_proc(42, "worker"))
    result = Kill().run(["-TERM", "42"], ctx)
    assert result.exit_code == EXIT_SUCCESS
    assert 42 not in ctx.procs


def test_kill_explicit_sigterm_by_number() -> None:
    ctx = _ctx(_proc(42, "worker"))
    result = Kill().run(["-15", "42"], ctx)
    assert result.exit_code == EXIT_SUCCESS
    assert 42 not in ctx.procs


def test_kill_sigkill_by_number() -> None:
    ctx = _ctx(_proc(42, "worker"))
    result = Kill().run(["-9", "42"], ctx)
    assert result.exit_code == EXIT_SUCCESS
    assert 42 not in ctx.procs


def test_kill_sigkill_by_name() -> None:
    ctx = _ctx(_proc(42, "worker"))
    result = Kill().run(["-KILL", "42"], ctx)
    assert result.exit_code == EXIT_SUCCESS
    assert 42 not in ctx.procs


def test_kill_sigkill_by_signame() -> None:
    ctx = _ctx(_proc(42, "worker"))
    result = Kill().run(["-SIGKILL", "42"], ctx)
    assert result.exit_code == EXIT_SUCCESS
    assert 42 not in ctx.procs


def test_kill_no_such_pid_returns_error() -> None:
    ctx = _ctx()
    result = Kill().run(["9999"], ctx)
    assert result.exit_code == EXIT_GENERAL_ERROR
    assert "9999" in result.stderr


def test_kill_invalid_pid_token_returns_error() -> None:
    ctx = _ctx(_proc(1, "init"))
    result = Kill().run(["notapid"], ctx)
    assert result.exit_code == EXIT_GENERAL_ERROR
    assert result.stderr


def test_kill_multiple_pids() -> None:
    ctx = _ctx(_proc(1, "a"), _proc(2, "b"), _proc(3, "c"))
    result = Kill().run(["1", "3"], ctx)
    assert result.exit_code == EXIT_SUCCESS
    assert 1 not in ctx.procs
    assert 3 not in ctx.procs
    assert 2 in ctx.procs  # untouched


def test_kill_sigint_by_number() -> None:
    ctx = _ctx(_proc(42, "interactive"))
    result = Kill().run(["-2", "42"], ctx)
    assert result.exit_code == EXIT_SUCCESS
    assert 42 not in ctx.procs


# ------------------------------------------------------------------ #
# kill — Daemon-Dragon mechanic (CRITICAL)
# ------------------------------------------------------------------ #


def test_daemon_dragon_ignores_sigterm() -> None:
    """A process with ignores={"SIGTERM"} survives ``kill <pid>`` (default SIGTERM)."""
    dragon = _proc(666, "daemon-dragon --spawn", ignores=frozenset({"SIGTERM", "SIGINT"}))
    ctx = _ctx(dragon)
    result = Kill().run(["666"], ctx)
    # kill exits 0 (real kill does not error when signal is ignored)
    assert result.exit_code == EXIT_SUCCESS
    # Dragon is still alive
    assert 666 in ctx.procs


def test_daemon_dragon_ignores_sigint() -> None:
    """A process with ignores={"SIGINT"} survives ``kill -2 <pid>``."""
    dragon = _proc(666, "daemon-dragon --spawn", ignores=frozenset({"SIGTERM", "SIGINT"}))
    ctx = _ctx(dragon)
    result = Kill().run(["-2", "666"], ctx)
    assert result.exit_code == EXIT_SUCCESS
    assert 666 in ctx.procs


def test_daemon_dragon_dies_to_sigkill() -> None:
    """A process ignoring SIGTERM/SIGINT is killed by ``kill -9 <pid>``."""
    dragon = _proc(666, "daemon-dragon --spawn", ignores=frozenset({"SIGTERM", "SIGINT"}))
    ctx = _ctx(dragon)
    result = Kill().run(["-9", "666"], ctx)
    assert result.exit_code == EXIT_SUCCESS
    assert 666 not in ctx.procs


def test_daemon_dragon_finisher_sequence() -> None:
    """The full scenario: SIGTERM ignored, SIGINT ignored, SIGKILL kills."""
    dragon = _proc(666, "daemon-dragon --spawn", ignores=frozenset({"SIGTERM", "SIGINT"}))
    ctx = _ctx(dragon)

    # First attempt: SIGTERM (default)
    Kill().run(["666"], ctx)
    assert 666 in ctx.procs, "dragon must survive SIGTERM"

    # Second attempt: SIGINT
    Kill().run(["-SIGINT", "666"], ctx)
    assert 666 in ctx.procs, "dragon must survive SIGINT"

    # Final: SIGKILL
    Kill().run(["-9", "666"], ctx)
    assert 666 not in ctx.procs, "dragon must die to SIGKILL"


# ------------------------------------------------------------------ #
# kill — /proc projection reflects table after mutation
# ------------------------------------------------------------------ #


def test_kill_proc_projection_updated_after_kill() -> None:
    """/proc/<pid> directory must vanish from the VFS after a successful kill."""
    ctx = _ctx(_proc(42, "target"))
    assert ctx.vfs.exists("/proc/42", "/")

    Kill().run(["42"], ctx)

    assert not ctx.vfs.exists("/proc/42", "/")


def test_kill_proc_projection_present_for_surviving_process() -> None:
    """A process that ignores the signal must still have its /proc dir."""
    dragon = _proc(666, "daemon-dragon", ignores=frozenset({"SIGTERM"}))
    ctx = _ctx(dragon)

    Kill().run(["666"], ctx)

    assert ctx.vfs.exists("/proc/666", "/")


def test_kill_proc_projection_partial_kill() -> None:
    """When two PIDs are killed, only their /proc entries are removed."""
    ctx = _ctx(_proc(1, "a"), _proc(2, "b"), _proc(3, "c"))
    Kill().run(["1", "3"], ctx)

    assert not ctx.vfs.exists("/proc/1", "/")
    assert ctx.vfs.exists("/proc/2", "/")
    assert not ctx.vfs.exists("/proc/3", "/")


# ------------------------------------------------------------------ #
# pgrep — golden output and error paths
# ------------------------------------------------------------------ #


def test_pgrep_no_args_returns_usage_error() -> None:
    ctx = _ctx()
    result = Pgrep().run([], ctx)
    assert result.exit_code == EXIT_USAGE_ERROR


def test_pgrep_prints_matching_pids() -> None:
    ctx = _ctx(_proc(1, "python app.py"), _proc(2, "nginx"), _proc(3, "python worker.py"))
    result = Pgrep().run(["python"], ctx)
    assert result.exit_code == EXIT_SUCCESS
    lines = result.stdout.strip().splitlines()
    assert set(lines) == {"1", "3"}


def test_pgrep_no_match_exits_1() -> None:
    ctx = _ctx(_proc(1, "bash"))
    result = Pgrep().run(["notfound"], ctx)
    assert result.exit_code == EXIT_GENERAL_ERROR
    assert result.stdout == ""


def test_pgrep_single_match() -> None:
    ctx = _ctx(_proc(7, "daemon-dragon"))
    result = Pgrep().run(["daemon-dragon"], ctx)
    assert result.exit_code == EXIT_SUCCESS
    assert result.stdout.strip() == "7"


def test_pgrep_case_sensitive() -> None:
    ctx = _ctx(_proc(1, "Python"), _proc(2, "python"))
    result = Pgrep().run(["Python"], ctx)
    lines = result.stdout.strip().splitlines()
    assert lines == ["1"]


def test_pgrep_pids_sorted_ascending() -> None:
    ctx = _ctx(_proc(5, "grep x"), _proc(2, "grep y"), _proc(8, "grep z"))
    result = Pgrep().run(["grep"], ctx)
    pids = [int(line) for line in result.stdout.strip().splitlines()]
    assert pids == [2, 5, 8]


# ------------------------------------------------------------------ #
# pkill — signals all matches, error paths
# ------------------------------------------------------------------ #


def test_pkill_no_args_returns_usage_error() -> None:
    ctx = _ctx()
    result = Pkill().run([], ctx)
    assert result.exit_code == EXIT_USAGE_ERROR


def test_pkill_default_sigterm_kills_matches() -> None:
    ctx = _ctx(_proc(1, "python app.py"), _proc(2, "nginx"), _proc(3, "python worker.py"))
    result = Pkill().run(["python"], ctx)
    assert result.exit_code == EXIT_SUCCESS
    assert 1 not in ctx.procs
    assert 3 not in ctx.procs
    assert 2 in ctx.procs


def test_pkill_no_match_exits_1() -> None:
    ctx = _ctx(_proc(1, "bash"))
    result = Pkill().run(["notfound"], ctx)
    assert result.exit_code == EXIT_GENERAL_ERROR


def test_pkill_sigkill_kills_all_matches() -> None:
    ctx = _ctx(_proc(1, "worker"), _proc(2, "worker"), _proc(3, "other"))
    result = Pkill().run(["-9", "worker"], ctx)
    assert result.exit_code == EXIT_SUCCESS
    assert 1 not in ctx.procs
    assert 2 not in ctx.procs
    assert 3 in ctx.procs


def test_pkill_proc_projection_updated() -> None:
    ctx = _ctx(_proc(42, "target"))
    assert ctx.vfs.exists("/proc/42", "/")
    Pkill().run(["target"], ctx)
    assert not ctx.vfs.exists("/proc/42", "/")


def test_pkill_warded_process_survives_sigterm() -> None:
    """A warded process ignoring SIGTERM is left running, pkill still exits 0 (matched)."""
    dragon = _proc(666, "daemon-dragon", ignores=frozenset({"SIGTERM"}))
    ctx = _ctx(dragon)
    result = Pkill().run(["daemon-dragon"], ctx)
    # There was a match, so exit 0
    assert result.exit_code == EXIT_SUCCESS
    # Dragon is still alive
    assert 666 in ctx.procs


def test_pkill_warded_process_dies_to_sigkill() -> None:
    dragon = _proc(666, "daemon-dragon", ignores=frozenset({"SIGTERM"}))
    ctx = _ctx(dragon)
    Pkill().run(["-9", "daemon-dragon"], ctx)
    assert 666 not in ctx.procs


# ------------------------------------------------------------------ #
# nice — report and set modes
# ------------------------------------------------------------------ #


def test_nice_no_args_lists_all_processes() -> None:
    ctx = _ctx(_proc(1, "init", nice=0), _proc(2, "worker", nice=5))
    result = Nice().run([], ctx)
    assert result.exit_code == EXIT_SUCCESS
    assert "init" in result.stdout
    assert "worker" in result.stdout
    assert "5" in result.stdout


def test_nice_set_updates_nice_value() -> None:
    ctx = _ctx(_proc(10, "app"))
    result = Nice().run(["-n", "7", "10"], ctx)
    assert result.exit_code == EXIT_SUCCESS
    assert ctx.procs.get(10) is not None
    assert ctx.procs.get(10).nice == 7  # type: ignore[union-attr]


def test_nice_set_no_such_pid_returns_error() -> None:
    ctx = _ctx()
    result = Nice().run(["-n", "5", "9999"], ctx)
    assert result.exit_code == EXIT_GENERAL_ERROR
    assert "9999" in result.stderr


def test_nice_invalid_n_value_returns_error() -> None:
    ctx = _ctx(_proc(1, "init"))
    result = Nice().run(["-n", "notanumber", "1"], ctx)
    assert result.exit_code == EXIT_USAGE_ERROR


def test_nice_missing_pid_after_n_returns_error() -> None:
    ctx = _ctx(_proc(1, "init"))
    result = Nice().run(["-n", "5"], ctx)
    assert result.exit_code == EXIT_USAGE_ERROR


def test_nice_clamps_to_range() -> None:
    ctx = _ctx(_proc(1, "greedy"))
    Nice().run(["-n", "-999", "1"], ctx)
    assert ctx.procs.get(1) is not None
    assert ctx.procs.get(1).nice == -20  # type: ignore[union-attr]


def test_nice_proc_projection_updated() -> None:
    ctx = _ctx(_proc(1, "app"))
    Nice().run(["-n", "3", "1"], ctx)
    status = ctx.vfs.read_file("/proc/1/status", "/")
    assert "3" in status


def test_nice_empty_table_report_mode() -> None:
    ctx = _ctx()
    result = Nice().run([], ctx)
    assert result.exit_code == EXIT_SUCCESS


# ------------------------------------------------------------------ #
# jobs — list background and stopped processes
# ------------------------------------------------------------------ #


def test_jobs_empty_when_no_background_or_stopped() -> None:
    ctx = _ctx(_proc(1, "init"), _proc(2, "bash"))
    result = Jobs().run([], ctx)
    assert result.exit_code == EXIT_SUCCESS
    assert result.stdout == ""


def test_jobs_shows_background_processes() -> None:
    ctx = _ctx(_proc(1, "bg_job", background=True))
    result = Jobs().run([], ctx)
    assert result.exit_code == EXIT_SUCCESS
    assert "bg_job" in result.stdout


def test_jobs_shows_stopped_processes() -> None:
    ctx = _ctx(_proc(2, "paused", state=ProcessState.STOPPED))
    result = Jobs().run([], ctx)
    assert result.exit_code == EXIT_SUCCESS
    assert "paused" in result.stdout


def test_jobs_shows_pid_in_output() -> None:
    ctx = _ctx(_proc(77, "watcher", background=True))
    result = Jobs().run([], ctx)
    assert "77" in result.stdout


def test_jobs_excludes_foreground_running() -> None:
    ctx = _ctx(_proc(1, "fg_proc"), _proc(2, "bg_proc", background=True))
    result = Jobs().run([], ctx)
    assert "fg_proc" not in result.stdout
    assert "bg_proc" in result.stdout


def test_jobs_excludes_zombies() -> None:
    ctx = _ctx(_proc(3, "zombie", state=ProcessState.ZOMBIE))
    result = Jobs().run([], ctx)
    assert result.stdout == ""


# ------------------------------------------------------------------ #
# fg — bring a job to the foreground
# ------------------------------------------------------------------ #


def test_fg_no_args_returns_usage_error() -> None:
    ctx = _ctx()
    result = Fg().run([], ctx)
    assert result.exit_code == EXIT_USAGE_ERROR


def test_fg_no_such_pid_returns_error() -> None:
    ctx = _ctx()
    result = Fg().run(["9999"], ctx)
    assert result.exit_code == EXIT_GENERAL_ERROR
    assert "9999" in result.stderr


def test_fg_invalid_pid_token_returns_error() -> None:
    ctx = _ctx()
    result = Fg().run(["notapid"], ctx)
    assert result.exit_code == EXIT_GENERAL_ERROR


def test_fg_sets_process_running() -> None:
    ctx = _ctx(_proc(5, "task", state=ProcessState.STOPPED))
    result = Fg().run(["5"], ctx)
    assert result.exit_code == EXIT_SUCCESS
    proc = ctx.procs.get(5)
    assert proc is not None
    assert proc.state is ProcessState.RUNNING


def test_fg_clears_background_flag() -> None:
    ctx = _ctx(_proc(5, "task", background=True))
    Fg().run(["5"], ctx)
    proc = ctx.procs.get(5)
    assert proc is not None
    assert proc.background is False


def test_fg_prints_command_name() -> None:
    ctx = _ctx(_proc(5, "my-task", background=True))
    result = Fg().run(["5"], ctx)
    assert "my-task" in result.stdout


def test_fg_proc_projection_updated() -> None:
    ctx = _ctx(_proc(5, "task", state=ProcessState.STOPPED))
    Fg().run(["5"], ctx)
    # After fg, status should reflect RUNNING state ("R")
    status = ctx.vfs.read_file("/proc/5/status", "/")
    assert "R" in status


# ------------------------------------------------------------------ #
# bg — resume a stopped process in the background
# ------------------------------------------------------------------ #


def test_bg_no_args_returns_usage_error() -> None:
    ctx = _ctx()
    result = Bg().run([], ctx)
    assert result.exit_code == EXIT_USAGE_ERROR


def test_bg_no_such_pid_returns_error() -> None:
    ctx = _ctx()
    result = Bg().run(["9999"], ctx)
    assert result.exit_code == EXIT_GENERAL_ERROR
    assert "9999" in result.stderr


def test_bg_invalid_pid_token_returns_error() -> None:
    ctx = _ctx()
    result = Bg().run(["notapid"], ctx)
    assert result.exit_code == EXIT_GENERAL_ERROR


def test_bg_resumes_stopped_process() -> None:
    ctx = _ctx(_proc(6, "paused", state=ProcessState.STOPPED))
    result = Bg().run(["6"], ctx)
    assert result.exit_code == EXIT_SUCCESS
    proc = ctx.procs.get(6)
    assert proc is not None
    assert proc.state is ProcessState.RUNNING


def test_bg_sets_background_flag() -> None:
    ctx = _ctx(_proc(6, "paused", state=ProcessState.STOPPED))
    Bg().run(["6"], ctx)
    proc = ctx.procs.get(6)
    assert proc is not None
    assert proc.background is True


def test_bg_includes_pid_in_output() -> None:
    ctx = _ctx(_proc(6, "bgapp", state=ProcessState.STOPPED))
    result = Bg().run(["6"], ctx)
    assert "6" in result.stdout


def test_bg_proc_projection_updated() -> None:
    ctx = _ctx(_proc(6, "paused", state=ProcessState.STOPPED))
    Bg().run(["6"], ctx)
    status = ctx.vfs.read_file("/proc/6/status", "/")
    assert "R" in status


def test_bg_already_running_sets_background_flag() -> None:
    """bg on an already-running process just marks it as background (no error)."""
    ctx = _ctx(_proc(7, "runner", state=ProcessState.RUNNING, background=False))
    result = Bg().run(["7"], ctx)
    assert result.exit_code == EXIT_SUCCESS
    proc = ctx.procs.get(7)
    assert proc is not None
    assert proc.background is True
