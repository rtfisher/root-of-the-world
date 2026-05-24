"""Golden tests for commands/core.py — pwd ls cd mkdir touch cat cp mv rm.

Each test asserts stdout content, VFS effect, and/or exit code against
documented coreutils behaviour.  VFS trees are built with VFSSpec or raw
VFS/Node calls so these tests have no dependency on other command modules.
"""

from __future__ import annotations

from pathlib import PurePosixPath

from rootoftheworld.commands import build_default_registry
from rootoftheworld.commands.base import ExecContext
from rootoftheworld.commands.core import (
    Cat,
    Cd,
    Cp,
    Ls,
    Mkdir,
    Mv,
    Pwd,
    Rm,
    Touch,
)
from rootoftheworld.shell.executor import Executor
from rootoftheworld.vfs.spec import VFSSpec
from rootoftheworld.vfs.vfs import VFS

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_HOME = "/home/sojourner"


def _make_vfs() -> VFS:
    """Minimal VFS with a home directory."""
    vfs = VFS()
    vfs.mkdir("/home", "/")
    vfs.mkdir(_HOME, "/")
    return vfs


def _ctx(vfs: VFS, cwd: str = _HOME, stdin: str = "") -> ExecContext:
    return ExecContext(vfs=vfs, cwd=PurePosixPath(cwd), stdin=stdin)


def _spec_vfs(tree: dict) -> VFS:
    return VFSSpec(tree=tree).build()


# ---------------------------------------------------------------------------
# pwd
# ---------------------------------------------------------------------------


class TestPwd:
    def test_prints_cwd(self) -> None:
        cmd = Pwd()
        result = cmd.run([], _ctx(_make_vfs()))
        assert result.stdout == f"{_HOME}\n"
        assert result.exit_code == 0

    def test_prints_root(self) -> None:
        cmd = Pwd()
        result = cmd.run([], _ctx(_make_vfs(), cwd="/"))
        assert result.stdout == "/\n"

    def test_ignores_extra_args(self) -> None:
        cmd = Pwd()
        result = cmd.run(["--logical"], _ctx(_make_vfs()))
        assert result.exit_code == 0
        assert result.stdout == f"{_HOME}\n"


# ---------------------------------------------------------------------------
# ls
# ---------------------------------------------------------------------------


