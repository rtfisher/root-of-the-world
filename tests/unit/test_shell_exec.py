"""Tests for Executor and ShellSession.

Uses minimal fake CommandHandlers so tests are independent of the real commands
package (which is implemented by separate agents). A real VFS is used throughout
because the executor reads/writes it for redirects.
"""

from __future__ import annotations

from pathlib import PurePosixPath

from rootoftheworld.commands.base import (
    BaseCommand,
    CommandRegistry,
    ExecContext,
    ExecResult,
)
from rootoftheworld.shell.executor import DEFAULT_HOME, Executor, ShellSession
from rootoftheworld.shell.parser import parse
from rootoftheworld.vfs.vfs import VFS

# ------------------------------------------------------------------ #
# Fake commands for tests
# ------------------------------------------------------------------ #


class EchoCmd(BaseCommand):
    """Prints its arguments joined by spaces."""

    name = "echo"

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
        return ExecResult(stdout=" ".join(args) + "\n")


class CatCmd(BaseCommand):
    """Copies stdin to stdout (like cat with no args)."""

    name = "cat"

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
        return ExecResult(stdout=ctx.stdin)


class UpperCmd(BaseCommand):
    """Uppercases stdin."""

    name = "upper"

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
        return ExecResult(stdout=ctx.stdin.upper())


class RevCmd(BaseCommand):
    """Reverses each line of stdin."""

    name = "rev"

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
        lines = ctx.stdin.splitlines(keepends=True)
        return ExecResult(stdout="".join(line[::-1] for line in lines))


class CdCmd(BaseCommand):
    """Fake cd: sets new_cwd to the first argument as an absolute path."""

    name = "cd"

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
        if not args:
            return ExecResult(stderr="cd: missing argument", exit_code=1)
        return ExecResult(new_cwd=PurePosixPath(args[0]))


class FailCmd(BaseCommand):
    """Always exits with code 1."""

    name = "fail"

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
        return ExecResult(stderr="fail: error", exit_code=1)


def _make_registry(*cmds: BaseCommand) -> CommandRegistry:
    reg = CommandRegistry()
    for cmd in cmds:
        reg.register(cmd)
    return reg


def _make_vfs() -> VFS:
    """Return a VFS with a minimal /home/sojourner tree."""
    vfs = VFS()
    vfs.mkdir("/home", "/")
    vfs.mkdir(DEFAULT_HOME, "/")
    return vfs


def _ctx(vfs: VFS, cwd: str = DEFAULT_HOME, stdin: str = "") -> ExecContext:
    return ExecContext(vfs=vfs, cwd=PurePosixPath(cwd), stdin=stdin)


# ------------------------------------------------------------------ #
# Executor.run_pipeline — basic dispatch
# ------------------------------------------------------------------ #


def test_run_single_command() -> None:
    reg = _make_registry(EchoCmd())
    ex = Executor(reg)
    vfs = _make_vfs()
    result = ex.run_pipeline(parse("echo hello world"), _ctx(vfs))
    assert result.exit_code == 0
    assert "hello world" in result.stdout


def test_run_unknown_command_returns_127() -> None:
    reg = _make_registry()  # empty registry
    ex = Executor(reg)
    result = ex.run_pipeline(parse("missing_cmd"), _ctx(_make_vfs()))
    assert result.exit_code == 127
    assert "command not found" in result.stderr


def test_unknown_command_message_contains_name() -> None:
    reg = _make_registry()
    ex = Executor(reg)
    result = ex.run_pipeline(parse("frobnicate"), _ctx(_make_vfs()))
    assert "frobnicate" in result.stderr


# ------------------------------------------------------------------ #
# Executor.run_pipeline — piping
# ------------------------------------------------------------------ #


def test_two_stage_pipe_threads_stdout_to_stdin() -> None:
    reg = _make_registry(EchoCmd(), UpperCmd())
    ex = Executor(reg)
    result = ex.run_pipeline(parse("echo hello | upper"), _ctx(_make_vfs()))
    assert result.stdout == "HELLO\n"


def test_three_stage_pipe() -> None:
    reg = _make_registry(EchoCmd(), UpperCmd(), CatCmd())
    ex = Executor(reg)
    result = ex.run_pipeline(parse("echo hi | upper | cat"), _ctx(_make_vfs()))
    assert result.stdout == "HI\n"


