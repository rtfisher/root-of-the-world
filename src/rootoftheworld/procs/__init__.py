"""The virtual process table — the second piece of sandbox state, beside the VFS.

World 4 (the Daemon Grove) runs here. The :class:`ProcessTable` is the
*authoritative* model of running processes — PID, command, owner, state, nice
value, and the signals a process ignores. ``/proc`` in the VFS is a **read-only
projection** of the table (built by :meth:`ProcessTable.sync_into`), so the
"everything is a file" metaphor still holds for inspection (``ls /proc``,
``cat /proc/<pid>/status``).

Like the VFS, the process table is **cloned per challenge attempt** — it threads
through :class:`~rootoftheworld.commands.base.ExecContext` as ``ctx.procs`` and the
validator clones it so judging stays effect-based. Signals mutate process state;
``SIGKILL`` (``kill -9``) is unblockable, while gentler signals can be ignored by
warded processes — the Daemon-Dragon's core mechanic.
"""

from __future__ import annotations

from rootoftheworld.procs.model import Process, ProcessState, Signal
from rootoftheworld.procs.spec import ProcessTableSpec
from rootoftheworld.procs.table import ProcessTable

__all__ = ["Process", "ProcessState", "Signal", "ProcessTable", "ProcessTableSpec"]