class TestLs:
    def test_lists_files_alphabetically(self) -> None:
        vfs = _spec_vfs({"home": {"sojourner": {"beta.txt": "b", "alpha.txt": "a"}}})
        cmd = Ls()
        result = cmd.run([], _ctx(vfs))
        lines = result.stdout.strip().split("\n")
        assert lines == ["alpha.txt", "beta.txt"]
        assert result.exit_code == 0

    def test_hidden_files_excluded_by_default(self) -> None:
        vfs = _spec_vfs({"home": {"sojourner": {".hidden": "h", "visible.txt": "v"}}})
        cmd = Ls()
        result = cmd.run([], _ctx(vfs))
        assert ".hidden" not in result.stdout
        assert "visible.txt" in result.stdout

    def test_flag_a_shows_hidden(self) -> None:
        vfs = _spec_vfs({"home": {"sojourner": {".hidden": "h", "visible.txt": "v"}}})
        cmd = Ls()
        result = cmd.run(["-a"], _ctx(vfs))
        assert ".hidden" in result.stdout
        assert "visible.txt" in result.stdout

    def test_flag_l_long_format_contains_mode(self) -> None:
        vfs = _spec_vfs({"home": {"sojourner": {"notes.txt": "hello"}}})
        cmd = Ls()
        result = cmd.run(["-l"], _ctx(vfs))
        # Long format lines start with permission bits like "-rw-r--r--"
        lines = [ln for ln in result.stdout.strip().split("\n") if ln]
        assert any(ln.startswith("-rw-") for ln in lines)
        assert "notes.txt" in result.stdout

    def test_flag_l_directory_has_d_prefix(self) -> None:
        vfs = _spec_vfs({"home": {"sojourner": {"subdir": {}}}})
        cmd = Ls()
        result = cmd.run(["-l"], _ctx(vfs))
        lines = [ln for ln in result.stdout.strip().split("\n") if ln]
        assert any(ln.startswith("d") and "subdir" in ln for ln in lines)

    def test_flag_h_human_readable_size(self) -> None:
        vfs = _spec_vfs({"home": {"sojourner": {"big.txt": "x" * 2048}}})
        cmd = Ls()
        result = cmd.run(["-lh"], _ctx(vfs))
        # Should see '2K' for a 2048-byte file.
        assert "2K" in result.stdout or "2.0K" in result.stdout

    def test_flag_t_sorts_by_mtime_newest_first(self) -> None:
        vfs = _make_vfs()
        # Create files in order; later mtime is higher.
        vfs.write_file(f"{_HOME}/first.txt", "/", "a")
        vfs.write_file(f"{_HOME}/second.txt", "/", "b")
        cmd = Ls()
        result = cmd.run(["-t"], _ctx(vfs))
        lines = [ln for ln in result.stdout.strip().split("\n") if ln]
        assert lines[0] == "second.txt"
        assert lines[1] == "first.txt"

    def test_flag_r_reverses_alphabetical_order(self) -> None:
        vfs = _spec_vfs({"home": {"sojourner": {"a.txt": "a", "b.txt": "b", "c.txt": "c"}}})
        cmd = Ls()
        result = cmd.run(["-r"], _ctx(vfs))
        lines = [ln for ln in result.stdout.strip().split("\n") if ln]
        assert lines == ["c.txt", "b.txt", "a.txt"]

    def test_flag_R_recursive_lists_subdirs(self) -> None:
        vfs = _spec_vfs(
            {
                "home": {
                    "sojourner": {
                        "file.txt": "content",
                        "sub": {"child.txt": "child"},
                    }
                }
            }
        )
        cmd = Ls()
        result = cmd.run(["-R"], _ctx(vfs))
        assert "file.txt" in result.stdout
        assert "child.txt" in result.stdout

    def test_explicit_directory_target(self) -> None:
        vfs = _spec_vfs(
            {"home": {"sojourner": {"docs": {"readme.txt": "read me"}, "other.txt": "x"}}}
        )
        cmd = Ls()
        result = cmd.run(["docs"], _ctx(vfs))
        assert "readme.txt" in result.stdout
        assert "other.txt" not in result.stdout

    def test_explicit_file_target(self) -> None:
        vfs = _spec_vfs({"home": {"sojourner": {"notes.txt": "n", "other.txt": "o"}}})
        cmd = Ls()
        result = cmd.run(["notes.txt"], _ctx(vfs))
        assert "notes.txt" in result.stdout
        assert "other.txt" not in result.stdout

    def test_nonexistent_path_returns_error(self) -> None:
        vfs = _make_vfs()
        cmd = Ls()
        result = cmd.run(["no_such_file"], _ctx(vfs))
        assert result.exit_code != 0
        assert "no_such_file" in result.stderr

    def test_invalid_flag_returns_usage_error(self) -> None:
        vfs = _make_vfs()
        cmd = Ls()
        result = cmd.run(["-Z"], _ctx(vfs))
        assert result.exit_code == 2

    def test_combined_flags_lah(self) -> None:
        """ls -lah should work (bundle of valid flags)."""
        vfs = _spec_vfs({"home": {"sojourner": {".hidden": "h", "big.txt": "x" * 1024}}})
        cmd = Ls()
        result = cmd.run(["-lah"], _ctx(vfs))
        assert result.exit_code == 0
        assert ".hidden" in result.stdout

    def test_empty_directory(self) -> None:
        vfs = _spec_vfs({"home": {"sojourner": {}}})
        cmd = Ls()
        result = cmd.run([], _ctx(vfs))
        assert result.stdout == ""
        assert result.exit_code == 0


# ---------------------------------------------------------------------------
# cd
# ---------------------------------------------------------------------------


