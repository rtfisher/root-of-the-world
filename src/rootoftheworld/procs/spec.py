"""Declarative process-table specifications for content authors.

A :class:`ProcessTableSpec` seeds a room's process table the same way a
:class:`~rootoftheworld.vfs.spec.VFSSpec` seeds its filesystem. See ``CONTENT.md``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from rootoftheworld.procs.model import DEFAULT_OWNER, Process, ProcessState
from rootoftheworld.procs.table import ProcessTable


@dataclass
class ProcessTableSpec:
    """A declarative, serialisable seed for a room's process table.

    Attributes:
        processes: One mapping per process. Recognised keys: ``pid`` (int,
            required), ``command`` (str, required), ``owner``, ``state``
            (a :class:`ProcessState` name), ``nice``, ``background``, ``ignores``
            (a list of signal names), ``ppid``.
    """

    processes: list[dict[str, Any]]

    @classmethod
    def empty(cls) -> ProcessTableSpec:
        """A spec describing an empty process table."""
        return cls(processes=[])

    @classmethod
    def from_data(cls, data: list[dict[str, Any]] | None) -> ProcessTableSpec:
        """Build a spec from parsed content data (``None`` -> empty).

        Args:
            data: A list of process-entry mappings as they appear in YAML content,
                or ``None`` to produce an empty spec.
        """
        if data is None:
            return cls.empty()
        return cls(processes=list(data))

    def build(self) -> ProcessTable:
        """Materialise a fresh, independent :class:`ProcessTable` from this spec.

        Each entry's recognised keys are:

        * ``pid`` (int, required) — process identifier.
        * ``command`` (str, required) — the command line.
        * ``owner`` (str, default ``"sojourner"``) — owning username.
        * ``state`` (str, default ``"RUNNING"``) — a :class:`ProcessState` member
          name, e.g. ``"SLEEPING"`` or ``"STOPPED"``.
        * ``nice`` (int, default ``0``) — scheduling niceness.
        * ``background`` (bool, default ``False``) — background job flag.
        * ``ignores`` (list[str], default ``[]``) — signal names the process ignores,
          e.g. ``["SIGTERM", "SIGINT"]``.
        * ``ppid`` (int, default ``1``) — parent PID (cosmetic).
        """
        procs: list[Process] = []
        for entry in self.processes:
            pid = int(entry["pid"])
            command = str(entry["command"])
            owner = str(entry.get("owner", DEFAULT_OWNER))

            # Parse state name to enum member; fall back to RUNNING on unknown values.
            state_name = str(entry.get("state", "RUNNING")).upper()
            try:
                state = ProcessState[state_name]
            except KeyError:
                state = ProcessState.RUNNING

            nice = int(entry.get("nice", 0))
            background = bool(entry.get("background", False))
            ignores_raw = entry.get("ignores", [])
            ignores: frozenset[str] = frozenset(str(s) for s in ignores_raw)
            ppid = int(entry.get("ppid", 1))

            procs.append(
                Process(
                    pid=pid,
                    command=command,
                    owner=owner,
                    state=state,
                    nice=nice,
                    background=background,
                    ignores=ignores,
                    ppid=ppid,
                )
            )

        return ProcessTable(procs)
