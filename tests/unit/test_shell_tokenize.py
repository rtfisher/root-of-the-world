"""Tests for the shell tokenizer.

Covers: single quotes, double quotes, backslash escapes, operators
(|, >, >>, <, &), empty/blank input, error paths, and a Hypothesis
property test (arbitrary input never raises anything other than ParseError
and always returns a token list when it succeeds).
"""

from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from rootoftheworld.shell.errors import ParseError
from rootoftheworld.shell.tokenizer import Token, TokenKind, tokenize

# ------------------------------------------------------------------ #
# Helpers
# ------------------------------------------------------------------ #

W = TokenKind.WORD
PIPE = TokenKind.PIPE
ROUT = TokenKind.REDIRECT_OUT
RAPPEND = TokenKind.REDIRECT_APPEND
RIN = TokenKind.REDIRECT_IN
BG = TokenKind.BACKGROUND


def words(*values: str) -> list[Token]:
    """Convenience: return a list of WORD tokens."""
    return [Token(kind=W, value=v) for v in values]


def toks(*pairs: tuple[TokenKind, str]) -> list[Token]:
    """Convenience: return tokens from (kind, value) pairs."""
    return [Token(kind=k, value=v) for k, v in pairs]


# ------------------------------------------------------------------ #
# Empty / blank input
# ------------------------------------------------------------------ #


def test_empty_string_returns_empty_list() -> None:
    assert tokenize("") == []


def test_blank_whitespace_returns_empty_list() -> None:
    assert tokenize("   \t  ") == []


# ------------------------------------------------------------------ #
# Plain WORD tokens
# ------------------------------------------------------------------ #


def test_single_word() -> None:
    assert tokenize("ls") == words("ls")


def test_multiple_words() -> None:
    assert tokenize("ls -la /tmp") == words("ls", "-la", "/tmp")


def test_extra_spaces_between_words() -> None:
    assert tokenize("ls   -l") == words("ls", "-l")


def test_leading_and_trailing_spaces() -> None:
    assert tokenize("  echo hello  ") == words("echo", "hello")


# ------------------------------------------------------------------ #
# Operators
# ------------------------------------------------------------------ #


def test_pipe_operator() -> None:
    tokens = tokenize("ls | grep foo")
    assert tokens == [
        Token(W, "ls"),
        Token(PIPE, "|"),
        Token(W, "grep"),
        Token(W, "foo"),
    ]


def test_redirect_out() -> None:
    assert tokenize("echo hi > out.txt") == [
        Token(W, "echo"),
        Token(W, "hi"),
        Token(ROUT, ">"),
        Token(W, "out.txt"),
    ]


def test_redirect_append() -> None:
    assert tokenize("echo hi >> log.txt") == [
        Token(W, "echo"),
        Token(W, "hi"),
        Token(RAPPEND, ">>"),
        Token(W, "log.txt"),
    ]


def test_redirect_in() -> None:
    assert tokenize("cat < input.txt") == [
        Token(W, "cat"),
        Token(RIN, "<"),
        Token(W, "input.txt"),
    ]


def test_background_operator() -> None:
    assert tokenize("sleep 10 &") == [
        Token(W, "sleep"),
        Token(W, "10"),
        Token(BG, "&"),
    ]


def test_redirect_append_distinguished_from_single_redirect_out() -> None:
    """'>>' must NOT be lexed as two '>' tokens."""
    tokens = tokenize(">>")
    assert len(tokens) == 1
    assert tokens[0].kind is RAPPEND


def test_multiple_pipes() -> None:
    tokens = tokenize("a | b | c")
    pipe_count = sum(1 for t in tokens if t.kind is PIPE)
    assert pipe_count == 2


# ------------------------------------------------------------------ #
# Single-quoted strings (fully literal)
# ------------------------------------------------------------------ #


def test_single_quote_basic() -> None:
    assert tokenize("'hello world'") == words("hello world")


def test_single_quote_preserves_special_chars() -> None:
    # Inside single quotes, | > < & and \ are all literal.
    assert tokenize("'a | b > c'") == words("a | b > c")


def test_single_quote_no_backslash_escape() -> None:
    # A backslash inside single quotes is LITERAL.
    assert tokenize(r"'a\nb'") == words(r"a\nb")


def test_single_quote_adjacent_word() -> None:
    # Quoted span merged into the surrounding word.
    assert tokenize("foo'bar'baz") == words("foobarbaz")


# ------------------------------------------------------------------ #
# Double-quoted strings (backslash escapes only)
# ------------------------------------------------------------------ #


def test_double_quote_basic() -> None:
    assert tokenize('"hello world"') == words("hello world")


def test_double_quote_escape_dquote() -> None:
    assert tokenize(r'"say \"hi\""') == words('say "hi"')


def test_double_quote_escape_backslash() -> None:
    assert tokenize(r'"a\\b"') == words(r"a\b")


def test_double_quote_escape_other_char() -> None:
    # \n inside double-quotes: backslash is consumed, 'n' is literal.
    assert tokenize(r'"a\nb"') == words("anb")


def test_double_quote_operators_are_literal() -> None:
    assert tokenize('"a | b"') == words("a | b")


def test_double_quote_adjacent_unquoted() -> None:
    assert tokenize('pre"mid"post') == words("premidpost")


def test_double_quote_empty() -> None:
    assert tokenize('""') == words("")


# ------------------------------------------------------------------ #
# Backslash escapes outside quotes
# ------------------------------------------------------------------ #


def test_backslash_space() -> None:
    # Escaped space is part of the word (no token split).
    assert tokenize(r"hello\ world") == words("hello world")


def test_backslash_pipe() -> None:
    assert tokenize(r"echo a\|b") == words("echo", "a|b")


def test_backslash_backslash() -> None:
    assert tokenize(r"a\\b") == words(r"a\b")


# ------------------------------------------------------------------ #
# Combined / edge cases
# ------------------------------------------------------------------ #


def test_word_with_mixed_quoting() -> None:
    # pre'mid1'"mid2"post  →  premid1mid2post
    assert tokenize("pre'mid1'\"mid2\"post") == words("premid1mid2post")


def test_operator_adjacent_to_word_no_space() -> None:
    # "ls|grep" — no spaces; still three tokens.
    assert tokenize("ls|grep") == [Token(W, "ls"), Token(PIPE, "|"), Token(W, "grep")]


def test_redirect_no_space() -> None:
    tokens = tokenize("echo hi>out.txt")
    assert Token(ROUT, ">") in tokens
    assert Token(W, "out.txt") in tokens


# ------------------------------------------------------------------ #
# Error paths
# ------------------------------------------------------------------ #


def test_unterminated_single_quote_raises() -> None:
    with pytest.raises(ParseError, match="single quote"):
        tokenize("echo 'unterminated")


def test_unterminated_double_quote_raises() -> None:
    with pytest.raises(ParseError, match="double quote"):
        tokenize('echo "unterminated')


def test_dangling_backslash_raises() -> None:
    with pytest.raises(ParseError, match="backslash"):
        tokenize("echo \\")


# ------------------------------------------------------------------ #
# Hypothesis property test
# ------------------------------------------------------------------ #


@given(st.text())
@settings(max_examples=500)
def test_tokenize_never_crashes_on_arbitrary_input(s: str) -> None:
    """tokenize() must never raise anything other than ParseError.

    If it succeeds, the result must be a list (possibly empty).
    """
    try:
        result = tokenize(s)
        assert isinstance(result, list)
    except ParseError:
        pass  # Expected for malformed input