class TestCd:
    def test_cd_to_directory(self) -> None:
        vfs = _spec_vfs({"home": {"sojourner": {"docs": {}}}})
        cmd = Cd()
        result = cmd.run(["docs"], _ctx(vfs))
        assert result.exit_code == 0
        assert result.new_cwd == PurePosixPath(f"{_HOME}/docs")
        assert result.stdout == ""

    def test_cd_absolute_path(self) -> None:
        vfs = _spec_vfs({"home": {"sojourner": {"docs": {}}}})
        cmd = Cd()
        result = cmd.run([f"{_HOME}/docs"], _ctx(vfs))
        assert result.exit_code == 0
        assert result.new_cwd == PurePosixPath(f"{_HOME}/docs")

    def test_cd_to_root(self) -> None:
        vfs = _make_vfs()
        cmd = Cd()
        result = cmd.run(["/"], _ctx(vfs))
        assert result.exit_code == 0
        assert result.new_cwd == PurePosixPath("/")

    def test_cd_dotdot(self) -> None:
        vfs = _spec_vfs({"home": {"sojourner": {"docs": {}}}})
        cmd = Cd()
        result = cmd.run([".."], _ctx(vfs, cwd=f"{_HOME}/docs"))
        assert result.exit_code == 0
        assert result.new_cwd == PurePosixPath(_HOME)

    def test_cd_no_args_goes_to_home(self) -> None:
        vfs = _make_vfs()
        cmd = Cd()
        ctx = ExecContext(
            vfs=vfs,
            cwd=PurePosixPath("/"),
            env={"HOME": _HOME},
            stdin="",
        )
        result = cmd.run([], ctx)
        assert result.exit_code == 0
        assert result.new_cwd == PurePosixPath(_HOME)

    def test_cd_nonexistent_returns_error(self) -> None:
        vfs = _make_vfs()
        cmd = Cd()
        result = cmd.run(["no_such_dir"], _ctx(vfs))
        assert result.exit_code != 0
        assert result.new_cwd is None
        assert "cd" in result.stderr

    def test_cd_to_file_returns_error(self) -> None:
        vfs = _spec_vfs({"home": {"sojourner": {"file.txt": "content"}}})
        cmd = Cd()
        result = cmd.run(["file.txt"], _ctx(vfs))
        assert result.exit_code != 0

    def test_cd_too_many_args(self) -> None:
        vfs = _make_vfs()
        cmd = Cd()
        result = cmd.run(["a", "b"], _ctx(vfs))
        assert result.exit_code == 2

    def test_cd_does_not_print(self) -> None:
        """cd must not produce stdout output (coreutils behaviour)."""
        vfs = _spec_vfs({"home": {"sojourner": {"docs": {}}}})
        cmd = Cd()
        result = cmd.run(["docs"], _ctx(vfs))
        assert result.stdout == ""


# ---------------------------------------------------------------------------
# mkdir
# ---------------------------------------------------------------------------


class TestMkdir:
    def test_creates_directory(self) -> None:
        vfs = _make_vfs()
        cmd = Mkdir()
        result = cmd.run(["newdir"], _ctx(vfs))
        assert result.exit_code == 0
        assert vfs.exists(f"{_HOME}/newdir", "/")

    def test_creates_multiple_directories(self) -> None:
        vfs = _make_vfs()
        cmd = Mkdir()
        result = cmd.run(["alpha", "beta"], _ctx(vfs))
        assert result.exit_code == 0
        assert vfs.exists(f"{_HOME}/alpha", "/")
        assert vfs.exists(f"{_HOME}/beta", "/")

    def test_flag_p_creates_parents(self) -> None:
        vfs = _make_vfs()
        cmd = Mkdir()
        result = cmd.run(["-p", "a/b/c"], _ctx(vfs))
        assert result.exit_code == 0
        assert vfs.exists(f"{_HOME}/a/b/c", "/")

    def test_flag_p_no_error_if_exists(self) -> None:
        """mkdir -p on an existing directory should succeed silently."""
        vfs = _spec_vfs({"home": {"sojourner": {"existing": {}}}})
        cmd = Mkdir()
        result = cmd.run(["-p", "existing"], _ctx(vfs))
        assert result.exit_code == 0

    def test_existing_directory_without_p_is_error(self) -> None:
        vfs = _spec_vfs({"home": {"sojourner": {"existing": {}}}})
        cmd = Mkdir()
        result = cmd.run(["existing"], _ctx(vfs))
        assert result.exit_code != 0
        assert "mkdir" in result.stderr

    def test_missing_operand_is_usage_error(self) -> None:
        vfs = _make_vfs()
        cmd = Mkdir()
        result = cmd.run([], _ctx(vfs))
        assert result.exit_code == 2

    def test_missing_parent_without_p_is_error(self) -> None:
        vfs = _make_vfs()
        cmd = Mkdir()
        result = cmd.run(["nonexistent/child"], _ctx(vfs))
        assert result.exit_code != 0

    def test_stdout_is_empty(self) -> None:
        vfs = _make_vfs()
        cmd = Mkdir()
        result = cmd.run(["mydir"], _ctx(vfs))
        assert result.stdout == ""


