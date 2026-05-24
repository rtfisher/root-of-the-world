"""Process & signal commands for World 4 — implemented by the commands-process agent.

Commands: ``ps kill pgrep pkill nice jobs fg bg``.

These commands operate on :attr:`ExecContext.procs` — the authoritative
:class:`~rootoftheworld.procs.table.ProcessTable`. Reading commands consult the
table (or its read-only ``/proc`` projection); mutating commands change process
state and then call ``ctx.procs.sync_into(ctx.vfs)`` so ``/proc`` stays current.

``SIGKILL`` (``kill -9``) can never be ignored: it is the one unanswerable signal,
and the campaign-final Daemon-Dragon — deaf to SIGTERM and SIGINT — falls only to
it. ``kill -9 1`` (PID 1) is a forbidden curse, not a move (see the curse system).
"""

from __future__ import annotations

from rootoftheworld.commands._util import OptionError, as_output, parse_args
from rootoftheworld.commands.base import (
    EXIT_GENERAL_ERROR,
    EXIT_USAGE_ERROR,
    BaseCommand,
    CommandRegistry,
    ExecContext,
    ExecResult,
)
from rootoftheworld.procs.model import ProcessState, Signal

# Column widths for ``ps`` output — matches coreutils aesthetics.
_PS_HEADER = f"{'PID':>7}  {'S':1}  {'NI':>3}  CMD"


class Ps(BaseCommand):
    """Report running processes from the process table (flags: ``-e``, ``a``, ``u``, ``x``)."""

    name = "ps"

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
        """Print a process table with PID, STATE, NICE, CMD columns.

        With no flags, shows the current user's processes (the full table for our
        purposes — every process belongs to the sandbox user). ``-e``, ``a``, ``u``,
        or ``x`` in any combination show all processes (no additional effect here
        since all processes are already shown, but accepted for realism).
        """
        parse_args(args)
        # All flag combinations are accepted; -e / aux style show all.
        # The table is always iterated in full; state is displayed as its letter.
        procs = ctx.procs.all()

        lines = [_PS_HEADER]
        for proc in procs:
            state_letter = proc.state.value  # e.g. "R", "S", "T", "Z"
            lines.append(f"{proc.pid:>7}  {state_letter:1}  {proc.nice:>3}  {proc.command}")

        return ExecResult(stdout=as_output(lines))

    def complete(self, partial: str, ctx: ExecContext) -> list[str]:
        return ["-e"]


class Kill(BaseCommand):
    """Send a signal to a process by PID, e.g. ``kill -9 <pid>``.

    The default signal is ``SIGTERM``. ``-9``/``-KILL``/``-SIGKILL`` always
    terminates the target; any signal a process lists in its ignore set leaves it
    running. Signals are parsed via :meth:`rootoftheworld.procs.model.Signal.parse`.
    """

    name = "kill"

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
        """Parse ``kill [-SIGNAL] <pid>...`` and deliver the signal.

        Signal argument detection: the first argument starting with ``-`` followed
        by a digit or an uppercase letter is treated as a signal specifier, not a
        flag, so we parse it manually rather than via ``parse_args``.
        """
        if not args:
            return ExecResult(
                stderr="kill: usage: kill [-SIGNAL] pid ...\n",
                exit_code=EXIT_USAGE_ERROR,
            )

        sig = Signal.SIGTERM  # default
        remaining = list(args)

        # Check whether the first argument is a signal specifier, e.g. "-9", "-KILL".
        if remaining and remaining[0].startswith("-"):
            candidate = remaining[0]
            parsed_sig = Signal.parse(candidate)
            if parsed_sig is not None:
                sig = parsed_sig
                remaining = remaining[1:]
            # Unknown -XXX flag: fall through and let the pid loop catch the error.

        if not remaining:
            return ExecResult(
                stderr="kill: usage: kill [-SIGNAL] pid ...\n",
                exit_code=EXIT_USAGE_ERROR,
            )

        errors: list[str] = []
        for token in remaining:
            try:
                pid = int(token)
            except ValueError:
                errors.append(f"kill: {token!r}: invalid PID\n")
                continue

            if pid not in ctx.procs:
                errors.append(f"kill: ({pid}) - No such process\n")
                continue

            # Deliver the signal. A warded process may survive — that is not an error
            # (mirrors real kill behaviour: no error when signal is ignored).
            ctx.procs.signal(pid, sig)

        if errors:
            ctx.procs.sync_into(ctx.vfs)
            return ExecResult(stderr="".join(errors), exit_code=EXIT_GENERAL_ERROR)

        ctx.procs.sync_into(ctx.vfs)
        return ExecResult()

    def complete(self, partial: str, ctx: ExecContext) -> list[str]:
        suggestions = [f"-{s.value}" for s in Signal]
        suggestions += [f"-{s.name}" for s in Signal]
        return suggestions


