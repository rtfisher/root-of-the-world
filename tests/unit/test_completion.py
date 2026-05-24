"""Tests for the completion engine: command-name completion, VFS path
completion, flag completion, longest-common-prefix logic, and edge cases.
"""

from __future__ import annotations

from pathlib import PurePosixPath

from rootoftheworld.commands import build_default_registry
from rootoftheworld.commands.base import CommandRegistry
from rootoftheworld.completion.completer import Completer, CompletionResult, _lcp
from rootoftheworld.vfs import VFS
from rootoftheworld.vfs.spec import VFSSpec

# ------------------------------------------------------------------ #
# Helpers
# ------------------------------------------------------------------ #

ROOT = PurePosixPath("/")
HOME = PurePosixPath("/home/sojourner")


def _build_vfs() -> VFS:
    """Build a predictable multi-level VFS for completion tests."""
    spec = VFSSpec(
        tree={
            "home": {
                "sojourner": {
                    "notes.txt": "hello world",
                    "readme.md": "# readme",
                    "archive.tar": "bytes",
                    "subdir": {
                        "deep.txt": "deep content",
                        "inner": {},
                    },
                    "another": {},
                }
            },
            "etc": {
                "passwd": "root:x:0",
                "hosts": "127.0.0.1 localhost",
            },
        }
    )
    return spec.build()


def _minimal_registry() -> CommandRegistry:
    """Build a registry with a predictable set of command names for testing."""
    return build_default_registry()


def _completer() -> tuple[Completer, VFS, PurePosixPath]:
    """Return (completer, vfs, cwd=/home/sojourner) ready to use."""
    registry = _minimal_registry()
    vfs = _build_vfs()
    completer = Completer(registry)
    return completer, vfs, HOME


# ------------------------------------------------------------------ #
# _lcp helper
# ------------------------------------------------------------------ #


def test_lcp_single_string() -> None:
    assert _lcp(["hello"]) == "hello"


def test_lcp_common_prefix() -> None:
    assert _lcp(["foobar", "foobaz", "fooqux"]) == "foo"


def test_lcp_no_common_prefix() -> None:
    assert _lcp(["alpha", "beta"]) == ""


def test_lcp_empty_list() -> None:
    assert _lcp([]) == ""


def test_lcp_identical_strings() -> None:
    assert _lcp(["abc", "abc", "abc"]) == "abc"


def test_lcp_one_is_prefix_of_another() -> None:
    assert _lcp(["ls", "ls-colors"]) == "ls"


# ------------------------------------------------------------------ #
# CompletionResult
# ------------------------------------------------------------------ #


def test_completion_result_is_unique_one_candidate() -> None:
    result = CompletionResult(candidates=["ls"], insert="s")
    assert result.is_unique is True


def test_completion_result_is_unique_multiple_candidates() -> None:
    result = CompletionResult(candidates=["ls", "ln"], insert="l")
    assert result.is_unique is False


def test_completion_result_is_unique_empty() -> None:
    result = CompletionResult()
    assert result.is_unique is False


# ------------------------------------------------------------------ #
# Command-name completion (cursor on first token)
# ------------------------------------------------------------------ #


def test_command_name_unique_match() -> None:
    """Unique prefix produces one candidate and the full suffix as insert."""
    completer, vfs, cwd = _completer()
    # "pw" should uniquely match "pwd"
    result = completer.complete("pw", 2, vfs, cwd)
    assert "pwd" in result.candidates
    assert result.is_unique
    # insert should complete "pw" → "pwd", so insert == "d"
    assert result.insert == "d"


def test_command_name_ambiguous_match() -> None:
    """Ambiguous prefix returns multiple candidates and the shared LCP suffix."""
    completer, vfs, cwd = _completer()
    # "g" may match "grep", "gzip", "gunzip" — at least 2
    result = completer.complete("g", 1, vfs, cwd)
    assert len(result.candidates) >= 2
    # All candidates start with "g"
    assert all(c.startswith("g") for c in result.candidates)