# ---------------------------------------------------------------------------
# touch
# ---------------------------------------------------------------------------


class TestTouch:
    def test_creates_new_file(self) -> None:
        vfs = _make_vfs()
        cmd = Touch()
        result = cmd.run(["newfile.txt"], _ctx(vfs))
        assert result.exit_code == 0
        assert vfs.exists(f"{_HOME}/newfile.txt", "/")

    def test_creates_multiple_files(self) -> None:
        vfs = _make_vfs()
        cmd = Touch()
        result = cmd.run(["a.txt", "b.txt"], _ctx(vfs))
        assert result.exit_code == 0
        assert vfs.exists(f"{_HOME}/a.txt", "/")
        assert vfs.exists(f"{_HOME}/b.txt", "/")

    def test_updates_mtime_on_existing_file(self) -> None:
        vfs = _make_vfs()
        vfs.write_file(f"{_HOME}/old.txt", "/", "content")
        node_before = vfs.resolve(f"{_HOME}/old.txt", "/")
        mtime_before = node_before.mtime

        cmd = Touch()
        result = cmd.run(["old.txt"], _ctx(vfs))
        assert result.exit_code == 0

        node_after = vfs.resolve(f"{_HOME}/old.txt", "/")
        assert node_after.mtime > mtime_before
        # Content must be preserved.
        assert node_after.content == "content"

    def test_missing_operand_is_usage_error(self) -> None:
        vfs = _make_vfs()
        cmd = Touch()
        result = cmd.run([], _ctx(vfs))
        assert result.exit_code == 2

    def test_touch_on_directory_is_error(self) -> None:
        vfs = _spec_vfs({"home": {"sojourner": {"subdir": {}}}})
        cmd = Touch()
        result = cmd.run(["subdir"], _ctx(vfs))
        assert result.exit_code != 0

    def test_stdout_is_empty(self) -> None:
        vfs = _make_vfs()
        cmd = Touch()
        result = cmd.run(["x.txt"], _ctx(vfs))
        assert result.stdout == ""


# ---------------------------------------------------------------------------
# cat
# ---------------------------------------------------------------------------


class TestCat:
    def test_reads_file(self) -> None:
        vfs = _spec_vfs({"home": {"sojourner": {"hello.txt": "hello world\n"}}})
        cmd = Cat()
        result = cmd.run(["hello.txt"], _ctx(vfs))
        assert result.exit_code == 0
        assert result.stdout == "hello world\n"

    def test_concatenates_multiple_files(self) -> None:
        vfs = _spec_vfs({"home": {"sojourner": {"a.txt": "first\n", "b.txt": "second\n"}}})
        cmd = Cat()
        result = cmd.run(["a.txt", "b.txt"], _ctx(vfs))
        assert result.stdout == "first\nsecond\n"

    def test_reads_stdin_when_no_args(self) -> None:
        """cat with no operands should pass stdin through (enables piping)."""
        vfs = _make_vfs()
        cmd = Cat()
        result = cmd.run([], _ctx(vfs, stdin="piped data\n"))
        assert result.stdout == "piped data\n"
        assert result.exit_code == 0

    def test_dash_reads_stdin(self) -> None:
        """cat - reads from stdin inline with other files."""
        vfs = _spec_vfs({"home": {"sojourner": {"b.txt": "B\n"}}})
        cmd = Cat()
        result = cmd.run(["-", "b.txt"], _ctx(vfs, stdin="A\n"))
        assert result.stdout == "A\nB\n"

    def test_nonexistent_file_is_error(self) -> None:
        vfs = _make_vfs()
        cmd = Cat()
        result = cmd.run(["missing.txt"], _ctx(vfs))
        assert result.exit_code != 0
        assert "missing.txt" in result.stderr or "cat" in result.stderr

    def test_directory_is_error(self) -> None:
        vfs = _spec_vfs({"home": {"sojourner": {"subdir": {}}}})
        cmd = Cat()
        result = cmd.run(["subdir"], _ctx(vfs))
        assert result.exit_code != 0

    def test_partial_success_with_mixed_files(self) -> None:
        """When one file exists and one doesn't, cat outputs the good file and errors on the bad."""
        vfs = _spec_vfs({"home": {"sojourner": {"good.txt": "content\n"}}})
        cmd = Cat()
        result = cmd.run(["good.txt", "bad.txt"], _ctx(vfs))
        assert "content\n" in result.stdout
        assert result.exit_code != 0


