"""The shell parser — implemented by the parser-engineer.

Turns a token stream into a :class:`Pipeline` AST.
"""

from __future__ import annotations

from rootoftheworld.shell.ast import CommandList, Pipeline, Redirect, RedirectKind, Stage
from rootoftheworld.shell.errors import ParseError
from rootoftheworld.shell.tokenizer import Token, TokenKind, tokenize


def parse(line: str) -> Pipeline:
    """Parse a shell input line into a :class:`Pipeline`.

    Tokenizes ``line``, splits on ``|`` into stages, and attaches each stage's
    redirects (``>``, ``>>``, ``<``) to it.  A trailing ``&`` sets
    ``Pipeline.background = True``.

    For lines containing ``&&`` short-circuit operators use
    :func:`parse_command_list` instead — this function rejects ``&&``.

    Args:
        line: The raw input line.

    Returns:
        The parsed :class:`Pipeline`; ``Pipeline.raw`` preserves ``line`` verbatim.

    Raises:
        ParseError: Empty/blank input, an empty stage (e.g. ``ls |`` or ``| ls``),
            a redirect with no target, ``&&`` (use :func:`parse_command_list`),
            or a malformed quote / dangling escape (propagated from the tokenizer).
    """
    tokens = tokenize(line)

    if any(t.kind is TokenKind.AND_IF for t in tokens):
        raise ParseError("'&&' chains require parse_command_list, not parse")

    if not tokens:
        raise ParseError("empty input")

    # Detect trailing & for background execution.
    background = False
    if tokens and tokens[-1].kind is TokenKind.BACKGROUND:
        background = True
        tokens = tokens[:-1]

    if not tokens:
        # Line was only "&".
        raise ParseError("empty input")

    # Split the token list into per-stage sublists on PIPE boundaries.
    stage_token_groups: list[list[Token]] = []
    current: list[Token] = []

    for tok in tokens:
        if tok.kind is TokenKind.PIPE:
            stage_token_groups.append(current)
            current = []
        else:
            current.append(tok)

    stage_token_groups.append(current)

    # Build each Stage by separating argv words from redirect tokens.
    stages: list[Stage] = []

    for group in stage_token_groups:
        argv: list[str] = []
        redirects: list[Redirect] = []
        idx = 0

        while idx < len(group):
            tok = group[idx]

            if tok.kind is TokenKind.WORD:
                argv.append(tok.value)
                idx += 1

            elif tok.kind in (
                TokenKind.REDIRECT_OUT,
                TokenKind.REDIRECT_APPEND,
                TokenKind.REDIRECT_IN,
            ):
                # The next token must be a WORD (the redirect target path).
                if idx + 1 >= len(group) or group[idx + 1].kind is not TokenKind.WORD:
                    raise ParseError(f"redirect '{tok.value}' has no target")
                target = group[idx + 1].value
                kind = _redirect_kind(tok.kind)
                redirects.append(Redirect(kind=kind, target=target))
                idx += 2

            else:
                # A BACKGROUND token here would be an error (only valid at end).
                raise ParseError(f"unexpected token '{tok.value}'")

        if not argv:
            raise ParseError("empty pipeline stage (no command)")

        stages.append(Stage(argv=argv, redirects=redirects))

    return Pipeline(stages=stages, raw=line, background=background)


# ------------------------------------------------------------------ #
# Internal helpers
# ------------------------------------------------------------------ #


def _redirect_kind(token_kind: TokenKind) -> RedirectKind:
    """Map a :class:`TokenKind` redirect variant to its :class:`RedirectKind`."""
    if token_kind is TokenKind.REDIRECT_OUT:
        return RedirectKind.STDOUT_TRUNCATE
    if token_kind is TokenKind.REDIRECT_APPEND:
        return RedirectKind.STDOUT_APPEND
    if token_kind is TokenKind.REDIRECT_IN:
        return RedirectKind.STDIN
    raise ParseError(f"not a redirect token kind: {token_kind}")  # pragma: no cover


def parse_command_list(line: str) -> CommandList:
    """Parse a line that may contain ``&&`` short-circuit operators.

    Splits the token stream on ``AND_IF`` boundaries, parses each segment as a
    :class:`Pipeline`, and wraps them in a :class:`CommandList`. A line with no
    ``&&`` yields a single-pipeline list.

    Args:
        line: The raw input line.

    Returns:
        A :class:`CommandList` with one entry per ``&&``-separated segment.

    Raises:
        ParseError: Empty input, an empty segment (``&&`` at start/end or
            ``&& &&``), or any single-pipeline parse error.
    """
    tokens = tokenize(line)
    if not tokens:
        raise ParseError("empty input")

    # Split tokens on AND_IF boundaries.
    segments: list[list[Token]] = []
    current: list[Token] = []
    operators: list[str] = []
    for tok in tokens:
        if tok.kind is TokenKind.AND_IF:
            if not current:
                raise ParseError("'&&' with no command on its left")
            segments.append(current)
            operators.append("&&")
            current = []
        else:
            current.append(tok)
    if not current:
        raise ParseError("'&&' with no command on its right")
    segments.append(current)

    # Parse each segment as a single Pipeline by re-running the single-pipeline
    # logic on its source slice. We reconstruct the source slice from the
    # original line by re-splitting on the operator (good enough for raw).
    raw_parts = line.split("&&") if "&&" in line else [line]
    pipelines: list[Pipeline] = []
    for idx, _ in enumerate(segments):
        seg_raw = raw_parts[idx].strip() if idx < len(raw_parts) else ""
        pipelines.append(parse(seg_raw))

    return CommandList(pipelines=pipelines, operators=operators, raw=line)