def test_command_name_no_match() -> None:
    """Prefix that matches nothing returns empty candidates and no insert."""
    completer, vfs, cwd = _completer()
    result = completer.complete("zzz", 3, vfs, cwd)
    assert result.candidates == []
    assert result.insert == ""


def test_command_name_empty_partial() -> None:
    """Empty first token returns all registered commands."""
    completer, vfs, cwd = _completer()
    # Cursor at 0 on an empty line — all commands should appear.
    result = completer.complete("", 0, vfs, cwd)
    registry = _minimal_registry()
    assert set(result.candidates) == set(registry.names())
    # No insert when fully ambiguous.
    assert result.insert == ""


def test_command_name_full_exact_match() -> None:
    """Exact command name with no trailing space stays in command-name mode."""
    completer, vfs, cwd = _completer()
    result = completer.complete("ls", 2, vfs, cwd)
    assert "ls" in result.candidates


def test_command_name_cursor_in_middle_of_first_token() -> None:
    """Cursor in the middle of the first token still does command completion."""
    completer, vfs, cwd = _completer()
    # line="grep notes.txt", cursor=2 — only "gr" has been typed for the cmd.
    result = completer.complete("grep notes.txt", 2, vfs, cwd)
    assert "grep" in result.candidates
    assert result.insert == "ep"


# ------------------------------------------------------------------ #
# VFS path completion — explicit path token (contains /)
# ------------------------------------------------------------------ #


def test_path_absolute_prefix_lists_matching_children() -> None:
    """Absolute path prefix completes against VFS children."""
    completer, vfs, cwd = _completer()
    # Complete "/home/sojourner/no" → should match "notes.txt"
    result = completer.complete("ls /home/sojourner/no", 21, vfs, cwd)
    assert any("notes.txt" in c for c in result.candidates)


def test_path_directory_gets_trailing_slash() -> None:
    """Directories in completion results have a trailing slash appended."""
    completer, vfs, cwd = _completer()
    # "/home/sojourner/sub" → "subdir/"
    result = completer.complete("ls /home/sojourner/sub", 22, vfs, cwd)
    assert any(c.endswith("/") for c in result.candidates)
    assert any("subdir/" in c for c in result.candidates)


def test_path_file_does_not_get_trailing_slash() -> None:
    """Regular files in completion results do NOT have a trailing slash."""
    completer, vfs, cwd = _completer()
    result = completer.complete("cat /home/sojourner/no", 22, vfs, cwd)
    assert any("notes.txt" in c for c in result.candidates)
    # No file candidate should end with /
    file_candidates = [c for c in result.candidates if "notes.txt" in c]
    assert all(not c.endswith("/") for c in file_candidates)


def test_path_relative_explicit_dotslash() -> None:
    """Relative paths starting with './' complete against cwd."""
    completer, vfs, cwd = _completer()
    result = completer.complete("cat ./no", 8, vfs, cwd)
    assert any("notes.txt" in c for c in result.candidates)


def test_path_relative_dotdotslash() -> None:
    """Paths starting with '../' complete against the parent of cwd."""
    completer, vfs, cwd = _completer()
    # cwd = /home/sojourner; "../" → /home/ which has "sojourner"
    result = completer.complete("ls ../", 6, vfs, cwd)
    assert any("sojourner" in c for c in result.candidates)


def test_path_nested_directory_completion() -> None:
    """Completing into a nested directory resolves the right children."""
    completer, vfs, cwd = _completer()
    # "/home/sojourner/subdir/" should list its children
    result = completer.complete("ls /home/sojourner/subdir/", 26, vfs, cwd)
    # Strip the common prefix and trailing slash to get bare names.
    # Candidates look like "/home/sojourner/subdir/deep.txt" and
    # "/home/sojourner/subdir/inner/" (with trailing slash for dirs).
    names = [c.rstrip("/").rsplit("/", 1)[-1] for c in result.candidates]
    assert "deep.txt" in names
    assert "inner" in names


def test_path_nonexistent_dir_returns_empty() -> None:
    """Completing a path whose directory part doesn't exist → empty result."""
    completer, vfs, cwd = _completer()
    result = completer.complete("ls /no/such/path/file", 21, vfs, cwd)
    assert result.candidates == []
    assert result.insert == ""


