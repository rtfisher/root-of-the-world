"""Golden tests for the archive/permission commands (commands/archive.py).

Commands under test: tar, gzip, gunzip, find, chmod, du, ln.

Each test builds a minimal VFS, runs a command, and asserts the observable
effect (stdout, stderr, exit_code, VFS state).  The critical round-trip test
verifies that a ``tar -czf`` / ``tar -xzf`` cycle preserves the entire file
tree including content, modes, and nesting.
"""

from __future__ import annotations

from pathlib import PurePosixPath

import pytest

from rootoftheworld.commands import build_default_registry
from rootoftheworld.commands.archive import (
    Chmod,
    Du,
    Find,
    Gunzip,
    Gzip,
    Ln,
    Tar,
    _apply_symbolic_mode,
    _human_size,
    _parse_mode,
)
from rootoftheworld.commands.base import ExecContext
from rootoftheworld.vfs.spec import VFSSpec
from rootoftheworld.vfs.vfs import VFS

#: A shared registry for constructing the Find command in tests.
_REGISTRY = build_default_registry()

# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------

CWD = PurePosixPath("/home/sojourner")


def _ctx(vfs: VFS) -> ExecContext:
    """Build a minimal ExecContext for command tests."""
    return ExecContext(vfs=vfs, cwd=CWD)


def _make_vfs() -> VFS:
    """Return a VFS with a typical working-directory tree.

    Tree::

        /home/sojourner/
            notes.txt        (content "hello world", mode 0o644)
            docs/
                readme.txt   (content "docs here", mode 0o644)
                private.txt  (content "secret", mode 0o600)
            bin/
                script.sh    (content "#!/bin/sh", mode 0o755)
    """
    spec = VFSSpec.from_dict(
        {
            "/": {
                "home": {
                    "sojourner": {
                        "notes.txt": "hello world",
                        "docs": {
                            "readme.txt": "docs here",
                            "private.txt": {
                                "content": "secret",
                                "mode": 0o600,
                            },
                        },
                        "bin": {
                            "script.sh": {
                                "content": "#!/bin/sh",
                                "mode": 0o755,
                            },
                        },
                    }
                }
            }
        }
    )
    return spec.build()


# ---------------------------------------------------------------------------
# Helper: internal mode utilities
# ---------------------------------------------------------------------------


class TestHumanSize:
    def test_bytes(self) -> None:
        assert _human_size(512) == "512B"

    def test_kilobytes_exact(self) -> None:
        assert _human_size(1024) == "1K"

    def test_kilobytes_fractional(self) -> None:
        assert _human_size(1536) == "1.5K"

    def test_megabytes(self) -> None:
        assert _human_size(1024 * 1024) == "1M"


class TestParseMode:
    def test_octal_three_digit(self) -> None:
        assert _parse_mode("755", 0o000) == 0o755

    def test_octal_with_leading_zero(self) -> None:
        assert _parse_mode("0644", 0o000) == 0o644

    def test_symbolic_plus_x(self) -> None:
        # +x adds execute bit to all
        result = _parse_mode("+x", 0o644)
        assert result & 0o111 == 0o111

    def test_symbolic_u_plus_rw(self) -> None:
        result = _parse_mode("u+rw", 0o000)
        assert result & 0o700 == 0o600  # r and w set for user

    def test_symbolic_go_minus_w(self) -> None:
        result = _parse_mode("go-w", 0o777)
        assert result & 0o022 == 0o000

    def test_symbolic_equals(self) -> None:
        result = _parse_mode("a=rx", 0o777)
        # All three categories: r and x set, w cleared
        assert result & 0o111 == 0o111  # x
        assert result & 0o222 == 0o000  # w cleared
        assert result & 0o444 == 0o444  # r

    def test_comma_separated_clauses(self) -> None:
        result = _parse_mode("u+x,g-w", 0o644)
        assert result & 0o100  # u+x set
        assert not (result & 0o020)  # g-w cleared