# ---------------------------------------------------------------------------
# cp
# ---------------------------------------------------------------------------


class TestCp:
    def test_copies_file(self) -> None:
        vfs = _spec_vfs({"home": {"sojourner": {"src.txt": "source content\n"}}})
        cmd = Cp()
        result = cmd.run(["src.txt", "dst.txt"], _ctx(vfs))
        assert result.exit_code == 0
        assert vfs.read_file(f"{_HOME}/dst.txt", "/") == "source content\n"

    def test_copy_does_not_remove_source(self) -> None:
        vfs = _spec_vfs({"home": {"sojourner": {"src.txt": "data"}}})
        cmd = Cp()
        cmd.run(["src.txt", "dst.txt"], _ctx(vfs))
        assert vfs.exists(f"{_HOME}/src.txt", "/")

    def test_copy_into_existing_directory(self) -> None:
        vfs = _spec_vfs({"home": {"sojourner": {"src.txt": "hello", "dest": {}}}})
        cmd = Cp()
        result = cmd.run(["src.txt", "dest"], _ctx(vfs))
        assert result.exit_code == 0
        assert vfs.read_file(f"{_HOME}/dest/src.txt", "/") == "hello"

    def test_recursive_directory_copy(self) -> None:
        vfs = _spec_vfs(
            {"home": {"sojourner": {"srcdir": {"file.txt": "content"}, "destroot": {}}}}
        )
        cmd = Cp()
        result = cmd.run(["-r", "srcdir", "destroot"], _ctx(vfs))
        assert result.exit_code == 0
        assert vfs.exists(f"{_HOME}/destroot/srcdir", "/")

    def test_directory_without_r_is_error(self) -> None:
        vfs = _spec_vfs({"home": {"sojourner": {"srcdir": {}, "dest": {}}}})
        cmd = Cp()
        result = cmd.run(["srcdir", "dest"], _ctx(vfs))
        assert result.exit_code != 0
        assert "cp" in result.stderr

    def test_missing_operand(self) -> None:
        vfs = _make_vfs()
        cmd = Cp()
        result = cmd.run(["only_one"], _ctx(vfs))
        assert result.exit_code != 0

    def test_nonexistent_source_is_error(self) -> None:
        vfs = _make_vfs()
        cmd = Cp()
        result = cmd.run(["missing.txt", "dest.txt"], _ctx(vfs))
        assert result.exit_code != 0

    def test_invalid_flag_is_usage_error(self) -> None:
        vfs = _make_vfs()
        cmd = Cp()
        result = cmd.run(["-Z", "a", "b"], _ctx(vfs))
        assert result.exit_code == 2


# ---------------------------------------------------------------------------
# mv
# ---------------------------------------------------------------------------


class TestMv:
    def test_renames_file(self) -> None:
        vfs = _spec_vfs({"home": {"sojourner": {"original.txt": "data"}}})
        cmd = Mv()
        result = cmd.run(["original.txt", "renamed.txt"], _ctx(vfs))
        assert result.exit_code == 0
        assert vfs.exists(f"{_HOME}/renamed.txt", "/")
        # Source should be gone.
        assert not vfs.exists(f"{_HOME}/original.txt", "/")

    def test_moves_file_into_directory(self) -> None:
        vfs = _spec_vfs({"home": {"sojourner": {"file.txt": "hello", "subdir": {}}}})
        cmd = Mv()
        result = cmd.run(["file.txt", "subdir"], _ctx(vfs))
        assert result.exit_code == 0
        assert vfs.exists(f"{_HOME}/subdir/file.txt", "/")
        assert not vfs.exists(f"{_HOME}/file.txt", "/")

    def test_moves_directory(self) -> None:
        vfs = _spec_vfs({"home": {"sojourner": {"srcdir": {"f.txt": "f"}, "destdir": {}}}})
        cmd = Mv()
        result = cmd.run(["srcdir", "destdir"], _ctx(vfs))
        assert result.exit_code == 0
        assert vfs.exists(f"{_HOME}/destdir/srcdir", "/")

    def test_missing_operand(self) -> None:
        vfs = _make_vfs()
        cmd = Mv()
        result = cmd.run(["only_one"], _ctx(vfs))
        assert result.exit_code != 0

    def test_nonexistent_source_is_error(self) -> None:
        vfs = _make_vfs()
        cmd = Mv()
        result = cmd.run(["ghost.txt", "dest.txt"], _ctx(vfs))
        assert result.exit_code != 0
        assert "mv" in result.stderr

    def test_stdout_is_empty_on_success(self) -> None:
        vfs = _spec_vfs({"home": {"sojourner": {"f.txt": "x"}}})
        cmd = Mv()
        result = cmd.run(["f.txt", "g.txt"], _ctx(vfs))
        assert result.stdout == ""


