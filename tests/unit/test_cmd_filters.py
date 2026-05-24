"""Golden tests for commands/filters.py.

One class per command. Each test exercises:
  - stdin-driven mode (pipeline support)
  - file-operand mode (via VFS)
  - every supported flag and its interaction
  - error paths and exit codes

Pipeline integration tests (filter-only pipelines) are at the bottom.

Coreutils reference: GNU coreutils 8.x on Linux.
"""

from __future__ import annotations

from pathlib import PurePosixPath

from rootoftheworld.commands import build_default_registry
from rootoftheworld.commands.base import (
    EXIT_GENERAL_ERROR,
    EXIT_SUCCESS,
    EXIT_USAGE_ERROR,
    ExecContext,
    ExecResult,
)
from rootoftheworld.commands.filters import Cut, Echo, Grep, Head, Sort, Tail, Uniq, Wc
from rootoftheworld.shell.executor import DEFAULT_HOME, Executor
from rootoftheworld.shell.parser import parse
from rootoftheworld.vfs.vfs import VFS

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

CWD = PurePosixPath(DEFAULT_HOME)


def _vfs_with_home() -> VFS:
    """Return a VFS that contains /home/sojourner (the default cwd)."""
    vfs = VFS()
    vfs.mkdir("/home", "/")
    vfs.mkdir(DEFAULT_HOME, "/")
    return vfs


def _ctx(stdin: str = "", vfs: VFS | None = None) -> ExecContext:
    v = vfs if vfs is not None else _vfs_with_home()
    return ExecContext(vfs=v, cwd=CWD, stdin=stdin)


def _run(cmd_obj: object, args: list[str], stdin: str = "", vfs: VFS | None = None) -> ExecResult:
    """Run a command object directly (bypasses the executor)."""
    return cmd_obj.run(args, _ctx(stdin=stdin, vfs=vfs))  # type: ignore[union-attr]


def _pipe(line: str, *, vfs: VFS | None = None, stdin: str = "") -> ExecResult:
    """Run a shell line through the full Executor with the default registry."""
    v = vfs if vfs is not None else _vfs_with_home()
    registry = build_default_registry()
    executor = Executor(registry)
    ctx = ExecContext(vfs=v, cwd=CWD, stdin=stdin)
    return executor.run_pipeline(parse(line), ctx)


# ---------------------------------------------------------------------------
# grep
# ---------------------------------------------------------------------------


