"""Golden tests for the commands-regex module: sed, awk, xargs.

Tests mirror coreutils behaviour for the supported flag subset, cover error
paths and non-zero exit codes, and are fully headless (no Textual, no real I/O).
"""

from __future__ import annotations

from pathlib import PurePosixPath

from rootoftheworld.commands import build_default_registry
from rootoftheworld.commands.base import (
    EXIT_USAGE_ERROR,
    CommandRegistry,
    ExecContext,
    ExecResult,
)
from rootoftheworld.commands.regex import Awk, Sed, Xargs
from rootoftheworld.vfs.vfs import VFS

# ---------------------------------------------------------------------------
# Fixtures and helpers
# ---------------------------------------------------------------------------

_CWD = PurePosixPath("/home/sojourner")


def _make_vfs() -> VFS:
    vfs = VFS()
    vfs.mkdir("/home", "/")
    vfs.mkdir("/home/sojourner", "/")
    return vfs


def _ctx(stdin: str = "", vfs: VFS | None = None) -> ExecContext:
    return ExecContext(
        vfs=vfs or _make_vfs(),
        cwd=_CWD,
        stdin=stdin,
    )


def _sed(args: list[str], stdin: str = "") -> ExecResult:
    return Sed().run(args, _ctx(stdin))


def _awk(args: list[str], stdin: str = "") -> ExecResult:
    return Awk().run(args, _ctx(stdin))


def _xargs(args: list[str], stdin: str = "", registry: CommandRegistry | None = None) -> ExecResult:
    reg = registry or build_default_registry()
    return Xargs(reg).run(args, _ctx(stdin))


# ---------------------------------------------------------------------------
# sed — basic substitution (s/pattern/replacement/)
# ---------------------------------------------------------------------------


def test_sed_basic_substitution() -> None:
    """First occurrence of pattern is replaced, line is printed."""
    result = _sed(["s/foo/bar/"], "foo baz foo\n")
    assert result.exit_code == 0
    assert result.stdout == "bar baz foo\n"


def test_sed_global_substitution() -> None:
    """``g`` flag replaces every occurrence on each line."""
    result = _sed(["s/o/0/g"], "foo boo moo\n")
    assert result.exit_code == 0
    assert result.stdout == "f00 b00 m00\n"


def test_sed_multiline_substitution() -> None:
    """Substitution applies independently to each line."""
    result = _sed(["s/x/y/"], "axb\nxxx\n")
    assert result.exit_code == 0
    assert result.stdout == "ayb\nyxx\n"


def test_sed_no_match_passes_line_through() -> None:
    """Lines that do not match the pattern are passed through unchanged."""
    result = _sed(["s/zzz/abc/"], "hello world\n")
    assert result.exit_code == 0
    assert result.stdout == "hello world\n"


def test_sed_empty_stdin_produces_empty_output() -> None:
    result = _sed(["s/a/b/"], "")
    assert result.exit_code == 0
    assert result.stdout == ""


def test_sed_n_flag_suppresses_auto_print() -> None:
    """``-n`` suppresses default output — nothing is emitted without ``p``."""
    result = _sed(["-n", "s/foo/bar/"], "foo\nbar\n")
    assert result.exit_code == 0
    assert result.stdout == ""


def test_sed_n_with_p_subst_flag_prints_matched_lines() -> None:
    """``-n s/pat/repl/p`` prints only lines where a substitution was made."""
    result = _sed(["-n", "s/foo/bar/p"], "foo\nbaz\nfoo again\n")
    assert result.exit_code == 0
    lines = result.stdout.splitlines()
    assert lines == ["bar", "bar again"]


def test_sed_p_subst_flag_without_n_double_prints_matched() -> None:
    """``s/pat/repl/p`` without ``-n`` auto-prints every line PLUS the matched ones."""
    result = _sed(["s/a/A/p"], "abc\ndef\n")
    assert result.exit_code == 0
    lines = result.stdout.splitlines()
    # "abc" matched → appears twice (auto-print + p); "def" unmatched → once.
    assert lines.count("Abc") == 2
    assert lines.count("def") == 1