# ---------------------------------------------------------------------------
# rm
# ---------------------------------------------------------------------------


class TestRm:
    def test_removes_file(self) -> None:
        vfs = _spec_vfs({"home": {"sojourner": {"todelete.txt": "gone"}}})
        cmd = Rm()
        result = cmd.run(["todelete.txt"], _ctx(vfs))
        assert result.exit_code == 0
        assert not vfs.exists(f"{_HOME}/todelete.txt", "/")

    def test_removes_multiple_files(self) -> None:
        vfs = _spec_vfs({"home": {"sojourner": {"a.txt": "a", "b.txt": "b"}}})
        cmd = Rm()
        result = cmd.run(["a.txt", "b.txt"], _ctx(vfs))
        assert result.exit_code == 0
        assert not vfs.exists(f"{_HOME}/a.txt", "/")
        assert not vfs.exists(f"{_HOME}/b.txt", "/")

    def test_removes_directory_with_r(self) -> None:
        vfs = _spec_vfs({"home": {"sojourner": {"mydir": {"child.txt": "c"}}}})
        cmd = Rm()
        result = cmd.run(["-r", "mydir"], _ctx(vfs))
        assert result.exit_code == 0
        assert not vfs.exists(f"{_HOME}/mydir", "/")

    def test_uppercase_R_also_recursive(self) -> None:
        vfs = _spec_vfs({"home": {"sojourner": {"mydir": {"child.txt": "c"}}}})
        cmd = Rm()
        result = cmd.run(["-R", "mydir"], _ctx(vfs))
        assert result.exit_code == 0
        assert not vfs.exists(f"{_HOME}/mydir", "/")

    def test_directory_without_r_is_error(self) -> None:
        vfs = _spec_vfs({"home": {"sojourner": {"mydir": {}}}})
        cmd = Rm()
        result = cmd.run(["mydir"], _ctx(vfs))
        assert result.exit_code != 0
        assert "rm" in result.stderr

    def test_nonexistent_without_f_is_error(self) -> None:
        vfs = _make_vfs()
        cmd = Rm()
        result = cmd.run(["ghost.txt"], _ctx(vfs))
        assert result.exit_code != 0

    def test_f_suppresses_nonexistent_error(self) -> None:
        """-f suppresses 'no such file' errors (coreutils behaviour)."""
        vfs = _make_vfs()
        cmd = Rm()
        result = cmd.run(["-f", "ghost.txt"], _ctx(vfs))
        assert result.exit_code == 0

    def test_f_no_operands_noop(self) -> None:
        """rm -f with no operands is a no-op."""
        vfs = _make_vfs()
        cmd = Rm()
        result = cmd.run(["-f"], _ctx(vfs))
        assert result.exit_code == 0

    def test_missing_operand_without_f(self) -> None:
        vfs = _make_vfs()
        cmd = Rm()
        result = cmd.run([], _ctx(vfs))
        assert result.exit_code == 2

    def test_invalid_flag_is_usage_error(self) -> None:
        vfs = _make_vfs()
        cmd = Rm()
        result = cmd.run(["-Z"], _ctx(vfs))
        assert result.exit_code == 2

    def test_rf_removes_nonempty_directory(self) -> None:
        vfs = _spec_vfs(
            {"home": {"sojourner": {"tree": {"sub": {"deep.txt": "d"}, "top.txt": "t"}}}}
        )
        cmd = Rm()
        result = cmd.run(["-rf", "tree"], _ctx(vfs))
        assert result.exit_code == 0
        assert not vfs.exists(f"{_HOME}/tree", "/")

    def test_stdout_is_empty_on_success(self) -> None:
        vfs = _spec_vfs({"home": {"sojourner": {"del.txt": "x"}}})
        cmd = Rm()
        result = cmd.run(["del.txt"], _ctx(vfs))
        assert result.stdout == ""


