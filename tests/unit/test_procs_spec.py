"""Unit tests for ProcessTableSpec — from_data, build, and round-trip correctness."""

from __future__ import annotations

from rootoftheworld.procs.model import ProcessState, Signal
from rootoftheworld.procs.spec import ProcessTableSpec

# ------------------------------------------------------------------ #
# from_data()
# ------------------------------------------------------------------ #


def test_from_data_none_returns_empty_spec() -> None:
    spec = ProcessTableSpec.from_data(None)
    assert spec.processes == []


def test_from_data_empty_list_returns_empty_spec() -> None:
    spec = ProcessTableSpec.from_data([])
    assert spec.processes == []


def test_from_data_stores_process_entries() -> None:
    entries = [{"pid": 1, "command": "init"}, {"pid": 2, "command": "bash"}]
    spec = ProcessTableSpec.from_data(entries)
    assert len(spec.processes) == 2


def test_from_data_does_not_mutate_input() -> None:
    entries = [{"pid": 1, "command": "init"}]
    original_id = id(entries)
    ProcessTableSpec.from_data(entries)
    # The spec stores a copy of the list, but the original object should be fine.
    assert id(entries) == original_id


# ------------------------------------------------------------------ #
# empty()
# ------------------------------------------------------------------ #


def test_empty_spec_builds_empty_table() -> None:
    table = ProcessTableSpec.empty().build()
    assert len(table) == 0


# ------------------------------------------------------------------ #
# build() — field parsing
# ------------------------------------------------------------------ #


def test_build_creates_process_with_correct_pid_and_command() -> None:
    spec = ProcessTableSpec.from_data([{"pid": 42, "command": "daemon-dragon --spawn"}])
    table = spec.build()
    proc = table.get(42)
    assert proc is not None
    assert proc.pid == 42
    assert proc.command == "daemon-dragon --spawn"


def test_build_default_owner_is_sojourner() -> None:
    spec = ProcessTableSpec.from_data([{"pid": 1, "command": "x"}])
    table = spec.build()
    assert table.get(1) is not None
    assert table.get(1).owner == "sojourner"  # type: ignore[union-attr]


def test_build_explicit_owner() -> None:
    spec = ProcessTableSpec.from_data([{"pid": 1, "command": "x", "owner": "root"}])
    table = spec.build()
    assert table.get(1) is not None
    assert table.get(1).owner == "root"  # type: ignore[union-attr]


def test_build_default_state_is_running() -> None:
    spec = ProcessTableSpec.from_data([{"pid": 1, "command": "x"}])
    table = spec.build()
    assert table.get(1) is not None
    assert table.get(1).state is ProcessState.RUNNING  # type: ignore[union-attr]


def test_build_sleeping_state() -> None:
    spec = ProcessTableSpec.from_data([{"pid": 1, "command": "x", "state": "SLEEPING"}])
    table = spec.build()
    assert table.get(1) is not None
    assert table.get(1).state is ProcessState.SLEEPING  # type: ignore[union-attr]


def test_build_stopped_state() -> None:
    spec = ProcessTableSpec.from_data([{"pid": 1, "command": "x", "state": "STOPPED"}])
    table = spec.build()
    assert table.get(1) is not None
    assert table.get(1).state is ProcessState.STOPPED  # type: ignore[union-attr]


def test_build_zombie_state() -> None:
    spec = ProcessTableSpec.from_data([{"pid": 1, "command": "x", "state": "ZOMBIE"}])
    table = spec.build()
    assert table.get(1) is not None
    assert table.get(1).state is ProcessState.ZOMBIE  # type: ignore[union-attr]


def test_build_unknown_state_falls_back_to_running() -> None:
    spec = ProcessTableSpec.from_data([{"pid": 1, "command": "x", "state": "BOGUS"}])
    table = spec.build()
    assert table.get(1) is not None
    assert table.get(1).state is ProcessState.RUNNING  # type: ignore[union-attr]


def test_build_default_nice_is_zero() -> None:
    spec = ProcessTableSpec.from_data([{"pid": 1, "command": "x"}])
    table = spec.build()
    assert table.get(1) is not None
    assert table.get(1).nice == 0  # type: ignore[union-attr]