def test_sed_p_command_without_n() -> None:
    """Standalone ``p`` without ``-n`` prints every line twice."""
    result = _sed(["p"], "alpha\nbeta\n")
    assert result.exit_code == 0
    lines = result.stdout.splitlines()
    assert lines == ["alpha", "alpha", "beta", "beta"]


def test_sed_n_with_addr_p_command_prints_matching() -> None:
    """``-n /pattern/p`` prints only lines that match the address pattern."""
    result = _sed(["-n", "/err/p"], "ok line\nerror occurred\nall good\n")
    assert result.exit_code == 0
    assert result.stdout == "error occurred\n"


def test_sed_bre_metacharacter_convention() -> None:
    """Bare ``(`` is literal in BRE; ``\\(`` is a group — sed uses BRE."""
    # In BRE a bare '.' is still a wildcard (metachar stays metachar for '.').
    result = _sed(["s/./X/"], "abc\n")
    assert result.exit_code == 0
    assert result.stdout == "Xbc\n"


def test_sed_replacement_backreference_not_required_but_literal_works() -> None:
    """Simple literal replacement (no back-references) works correctly."""
    result = _sed(["s/world/universe/"], "hello world\n")
    assert result.exit_code == 0
    assert result.stdout == "hello universe\n"


def test_sed_alternate_delimiter() -> None:
    """sed allows any delimiter in the s command, not just ``/``."""
    result = _sed(["s|foo|bar|"], "foo baz\n")
    assert result.exit_code == 0
    assert result.stdout == "bar baz\n"


# ---------------------------------------------------------------------------
# sed — error paths
# ---------------------------------------------------------------------------


def test_sed_no_script_returns_usage_error() -> None:
    result = _sed([], "anything\n")
    assert result.exit_code == EXIT_USAGE_ERROR
    assert result.stderr != ""


def test_sed_unrecognised_expression_returns_usage_error() -> None:
    result = _sed(["!notacommand"], "line\n")
    assert result.exit_code == EXIT_USAGE_ERROR
    assert "sed" in result.stderr


# ---------------------------------------------------------------------------
# sed — multiple expressions via semicolon
# ---------------------------------------------------------------------------


def test_sed_semicolon_separated_expressions() -> None:
    """Multiple expressions separated by ``;`` are applied in sequence."""
    result = _sed(["s/a/A/;s/b/B/"], "abba\n")
    assert result.exit_code == 0
    assert result.stdout == "ABba\n"


# ---------------------------------------------------------------------------
# awk — field access with default separator
# ---------------------------------------------------------------------------


def test_awk_print_field_one_default_sep() -> None:
    """``awk '{print $1}'`` extracts the first whitespace-delimited field."""
    result = _awk(["{print $1}"], "hello world foo\n")
    assert result.exit_code == 0
    assert result.stdout == "hello\n"


def test_awk_print_field_two_default_sep() -> None:
    result = _awk(["{print $2}"], "hello world foo\n")
    assert result.exit_code == 0
    assert result.stdout == "world\n"


def test_awk_print_dollar_zero() -> None:
    """``$0`` is the entire input line."""
    result = _awk(["{print $0}"], "hello world\n")
    assert result.exit_code == 0
    assert result.stdout == "hello world\n"


def test_awk_print_nf() -> None:
    """``$NF`` is the last field; bare ``NF`` is the field count."""
    result = _awk(["{print $NF}"], "a b c\n")
    assert result.exit_code == 0
    assert result.stdout == "c\n"


def test_awk_print_bare_nf_count() -> None:
    result = _awk(["{print NF}"], "one two three\n")
    assert result.exit_code == 0
    assert result.stdout == "3\n"


def test_awk_multiline_input() -> None:
    """Each line is processed independently."""
    result = _awk(["{print $1}"], "alpha beta\ngamma delta\n")
    assert result.exit_code == 0
    assert result.stdout == "alpha\ngamma\n"


# ---------------------------------------------------------------------------
# awk — custom field separator (-F)
# ---------------------------------------------------------------------------


def test_awk_custom_separator_colon() -> None:
    """``-F :`` splits on colon (like /etc/passwd processing)."""
    result = _awk(["-F", ":", "{print $1}"], "root:x:0:0:root:/root:/bin/bash\n")
    assert result.exit_code == 0
    assert result.stdout == "root\n"