class TestGrep:
    def test_basic_match_stdin(self) -> None:
        result = _run(Grep(), ["foo"], stdin="foo\nbar\nbaz\n")
        assert result.stdout == "foo\n"
        assert result.exit_code == EXIT_SUCCESS

    def test_no_match_exit_1(self) -> None:
        result = _run(Grep(), ["xyz"], stdin="foo\nbar\n")
        assert result.exit_code == 1
        assert result.stdout == ""

    def test_invert_flag(self) -> None:
        result = _run(Grep(), ["-v", "foo"], stdin="foo\nbar\nbaz\n")
        assert result.stdout == "bar\nbaz\n"
        assert result.exit_code == EXIT_SUCCESS

    def test_ignore_case_flag(self) -> None:
        result = _run(Grep(), ["-i", "FOO"], stdin="foo\nFOO\nbar\n")
        assert result.stdout == "foo\nFOO\n"
        assert result.exit_code == EXIT_SUCCESS

    def test_line_number_flag(self) -> None:
        result = _run(Grep(), ["-n", "foo"], stdin="foo\nbar\nfoo\n")
        assert "1:foo" in result.stdout
        assert "3:foo" in result.stdout
        assert result.exit_code == EXIT_SUCCESS

    def test_count_flag(self) -> None:
        result = _run(Grep(), ["-c", "foo"], stdin="foo\nbar\nfoo\n")
        assert result.stdout.strip() == "2"
        assert result.exit_code == EXIT_SUCCESS

    def test_count_zero_exit_1(self) -> None:
        result = _run(Grep(), ["-c", "xyz"], stdin="foo\nbar\n")
        assert result.stdout.strip() == "0"
        assert result.exit_code == 1

    def test_extended_regex_flag(self) -> None:
        result = _run(Grep(), ["-E", "foo|baz"], stdin="foo\nbar\nbaz\n")
        assert result.stdout == "foo\nbaz\n"
        assert result.exit_code == EXIT_SUCCESS

    def test_bre_vs_ere_alternation(self) -> None:
        # BRE: bare | is literal; ERE: bare | is alternation.
        bre = _run(Grep(), ["foo|bar"], stdin="foo\nfoo|bar\nbar\n")
        assert "foo|bar" in bre.stdout
        ere = _run(Grep(), ["-E", "foo|bar"], stdin="foo\nbar\nbaz\n")
        assert "foo" in ere.stdout
        assert "bar" in ere.stdout

    def test_file_operand_mode(self) -> None:
        vfs = _vfs_with_home()
        vfs.write_file(f"{DEFAULT_HOME}/data.txt", "/", "hello\nworld\nhello again\n")
        result = _run(Grep(), ["hello", "data.txt"], vfs=vfs)
        assert "hello" in result.stdout
        assert "world" not in result.stdout
        assert result.exit_code == EXIT_SUCCESS

    def test_file_not_found_returns_error(self) -> None:
        result = _run(Grep(), ["foo", "nonexistent.txt"])
        assert result.exit_code == EXIT_GENERAL_ERROR
        assert result.stderr != ""

    def test_no_args_usage_error(self) -> None:
        result = _run(Grep(), [])
        assert result.exit_code == EXIT_USAGE_ERROR
        assert result.stderr != ""

    def test_combined_i_v_flags(self) -> None:
        # -i -v: case-insensitive invert — skip lines matching FOO (case-insensitive).
        result = _run(Grep(), ["-iv", "FOO"], stdin="foo\nbar\nbaz\n")
        assert "foo" not in result.stdout
        assert "bar" in result.stdout

    def test_empty_input_no_match(self) -> None:
        result = _run(Grep(), ["x"], stdin="")
        assert result.exit_code == 1
        assert result.stdout == ""

    def test_multiline_matches_all_matching(self) -> None:
        result = _run(Grep(), ["a"], stdin="apple\nbanana\ncherry\n")
        assert result.stdout == "apple\nbanana\n"

    def test_count_with_invert(self) -> None:
        # -c -v: count of non-matching lines.
        result = _run(Grep(), ["-cv", "foo"], stdin="foo\nbar\nbaz\n")
        assert result.stdout.strip() == "2"


# ---------------------------------------------------------------------------
# wc
# ---------------------------------------------------------------------------


class TestWc:
    def test_all_counts_stdin(self) -> None:
        # "hello world\n" → 1 line, 2 words, 12 bytes.
        result = _run(Wc(), [], stdin="hello world\n")
        parts = result.stdout.split()
        assert parts == ["1", "2", "12"]
        assert result.exit_code == EXIT_SUCCESS

    def test_lines_only(self) -> None:
        result = _run(Wc(), ["-l"], stdin="a\nb\nc\n")
        assert result.stdout.strip() == "3"

    def test_words_only(self) -> None:
        result = _run(Wc(), ["-w"], stdin="one two three\n")
        assert result.stdout.strip() == "3"

    def test_bytes_only(self) -> None:
        result = _run(Wc(), ["-c"], stdin="abc\n")
        assert result.stdout.strip() == "4"

    def test_empty_input(self) -> None:
        result = _run(Wc(), [], stdin="")
        parts = result.stdout.split()
        assert parts == ["0", "0", "0"]

    def test_file_operand_mode(self) -> None:
        vfs = _vfs_with_home()
        vfs.write_file(f"{DEFAULT_HOME}/counts.txt", "/", "line one\nline two\n")
        result = _run(Wc(), ["counts.txt"], vfs=vfs)
        parts = result.stdout.split()
        assert parts[0] == "2"  # 2 lines

    def test_file_not_found(self) -> None:
        result = _run(Wc(), ["missing.txt"])
        assert result.exit_code == EXIT_GENERAL_ERROR

    def test_column_width_right_justified(self) -> None:
        # coreutils right-justifies counts in 8-wide columns.
        result = _run(Wc(), [], stdin="a\n")
        # All counts should appear in result.stdout with right-justification.
        assert result.stdout.startswith(" ")

    def test_wc_l_only_shows_one_count(self) -> None:
        result = _run(Wc(), ["-l"], stdin="a\nb\n")
        # Only one number should appear.
        assert len(result.stdout.split()) == 1


# ---------------------------------------------------------------------------
# sort
# ---------------------------------------------------------------------------