class Pgrep(BaseCommand):
    """Print the PIDs whose command line matches a pattern."""

    name = "pgrep"

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
        """Print one PID per line for every process whose command contains ``pattern``."""
        parsed = parse_args(args)

        if not parsed.positionals:
            return ExecResult(
                stderr="pgrep: usage: pgrep <pattern>\n",
                exit_code=EXIT_USAGE_ERROR,
            )

        pattern = parsed.positionals[0]
        matches = ctx.procs.matching(pattern)

        if not matches:
            # pgrep exits 1 when no processes match (POSIX pgrep convention).
            return ExecResult(exit_code=EXIT_GENERAL_ERROR)

        lines = [str(proc.pid) for proc in matches]
        return ExecResult(stdout=as_output(lines))

    def complete(self, partial: str, ctx: ExecContext) -> list[str]:
        return []


class Pkill(BaseCommand):
    """Signal every process whose command line matches a pattern (flag: ``-<SIG>``)."""

    name = "pkill"

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
        """Parse ``pkill [-SIGNAL] <pattern>`` and signal all matching processes.

        Like ``kill``, a process that ignores the signal is left running without error.
        Exits 1 if no processes matched; 0 if at least one matched (whether or not
        the signal had effect).
        """
        if not args:
            return ExecResult(
                stderr="pkill: usage: pkill [-SIGNAL] pattern\n",
                exit_code=EXIT_USAGE_ERROR,
            )

        sig = Signal.SIGTERM
        remaining = list(args)

        # Peel off an optional leading signal specifier.
        if remaining and remaining[0].startswith("-"):
            candidate = remaining[0]
            parsed_sig = Signal.parse(candidate)
            if parsed_sig is not None:
                sig = parsed_sig
                remaining = remaining[1:]

        if not remaining:
            return ExecResult(
                stderr="pkill: usage: pkill [-SIGNAL] pattern\n",
                exit_code=EXIT_USAGE_ERROR,
            )

        pattern = remaining[0]
        matches = ctx.procs.matching(pattern)

        if not matches:
            # pkill exits 1 when no process matched (POSIX pkill convention).
            return ExecResult(exit_code=EXIT_GENERAL_ERROR)

        for proc in matches:
            ctx.procs.signal(proc.pid, sig)

        ctx.procs.sync_into(ctx.vfs)
        return ExecResult()

    def complete(self, partial: str, ctx: ExecContext) -> list[str]:
        suggestions = [f"-{s.value}" for s in Signal]
        suggestions += [f"-{s.name}" for s in Signal]
        return suggestions


class Nice(BaseCommand):
    """Report or set a process's scheduling niceness (flag: ``-n``)."""

    name = "nice"

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
        """Set a process's nice value with ``nice -n <N> <pid>``, or report current values.

        ``nice`` with no arguments prints the current niceness of all processes.
        ``nice -n <N> <pid>`` sets the nice value for the given PID.
        """
        try:
            parsed = parse_args(args, value_flags=frozenset({"n"}))
        except OptionError as exc:
            return ExecResult(stderr=f"nice: {exc}\n", exit_code=EXIT_USAGE_ERROR)

        if "n" not in parsed.flags:
            # Report mode: list PID and nice for every process.
            procs = ctx.procs.all()
            if not procs:
                return ExecResult(stdout="")
            lines = [f"{proc.pid:>7}  {proc.nice:>3}  {proc.command}" for proc in procs]
            return ExecResult(stdout=as_output(lines))

        # Set mode: -n <N> <pid>
        raw_n = parsed.values.get("n", "")
        try:
            nice_val = int(raw_n)
        except ValueError:
            return ExecResult(
                stderr=f"nice: invalid nice value: {raw_n!r}\n",
                exit_code=EXIT_USAGE_ERROR,
            )

        if not parsed.positionals:
            return ExecResult(
                stderr="nice: usage: nice -n <N> <pid>\n",
                exit_code=EXIT_USAGE_ERROR,
            )

        errors: list[str] = []
        for token in parsed.positionals:
            try:
                pid = int(token)
            except ValueError:
                errors.append(f"nice: {token!r}: invalid PID\n")
                continue

            if not ctx.procs.set_nice(pid, nice_val):
                errors.append(f"nice: ({pid}) - No such process\n")

        if errors:
            ctx.procs.sync_into(ctx.vfs)
            return ExecResult(stderr="".join(errors), exit_code=EXIT_GENERAL_ERROR)

        ctx.procs.sync_into(ctx.vfs)
        return ExecResult()

    def complete(self, partial: str, ctx: ExecContext) -> list[str]:
        return ["-n"]