def test_pipe_shares_same_vfs() -> None:
    """Both stages of a pipeline must share the same VFS instance (mutations propagate)."""

    class WriteCmd(BaseCommand):
        name = "write"

        def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
            # Create a file in the VFS; subsequent stages see it.
            ctx.vfs.write_file("/home/sojourner/created.txt", "/", "created")
            return ExecResult(stdout="done\n")

    class CheckCmd(BaseCommand):
        name = "check"

        def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
            # If VFS is shared, the file exists.
            exists = ctx.vfs.exists("/home/sojourner/created.txt", "/")
            return ExecResult(stdout="yes\n" if exists else "no\n")

    reg = _make_registry(WriteCmd(), CheckCmd())
    ex = Executor(reg)
    result = ex.run_pipeline(parse("write | check"), _ctx(_make_vfs()))
    assert result.stdout == "yes\n"


# ------------------------------------------------------------------ #
# Executor.run_pipeline — redirects
# ------------------------------------------------------------------ #


def test_redirect_stdout_truncate_writes_file() -> None:
    reg = _make_registry(EchoCmd())
    ex = Executor(reg)
    vfs = _make_vfs()
    ex.run_pipeline(parse("echo hello > output.txt"), _ctx(vfs))
    content = vfs.read_file("/home/sojourner/output.txt", DEFAULT_HOME)
    assert content == "hello\n"


def test_redirect_stdout_append_appends_to_file() -> None:
    reg = _make_registry(EchoCmd())
    ex = Executor(reg)
    vfs = _make_vfs()
    vfs.write_file("/home/sojourner/log.txt", "/", "first\n")
    ex.run_pipeline(parse("echo second >> log.txt"), _ctx(vfs))
    content = vfs.read_file("/home/sojourner/log.txt", DEFAULT_HOME)
    assert content == "first\nsecond\n"


def test_redirect_stdout_truncate_overwrites_existing() -> None:
    reg = _make_registry(EchoCmd())
    ex = Executor(reg)
    vfs = _make_vfs()
    vfs.write_file("/home/sojourner/file.txt", "/", "old content\n")
    ex.run_pipeline(parse("echo new > file.txt"), _ctx(vfs))
    content = vfs.read_file("/home/sojourner/file.txt", DEFAULT_HOME)
    assert content == "new\n"


def test_redirect_stdin_loads_file_content() -> None:
    reg = _make_registry(CatCmd())
    ex = Executor(reg)
    vfs = _make_vfs()
    vfs.write_file("/home/sojourner/data.txt", "/", "file contents\n")
    result = ex.run_pipeline(parse("cat < data.txt"), _ctx(vfs))
    assert result.stdout == "file contents\n"


def test_redirect_stdin_and_stdout_together() -> None:
    reg = _make_registry(UpperCmd())
    ex = Executor(reg)
    vfs = _make_vfs()
    vfs.write_file("/home/sojourner/in.txt", "/", "hello\n")
    ex.run_pipeline(parse("upper < in.txt > out.txt"), _ctx(vfs))
    assert vfs.read_file("/home/sojourner/out.txt", DEFAULT_HOME) == "HELLO\n"


def test_pipe_plus_redirect_on_final_stage() -> None:
    reg = _make_registry(EchoCmd(), UpperCmd())
    ex = Executor(reg)
    vfs = _make_vfs()
    ex.run_pipeline(parse("echo world | upper > out.txt"), _ctx(vfs))
    assert vfs.read_file("/home/sojourner/out.txt", DEFAULT_HOME) == "WORLD\n"


# ------------------------------------------------------------------ #
# Executor.run_line — parse error handling
# ------------------------------------------------------------------ #


def test_run_line_returns_exit2_on_parse_error() -> None:
    reg = _make_registry()
    ex = Executor(reg)
    result = ex.run_line("", _ctx(_make_vfs()))
    assert result.exit_code == 2


def test_run_line_empty_input_gives_stderr() -> None:
    reg = _make_registry()
    ex = Executor(reg)
    result = ex.run_line("", _ctx(_make_vfs()))
    assert result.stderr != ""


def test_run_line_unterminated_quote_gives_exit2() -> None:
    reg = _make_registry()
    ex = Executor(reg)
    result = ex.run_line("echo 'oops", _ctx(_make_vfs()))
    assert result.exit_code == 2


def test_run_line_executes_valid_line() -> None:
    reg = _make_registry(EchoCmd())
    ex = Executor(reg)
    result = ex.run_line("echo test", _ctx(_make_vfs()))
    assert result.exit_code == 0
    assert "test" in result.stdout