class TestSort:
    def test_alphabetic_sort_stdin(self) -> None:
        result = _run(Sort(), [], stdin="banana\napple\ncherry\n")
        assert result.stdout == "apple\nbanana\ncherry\n"
        assert result.exit_code == EXIT_SUCCESS

    def test_reverse_flag(self) -> None:
        result = _run(Sort(), ["-r"], stdin="apple\nbanana\ncherry\n")
        assert result.stdout == "cherry\nbanana\napple\n"

    def test_numeric_flag(self) -> None:
        result = _run(Sort(), ["-n"], stdin="10\n2\n20\n1\n")
        assert result.stdout == "1\n2\n10\n20\n"

    def test_numeric_reverse(self) -> None:
        result = _run(Sort(), ["-nr"], stdin="10\n2\n20\n1\n")
        assert result.stdout == "20\n10\n2\n1\n"

    def test_unique_flag(self) -> None:
        result = _run(Sort(), ["-u"], stdin="b\na\nb\nc\na\n")
        assert result.stdout == "a\nb\nc\n"

    def test_unique_preserves_first(self) -> None:
        result = _run(Sort(), ["-u"], stdin="foo\nfoo\nbar\n")
        lines = result.stdout.splitlines()
        assert lines.count("foo") == 1

    def test_file_operand_mode(self) -> None:
        vfs = _vfs_with_home()
        vfs.write_file(f"{DEFAULT_HOME}/words.txt", "/", "cat\nant\nbird\n")
        result = _run(Sort(), ["words.txt"], vfs=vfs)
        assert result.stdout == "ant\nbird\ncat\n"

    def test_file_not_found(self) -> None:
        result = _run(Sort(), ["ghost.txt"])
        assert result.exit_code == EXIT_GENERAL_ERROR

    def test_empty_input(self) -> None:
        result = _run(Sort(), [], stdin="")
        assert result.stdout == ""
        assert result.exit_code == EXIT_SUCCESS

    def test_already_sorted(self) -> None:
        result = _run(Sort(), [], stdin="a\nb\nc\n")
        assert result.stdout == "a\nb\nc\n"


# ---------------------------------------------------------------------------
# uniq
# ---------------------------------------------------------------------------


class TestUniq:
    def test_deduplicate_adjacent_stdin(self) -> None:
        result = _run(Uniq(), [], stdin="a\na\nb\nb\nc\n")
        assert result.stdout == "a\nb\nc\n"
        assert result.exit_code == EXIT_SUCCESS

    def test_non_adjacent_not_deduplicated(self) -> None:
        # Real uniq only collapses *adjacent* duplicates.
        result = _run(Uniq(), [], stdin="a\nb\na\n")
        assert result.stdout == "a\nb\na\n"

    def test_count_prefix_flag(self) -> None:
        result = _run(Uniq(), ["-c"], stdin="a\na\nb\n")
        lines = result.stdout.splitlines()
        assert lines[0].endswith("a")
        assert "2" in lines[0]
        assert "1" in lines[1]

    def test_count_format_right_justified(self) -> None:
        # coreutils uses "%7d %s" format.
        result = _run(Uniq(), ["-c"], stdin="x\n")
        assert result.stdout.strip().endswith("x")
        # Count field should be 7-wide.
        first_line = result.stdout.rstrip("\n")
        assert first_line.startswith("      1")

    def test_duplicates_only_flag(self) -> None:
        result = _run(Uniq(), ["-d"], stdin="a\na\nb\nc\nc\n")
        assert "a" in result.stdout
        assert "c" in result.stdout
        assert "b" not in result.stdout

    def test_file_operand_mode(self) -> None:
        vfs = _vfs_with_home()
        vfs.write_file(f"{DEFAULT_HOME}/dup.txt", "/", "x\nx\ny\n")
        result = _run(Uniq(), ["dup.txt"], vfs=vfs)
        assert result.stdout == "x\ny\n"

    def test_file_not_found(self) -> None:
        result = _run(Uniq(), ["ghost.txt"])
        assert result.exit_code == EXIT_GENERAL_ERROR

    def test_empty_input(self) -> None:
        result = _run(Uniq(), [], stdin="")
        assert result.stdout == ""
        assert result.exit_code == EXIT_SUCCESS

    def test_single_line(self) -> None:
        result = _run(Uniq(), [], stdin="hello\n")
        assert result.stdout == "hello\n"


# ---------------------------------------------------------------------------
# head
# ---------------------------------------------------------------------------