class Jobs(BaseCommand):
    """List background and stopped jobs in the process table."""

    name = "jobs"

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
        """Print every process that is either in the background or STOPPED.

        Output format: ``[<pid>]  <STATE>  <CMD>``, one line per job.
        The ``+`` marker on the most recent job (lowest PID in background) mirrors
        shell ``jobs`` conventions and helps the player identify fg/bg targets.
        """
        jobs = [
            proc
            for proc in ctx.procs.alive()
            if proc.background or proc.state is ProcessState.STOPPED
        ]

        if not jobs:
            return ExecResult(stdout="")

        lines: list[str] = []
        for proc in jobs:
            state_word = proc.state.name  # e.g. "RUNNING", "STOPPED"
            bg_mark = "&" if proc.background else " "
            lines.append(f"[{proc.pid}]{bg_mark}  {state_word}  {proc.command}")

        return ExecResult(stdout=as_output(lines))

    def complete(self, partial: str, ctx: ExecContext) -> list[str]:
        return []


class Fg(BaseCommand):
    """Bring a background/stopped process to the foreground (RUNNING, not background)."""

    name = "fg"

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
        """Set PID to RUNNING and clear its background flag.

        Usage: ``fg <pid>``
        """
        if not args:
            return ExecResult(
                stderr="fg: usage: fg <pid>\n",
                exit_code=EXIT_USAGE_ERROR,
            )

        try:
            pid = int(args[0])
        except ValueError:
            return ExecResult(
                stderr=f"fg: {args[0]!r}: invalid PID\n",
                exit_code=EXIT_GENERAL_ERROR,
            )

        proc = ctx.procs.get(pid)
        if proc is None:
            return ExecResult(
                stderr=f"fg: ({pid}) - No such process\n",
                exit_code=EXIT_GENERAL_ERROR,
            )

        proc.state = ProcessState.RUNNING
        proc.background = False
        ctx.procs.sync_into(ctx.vfs)
        return ExecResult(stdout=f"{proc.command}\n")

    def complete(self, partial: str, ctx: ExecContext) -> list[str]:
        return []


class Bg(BaseCommand):
    """Resume a stopped process in the background."""

    name = "bg"

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
        """Set a STOPPED process to RUNNING in the background.

        Usage: ``bg <pid>``

        The process must currently be STOPPED (SIGSTOP'd or job-control stopped).
        If it is already RUNNING and in the background, this is a no-op (no error).
        """
        if not args:
            return ExecResult(
                stderr="bg: usage: bg <pid>\n",
                exit_code=EXIT_USAGE_ERROR,
            )

        try:
            pid = int(args[0])
        except ValueError:
            return ExecResult(
                stderr=f"bg: {args[0]!r}: invalid PID\n",
                exit_code=EXIT_GENERAL_ERROR,
            )

        proc = ctx.procs.get(pid)
        if proc is None:
            return ExecResult(
                stderr=f"bg: ({pid}) - No such process\n",
                exit_code=EXIT_GENERAL_ERROR,
            )

        if proc.state is ProcessState.STOPPED:
            proc.state = ProcessState.RUNNING

        proc.background = True
        ctx.procs.sync_into(ctx.vfs)
        return ExecResult(stdout=f"[{proc.pid}]& {proc.command}\n")

    def complete(self, partial: str, ctx: ExecContext) -> list[str]:
        return []


def register(registry: CommandRegistry) -> None:
    """Register every process command with ``registry``."""
    for command in (Ps, Kill, Pgrep, Pkill, Nice, Jobs, Fg, Bg):
        registry.register(command())
