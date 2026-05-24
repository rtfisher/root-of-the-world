"""The pipeline executor and the live-shell session — implemented by the parser-engineer.

The :class:`Executor` runs a parsed :class:`Pipeline` against a registry of command
handlers, threading one stage's ``stdout`` into the next stage's ``stdin`` and a
single shared :class:`VFS` through every stage. :class:`ShellSession` wraps an
executor with the persistent state the live TUI shell needs (cwd, env, history).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import PurePosixPath

from rootoftheworld.commands.base import (
    EXIT_COMMAND_NOT_FOUND,
    CommandRegistry,
    ExecContext,
    ExecResult,
)
from rootoftheworld.shell.ast import Pipeline, RedirectKind
from rootoftheworld.shell.errors import ParseError
from rootoftheworld.shell.parser import parse_command_list
from rootoftheworld.vfs.errors import VFSError
from rootoftheworld.vfs.vfs import VFS

DEFAULT_HOME = "/home/sojourner"


class Executor:
    """Runs parsed pipelines against a command registry."""

    def __init__(self, registry: CommandRegistry) -> None:
        """Create an executor backed by ``registry``."""
        self._registry = registry

    @property
    def registry(self) -> CommandRegistry:
        """The command registry this executor dispatches to."""
        return self._registry

    def run_pipeline(self, pipeline: Pipeline, ctx: ExecContext) -> ExecResult:
        """Execute a parsed pipeline.

        Each stage runs with the previous stage's ``stdout`` as its ``stdin``; the
        VFS is shared so mutations thread through. Redirects (``>``/``>>``/``<``)
        are applied by the executor, not by commands. An unknown command yields a
        shell-style error and exit code 127. Returns the final stage's result
        (its ``new_cwd`` propagates outward).

        When ``pipeline.background`` is True the pipeline is *not* executed
        synchronously; instead the raw command line is handed off to the process
        table via ``ctx.procs.spawn`` and an exit-code-0 result is returned
        immediately.
        """
        # Background: spawn the whole command line into the process table and return.
        if pipeline.background:
            ctx.procs.spawn(pipeline.raw.rstrip("&").strip())
            return ExecResult(exit_code=0)

        result = ExecResult()  # default: success with empty output
        current_stdin = ctx.stdin

        for stage in pipeline.stages:
            # Build the context for this stage.  Stdin for the first stage comes
            # from the caller (or a '<' redirect below); subsequent stages inherit
            # the previous stage's stdout.
            stage_ctx = ctx.with_stdin(current_stdin)

            # Apply a '<' (stdin) redirect for the first stage.
            # Architecture §6: "< loads a file as stage-0 stdin".
            # We handle it for any stage that declares it; stage-0 is canonical.
            stdin_override: str | None = None
            redirect_error: ExecResult | None = None
            for redirect in stage.redirects:
                if redirect.kind is RedirectKind.STDIN:
                    try:
                        stdin_override = ctx.vfs.read_file(redirect.target, ctx.cwd)
                    except VFSError as exc:
                        redirect_error = ExecResult(
                            stderr=f"{stage.command}: {redirect.target}: {exc.message}",
                            exit_code=1,
                        )
                        break
            if redirect_error is not None:
                result = redirect_error
                current_stdin = ""
                continue
            if stdin_override is not None:
                stage_ctx = stage_ctx.with_stdin(stdin_override)

            # Dispatch to the command handler.
            handler = self._registry.get(stage.command)
            if handler is None:
                result = ExecResult(
                    stderr=f"{stage.command}: command not found",
                    exit_code=EXIT_COMMAND_NOT_FOUND,
                )
                # A failed stage still threads a empty string into the next stage.
                current_stdin = ""
                continue

            result = handler.run(stage.argv[1:], stage_ctx)
            current_stdin = result.stdout

        # Apply stdout redirects from the FINAL stage only.
        # (Intermediate stages' output goes into the pipe, not a file.)
        final_stage = pipeline.stages[-1]
        for redirect in final_stage.redirects:
            try:
                if redirect.kind is RedirectKind.STDOUT_TRUNCATE:
                    ctx.vfs.write_file(redirect.target, ctx.cwd, result.stdout, append=False)
                elif redirect.kind is RedirectKind.STDOUT_APPEND:
                    ctx.vfs.write_file(redirect.target, ctx.cwd, result.stdout, append=True)
            except VFSError as exc:
                # A failed redirect supersedes the stage result with a shell-style
                # error so the UI never sees an uncaught exception.
                return ExecResult(
                    stderr=f"{final_stage.command}: {redirect.target}: {exc.message}",
                    exit_code=1,
                )

        return result

    def run_line(self, line: str, ctx: ExecContext) -> ExecResult:
        """Parse ``line`` and execute it, honouring ``&&`` short-circuit chains.

        Multiple pipelines joined by ``&&`` are run in order; the next one only
        runs if the previous returned exit code 0 (shell-standard semantics).
        Stdout/stderr accumulate across the chain, so a successful first command's
        output stays visible. A :class:`~rootoftheworld.shell.errors.ParseError`
        is caught and converted to an :class:`ExecResult` with shell-style
        ``stderr`` and exit code 2 — the game never crashes on bad input.
        """
        try:
            command_list = parse_command_list(line)
        except ParseError as exc:
            return ExecResult(stderr=str(exc), exit_code=2)

        # Single pipeline: run directly (cheap fast path).
        if len(command_list.pipelines) == 1:
            return self.run_pipeline(command_list.pipelines[0], ctx)

        # Chain: run each in order; short-circuit on the first non-zero exit.
        # A `cd` mid-chain must update ctx.cwd in place so the next pipeline in
        # the SAME chain sees the new directory (`cd foo && pwd` must print foo).
        accumulated_stdout = ""
        accumulated_stderr = ""
        final_new_cwd: PurePosixPath | None = None
        last_result = ExecResult()
        for pipeline in command_list.pipelines:
            last_result = self.run_pipeline(pipeline, ctx)
            accumulated_stdout += last_result.stdout
            accumulated_stderr += last_result.stderr
            if last_result.new_cwd is not None:
                ctx.cwd = last_result.new_cwd  # apply within the chain
                final_new_cwd = last_result.new_cwd
            if last_result.exit_code != 0:
                break  # short-circuit AND

        return ExecResult(
            stdout=accumulated_stdout,
            stderr=accumulated_stderr,
            exit_code=last_result.exit_code,
            new_cwd=final_new_cwd,
        )

        return self.run_pipeline(pipeline, ctx)


@dataclass
class ShellSession:
    """Persistent live-shell state for the TUI.

    The challenge :class:`~rootoftheworld.challenges.validator.Validator` does *not*
    use this — it executes each attempt against a freshly cloned VFS. ``ShellSession``
    exists so the on-screen shell can keep a working directory, environment, and
    input history.

    Attributes:
        vfs: The filesystem this session operates on.
        executor: The executor used to run lines.
        cwd: Current working directory.
        env: Environment variables.
        history: Submitted input lines, oldest first.
    """

    vfs: VFS
    executor: Executor
    cwd: PurePosixPath = field(default_factory=lambda: PurePosixPath(DEFAULT_HOME))
    env: dict[str, str] = field(default_factory=dict)
    history: list[str] = field(default_factory=list)

    def execute(self, line: str) -> ExecResult:
        """Run ``line``, record it in history, and apply any ``new_cwd``."""
        self.history.append(line)

        ctx = ExecContext(
            vfs=self.vfs,
            cwd=self.cwd,
            env=self.env,
            stdin="",
        )
        result = self.executor.run_line(line, ctx)

        if result.new_cwd is not None:
            self.cwd = result.new_cwd

        return result