class TestHead:
    def test_default_10_lines_stdin(self) -> None:
        lines = "\n".join(str(i) for i in range(1, 21)) + "\n"
        result = _run(Head(), [], stdin=lines)
        assert result.stdout == "\n".join(str(i) for i in range(1, 11)) + "\n"
        assert result.exit_code == EXIT_SUCCESS

    def test_n_flag_fewer_lines(self) -> None:
        result = _run(Head(), ["-n", "3"], stdin="a\nb\nc\nd\ne\n")
        assert result.stdout == "a\nb\nc\n"

    def test_n_flag_more_than_available(self) -> None:
        result = _run(Head(), ["-n", "100"], stdin="x\ny\n")
        assert result.stdout == "x\ny\n"

    def test_n_zero(self) -> None:
        result = _run(Head(), ["-n", "0"], stdin="a\nb\n")
        assert result.stdout == ""
        assert result.exit_code == EXIT_SUCCESS

    def test_file_operand_mode(self) -> None:
        vfs = _vfs_with_home()
        vfs.write_file(f"{DEFAULT_HOME}/long.txt", "/", "1\n2\n3\n4\n5\n")
        result = _run(Head(), ["-n", "2", "long.txt"], vfs=vfs)
        assert result.stdout == "1\n2\n"

    def test_file_not_found(self) -> None:
        result = _run(Head(), ["ghost.txt"])
        assert result.exit_code == EXIT_GENERAL_ERROR

    def test_invalid_n_value(self) -> None:
        result = _run(Head(), ["-n", "abc"], stdin="a\n")
        assert result.exit_code == EXIT_USAGE_ERROR
        assert result.stderr != ""

    def test_negative_n_value(self) -> None:
        result = _run(Head(), ["-n", "-3"], stdin="a\nb\nc\n")
        assert result.exit_code == EXIT_USAGE_ERROR

    def test_empty_input(self) -> None:
        result = _run(Head(), [], stdin="")
        assert result.stdout == ""
        assert result.exit_code == EXIT_SUCCESS

    def test_exactly_n_lines(self) -> None:
        result = _run(Head(), ["-n", "3"], stdin="a\nb\nc\n")
        assert result.stdout == "a\nb\nc\n"


# ---------------------------------------------------------------------------
# tail
# ---------------------------------------------------------------------------


class TestTail:
    def test_default_10_lines_stdin(self) -> None:
        lines = "\n".join(str(i) for i in range(1, 21)) + "\n"
        result = _run(Tail(), [], stdin=lines)
        assert result.stdout == "\n".join(str(i) for i in range(11, 21)) + "\n"
        assert result.exit_code == EXIT_SUCCESS

    def test_n_flag_last_lines(self) -> None:
        result = _run(Tail(), ["-n", "3"], stdin="a\nb\nc\nd\ne\n")
        assert result.stdout == "c\nd\ne\n"

    def test_n_more_than_available(self) -> None:
        result = _run(Tail(), ["-n", "100"], stdin="x\ny\n")
        assert result.stdout == "x\ny\n"

    def test_n_zero(self) -> None:
        result = _run(Tail(), ["-n", "0"], stdin="a\nb\n")
        assert result.stdout == ""
        assert result.exit_code == EXIT_SUCCESS

    def test_file_operand_mode(self) -> None:
        vfs = _vfs_with_home()
        vfs.write_file(f"{DEFAULT_HOME}/data.txt", "/", "1\n2\n3\n4\n5\n")
        result = _run(Tail(), ["-n", "2", "data.txt"], vfs=vfs)
        assert result.stdout == "4\n5\n"

    def test_file_not_found(self) -> None:
        result = _run(Tail(), ["ghost.txt"])
        assert result.exit_code == EXIT_GENERAL_ERROR

    def test_invalid_n_value(self) -> None:
        result = _run(Tail(), ["-n", "bad"], stdin="a\n")
        assert result.exit_code == EXIT_USAGE_ERROR

    def test_negative_n_value(self) -> None:
        result = _run(Tail(), ["-n", "-1"], stdin="a\nb\n")
        assert result.exit_code == EXIT_USAGE_ERROR

    def test_empty_input(self) -> None:
        result = _run(Tail(), [], stdin="")
        assert result.stdout == ""
        assert result.exit_code == EXIT_SUCCESS

    def test_single_line(self) -> None:
        result = _run(Tail(), ["-n", "1"], stdin="only\n")
        assert result.stdout == "only\n"


