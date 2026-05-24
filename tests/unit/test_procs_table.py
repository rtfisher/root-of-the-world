"""Unit tests for ProcessTable — clone, spawn, signal, matching, set_nice, sync_into.

Covers the primary contract requirements:
- clone() is deeply independent (mutating a clone never affects the original).
- spawn() allocates fresh, sequential PIDs.
- signal() covers every semantic path (SIGKILL, SIGSTOP, SIGCONT, SIGTERM/ignored,
  SIGTERM/affected, no-such-PID).
- matching() is a case-sensitive substring search over command fields.
- set_nice() clamps to the -20..19 range and returns correct success/failure.
- sync_into() builds a correct, read-only /proc tree in the VFS.
"""

from __future__ import annotations

from rootoftheworld.procs.model import Process, ProcessState, Signal
from rootoftheworld.procs.table import ProcessTable
from rootoftheworld.vfs import VFS

# ------------------------------------------------------------------ #
# Helpers
# ------------------------------------------------------------------ #


def _table(*procs: Process) -> ProcessTable:
    """Build a ProcessTable seeded with the given processes."""
    return ProcessTable(list(procs))


def _proc(
    pid: int,
    command: str = "dummy",
    *,
    state: ProcessState = ProcessState.RUNNING,
    ignores: frozenset[str] = frozenset(),
    nice: int = 0,
) -> Process:
    return Process(pid=pid, command=command, state=state, ignores=ignores, nice=nice)


# ------------------------------------------------------------------ #
# clone() — independence guarantees
# ------------------------------------------------------------------ #


def test_clone_returns_different_object() -> None:
    table = _table(_proc(1))
    clone = table.clone()
    assert clone is not table


def test_clone_process_objects_are_different() -> None:
    table = _table(_proc(1, "bash"))
    clone = table.clone()
    # The Process instance in the clone must be a fresh object.
    assert clone.get(1) is not table.get(1)


def test_clone_mutating_command_on_clone_does_not_affect_original() -> None:
    table = _table(_proc(1, "bash"))
    clone = table.clone()
    proc_in_clone = clone.get(1)
    assert proc_in_clone is not None
    proc_in_clone.command = "zsh"
    # Original is untouched.
    assert table.get(1) is not None
    assert table.get(1).command == "bash"  # type: ignore[union-attr]


def test_clone_mutating_state_on_clone_does_not_affect_original() -> None:
    table = _table(_proc(1))
    clone = table.clone()
    proc_in_clone = clone.get(1)
    assert proc_in_clone is not None
    proc_in_clone.state = ProcessState.ZOMBIE
    assert table.get(1) is not None
    assert table.get(1).state is ProcessState.RUNNING  # type: ignore[union-attr]


def test_clone_killing_on_clone_does_not_affect_original() -> None:
    table = _table(_proc(1), _proc(2))
    clone = table.clone()
    clone.signal(1, Signal.SIGKILL)
    # Original still has PID 1.
    assert 1 in table
    assert 1 not in clone


def test_clone_spawning_on_clone_does_not_affect_original() -> None:
    table = _table(_proc(1))
    clone = table.clone()
    clone.spawn("new_proc")
    # The original should not grow.
    assert len(table) == 1


def test_clone_of_empty_table() -> None:
    table = ProcessTable()
    clone = table.clone()
    assert len(clone) == 0
    clone.spawn("test")
    assert len(table) == 0


# ------------------------------------------------------------------ #
# all() and alive()
# ------------------------------------------------------------------ #


def test_all_sorted_by_pid() -> None:
    table = _table(_proc(3), _proc(1), _proc(2))
    assert [p.pid for p in table.all()] == [1, 2, 3]


def test_all_includes_zombies() -> None:
    table = _table(_proc(1, state=ProcessState.ZOMBIE), _proc(2))
    pids = [p.pid for p in table.all()]
    assert 1 in pids and 2 in pids


def test_alive_excludes_zombies() -> None:
    table = _table(_proc(1, state=ProcessState.ZOMBIE), _proc(2))
    alive_pids = [p.pid for p in table.alive()]
    assert 1 not in alive_pids
    assert 2 in alive_pids


