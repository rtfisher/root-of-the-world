"""The process table and its ``/proc`` projection — implemented by the procs-engineer.

CONTRACT (frozen): method names, signatures, and the signal semantics described
below are part of the public contract.
"""

from __future__ import annotations

from rootoftheworld.procs.model import DEFAULT_OWNER, Process, ProcessState, Signal
from rootoftheworld.vfs.node import Node, NodeType, ProcessInfo
from rootoftheworld.vfs.vfs import VFS

#: Mount point of the read-only process projection inside the VFS.
PROC_ROOT = "/proc"

#: Base PID for the first spawned process when the table is empty.
_SPAWN_BASE_PID = 1000

#: Niceness range, matching POSIX convention.
_NICE_MIN = -20
_NICE_MAX = 19


class ProcessTable:
    """The authoritative, in-memory table of running processes.

    The table is the second piece of sandbox state beside the :class:`VFS`. It is
    cloned per challenge attempt so the validator stays effect-based.
    """

    def __init__(self, processes: list[Process] | None = None) -> None:
        """Create a table, optionally seeded with ``processes``."""
        self._procs: dict[int, Process] = {}
        for process in processes or []:
            self._procs[process.pid] = process

    def __len__(self) -> int:
        return len(self._procs)

    def __contains__(self, pid: object) -> bool:
        return pid in self._procs

    def get(self, pid: int) -> Process | None:
        """Return the process with ``pid``, or ``None`` if there is none."""
        return self._procs.get(pid)

    def pids(self) -> list[int]:
        """Return every PID, ascending."""
        return sorted(self._procs)

    def clone(self) -> ProcessTable:
        """Return a deep, fully independent copy.

        The validator clones the table on every attempt; mutating the clone must
        never affect the original.
        """
        # Each Process.clone() returns an independent copy via dataclasses.replace.
        new_table = ProcessTable()
        new_table._procs = {pid: proc.clone() for pid, proc in self._procs.items()}
        return new_table

    def all(self) -> list[Process]:
        """Return every process (zombies included), sorted by PID."""
        return [self._procs[pid] for pid in sorted(self._procs)]

    def alive(self) -> list[Process]:
        """Return every non-zombie process, sorted by PID."""
        return [
            self._procs[pid]
            for pid in sorted(self._procs)
            if self._procs[pid].state is not ProcessState.ZOMBIE
        ]

    def matching(self, pattern: str) -> list[Process]:
        """Return processes whose command contains ``pattern`` — powers ``pgrep``/``pkill``.

        Matching is a case-sensitive substring search, consistent with ``pgrep``
        default behaviour.
        """
        return [proc for proc in self.all() if pattern in proc.command]

    def spawn(
        self,
        command: str,
        *,
        owner: str = DEFAULT_OWNER,
        background: bool = False,
        nice: int = 0,
    ) -> Process:
        """Add a new process with a fresh unused PID (powers ``cmd &``). Return it."""
        # Allocate the next unused PID: one above the current maximum, or the
        # base sentinel when the table is empty.
        if self._procs:
            new_pid = max(self._procs) + 1
        else:
            new_pid = _SPAWN_BASE_PID

        proc = Process(
            pid=new_pid,
            command=command,
            owner=owner,
            state=ProcessState.RUNNING,
            nice=max(_NICE_MIN, min(_NICE_MAX, nice)),
            background=background,
        )
        self._procs[new_pid] = proc
        return proc

    def signal(self, pid: int, sig: Signal) -> bool:
        """Deliver ``sig`` to process ``pid`` and mutate its state.

        Semantics:

        * ``SIGKILL`` — removes the process unconditionally (unblockable).
        * ``SIGSTOP`` — sets state ``STOPPED``; ``SIGCONT`` — sets ``RUNNING`` (both
          unblockable).
        * ``SIGTERM`` / ``SIGINT`` / ``SIGHUP`` — removes the process *unless* it
          lists that signal in :attr:`Process.ignores` (a warded process — the
          Daemon-Dragon's mechanic).

        Returns ``True`` if the process was affected, ``False`` if it ignored the
        signal or no such PID exists.
        """
        proc = self._procs.get(pid)
        if proc is None:
            return False

        if sig is Signal.SIGKILL:
            # Unblockable termination: remove regardless of ignores.
            del self._procs[pid]
            return True

        if sig is Signal.SIGSTOP:
            # Unblockable stop: transition to STOPPED state.
            proc.state = ProcessState.STOPPED
            return True

        if sig is Signal.SIGCONT:
            # Unblockable resume: transition back to RUNNING.
            proc.state = ProcessState.RUNNING
            return True

        # For SIGTERM, SIGINT, SIGHUP: check whether the process ignores this signal.
        if proc.ignores_signal(sig):
            # Warded process — signal has no effect.
            return False

        # Signal is lethal: remove the process.
        del self._procs[pid]
        return True

    def set_nice(self, pid: int, nice: int) -> bool:
        """Set process ``pid``'s niceness (clamped to -20..19). Return success."""
        proc = self._procs.get(pid)
        if proc is None:
            return False
        proc.nice = max(_NICE_MIN, min(_NICE_MAX, nice))
        return True

    def sync_into(self, vfs: VFS) -> None:
        """(Re)build the read-only ``/proc`` grove in ``vfs`` from this table.

        Replaces ``/proc`` with one directory per process — ``/proc/<pid>/`` — each
        tagged with a :class:`~rootoftheworld.vfs.node.ProcessInfo` and holding
        read-only ``cmdline`` and ``status`` files. Process commands call this
        after mutating the table so ``ls /proc`` / ``cat /proc/<pid>/status`` stay
        current; the validator calls it once at room setup.
        """
        # Remove the existing /proc tree if present so we start fresh.
        if vfs.exists(PROC_ROOT, "/"):
            vfs.remove(PROC_ROOT, "/", recursive=True)

        # Create /proc as a plain read-only directory.
        proc_dir = vfs.mkdir(PROC_ROOT, "/", mode=0o555)

        # Populate one sub-directory per process.
        for proc in self.all():
            pid_str = str(proc.pid)

            # Build the /proc/<pid> directory node directly so we can attach
            # ProcessInfo and keep the mode read-only without an extra chmod pass.
            pid_dir = Node(
                name=pid_str,
                ntype=NodeType.DIR,
                mode=0o555,
                owner=proc.owner,
                mtime=vfs.next_mtime(),
                process=ProcessInfo(
                    pid=proc.pid,
                    command=proc.command,
                    ignores=proc.ignores,
                ),
            )

            # cmdline file — the raw command line.
            cmdline_node = Node.new_file("cmdline", content=proc.command, mode=0o444)
            cmdline_node.mtime = vfs.next_mtime()
            pid_dir.children["cmdline"] = cmdline_node

            # status file — a human-readable block mirroring Linux /proc/<pid>/status.
            status_content = (
                f"Name:\t{proc.command.split()[0] if proc.command else ''}\n"
                f"State:\t{proc.state.value}\n"
                f"Pid:\t{proc.pid}\n"
                f"PPid:\t{proc.ppid}\n"
                f"Uid:\t{proc.owner}\n"
                f"Nice:\t{proc.nice}\n"
            )
            status_node = Node.new_file("status", content=status_content, mode=0o444)
            status_node.mtime = vfs.next_mtime()
            pid_dir.children["status"] = status_node

            # Attach the pid directory directly to the /proc node.
            proc_dir.children[pid_str] = pid_dir