# ---------------------------------------------------------------------------
# cut
# ---------------------------------------------------------------------------


class TestCut:
    def test_field_mode_tab_delimited(self) -> None:
        # Default delimiter is tab.
        result = _run(Cut(), ["-f", "2"], stdin="a\tb\tc\n")
        assert result.stdout == "b\n"
        assert result.exit_code == EXIT_SUCCESS

    def test_field_mode_custom_delim(self) -> None:
        result = _run(Cut(), ["-d", ":", "-f", "1"], stdin="root:x:0\n")
        assert result.stdout == "root\n"

    def test_field_range(self) -> None:
        result = _run(Cut(), ["-d", ":", "-f", "1-2"], stdin="a:b:c:d\n")
        assert result.stdout == "a:b\n"

    def test_field_list(self) -> None:
        result = _run(Cut(), ["-d", ",", "-f", "1,3"], stdin="a,b,c,d\n")
        assert result.stdout == "a,c\n"

    def test_char_mode(self) -> None:
        result = _run(Cut(), ["-c", "1-3"], stdin="abcdef\n")
        assert result.stdout == "abc\n"

    def test_char_mode_single(self) -> None:
        result = _run(Cut(), ["-c", "2"], stdin="hello\n")
        assert result.stdout == "e\n"

    def test_char_mode_list(self) -> None:
        result = _run(Cut(), ["-c", "1,3,5"], stdin="abcde\n")
        assert result.stdout == "ace\n"

    def test_no_list_specified_error(self) -> None:
        result = _run(Cut(), [], stdin="x\n")
        assert result.exit_code == EXIT_USAGE_ERROR
        assert result.stderr != ""

    def test_both_f_and_c_error(self) -> None:
        result = _run(Cut(), ["-f", "1", "-c", "1"], stdin="x\n")
        assert result.exit_code == EXIT_USAGE_ERROR

    def test_file_operand_mode(self) -> None:
        vfs = _vfs_with_home()
        vfs.write_file(f"{DEFAULT_HOME}/csv.txt", "/", "a,b,c\nd,e,f\n")
        result = _run(Cut(), ["-d", ",", "-f", "2", "csv.txt"], vfs=vfs)
        assert result.stdout == "b\ne\n"

    def test_file_not_found(self) -> None:
        result = _run(Cut(), ["-f", "1", "ghost.txt"])
        assert result.exit_code == EXIT_GENERAL_ERROR

    def test_open_ended_range(self) -> None:
        result = _run(Cut(), ["-d", ":", "-f", "2-"], stdin="a:b:c:d\n")
        assert result.stdout == "b:c:d\n"

    def test_char_open_ended_range(self) -> None:
        result = _run(Cut(), ["-c", "3-"], stdin="abcde\n")
        assert result.stdout == "cde\n"

    def test_multiline_file_output(self) -> None:
        result = _run(Cut(), ["-c", "1"], stdin="abc\ndef\n")
        assert result.stdout == "a\nd\n"


# ---------------------------------------------------------------------------
# echo
# ---------------------------------------------------------------------------


class TestEcho:
    def test_basic_output(self) -> None:
        result = _run(Echo(), ["hello", "world"])
        assert result.stdout == "hello world\n"
        assert result.exit_code == EXIT_SUCCESS

    def test_no_args_empty_line(self) -> None:
        result = _run(Echo(), [])
        assert result.stdout == "\n"

    def test_n_flag_suppresses_newline(self) -> None:
        result = _run(Echo(), ["-n", "hello"])
        assert result.stdout == "hello"
        assert not result.stdout.endswith("\n")

    def test_n_flag_no_trailing_newline(self) -> None:
        result = _run(Echo(), ["-n", "a", "b"])
        assert result.stdout == "a b"

    def test_n_not_treated_as_flag_mid_args(self) -> None:
        # "-n" is only a flag if it's the first argument — elsewhere it's text.
        result = _run(Echo(), ["hello", "-n"])
        assert result.stdout == "hello -n\n"

    def test_ignores_stdin(self) -> None:
        # echo always ignores stdin (it's not a stream filter, just an argument printer).
        result = _run(Echo(), ["output"], stdin="ignored\n")
        assert result.stdout == "output\n"

    def test_special_characters_pass_through(self) -> None:
        result = _run(Echo(), ["foo*bar"])
        assert result.stdout == "foo*bar\n"

    def test_exit_code_always_zero(self) -> None:
        result = _run(Echo(), [])
        assert result.exit_code == EXIT_SUCCESS