def test_alive_includes_stopped() -> None:
    table = _table(_proc(1, state=ProcessState.STOPPED), _proc(2))
    alive_pids = [p.pid for p in table.alive()]
    assert 1 in alive_pids


def test_alive_sorted_by_pid() -> None:
    table = _table(_proc(5), _proc(2), _proc(10))
    assert [p.pid for p in table.alive()] == [2, 5, 10]


# ------------------------------------------------------------------ #
# spawn() — PID allocation
# ------------------------------------------------------------------ #


def test_spawn_on_empty_table_uses_base_pid() -> None:
    table = ProcessTable()
    proc = table.spawn("init")
    assert proc.pid == 1000  # _SPAWN_BASE_PID


def test_spawn_allocates_max_plus_one() -> None:
    table = _table(_proc(42))
    proc = table.spawn("worker")
    assert proc.pid == 43


def test_spawn_second_process_increments() -> None:
    table = ProcessTable()
    p1 = table.spawn("a")
    p2 = table.spawn("b")
    assert p2.pid == p1.pid + 1


def test_spawn_returns_running_process() -> None:
    table = ProcessTable()
    proc = table.spawn("daemon")
    assert proc.state is ProcessState.RUNNING


def test_spawn_sets_command() -> None:
    table = ProcessTable()
    proc = table.spawn("myapp --flag")
    assert proc.command == "myapp --flag"


def test_spawn_process_is_in_table() -> None:
    table = ProcessTable()
    proc = table.spawn("sentinel")
    assert proc.pid in table


def test_spawn_background_flag() -> None:
    table = ProcessTable()
    proc = table.spawn("bg_job", background=True)
    assert proc.background is True


def test_spawn_nice_is_stored() -> None:
    table = ProcessTable()
    proc = table.spawn("polite", nice=10)
    assert proc.nice == 10


def test_spawn_nice_clamped_on_spawn() -> None:
    table = ProcessTable()
    # Nice values outside -20..19 should be clamped.
    p_high = table.spawn("greedy", nice=-99)
    assert p_high.nice == -20
    p_low = table.spawn("idle", nice=99)
    assert p_low.nice == 19


# ------------------------------------------------------------------ #
# signal() — all semantic paths
# ------------------------------------------------------------------ #


def test_signal_sigkill_removes_process() -> None:
    table = _table(_proc(1))
    result = table.signal(1, Signal.SIGKILL)
    assert result is True
    assert 1 not in table


def test_signal_sigkill_unblockable_even_if_listed_in_ignores() -> None:
    # SIGKILL must kill the process even when the process lists it in ignores.
    proc = _proc(1, ignores=frozenset({"SIGKILL"}))
    table = _table(proc)
    result = table.signal(1, Signal.SIGKILL)
    assert result is True
    assert 1 not in table


def test_signal_sigstop_sets_stopped_state() -> None:
    table = _table(_proc(1))
    result = table.signal(1, Signal.SIGSTOP)
    assert result is True
    assert table.get(1) is not None
    assert table.get(1).state is ProcessState.STOPPED  # type: ignore[union-attr]


def test_signal_sigstop_unblockable() -> None:
    # SIGSTOP is unblockable: a process that lists it in ignores is still stopped.
    proc = _proc(1, ignores=frozenset({"SIGSTOP"}))
    table = _table(proc)
    result = table.signal(1, Signal.SIGSTOP)
    assert result is True
    assert table.get(1) is not None
    assert table.get(1).state is ProcessState.STOPPED  # type: ignore[union-attr]


def test_signal_sigcont_resumes_stopped_process() -> None:
    proc = _proc(1, state=ProcessState.STOPPED)
    table = _table(proc)
    result = table.signal(1, Signal.SIGCONT)
    assert result is True
    assert table.get(1) is not None
    assert table.get(1).state is ProcessState.RUNNING  # type: ignore[union-attr]


def test_signal_sigterm_removes_unguarded_process() -> None:
    table = _table(_proc(1))
    result = table.signal(1, Signal.SIGTERM)
    assert result is True
    assert 1 not in table