def test_awk_custom_separator_comma() -> None:
    result = _awk(["-F", ",", "{print $2}"], "a,b,c\n")
    assert result.exit_code == 0
    assert result.stdout == "b\n"


def test_awk_custom_separator_tab() -> None:
    result = _awk(["-F", "\t", "{print $3}"], "col1\tcol2\tcol3\n")
    assert result.exit_code == 0
    assert result.stdout == "col3\n"


# ---------------------------------------------------------------------------
# awk — pattern filtering
# ---------------------------------------------------------------------------


def test_awk_pattern_filter_matching_lines_only() -> None:
    """``/pattern/ { print $1 }`` emits only lines matching the address."""
    result = _awk(["/error/{print $0}"], "info: ok\nerror: bad thing\ninfo: fine\n")
    assert result.exit_code == 0
    assert result.stdout == "error: bad thing\n"


def test_awk_pattern_filter_no_match_produces_no_output() -> None:
    result = _awk(["/zzz/{print $0}"], "hello\nworld\n")
    assert result.exit_code == 0
    assert result.stdout == ""


def test_awk_pattern_filter_with_custom_sep() -> None:
    """Pattern filter and -F can be combined.

    The pattern ``^active$`` anchors to the full field so that it does not
    match the substring "active" inside "inactive".  The input has two lines:
    one with a status field of "active" and one with "inactive".
    """
    # Use anchored ERE pattern to avoid matching "inactive" as a substring.
    result = _awk(["-F", ",", "/,active$/{print $2}"], "alice,admin,active\nbob,user,inactive\n")
    assert result.exit_code == 0
    assert result.stdout == "admin\n"


# ---------------------------------------------------------------------------
# awk — print multiple fields
# ---------------------------------------------------------------------------


def test_awk_print_multiple_fields() -> None:
    """``print $1, $3`` joins the two fields with a space."""
    result = _awk(["{print $1, $3}"], "a b c d\n")
    assert result.exit_code == 0
    assert result.stdout == "a c\n"


def test_awk_bare_print_emits_whole_line() -> None:
    """``{ print }`` without arguments prints the whole record."""
    result = _awk(["{print}"], "hello world\n")
    assert result.exit_code == 0
    assert result.stdout == "hello world\n"


# ---------------------------------------------------------------------------
# awk — error paths
# ---------------------------------------------------------------------------


def test_awk_no_program_returns_usage_error() -> None:
    result = _awk([])
    assert result.exit_code == EXIT_USAGE_ERROR
    assert "awk" in result.stderr


def test_awk_unrecognised_program_returns_usage_error() -> None:
    result = _awk(["BEGIN{print}"])  # BEGIN not supported in this subset
    assert result.exit_code == EXIT_USAGE_ERROR
    assert result.stderr != ""


# ---------------------------------------------------------------------------
# xargs — basic operation
# ---------------------------------------------------------------------------


def test_xargs_appends_tokens_to_command() -> None:
    """xargs appends whitespace-split stdin tokens to the given command."""
    # Use ``echo`` from the default registry as the target command.
    reg = build_default_registry()
    result = _xargs(["echo"], stdin="hello world\n", registry=reg)
    assert result.exit_code == 0
    # echo should receive "hello" and "world" as arguments.
    assert "hello" in result.stdout
    assert "world" in result.stdout


def test_xargs_empty_stdin_is_no_op() -> None:
    reg = build_default_registry()
    result = _xargs(["echo"], stdin="", registry=reg)
    assert result.exit_code == 0


def test_xargs_multiline_stdin_is_flattened() -> None:
    """Multiple lines of stdin are tokenised into a single flat list."""
    reg = build_default_registry()
    result = _xargs(["echo"], stdin="a\nb\nc\n", registry=reg)
    assert result.exit_code == 0
    assert "a" in result.stdout
    assert "b" in result.stdout
    assert "c" in result.stdout


# ---------------------------------------------------------------------------
# xargs — -n flag (max-args per invocation)
# ---------------------------------------------------------------------------