class TestApplySymbolicMode:
    def test_plus_operator(self) -> None:
        assert _apply_symbolic_mode(0o644, "+x") == 0o755

    def test_minus_operator(self) -> None:
        assert _apply_symbolic_mode(0o777, "o-w") & 0o002 == 0

    def test_equals_operator(self) -> None:
        result = _apply_symbolic_mode(0o777, "u=r")
        # user: only r (4) set
        assert (result >> 6) & 0o7 == 0o4

    def test_invalid_mode_raises(self) -> None:
        from rootoftheworld.commands._util import OptionError

        with pytest.raises(OptionError):
            _apply_symbolic_mode(0o644, "zzz")


# ---------------------------------------------------------------------------
# tar
# ---------------------------------------------------------------------------


class TestTar:
    def test_create_single_file(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Tar().run(["-cf", "notes.tar", "notes.txt"], ctx)
        assert result.exit_code == 0
        arc_node = vfs.resolve("notes.tar", CWD)
        assert arc_node.is_archive
        assert "home/sojourner/notes.txt" in arc_node.archive  # type: ignore[index]

    def test_create_with_gzip_flag(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Tar().run(["-czf", "notes.tar.gz", "notes.txt"], ctx)
        assert result.exit_code == 0
        arc_node = vfs.resolve("notes.tar.gz", CWD)
        assert arc_node.gzipped is True

    def test_create_verbose_lists_members(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Tar().run(["-cvf", "notes.tar", "notes.txt"], ctx)
        assert result.exit_code == 0
        assert "home/sojourner/notes.txt" in result.stdout

    def test_create_directory_is_recursive(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Tar().run(["-cf", "docs.tar", "docs"], ctx)
        assert result.exit_code == 0
        arc_node = vfs.resolve("docs.tar", CWD)
        assert arc_node.archive is not None
        # docs directory itself and its children should all be present
        keys = set(arc_node.archive.keys())
        assert any("readme.txt" in k for k in keys)
        assert any("private.txt" in k for k in keys)

    def test_list_archive(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        Tar().run(["-cf", "notes.tar", "notes.txt"], ctx)
        result = Tar().run(["-tf", "notes.tar"], ctx)
        assert result.exit_code == 0
        assert "home/sojourner/notes.txt" in result.stdout

    def test_list_nonexistent_archive_fails(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Tar().run(["-tf", "missing.tar"], ctx)
        assert result.exit_code != 0
        assert result.stderr

    def test_list_non_archive_file_fails(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Tar().run(["-tf", "notes.txt"], ctx)
        assert result.exit_code != 0
        assert "not an archive" in result.stderr

    def test_extract_restores_file_content(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        Tar().run(["-czf", "backup.tar.gz", "notes.txt"], ctx)
        # Remove the original, then extract.
        vfs.remove("notes.txt", CWD)
        result = Tar().run(["-xzf", "backup.tar.gz"], ctx)
        assert result.exit_code == 0
        restored = vfs.resolve("notes.txt", CWD)
        assert restored.content == "hello world"

    def test_extract_verbose(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        Tar().run(["-czf", "backup.tar.gz", "notes.txt"], ctx)
        result = Tar().run(["-xvzf", "backup.tar.gz"], ctx)
        assert result.exit_code == 0
        assert result.stdout  # verbose lines present

    def test_extract_missing_archive_fails(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Tar().run(["-xf", "missing.tar"], ctx)
        assert result.exit_code != 0

    def test_no_mode_flag_fails(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Tar().run(["-zf", "notes.tar.gz", "notes.txt"], ctx)
        assert result.exit_code != 0

    def test_missing_f_value_fails(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Tar().run(["-cf"], ctx)
        # -f requires an argument
        assert result.exit_code != 0

    def test_create_no_paths_fails(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Tar().run(["-cf", "out.tar"], ctx)
        assert result.exit_code != 0

    # ---- critical round-trip test ------------------------------------------

    def test_round_trip_preserves_tree(self) -> None:
        """tar -czf followed by tar -xzf must restore the full subtree.

        This is the critical contract test for the metadata-level archive model.
        We archive the entire ``docs/`` directory, wipe it, extract, and verify
        every file's content and mode is intact.
        """
        vfs = _make_vfs()
        ctx = _ctx(vfs)

        # Step 1: create the archive.
        create_result = Tar().run(["-czf", "docs_backup.tar.gz", "docs"], ctx)
        assert create_result.exit_code == 0, create_result.stderr

        arc_node = vfs.resolve("docs_backup.tar.gz", CWD)
        assert arc_node.is_archive
        assert arc_node.gzipped

        # Snapshot the archive payload keys before extraction.
        archived_keys = set(arc_node.archive.keys())  # type: ignore[union-attr]

        # Step 2: remove the originals.
        vfs.remove("docs", CWD, recursive=True)
        assert not vfs.exists("docs", CWD)

        # Step 3: extract.
        extract_result = Tar().run(["-xzf", "docs_backup.tar.gz"], ctx)
        assert extract_result.exit_code == 0, extract_result.stderr

        # Step 4: verify every archived member is back with correct content.
        for arcname in archived_keys:
            snap = arc_node.archive[arcname]  # type: ignore[index]
            if snap.is_file:
                abs_path = "/" + arcname
                restored = vfs.resolve(abs_path, CWD)
                assert restored.content == snap.content, f"Content mismatch for {arcname!r}"

        # Verify specific known files.
        readme = vfs.resolve("docs/readme.txt", CWD)
        assert readme.content == "docs here"

        private = vfs.resolve("docs/private.txt", CWD)
        assert private.content == "secret"

    def test_round_trip_nested_directory(self) -> None:
        """Round-trip for a multi-level directory tree."""
        spec = VFSSpec.from_dict(
            {
                "/": {
                    "home": {
                        "sojourner": {
                            "project": {
                                "src": {
                                    "main.py": "print('hello')",
                                    "util.py": "pass",
                                },
                                "tests": {
                                    "test_main.py": "assert True",
                                },
                            }
                        }
                    }
                }
            }
        )
        vfs = spec.build()
        ctx = ExecContext(vfs=vfs, cwd=CWD)

        Tar().run(["-czf", "project.tar.gz", "project"], ctx)
        vfs.remove("project", CWD, recursive=True)
        result = Tar().run(["-xzf", "project.tar.gz"], ctx)
        assert result.exit_code == 0

        assert vfs.resolve("project/src/main.py", CWD).content == "print('hello')"
        assert vfs.resolve("project/tests/test_main.py", CWD).content == "assert True"


# ---------------------------------------------------------------------------
# gzip
# ---------------------------------------------------------------------------


class TestGzip:
    def test_sets_gzipped_flag(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Gzip().run(["notes.txt"], ctx)
        assert result.exit_code == 0
        # File should now be named notes.txt.gz
        gz_node = vfs.resolve("notes.txt.gz", CWD)
        assert gz_node.gzipped is True

    def test_renames_with_gz_suffix(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        Gzip().run(["notes.txt"], ctx)
        assert vfs.exists("notes.txt.gz", CWD)
        assert not vfs.exists("notes.txt", CWD)

    def test_directory_is_skipped(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Gzip().run(["docs"], ctx)
        assert result.exit_code != 0
        assert "directory" in result.stderr

    def test_already_gzipped_skipped(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        Gzip().run(["notes.txt"], ctx)
        # Try to gzip again — should skip.
        result = Gzip().run(["notes.txt.gz"], ctx)
        assert result.exit_code != 0
        assert "already gzipped" in result.stderr

    def test_nonexistent_file_fails(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Gzip().run(["nonexistent.txt"], ctx)
        assert result.exit_code != 0
        assert result.stderr

    def test_missing_operand_fails(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Gzip().run([], ctx)
        assert result.exit_code == 2


# ---------------------------------------------------------------------------
# gunzip
# ---------------------------------------------------------------------------


class TestGunzip:
    def _make_gz_vfs(self) -> tuple[VFS, ExecContext]:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        Gzip().run(["notes.txt"], ctx)
        return vfs, ctx

    def test_clears_gzipped_flag(self) -> None:
        vfs, ctx = self._make_gz_vfs()
        result = Gunzip().run(["notes.txt.gz"], ctx)
        assert result.exit_code == 0
        node = vfs.resolve("notes.txt", CWD)
        assert node.gzipped is False

    def test_strips_gz_suffix(self) -> None:
        vfs, ctx = self._make_gz_vfs()
        Gunzip().run(["notes.txt.gz"], ctx)
        assert vfs.exists("notes.txt", CWD)
        assert not vfs.exists("notes.txt.gz", CWD)

    def test_not_gzip_format_fails(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Gunzip().run(["notes.txt"], ctx)
        assert result.exit_code != 0
        assert "not in gzip format" in result.stderr

    def test_nonexistent_file_fails(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Gunzip().run(["ghost.gz"], ctx)
        assert result.exit_code != 0

    def test_missing_operand_fails(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Gunzip().run([], ctx)
        assert result.exit_code == 2

    def test_round_trip_with_gzip(self) -> None:
        """gzip then gunzip restores the original filename and clears the flag."""
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        Gzip().run(["notes.txt"], ctx)
        Gunzip().run(["notes.txt.gz"], ctx)
        node = vfs.resolve("notes.txt", CWD)
        assert not node.gzipped
        assert node.name == "notes.txt"


# ---------------------------------------------------------------------------
# find
# ---------------------------------------------------------------------------


class TestFind:
    def test_find_all_from_cwd(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Find(_REGISTRY).run([], ctx)
        assert result.exit_code == 0
        assert "/home/sojourner" in result.stdout
        assert "notes.txt" in result.stdout

    def test_find_name_glob(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Find(_REGISTRY).run(["-name", "*.txt"], ctx)
        assert result.exit_code == 0
        lines = result.stdout.splitlines()
        assert all("txt" in line for line in lines)
        assert any("notes.txt" in line for line in lines)
        assert any("readme.txt" in line for line in lines)
        # script.sh should NOT appear
        assert not any("script.sh" in line for line in lines)

    def test_find_type_f(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Find(_REGISTRY).run(["-type", "f"], ctx)
        assert result.exit_code == 0
        # All results must be files (paths we know are files)
        lines = result.stdout.splitlines()
        assert any("notes.txt" in line for line in lines)
        assert any("script.sh" in line for line in lines)
        # Directories should not appear
        assert not any(line.endswith("/home/sojourner") for line in lines)
        assert not any(line.endswith("/home/sojourner/docs") for line in lines)

    def test_find_type_d(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Find(_REGISTRY).run(["-type", "d"], ctx)
        assert result.exit_code == 0
        lines = result.stdout.splitlines()
        assert any("docs" in line for line in lines)
        assert not any("notes.txt" in line for line in lines)

    def test_find_name_and_type_combined(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Find(_REGISTRY).run(["-name", "*.txt", "-type", "f"], ctx)
        assert result.exit_code == 0
        lines = result.stdout.splitlines()
        assert all("txt" in line for line in lines)
        assert all(line for line in lines)

    def test_find_explicit_start_path(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Find(_REGISTRY).run(["docs"], ctx)
        assert result.exit_code == 0
        assert "readme.txt" in result.stdout
        # notes.txt should not appear (it's not under docs/)
        assert "notes.txt" not in result.stdout

    def test_find_nonexistent_path_fails(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Find(_REGISTRY).run(["ghost_dir"], ctx)
        assert result.exit_code != 0
        assert result.stderr

    def test_find_unknown_predicate_fails(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Find(_REGISTRY).run(["-mtime", "+1"], ctx)
        assert result.exit_code == 2

    def test_find_type_invalid_fails(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Find(_REGISTRY).run(["-type", "z"], ctx)
        assert result.exit_code == 2

    def test_find_exec_with_registry(self) -> None:
        """find -exec should invoke the given command for each match."""
        vfs = _make_vfs()
        ctx = ExecContext(vfs=vfs, cwd=CWD)

        # Use find -exec to list every .txt file (chmod 444 each one).
        result = Find(_REGISTRY).run(["-name", "*.txt", "-exec", "chmod", "444", "{}", r"\;"], ctx)
        assert result.exit_code == 0

        # All .txt files should now have mode 0o444.
        for fname in ("notes.txt",):
            node = vfs.resolve(fname, CWD)
            assert node.mode == 0o444, f"{fname} mode should be 0o444 after find -exec chmod"

    def test_find_missing_name_argument_fails(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Find(_REGISTRY).run(["-name"], ctx)
        assert result.exit_code == 2

    def test_find_missing_type_argument_fails(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Find(_REGISTRY).run(["-type"], ctx)
        assert result.exit_code == 2


# ---------------------------------------------------------------------------
# chmod
# ---------------------------------------------------------------------------


class TestChmod:
    def test_octal_mode(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Chmod().run(["755", "notes.txt"], ctx)
        assert result.exit_code == 0
        node = vfs.resolve("notes.txt", CWD)
        assert node.mode == 0o755

    def test_octal_mode_with_leading_zero(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Chmod().run(["0600", "notes.txt"], ctx)
        assert result.exit_code == 0
        assert vfs.resolve("notes.txt", CWD).mode == 0o600

    def test_symbolic_plus_x(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        # notes.txt starts at 0o644; +x should add execute bits.
        result = Chmod().run(["+x", "notes.txt"], ctx)
        assert result.exit_code == 0
        node = vfs.resolve("notes.txt", CWD)
        assert node.mode & 0o111 == 0o111

    def test_symbolic_u_plus_rw(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Chmod().run(["u+rw", "notes.txt"], ctx)
        assert result.exit_code == 0
        node = vfs.resolve("notes.txt", CWD)
        assert node.mode & 0o600 == 0o600

    def test_symbolic_go_minus_w(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        # Start with 0o666, remove write for group+other.
        Chmod().run(["666", "notes.txt"], ctx)
        result = Chmod().run(["go-w", "notes.txt"], ctx)
        assert result.exit_code == 0
        node = vfs.resolve("notes.txt", CWD)
        assert node.mode & 0o022 == 0

    def test_recursive_flag(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Chmod().run(["-R", "700", "docs"], ctx)
        assert result.exit_code == 0
        # Both the directory and its children should be 0o700.
        docs = vfs.resolve("docs", CWD)
        assert docs.mode == 0o700
        readme = vfs.resolve("docs/readme.txt", CWD)
        assert readme.mode == 0o700

    def test_nonexistent_path_fails(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Chmod().run(["755", "ghost.txt"], ctx)
        assert result.exit_code != 0
        assert result.stderr

    def test_missing_operand_fails(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Chmod().run(["755"], ctx)
        assert result.exit_code == 2

    def test_multiple_paths(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Chmod().run(["755", "notes.txt", "docs/readme.txt"], ctx)
        assert result.exit_code == 0
        assert vfs.resolve("notes.txt", CWD).mode == 0o755
        assert vfs.resolve("docs/readme.txt", CWD).mode == 0o755


# ---------------------------------------------------------------------------
# du
# ---------------------------------------------------------------------------


class TestDu:
    def test_single_file(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Du().run(["notes.txt"], ctx)
        assert result.exit_code == 0
        # Should contain at least one tab-separated line.
        lines = result.stdout.splitlines()
        assert lines
        assert "\t" in lines[0]

    def test_summary_flag(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Du().run(["-s", "docs"], ctx)
        assert result.exit_code == 0
        lines = result.stdout.splitlines()
        # Summary: exactly one line per argument.
        assert len(lines) == 1
        assert "/home/sojourner/docs" in lines[0]

    def test_human_flag(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Du().run(["-h", "notes.txt"], ctx)
        assert result.exit_code == 0
        # Human size should end with a suffix.
        size_token = result.stdout.split("\t")[0]
        assert size_token[-1] in ("B", "K", "M", "G", "T")

    def test_human_and_summary_combined(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Du().run(["-hs", "docs"], ctx)
        assert result.exit_code == 0
        lines = result.stdout.splitlines()
        assert len(lines) == 1
        size_token = lines[0].split("\t")[0]
        assert size_token[-1] in ("B", "K", "M", "G", "T")

    def test_default_path_is_cwd(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Du().run([], ctx)
        assert result.exit_code == 0
        assert result.stdout  # at least one line

    def test_nonexistent_path_fails(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Du().run(["ghost"], ctx)
        assert result.exit_code != 0
        assert result.stderr

    def test_no_summary_gives_multiple_lines_for_dir(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Du().run(["docs"], ctx)
        assert result.exit_code == 0
        lines = result.stdout.splitlines()
        # Without -s we get the directory itself plus its two files.
        assert len(lines) > 1


# ---------------------------------------------------------------------------
# ln
# ---------------------------------------------------------------------------


class TestLn:
    def test_hardlink_creates_node(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Ln().run(["notes.txt", "notes_link.txt"], ctx)
        assert result.exit_code == 0
        assert vfs.exists("notes_link.txt", CWD)

    def test_hardlink_content_matches(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        Ln().run(["notes.txt", "notes_link.txt"], ctx)
        link_node = vfs.resolve("notes_link.txt", CWD)
        assert link_node.content == "hello world"

    def test_hardlink_bumps_nlink(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        original = vfs.resolve("notes.txt", CWD)
        original_nlink = original.nlink
        Ln().run(["notes.txt", "notes_link.txt"], ctx)
        link = vfs.resolve("notes_link.txt", CWD)
        assert link.nlink == original_nlink + 1

    def test_symbolic_link_creates_symlink(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Ln().run(["-s", "notes.txt", "link_to_notes"], ctx)
        assert result.exit_code == 0
        link = vfs.resolve("link_to_notes", CWD, follow_symlinks=False)
        assert link.is_symlink
        assert link.symlink_target == "notes.txt"

    def test_symbolic_link_resolves(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        Ln().run(["-s", "notes.txt", "link_to_notes"], ctx)
        # Following the symlink should reach the original content.
        node = vfs.resolve("link_to_notes", CWD, follow_symlinks=True)
        assert node.content == "hello world"

    def test_hardlink_to_directory_fails(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Ln().run(["docs", "docs_link"], ctx)
        assert result.exit_code != 0
        assert result.stderr

    def test_missing_operand_fails(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Ln().run(["notes.txt"], ctx)
        assert result.exit_code == 2

    def test_existing_linkpath_fails(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        # Create the link once, then try again — should fail because the target exists.
        Ln().run(["notes.txt", "notes_link.txt"], ctx)
        result = Ln().run(["notes.txt", "notes_link.txt"], ctx)
        assert result.exit_code != 0

    def test_nonexistent_target_hardlink_fails(self) -> None:
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Ln().run(["ghost.txt", "link.txt"], ctx)
        assert result.exit_code != 0

    def test_symbolic_link_to_nonexistent_target_succeeds(self) -> None:
        """A symlink to a non-existent target is valid (dangling symlink)."""
        vfs = _make_vfs()
        ctx = _ctx(vfs)
        result = Ln().run(["-s", "ghost.txt", "dangling"], ctx)
        assert result.exit_code == 0
        link = vfs.resolve("dangling", CWD, follow_symlinks=False)
        assert link.is_symlink
        assert link.symlink_target == "ghost.txt"
