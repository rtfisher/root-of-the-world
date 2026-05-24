"""The shell tokenizer — implemented by the parser-engineer.

Splits a raw input line into :class:`Token` objects, respecting single quotes
(literal), double quotes (literal except backslash escapes), backslash escapes,
and the operators ``|``, ``>``, ``>>``, ``<``, ``&``. Word tokens carry their
*unquoted* value.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from rootoftheworld.shell.errors import ParseError


class TokenKind(Enum):
    """The kinds of token the shell recognises."""

    WORD = "word"
    PIPE = "|"
    REDIRECT_OUT = ">"
    REDIRECT_APPEND = ">>"
    REDIRECT_IN = "<"
    BACKGROUND = "&"
    AND_IF = "&&"  # short-circuit AND: run the next command only if exit code 0


@dataclass(frozen=True)
class Token:
    """A single lexical token.

    Attributes:
        kind: The token kind.
        value: For ``WORD``, the unquoted text; for operators, the operator string.
    """

    kind: TokenKind
    value: str


def tokenize(line: str) -> list[Token]:
    """Tokenize a shell input line.

    Handles:
    - Single-quoted strings: contents are completely literal (no escape processing).
    - Double-quoted strings: literal except ``\\`` can escape ``"``, ``\\``, and
      any other character (the backslash is consumed and the next char is literal).
    - Backslash outside quotes: the next character is taken literally.
    - Operators: ``|``, ``>>``, ``>``, ``<``, ``&`` are emitted as their own tokens.
    - Whitespace: separates tokens; is never part of a WORD unless quoted.

    Args:
        line: The raw input.

    Returns:
        The list of tokens (empty for blank input).

    Raises:
        ParseError: On an unterminated quote or a dangling escape (backslash at
            end of input without a following character).
    """
    tokens: list[Token] = []
    i = 0
    n = len(line)

    while i < n:
        ch = line[i]

        # Skip whitespace between tokens (never inside a word being built).
        if ch in (" ", "\t"):
            i += 1
            continue

        # Operators — check ">>" before ">" so the two-char form wins.
        if ch == "|":
            tokens.append(Token(kind=TokenKind.PIPE, value="|"))
            i += 1
            continue

        if ch == "&":
            # Check for the two-char "&&" (AND_IF) before the single-char "&".
            if i + 1 < n and line[i + 1] == "&":
                tokens.append(Token(kind=TokenKind.AND_IF, value="&&"))
                i += 2
            else:
                tokens.append(Token(kind=TokenKind.BACKGROUND, value="&"))
                i += 1
            continue

        if ch == "<":
            tokens.append(Token(kind=TokenKind.REDIRECT_IN, value="<"))
            i += 1
            continue

        if ch == ">":
            if i + 1 < n and line[i + 1] == ">":
                tokens.append(Token(kind=TokenKind.REDIRECT_APPEND, value=">>"))
                i += 2
            else:
                tokens.append(Token(kind=TokenKind.REDIRECT_OUT, value=">"))
                i += 1
            continue

        # Anything else starts a WORD. Collect characters, merging adjacent
        # quoted/unquoted spans into a single token (e.g. foo"bar"baz → foobarbaz).
        word_parts: list[str] = []

        while i < n and line[i] not in (" ", "\t", "|", ">", "<", "&"):
            ch = line[i]

            if ch == "\\":
                # Backslash escape: next character is literal.
                if i + 1 >= n:
                    raise ParseError("dangling backslash at end of input")
                word_parts.append(line[i + 1])
                i += 2

            elif ch == "'":
                # Single-quoted span: everything until the closing ' is literal.
                i += 1  # consume opening quote
                start = i
                while i < n and line[i] != "'":
                    i += 1
                if i >= n:
                    raise ParseError("unterminated single quote")
                word_parts.append(line[start:i])
                i += 1  # consume closing quote

            elif ch == '"':
                # Double-quoted span: only \\ and \" are special inside.
                i += 1  # consume opening quote
                while i < n and line[i] != '"':
                    if line[i] == "\\" and i + 1 < n:
                        # Backslash escapes any character inside double quotes.
                        word_parts.append(line[i + 1])
                        i += 2
                    else:
                        word_parts.append(line[i])
                        i += 1
                if i >= n:
                    raise ParseError("unterminated double quote")
                i += 1  # consume closing quote

            else:
                word_parts.append(ch)
                i += 1

        tokens.append(Token(kind=TokenKind.WORD, value="".join(word_parts)))

    return tokens