def test_xargs_n_flag_splits_into_batches() -> None:
    """``-n 1`` invokes the command once per token."""
    reg = build_default_registry()
    result = _xargs(["-n", "1", "echo"], stdin="x y z\n", registry=reg)
    assert result.exit_code == 0
    # Three separate echo invocations → three lines.
    lines = result.stdout.splitlines()
    assert len(lines) == 3
    assert lines == ["x", "y", "z"]


def test_xargs_n2_splits_into_pairs() -> None:
    """``-n 2`` groups tokens into pairs per invocation."""
    reg = build_default_registry()
    result = _xargs(["-n", "2", "echo"], stdin="a b c d\n", registry=reg)
    assert result.exit_code == 0
    lines = result.stdout.splitlines()
    assert len(lines) == 2
    assert "a" in lines[0] and "b" in lines[0]
    assert "c" in lines[1] and "d" in lines[1]


def test_xargs_n_invalid_value_returns_usage_error() -> None:
    reg = build_default_registry()
    result = _xargs(["-n", "0", "echo"], stdin="x\n", registry=reg)
    assert result.exit_code == EXIT_USAGE_ERROR


def test_xargs_n_non_numeric_returns_usage_error() -> None:
    reg = build_default_registry()
    result = _xargs(["-n", "abc", "echo"], stdin="x\n", registry=reg)
    assert result.exit_code == EXIT_USAGE_ERROR


# ---------------------------------------------------------------------------
# xargs — -I flag (replace-string mode)
# ---------------------------------------------------------------------------


def test_xargs_replace_string_mode() -> None:
    """``-I {}`` substitutes each token for ``{}`` in the command arguments."""
    # We need a command that echoes its argument in a way we can verify.
    # Use echo from the default registry; verify per-token invocations.
    reg = build_default_registry()
    result = _xargs(["-I", "{}", "echo", "item:{}"], stdin="alpha\nbeta\n", registry=reg)
    assert result.exit_code == 0
    lines = result.stdout.splitlines()
    assert "item:alpha" in lines
    assert "item:beta" in lines


def test_xargs_replace_string_one_invocation_per_token() -> None:
    """Each token triggers exactly one invocation when -I is active."""
    reg = build_default_registry()
    result = _xargs(["-I", "X", "echo", "X"], stdin="p q r\n", registry=reg)
    assert result.exit_code == 0
    lines = result.stdout.splitlines()
    # p, q, r each tokenised separately → 3 lines even though they were on one line.
    assert len(lines) == 3


# ---------------------------------------------------------------------------
# xargs — error paths
# ---------------------------------------------------------------------------


def test_xargs_no_command_returns_usage_error() -> None:
    reg = build_default_registry()
    result = _xargs([], stdin="x\n", registry=reg)
    assert result.exit_code == EXIT_USAGE_ERROR
    assert "xargs" in result.stderr


def test_xargs_unknown_command_returns_error() -> None:
    """xargs forwards a non-zero exit when the delegated command is not found."""
    reg = build_default_registry()
    result = _xargs(["definitely_not_a_command"], stdin="x\n", registry=reg)
    assert result.exit_code != 0
    assert "not found" in result.stderr


# ---------------------------------------------------------------------------
# Integration: sed piped through awk conceptually (run sequentially)
# ---------------------------------------------------------------------------


def test_sed_then_awk_field_extraction() -> None:
    """Verify sed output can feed into awk: simulate a pipe manually.

    Input line: ``"2026-05-01 error: disk full"``
    After sed:  ``"2026-05-01 ERROR: disk full"``
    Fields ($1=date, $2=ERROR:, $3=disk, $4=full)

    We extract $2 so we see the uppercased token.
    """
    sed_result = _sed(["s/error/ERROR/"], "2026-05-01 error: disk full\n2026-05-01 ok\n")
    assert sed_result.exit_code == 0
    # $2 is "ERROR:" on the first line and "ok" on the second.
    awk_result = _awk(["{print $2}"], sed_result.stdout)
    assert awk_result.exit_code == 0
    lines = awk_result.stdout.splitlines()
    assert lines[0] == "ERROR:"
    assert lines[1] == "ok"