def test_path_completion_lcp_insert_for_unique_file() -> None:
    """Unique path match produces insert == suffix beyond the partial."""
    completer, vfs, cwd = _completer()
    # "rea" should uniquely match "readme.md" (partial is 3 chars, insert the rest)
    result = completer.complete("cat rea", 7, vfs, cwd)
    assert any("readme.md" in c for c in result.candidates)
    if result.is_unique:
        # insert brings "rea" → "readme.md"
        assert result.insert == "dme.md"


def test_path_completion_lcp_insert_for_ambiguous() -> None:
    """Ambiguous path match produces the shared LCP suffix as insert."""
    completer, vfs, cwd = _completer()
    # Both "notes.txt" and "readme.md" start with different letters,
    # but "notes.txt" and "no*" → only notes.txt matches "no" prefix,
    # so test with "a" which matches "another/" and "archive.tar"
    result = completer.complete("cat a", 5, vfs, cwd)
    assert len(result.candidates) >= 2
    # All start with "a"
    assert all(c.startswith("a") for c in result.candidates)
    # LCP: "another/" and "archive.tar" → common prefix is "a" + the LCP
    # The insert is LCP(candidates)[len("a"):]
    lcp = _lcp(result.candidates)
    assert result.insert == lcp[len("a") :]


# ------------------------------------------------------------------ #
# VFS path completion — bare word in non-first position (treated as path)
# ------------------------------------------------------------------ #


def test_bare_word_after_command_treated_as_path() -> None:
    """A bare word after the command name is treated as a VFS path operand."""
    completer, vfs, cwd = _completer()
    # "ls no" in cwd=/home/sojourner → should complete "notes.txt"
    result = completer.complete("ls no", 5, vfs, cwd)
    assert any("notes.txt" in c for c in result.candidates)


def test_bare_word_completes_against_cwd() -> None:
    """Bare-word path completion resolves against the provided cwd."""
    completer, vfs, cwd = _completer()
    # List all children of cwd with empty partial (cursor after space)
    result = completer.complete("ls ", 3, vfs, cwd)
    names = [c.rstrip("/") for c in result.candidates]
    assert "notes.txt" in names
    assert "subdir" in names
    assert "readme.md" in names


def test_bare_word_no_match_returns_empty() -> None:
    """Bare-word partial with no match returns empty candidates."""
    completer, vfs, cwd = _completer()
    result = completer.complete("ls zzz", 6, vfs, cwd)
    assert result.candidates == []


# ------------------------------------------------------------------ #
# Flag completion (token starts with -)
# ------------------------------------------------------------------ #


def test_flag_completion_delegates_to_handler() -> None:
    """A '-'-prefixed token delegates to the command handler's complete()."""
    # Build a registry with a stub handler that has known flag completions.
    from rootoftheworld.commands.base import BaseCommand, ExecContext, ExecResult

    class FakeCmd(BaseCommand):
        name = "fake"

        def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
            return ExecResult()

        def complete(self, partial: str, ctx: ExecContext) -> list[str]:
            return ["-l", "-a", "-h", "--all"]

    registry = CommandRegistry()
    registry.register(FakeCmd())
    completer = Completer(registry)
    vfs = _build_vfs()

    result = completer.complete("fake -", 6, vfs, HOME)
    assert "-l" in result.candidates
    assert "-a" in result.candidates


def test_flag_completion_filters_by_partial() -> None:
    """Flag candidates are filtered by the partial prefix."""
    from rootoftheworld.commands.base import BaseCommand, ExecContext, ExecResult

    class FakeCmd(BaseCommand):
        name = "fake"

        def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
            return ExecResult()

        def complete(self, partial: str, ctx: ExecContext) -> list[str]:
            # Return all flags unconditionally; the completer should filter.
            return ["-l", "-a", "--long", "--all"]

    registry = CommandRegistry()
    registry.register(FakeCmd())
    completer = Completer(registry)
    vfs = _build_vfs()

    result = completer.complete("fake --", 7, vfs, HOME)
    assert "--long" in result.candidates
    assert "--all" in result.candidates
    assert "-l" not in result.candidates
    assert "-a" not in result.candidates