def test_signal_sigterm_ignored_by_warded_process() -> None:
    # The Daemon-Dragon mechanic: SIGTERM is in ignores → no effect.
    proc = _proc(1, ignores=frozenset({"SIGTERM"}))
    table = _table(proc)
    result = table.signal(1, Signal.SIGTERM)
    assert result is False
    assert 1 in table


def test_signal_sigint_ignored_by_warded_process() -> None:
    proc = _proc(1, ignores=frozenset({"SIGINT"}))
    table = _table(proc)
    result = table.signal(1, Signal.SIGINT)
    assert result is False
    assert 1 in table


def test_signal_sighup_removes_unguarded_process() -> None:
    table = _table(_proc(1))
    result = table.signal(1, Signal.SIGHUP)
    assert result is True
    assert 1 not in table


def test_signal_sighup_ignored_by_warded_process() -> None:
    proc = _proc(1, ignores=frozenset({"SIGHUP"}))
    table = _table(proc)
    result = table.signal(1, Signal.SIGHUP)
    assert result is False
    assert 1 in table


def test_signal_no_such_pid_returns_false() -> None:
    table = ProcessTable()
    result = table.signal(9999, Signal.SIGKILL)
    assert result is False


def test_signal_sigkill_after_sigterm_ignored_still_kills() -> None:
    # Multi-step: warded against SIGTERM but not SIGKILL.
    proc = _proc(1, ignores=frozenset({"SIGTERM"}))
    table = _table(proc)
    table.signal(1, Signal.SIGTERM)
    assert 1 in table  # survived SIGTERM
    table.signal(1, Signal.SIGKILL)
    assert 1 not in table  # cannot survive SIGKILL


# ------------------------------------------------------------------ #
# matching()
# ------------------------------------------------------------------ #


def test_matching_returns_processes_with_substring() -> None:
    table = _table(_proc(1, "python app.py"), _proc(2, "nginx"), _proc(3, "python worker.py"))
    matched = table.matching("python")
    assert {p.pid for p in matched} == {1, 3}


def test_matching_case_sensitive() -> None:
    table = _table(_proc(1, "Python"), _proc(2, "python"))
    # Uppercase P only matches the first.
    assert len(table.matching("Python")) == 1
    assert table.matching("Python")[0].pid == 1


def test_matching_no_results_returns_empty_list() -> None:
    table = _table(_proc(1, "bash"))
    assert table.matching("notfound") == []


def test_matching_full_command_match() -> None:
    table = _table(_proc(1, "daemon-dragon --spawn"))
    matched = table.matching("daemon-dragon --spawn")
    assert len(matched) == 1


def test_matching_sorted_by_pid() -> None:
    table = _table(_proc(5, "grep x"), _proc(2, "grep y"), _proc(8, "grep z"))
    pids = [p.pid for p in table.matching("grep")]
    assert pids == [2, 5, 8]


# ------------------------------------------------------------------ #
# set_nice()
# ------------------------------------------------------------------ #


def test_set_nice_returns_true_for_existing_pid() -> None:
    table = _table(_proc(1))
    assert table.set_nice(1, 5) is True


def test_set_nice_updates_value() -> None:
    table = _table(_proc(1))
    table.set_nice(1, 7)
    assert table.get(1) is not None
    assert table.get(1).nice == 7  # type: ignore[union-attr]


def test_set_nice_clamps_low() -> None:
    table = _table(_proc(1))
    table.set_nice(1, -999)
    assert table.get(1) is not None
    assert table.get(1).nice == -20  # type: ignore[union-attr]


def test_set_nice_clamps_high() -> None:
    table = _table(_proc(1))
    table.set_nice(1, 999)
    assert table.get(1) is not None
    assert table.get(1).nice == 19  # type: ignore[union-attr]


def test_set_nice_boundary_minus_20() -> None:
    table = _table(_proc(1))
    assert table.set_nice(1, -20) is True
    assert table.get(1) is not None
    assert table.get(1).nice == -20  # type: ignore[union-attr]


def test_set_nice_boundary_19() -> None:
    table = _table(_proc(1))
    assert table.set_nice(1, 19) is True
    assert table.get(1) is not None
    assert table.get(1).nice == 19  # type: ignore[union-attr]