# ---------------------------------------------------------------------------
# Pipeline integration through Executor + build_default_registry()
# ---------------------------------------------------------------------------


class TestPipelineIntegration:
    """Smoke-test core commands through the real Executor and registry.

    These tests use only core commands so they are self-contained — other
    command modules are not required to be implemented yet.
    """

    def _make_executor(self) -> tuple[Executor, VFS]:
        registry = build_default_registry()
        vfs = _make_vfs()
        return Executor(registry), vfs

    def test_pwd_via_executor(self) -> None:
        ex, vfs = self._make_executor()
        result = ex.run_line("pwd", _ctx(vfs))
        assert result.exit_code == 0
        assert _HOME in result.stdout

    def test_mkdir_then_ls_via_executor(self) -> None:
        ex, vfs = self._make_executor()
        mkdir_result = ex.run_line("mkdir testdir", _ctx(vfs))
        assert mkdir_result.exit_code == 0
        ls_result = ex.run_line("ls", _ctx(vfs))
        assert "testdir" in ls_result.stdout

    def test_touch_creates_file_listed_by_ls(self) -> None:
        ex, vfs = self._make_executor()
        ex.run_line("touch myfile.txt", _ctx(vfs))
        ls_result = ex.run_line("ls", _ctx(vfs))
        assert "myfile.txt" in ls_result.stdout

    def test_cat_via_redirect_and_pipe(self) -> None:
        """Write a file via VFS, then read it with cat through the executor."""
        ex, vfs = self._make_executor()
        vfs.write_file(f"{_HOME}/data.txt", "/", "pipeline test\n")
        ctx = _ctx(vfs)
        result = ex.run_line("cat data.txt", ctx)
        assert result.exit_code == 0
        assert "pipeline test" in result.stdout

    def test_mkdir_p_via_executor(self) -> None:
        ex, vfs = self._make_executor()
        result = ex.run_line("mkdir -p deep/nested/path", _ctx(vfs))
        assert result.exit_code == 0
        assert vfs.exists(f"{_HOME}/deep/nested/path", "/")

    def test_rm_r_removes_tree_via_executor(self) -> None:
        ex, vfs = self._make_executor()
        vfs.mkdir(f"{_HOME}/tree", "/")
        vfs.write_file(f"{_HOME}/tree/leaf.txt", "/", "leaf")
        result = ex.run_line("rm -r tree", _ctx(vfs))
        assert result.exit_code == 0
        assert not vfs.exists(f"{_HOME}/tree", "/")

    def test_cp_then_cat_via_executor(self) -> None:
        ex, vfs = self._make_executor()
        vfs.write_file(f"{_HOME}/original.txt", "/", "hello\n")
        ex.run_line("cp original.txt copy.txt", _ctx(vfs))
        result = ex.run_line("cat copy.txt", _ctx(vfs))
        assert result.stdout == "hello\n"

    def test_mv_via_executor(self) -> None:
        ex, vfs = self._make_executor()
        vfs.write_file(f"{_HOME}/before.txt", "/", "data")
        ex.run_line("mv before.txt after.txt", _ctx(vfs))
        assert vfs.exists(f"{_HOME}/after.txt", "/")
        assert not vfs.exists(f"{_HOME}/before.txt", "/")

    def test_ls_pipe_to_cat(self) -> None:
        """ls | cat should pass ls stdout as cat's stdin (cat with no args passes through)."""
        ex, vfs = self._make_executor()
        vfs.write_file(f"{_HOME}/alpha.txt", "/", "a")
        vfs.write_file(f"{_HOME}/beta.txt", "/", "b")
        result = ex.run_line("ls | cat", _ctx(vfs))
        assert result.exit_code == 0
        assert "alpha.txt" in result.stdout
        assert "beta.txt" in result.stdout