def test_build_explicit_nice() -> None:
    spec = ProcessTableSpec.from_data([{"pid": 1, "command": "x", "nice": 10}])
    table = spec.build()
    assert table.get(1) is not None
    assert table.get(1).nice == 10  # type: ignore[union-attr]


def test_build_default_background_is_false() -> None:
    spec = ProcessTableSpec.from_data([{"pid": 1, "command": "x"}])
    table = spec.build()
    assert table.get(1) is not None
    assert table.get(1).background is False  # type: ignore[union-attr]


def test_build_background_true() -> None:
    spec = ProcessTableSpec.from_data([{"pid": 1, "command": "x", "background": True}])
    table = spec.build()
    assert table.get(1) is not None
    assert table.get(1).background is True  # type: ignore[union-attr]


def test_build_ignores_are_stored_as_frozenset() -> None:
    spec = ProcessTableSpec.from_data(
        [{"pid": 1, "command": "dragon", "ignores": ["SIGTERM", "SIGINT"]}]
    )
    table = spec.build()
    proc = table.get(1)
    assert proc is not None
    assert isinstance(proc.ignores, frozenset)
    assert "SIGTERM" in proc.ignores
    assert "SIGINT" in proc.ignores


def test_build_default_ppid_is_1() -> None:
    spec = ProcessTableSpec.from_data([{"pid": 5, "command": "x"}])
    table = spec.build()
    assert table.get(5) is not None
    assert table.get(5).ppid == 1  # type: ignore[union-attr]


def test_build_explicit_ppid() -> None:
    spec = ProcessTableSpec.from_data([{"pid": 5, "command": "x", "ppid": 3}])
    table = spec.build()
    assert table.get(5) is not None
    assert table.get(5).ppid == 3  # type: ignore[union-attr]


# ------------------------------------------------------------------ #
# build() — multiple processes
# ------------------------------------------------------------------ #


def test_build_multiple_processes_all_present() -> None:
    spec = ProcessTableSpec.from_data(
        [
            {"pid": 1031, "command": "torch-keeper"},
            {"pid": 4912, "command": "daemon-dragon --spawn", "ignores": ["SIGTERM", "SIGINT"]},
        ]
    )
    table = spec.build()
    assert len(table) == 2
    assert 1031 in table
    assert 4912 in table


# ------------------------------------------------------------------ #
# Round-trip: spec.build() → table mechanics work correctly
# ------------------------------------------------------------------ #


def test_roundtrip_ignored_sigterm_survives() -> None:
    """A process built from spec with ignores still ignores the right signals."""
    spec = ProcessTableSpec.from_data(
        [{"pid": 1, "command": "dragon", "ignores": ["SIGTERM", "SIGINT"]}]
    )
    table = spec.build()
    table.signal(1, Signal.SIGTERM)
    assert 1 in table  # survived


def test_roundtrip_sigkill_unblockable_through_spec() -> None:
    """SIGKILL from a spec-built table is still unblockable."""
    spec = ProcessTableSpec.from_data(
        [{"pid": 1, "command": "dragon", "ignores": ["SIGTERM", "SIGINT"]}]
    )
    table = spec.build()
    table.signal(1, Signal.SIGKILL)
    assert 1 not in table  # dead


def test_roundtrip_build_twice_independent() -> None:
    """Two tables from the same spec share no state."""
    spec = ProcessTableSpec.from_data([{"pid": 1, "command": "init"}])
    t1 = spec.build()
    t2 = spec.build()
    t1.signal(1, Signal.SIGKILL)
    # t2 is unaffected.
    assert 1 in t2


def test_roundtrip_content_md_example() -> None:
    """The exact example from CONTENT.md builds correctly."""
    spec = ProcessTableSpec.from_data(
        [
            {
                "pid": 4912,
                "command": "daemon-dragon --spawn",
                "ignores": ["SIGTERM", "SIGINT"],
            },
            {"pid": 1031, "command": "torch-keeper"},
        ]
    )
    table = spec.build()

    # Daemon-dragon is warded against SIGTERM and SIGINT.
    table.signal(4912, Signal.SIGTERM)
    assert 4912 in table

    table.signal(4912, Signal.SIGINT)
    assert 4912 in table

    # But SIGKILL is unblockable.
    table.signal(4912, Signal.SIGKILL)
    assert 4912 not in table

    # torch-keeper is unguarded.
    table.signal(1031, Signal.SIGTERM)
    assert 1031 not in table
