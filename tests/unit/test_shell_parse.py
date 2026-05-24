"""Tests for the shell parser.

Covers: single-stage pipelines, multi-stage pipelines, redirects (>, >>, <),
trailing & (background), the Pipeline.raw field, and all ParseError paths.
"""

from __future__ import annotations

import pytest

from rootoftheworld.shell.ast import Redirect, RedirectKind
from rootoftheworld.shell.errors import ParseError
from rootoftheworld.shell.parser import parse

# ------------------------------------------------------------------ #
# Helpers
# ------------------------------------------------------------------ #

RTRUNC = RedirectKind.STDOUT_TRUNCATE
RAPPEND = RedirectKind.STDOUT_APPEND
RSTDIN = RedirectKind.STDIN


# ------------------------------------------------------------------ #
# Basic single-stage pipelines
# ------------------------------------------------------------------ #


def test_single_word_command() -> None:
    p = parse("ls")
    assert p.stage_count == 1
    assert p.stages[0].argv == ["ls"]
    assert p.stages[0].redirects == []
    assert p.background is False


def test_command_with_flags_and_arg() -> None:
    p = parse("ls -la /tmp")
    assert p.stages[0].argv == ["ls", "-la", "/tmp"]


def test_raw_is_preserved_verbatim() -> None:
    raw = "  echo hello  "
    assert parse(raw).raw == raw


# ------------------------------------------------------------------ #
# Multi-stage pipelines
# ------------------------------------------------------------------ #


def test_two_stage_pipeline() -> None:
    p = parse("ls | grep foo")
    assert p.stage_count == 2
    assert p.stages[0].argv == ["ls"]
    assert p.stages[1].argv == ["grep", "foo"]


def test_three_stage_pipeline() -> None:
    p = parse("cat file.txt | sort | uniq -c")
    assert p.stage_count == 3
    assert p.stages[2].argv == ["uniq", "-c"]


def test_pipeline_raw_preserved_with_pipes() -> None:
    raw = "ls | grep foo | head -5"
    assert parse(raw).raw == raw


# ------------------------------------------------------------------ #
# Redirects
# ------------------------------------------------------------------ #


def test_redirect_stdout_truncate() -> None:
    p = parse("echo hello > out.txt")
    stage = p.stages[0]
    assert stage.argv == ["echo", "hello"]
    assert stage.redirects == [Redirect(kind=RTRUNC, target="out.txt")]


def test_redirect_stdout_append() -> None:
    p = parse("echo hi >> log.txt")
    stage = p.stages[0]
    assert stage.redirects == [Redirect(kind=RAPPEND, target="log.txt")]


def test_redirect_stdin() -> None:
    p = parse("cat < input.txt")
    stage = p.stages[0]
    assert stage.redirects == [Redirect(kind=RSTDIN, target="input.txt")]


def test_redirect_on_final_stage_of_pipeline() -> None:
    p = parse("ls | grep foo > out.txt")
    assert p.stages[0].redirects == []
    assert p.stages[1].redirects == [Redirect(kind=RTRUNC, target="out.txt")]


def test_multiple_redirects_on_one_stage() -> None:
    p = parse("sort < in.txt > out.txt")
    stage = p.stages[0]
    assert Redirect(kind=RSTDIN, target="in.txt") in stage.redirects
    assert Redirect(kind=RTRUNC, target="out.txt") in stage.redirects


def test_redirect_target_is_unquoted() -> None:
    """Quote in redirect target path must be resolved by the tokenizer."""
    p = parse("echo hi > 'my file.txt'")
    assert p.stages[0].redirects == [Redirect(kind=RTRUNC, target="my file.txt")]


# ------------------------------------------------------------------ #
# Background operator &
# ------------------------------------------------------------------ #


def test_trailing_ampersand_sets_background_true() -> None:
    p = parse("sleep 10 &")
    assert p.background is True


def test_background_true_argv_excludes_ampersand() -> None:
    p = parse("sleep 10 &")
    assert p.stages[0].argv == ["sleep", "10"]


def test_no_ampersand_background_is_false() -> None:
    assert parse("ls").background is False


def test_pipeline_with_background() -> None:
    p = parse("cat file | grep foo &")
    assert p.background is True
    assert p.stage_count == 2


# ------------------------------------------------------------------ #
# ParseError paths
# ------------------------------------------------------------------ #


def test_empty_string_raises_parse_error() -> None:
    with pytest.raises(ParseError):
        parse("")


def test_blank_whitespace_raises_parse_error() -> None:
    with pytest.raises(ParseError):
        parse("   ")


def test_only_ampersand_raises_parse_error() -> None:
    with pytest.raises(ParseError):
        parse("&")


def test_leading_pipe_raises_parse_error() -> None:
    # "| ls" — the first stage is empty.
    with pytest.raises(ParseError):
        parse("| ls")


def test_trailing_pipe_raises_parse_error() -> None:
    # "ls |" — the final stage is empty.
    with pytest.raises(ParseError):
        parse("ls |")


def test_pipe_between_empty_stages_raises() -> None:
    with pytest.raises(ParseError):
        parse("ls | | grep foo")


def test_redirect_with_no_target_raises() -> None:
    with pytest.raises(ParseError):
        parse("echo hello >")


def test_redirect_append_with_no_target_raises() -> None:
    with pytest.raises(ParseError):
        parse("echo hello >>")


def test_redirect_in_with_no_target_raises() -> None:
    with pytest.raises(ParseError):
        parse("cat <")


def test_unterminated_quote_raises() -> None:
    with pytest.raises(ParseError):
        parse("echo 'oops")


def test_dangling_backslash_raises() -> None:
    with pytest.raises(ParseError):
        parse("echo \\")


# ------------------------------------------------------------------ #
# Stage dataclass sanity
# ------------------------------------------------------------------ #


def test_stage_command_property() -> None:
    p = parse("grep -r foo .")
    assert p.stages[0].command == "grep"


def test_pipeline_stage_count() -> None:
    assert parse("a | b | c | d").stage_count == 4