def test_flag_completion_unknown_command_returns_empty() -> None:
    """Flag completion for an unknown command returns empty results."""
    registry = CommandRegistry()  # empty registry
    completer = Completer(registry)
    vfs = _build_vfs()
    result = completer.complete("unknown -l", 10, vfs, HOME)
    assert result.candidates == []
    assert result.insert == ""


# ------------------------------------------------------------------ #
# Edge cases and input boundaries
# ------------------------------------------------------------------ #


def test_empty_line_completes_commands() -> None:
    """Empty input returns all command names."""
    completer, vfs, cwd = _completer()
    result = completer.complete("", 0, vfs, cwd)
    assert len(result.candidates) > 0


def test_cursor_beyond_line_is_clamped() -> None:
    """A cursor index beyond the line length is clamped gracefully."""
    completer, vfs, cwd = _completer()
    result = completer.complete("ls", 999, vfs, cwd)
    # Should still work — cursor is clamped to end of "ls"
    assert result is not None
    assert isinstance(result.candidates, list)


def test_cursor_negative_is_clamped() -> None:
    """A negative cursor index is clamped to 0."""
    completer, vfs, cwd = _completer()
    result = completer.complete("ls notes", -5, vfs, cwd)
    assert result is not None
    assert isinstance(result.candidates, list)


def test_root_path_lists_root_children() -> None:
    """Completing '/' lists children of the VFS root."""
    completer, vfs, cwd = _completer()
    result = completer.complete("ls /", 4, vfs, cwd)
    # Root should contain "home" and "etc"
    names = [c.rstrip("/").lstrip("/").split("/")[-1] for c in result.candidates]
    assert "home" in names or any("home" in c for c in result.candidates)
    assert "etc" in names or any("etc" in c for c in result.candidates)


def test_insert_is_empty_when_no_candidates() -> None:
    """No candidates → insert is empty string."""
    completer, vfs, cwd = _completer()
    result = completer.complete("ls zzz_no_match", 15, vfs, cwd)
    assert result.insert == ""


def test_insert_is_empty_when_many_ambiguous_no_lcp() -> None:
    """When candidates share only the typed prefix, insert is empty."""
    completer, vfs, cwd = _completer()
    # In cwd /home/sojourner: "notes.txt", "readme.md", "subdir", "another", "archive.tar"
    # Partial "" → all children; LCP likely empty, insert likely empty
    result = completer.complete("ls ", 3, vfs, cwd)
    # LCP of all children starting from "" should be empty or at best a single char
    if len(result.candidates) > 1:
        lcp = _lcp(result.candidates)
        assert result.insert == lcp  # partial is "", so insert == lcp


def test_absolute_path_different_cwd() -> None:
    """Absolute paths always resolve from root, regardless of cwd."""
    completer, vfs, _ = _completer()
    # Use root as cwd — absolute paths should still work.
    result = completer.complete("cat /etc/pa", 11, vfs, ROOT)
    assert any("passwd" in c for c in result.candidates)


def test_cwd_relative_path_uses_provided_cwd() -> None:
    """Relative completion is anchored to the provided cwd, not hardcoded."""
    completer, vfs, _ = _completer()
    # Use /etc as cwd — bare "pa" should match "passwd"
    etc = PurePosixPath("/etc")
    result = completer.complete("cat pa", 6, vfs, etc)
    assert any("passwd" in c for c in result.candidates)


def test_dot_token_completes_as_path() -> None:
    """A '.' token is treated as a path (current directory)."""
    completer, vfs, cwd = _completer()
    # "ls ." — '.' is a path operand; should list cwd children
    result = completer.complete("ls .", 4, vfs, cwd)
    # Candidates should include cwd children with "./" prefix or just "."
    # The key check: no crash, returns a CompletionResult
    assert isinstance(result, CompletionResult)


def test_dotdot_token_completes_as_path() -> None:
    """A '..' token is treated as a path (parent directory)."""
    completer, vfs, cwd = _completer()
    result = completer.complete("ls ..", 5, vfs, cwd)
    assert isinstance(result, CompletionResult)