# ---------------------------------------------------------------------------
# Pipeline integration tests (filter-only)
# ---------------------------------------------------------------------------


class TestPipelines:
    """End-to-end pipeline tests using only filter commands via the Executor."""

    def test_grep_pipe_sort(self) -> None:
        vfs = _vfs_with_home()
        result = _pipe("grep a | sort", stdin="banana\napple\ncherry\navocado\n", vfs=vfs)
        lines = result.stdout.splitlines()
        assert lines == ["apple", "avocado", "banana"]

    def test_sort_pipe_uniq(self) -> None:
        vfs = _vfs_with_home()
        result = _pipe("sort | uniq", stdin="b\na\nb\nc\na\n", vfs=vfs)
        assert result.stdout == "a\nb\nc\n"

    def test_sort_pipe_uniq_c(self) -> None:
        vfs = _vfs_with_home()
        result = _pipe("sort | uniq -c", stdin="b\na\nb\nc\na\n", vfs=vfs)
        lines = result.stdout.splitlines()
        # Should have 3 unique values with counts.
        assert len(lines) == 3
        # "a" appears twice.
        a_line = next(ln for ln in lines if ln.endswith(" a"))
        assert "2" in a_line

    def test_head_pipe_tail(self) -> None:
        vfs = _vfs_with_home()
        nums = "\n".join(str(i) for i in range(1, 11)) + "\n"
        # head -5 gives 1..5; tail -2 of that gives 4..5.
        result = _pipe("head -n 5 | tail -n 2", stdin=nums, vfs=vfs)
        assert result.stdout == "4\n5\n"

    def test_grep_pipe_wc(self) -> None:
        vfs = _vfs_with_home()
        result = _pipe("grep foo | wc -l", stdin="foo\nbar\nfoo\nbaz\n", vfs=vfs)
        assert result.stdout.strip() == "2"

    def test_sort_pipe_uniq_pipe_sort_n(self) -> None:
        vfs = _vfs_with_home()
        result = _pipe(
            "sort | uniq -c | sort -n",
            stdin="c\nb\na\nb\nc\nc\n",
            vfs=vfs,
        )
        lines = result.stdout.splitlines()
        # Three distinct values; counts: a=1, b=2, c=3.
        assert len(lines) == 3
        # Numerically sorted by count: a, b, c.
        assert lines[0].endswith(" a")
        assert lines[-1].endswith(" c")

    def test_cut_pipe_sort(self) -> None:
        vfs = _vfs_with_home()
        result = _pipe(
            "cut -d: -f1 | sort",
            stdin="charlie:30\nalice:25\nbob:28\n",
            vfs=vfs,
        )
        assert result.stdout == "alice\nbob\ncherry\n".replace("cherry", "charlie")

    def test_echo_pipe_grep(self) -> None:
        vfs = _vfs_with_home()
        result = _pipe("echo 'hello world' | grep hello", vfs=vfs)
        assert "hello" in result.stdout
        assert result.exit_code == EXIT_SUCCESS

    def test_grep_v_pipe_sort(self) -> None:
        vfs = _vfs_with_home()
        result = _pipe(
            "grep -v skip | sort",
            stdin="beta\nskip me\nalpha\nskip this\n",
            vfs=vfs,
        )
        assert result.stdout == "alpha\nbeta\n"

    def test_file_through_pipeline(self) -> None:
        vfs = _vfs_with_home()
        vfs.write_file(
            f"{DEFAULT_HOME}/words.txt",
            "/",
            "dog\ncat\nbird\ndog\ncat\nfish\n",
        )
        result = _pipe("sort words.txt | uniq -c | sort -rn", vfs=vfs)
        lines = result.stdout.splitlines()
        # dog and cat appear twice; bird and fish once.
        assert len(lines) == 4
        # First two lines should have count 2.
        assert "2" in lines[0]
        assert "2" in lines[1]

    def test_wc_l_counts_grep_results(self) -> None:
        vfs = _vfs_with_home()
        result = _pipe(
            "grep -E 'a|e' | wc -l",
            stdin="apple\nbanana\ncherry\ndate\nfig\n",
            vfs=vfs,
        )
        # apple (a,e), banana (a), cherry (e), date (a,e) match; fig does not → 4 lines.
        assert result.stdout.strip() == "4"