def test_set_nice_returns_false_for_missing_pid() -> None:
    table = ProcessTable()
    assert table.set_nice(9999, 0) is False


# ------------------------------------------------------------------ #
# sync_into() — /proc VFS projection
# ------------------------------------------------------------------ #


def test_sync_into_creates_proc_directory() -> None:
    table = _table(_proc(1, "init"))
    vfs = VFS()
    table.sync_into(vfs)
    assert vfs.exists("/proc", "/")


def test_sync_into_creates_pid_subdirectory() -> None:
    table = _table(_proc(42, "syslogd"))
    vfs = VFS()
    table.sync_into(vfs)
    assert vfs.exists("/proc/42", "/")


def test_sync_into_cmdline_file_exists_and_is_readable() -> None:
    table = _table(_proc(7, "daemon-dragon --spawn"))
    vfs = VFS()
    table.sync_into(vfs)
    content = vfs.read_file("/proc/7/cmdline", "/")
    assert content == "daemon-dragon --spawn"


def test_sync_into_status_file_exists_and_contains_pid() -> None:
    table = _table(_proc(99, "worker"))
    vfs = VFS()
    table.sync_into(vfs)
    status = vfs.read_file("/proc/99/status", "/")
    assert "99" in status


def test_sync_into_status_contains_state() -> None:
    proc = _proc(5, "idle_proc", state=ProcessState.SLEEPING)
    table = _table(proc)
    vfs = VFS()
    table.sync_into(vfs)
    status = vfs.read_file("/proc/5/status", "/")
    # ProcessState.SLEEPING has value "S".
    assert "S" in status


def test_sync_into_cmdline_is_read_only() -> None:
    """cmdline and status files must be mode 0o444."""
    table = _table(_proc(3, "guarded"))
    vfs = VFS()
    table.sync_into(vfs)
    cmdline_node = vfs.resolve("/proc/3/cmdline", "/")
    assert cmdline_node.mode == 0o444


def test_sync_into_status_is_read_only() -> None:
    table = _table(_proc(3, "guarded"))
    vfs = VFS()
    table.sync_into(vfs)
    status_node = vfs.resolve("/proc/3/status", "/")
    assert status_node.mode == 0o444


def test_sync_into_pid_dir_has_process_info() -> None:
    table = _table(_proc(11, "torch-keeper"))
    vfs = VFS()
    table.sync_into(vfs)
    pid_dir_node = vfs.resolve("/proc/11", "/")
    assert pid_dir_node.process is not None
    assert pid_dir_node.process.pid == 11
    assert pid_dir_node.process.command == "torch-keeper"


def test_sync_into_process_info_carries_ignores() -> None:
    proc = _proc(1, "dragon", ignores=frozenset({"SIGTERM", "SIGINT"}))
    table = _table(proc)
    vfs = VFS()
    table.sync_into(vfs)
    pid_dir_node = vfs.resolve("/proc/1", "/")
    assert pid_dir_node.process is not None
    assert "SIGTERM" in pid_dir_node.process.ignores
    assert "SIGINT" in pid_dir_node.process.ignores


def test_sync_into_replaces_existing_proc() -> None:
    """Calling sync_into twice rebuilds /proc from the current table state."""
    table = _table(_proc(1, "first"))
    vfs = VFS()
    table.sync_into(vfs)
    # Kill PID 1, add PID 2, then re-sync.
    table.signal(1, Signal.SIGKILL)
    table.spawn("second")
    table.sync_into(vfs)
    assert not vfs.exists("/proc/1", "/")
    assert vfs.exists("/proc/1000", "/")


def test_sync_into_multiple_processes() -> None:
    table = _table(_proc(1, "init"), _proc(2, "bash"), _proc(3, "vim"))
    vfs = VFS()
    table.sync_into(vfs)
    for pid in (1, 2, 3):
        assert vfs.exists(f"/proc/{pid}", "/")


def test_sync_into_empty_table_creates_empty_proc() -> None:
    table = ProcessTable()
    vfs = VFS()
    table.sync_into(vfs)
    assert vfs.exists("/proc", "/")
    children = vfs.list_dir("/proc", "/")
    assert children == []