def test_run_line_trailing_pipe_gives_exit2() -> None:
    reg = _make_registry(EchoCmd())
    ex = Executor(reg)
    result = ex.run_line("echo hello |", _ctx(_make_vfs()))
    assert result.exit_code == 2


# ------------------------------------------------------------------ #
# ShellSession.execute — history, cwd propagation
# ------------------------------------------------------------------ #


def test_session_execute_records_history() -> None:
    reg = _make_registry(EchoCmd())
    vfs = _make_vfs()
    session = ShellSession(vfs=vfs, executor=Executor(reg))
    session.execute("echo one")
    session.execute("echo two")
    assert session.history == ["echo one", "echo two"]


def test_session_execute_records_even_failed_lines() -> None:
    reg = _make_registry()
    vfs = _make_vfs()
    session = ShellSession(vfs=vfs, executor=Executor(reg))
    session.execute("")  # parse error
    assert len(session.history) == 1


def test_session_execute_applies_new_cwd() -> None:
    reg = _make_registry(CdCmd())
    vfs = _make_vfs()
    vfs.mkdir("/home/sojourner/docs", "/")
    session = ShellSession(vfs=vfs, executor=Executor(reg))
    assert session.cwd == PurePosixPath(DEFAULT_HOME)
    session.execute("cd /home/sojourner/docs")
    assert session.cwd == PurePosixPath("/home/sojourner/docs")


def test_session_execute_no_new_cwd_leaves_cwd_unchanged() -> None:
    reg = _make_registry(EchoCmd())
    vfs = _make_vfs()
    session = ShellSession(vfs=vfs, executor=Executor(reg))
    original_cwd = session.cwd
    session.execute("echo hi")
    assert session.cwd == original_cwd


def test_session_cwd_propagates_to_next_command() -> None:
    """After cd, the next command runs with the updated cwd."""

    class PwdCmd(BaseCommand):
        name = "pwd"

        def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
            return ExecResult(stdout=str(ctx.cwd) + "\n")

    reg = _make_registry(CdCmd(), PwdCmd())
    vfs = _make_vfs()
    vfs.mkdir("/home/sojourner/sub", "/")
    session = ShellSession(vfs=vfs, executor=Executor(reg))
    session.execute("cd /home/sojourner/sub")
    result = session.execute("pwd")
    assert "/home/sojourner/sub" in result.stdout


def test_session_default_cwd() -> None:
    reg = _make_registry()
    vfs = _make_vfs()
    session = ShellSession(vfs=vfs, executor=Executor(reg))
    assert session.cwd == PurePosixPath(DEFAULT_HOME)


def test_session_execute_returns_exec_result() -> None:
    reg = _make_registry(EchoCmd())
    vfs = _make_vfs()
    session = ShellSession(vfs=vfs, executor=Executor(reg))
    result = session.execute("echo hi")
    assert isinstance(result, ExecResult)


# ------------------------------------------------------------------ #
# Background flag: parser sets it (execution path tested at integration)
# ------------------------------------------------------------------ #


def test_background_pipeline_flag_is_true() -> None:
    """The parser must set background=True on a '&'-terminated line."""
    p = parse("sleep 100 &")
    assert p.background is True


def test_foreground_pipeline_flag_is_false() -> None:
    p = parse("sleep 100")
    assert p.background is False


# ------------------------------------------------------------------ #
# Exit code propagation
# ------------------------------------------------------------------ #


def test_unknown_command_in_pipeline_continues_and_final_result_is_127() -> None:
    """An unknown command mid-pipe should propagate exit 127 as the final result
    only if it is the last stage."""
    reg = _make_registry(EchoCmd())
    ex = Executor(reg)
    # "missing" is the final stage — its exit_code 127 is what we see.
    result = ex.run_pipeline(parse("echo hi | missing_cmd"), _ctx(_make_vfs()))
    assert result.exit_code == 127


def test_failed_intermediate_stage_still_runs_next() -> None:
    """If an intermediate stage fails, later stages still run (like a real shell pipe)."""
    reg = _make_registry(FailCmd(), EchoCmd())
    ex = Executor(reg)
    # fail produces empty stdout → echo gets empty stdin, but still runs.
    result = ex.run_pipeline(parse("fail | echo done"), _ctx(_make_vfs()))
    # The FINAL stage (echo) produced output and succeeded.
    assert result.exit_code == 0
    assert "done" in result.stdout
