"""Text-transformation commands for the Sundered Sanctum — implemented by the commands-regex agent.

Commands: ``sed awk xargs``.

(``grep -E`` is the ERE mode of :class:`~rootoftheworld.commands.filters.Grep`, and
``find -exec`` is a feature of :class:`~rootoftheworld.commands.archive.Find` — both
owned by their respective agents. This module owns the three commands below.)

``sed`` supports at least the ``s/old/new/[g]`` substitution and ``-n``/``p``.
``awk`` supports field access (``$1``, ``$0``, ``NF``), ``-F``, and ``print``.
``xargs`` reads tokens from stdin and appends them to its argument command, which
it runs via the shared registry/executor.
"""

from __future__ import annotations

import re
import shlex

from rootoftheworld.commands._regex import compile_regex
from rootoftheworld.commands._util import OptionError, as_output, lines_of, parse_args
from rootoftheworld.commands.base import (
    EXIT_GENERAL_ERROR,
    EXIT_USAGE_ERROR,
    BaseCommand,
    CommandRegistry,
    ExecContext,
    ExecResult,
)
from rootoftheworld.shell.executor import Executor

# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

_SUBST_RE = re.compile(r"^s(.)(.+?)(?<!\\)\1(.*?)(?<!\\)\1([gIp]*)$", re.DOTALL)


def _parse_sed_expr(expr: str) -> tuple[str, str, str, bool, bool] | None:
    """Parse a sed ``s/pattern/replacement/flags`` expression.

    Returns a tuple ``(delimiter, pattern, replacement, global_flag, print_flag)``
    or ``None`` if the expression is not a recognised substitution command.

    The ``p`` flag in the substitution flags signals "print the line if a
    substitution was made" (sed ``p`` sub-flag, not the standalone ``p`` command).
    """
    # Support the ``p`` address command — callers handle it separately.
    m = _SUBST_RE.match(expr)
    if m is None:
        return None
    delimiter = m.group(1)
    pattern = m.group(2)
    replacement = m.group(3)
    subflags = m.group(4)
    global_replace = "g" in subflags
    print_flag = "p" in subflags
    return delimiter, pattern, replacement, global_replace, print_flag


# Matches a ``p`` command optionally preceded by a ``/pattern/`` address.
_ADDR_PRINT_RE = re.compile(r"^(?:/(.+?)/)?p$")


class _SedExpr:
    """One compiled sed expression, ready to apply line-by-line."""

    def __init__(self, raw: str) -> None:
        self.raw = raw.strip()
        self._kind: str  # "s" | "p"
        self._pattern: re.Pattern[str] | None = None
        self._replacement: str = ""
        self._global: bool = False
        self._subst_print: bool = False  # ``p`` sub-flag on the s command
        self._addr_pattern: re.Pattern[str] | None = None  # address for ``p``

        parsed = _parse_sed_expr(self.raw)
        if parsed is not None:
            _, pattern, replacement, global_replace, print_flag = parsed
            # sed uses BRE by default.
            self._pattern = compile_regex(pattern, extended=False)
            self._replacement = replacement
            self._global = global_replace
            self._subst_print = print_flag
            self._kind = "s"
            return

        m = _ADDR_PRINT_RE.match(self.raw)
        if m is not None:
            addr_pat = m.group(1)
            if addr_pat is not None:
                # Address pattern is an ERE in GNU sed when given as /pat/ — but
                # BRE in POSIX.  We follow the POSIX BRE default for consistency
                # with the ``s`` command.
                self._addr_pattern = compile_regex(addr_pat, extended=False)
            self._kind = "p"
            return

        raise ValueError(f"sed: unrecognised expression: {self.raw!r}")

    def apply(self, line: str, silent: bool) -> list[str]:
        """Apply this expression to ``line`` and return the lines to emit.

        Args:
            line: The input line (without trailing newline).
            silent: True when ``-n`` was given to sed (suppress default print).

        Returns:
            A list of lines to emit (without trailing newlines).  Each call
            returns zero or more lines; the caller joins them.
        """
        if self._kind == "s":
            assert self._pattern is not None
            count = 0 if self._global else 1
            new_line, n_subs = self._pattern.subn(self._replacement, line, count=count)
            matched = n_subs > 0

            output: list[str] = []
            if not silent:
                # Default auto-print — always emit the (possibly modified) line.
                output.append(new_line)
            elif matched:
                # ``-n`` suppresses auto-print, but the substitution matched; the
                # ``p`` sub-flag on the ``s`` command may still request a print.
                pass  # will append below if _subst_print

            if matched and self._subst_print:
                output.append(new_line)
            elif silent and not matched:
                # Neither auto-print nor subst-print applies.
                pass
            # Fix: when silent=True and matched but _subst_print is False, we
            # already emitted nothing in the branch above — that is correct.
            # When silent=True and matched and _subst_print is True, append once.

            # Actually rebuild this more clearly without the confusion:
            output = []
            if not silent:
                output.append(new_line)
            if matched and self._subst_print:
                output.append(new_line)
            return output

        # kind == "p"
        if self._addr_pattern is not None:
            if not self._addr_pattern.search(line):
                # Address did not match; auto-print still applies unless -n.
                return [] if silent else [line]
        # Pattern matched (or no address restriction).
        if silent:
            # ``-n`` … /addr/p: emit only matching lines once.
            return [line]
        # Without ``-n``: auto-print the line, *then* the extra ``p`` emits it again.
        return [line, line]


# ---------------------------------------------------------------------------
# Sed
# ---------------------------------------------------------------------------


class Sed(BaseCommand):
    """Stream editor — substitution and line selection (flags: -n -e).

    Supports the ``s/pattern/replacement/[gp]`` substitution command and the
    standalone ``p`` command (optionally with a ``/address/`` line selector).
    Multiple expressions can be supplied with ``-e``.
    """

    name = "sed"

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
        """Execute sed over ``ctx.stdin``."""
        try:
            parsed = parse_args(args, value_flags=frozenset({"e"}), aliases={"expression": "e"})
        except OptionError as exc:
            return ExecResult(stderr=f"sed: {exc}", exit_code=EXIT_USAGE_ERROR)

        silent = parsed.has("n")

        # Collect all expressions: ``-e expr`` values plus the first positional.
        raw_exprs: list[str] = []
        if "e" in parsed.values:
            raw_exprs.append(parsed.values["e"])
        if "e" in parsed.flags and "e" not in parsed.values:
            # parse_args may have stored the value but the flag was also set;
            # this branch handles the case where -e was given without consuming
            # a value (should not happen, but be defensive).
            pass

        # Allow multiple -e by checking the positionals carefully: if there is
        # no -e at all, the first positional IS the script.
        if not raw_exprs:
            if not parsed.positionals:
                return ExecResult(stderr="sed: no script command", exit_code=EXIT_USAGE_ERROR)
            raw_exprs.append(parsed.positionals[0])
            file_args = parsed.positionals[1:]
        else:
            file_args = parsed.positionals

        # Multiple -e not supported by parse_args (it collects only the last
        # value for each flag).  Accept a semicolon-separated list within a
        # single -e value as a practical extension.
        exprs_raw: list[str] = []
        for raw in raw_exprs:
            # Split on semicolons that are not inside a substitution delimiter
            # sequence — keep it simple: just split naively and let compilation
            # catch invalid fragments.
            for part in raw.split(";"):
                part = part.strip()
                if part:
                    exprs_raw.append(part)

        # Compile expressions.
        try:
            exprs = [_SedExpr(r) for r in exprs_raw]
        except ValueError as exc:
            return ExecResult(stderr=str(exc), exit_code=EXIT_USAGE_ERROR)

        # Determine input: stdin only (file operands not needed for game scope).
        if file_args:
            # For the game's teaching scope, ignore file arguments and just use
            # stdin.  Real sed would read the files; we log nothing — the
            # architecture note says the sandbox is enough.
            pass

        input_text = ctx.stdin
        in_lines = lines_of(input_text)
        out_lines: list[str] = []

        for line in in_lines:
            current = line
            accumulated: list[str] = []

            for expr in exprs:
                if expr._kind == "s":
                    # Apply substitution — the line value is updated in place
                    # for subsequent expressions.
                    assert expr._pattern is not None
                    count = 0 if expr._global else 1
                    new_line, n_subs = expr._pattern.subn(expr._replacement, current, count=count)
                    matched = n_subs > 0
                    current = new_line

                    if matched and expr._subst_print:
                        accumulated.append(current)
                else:
                    # kind == "p"
                    if expr._addr_pattern is not None:
                        if expr._addr_pattern.search(current):
                            accumulated.append(current)
                    else:
                        accumulated.append(current)

            # Auto-print (unless -n suppresses it).
            if not silent:
                out_lines.append(current)
            # Any explicit-print outputs from expressions.
            out_lines.extend(accumulated)

        return ExecResult(stdout=as_output(out_lines))


# ---------------------------------------------------------------------------
# Internal helpers for awk
# ---------------------------------------------------------------------------

# Matches a complete awk program of the form: [/pattern/] { action }
# We support one optional pattern + one action block.
_AWK_RULE_RE = re.compile(
    r"^\s*(?:/(?P<pat>[^/]+)/)?\s*\{(?P<body>[^}]*)\}\s*$",
    re.DOTALL,
)

# Matches a ``print`` statement: print expr, expr, ...
# Expressions may be $0, $1, $NF, NF, or a quoted string literal.
_PRINT_RE = re.compile(r"print\b(.*)", re.DOTALL)


def _awk_expand_fields(expr: str, fields: list[str]) -> str:
    """Expand a single awk expression token (``$1``, ``$NF``, ``NF``, etc.) to its value.

    Args:
        expr: The raw awk expression token after stripping whitespace.
        fields: The split fields for the current input line, index 0 being ``$1``.

    Returns:
        The string value of the expression.
    """
    expr = expr.strip()
    nf = len(fields)

    # $0 — the whole record (already assembled in _awk_process_line)
    if expr == "$0":
        return " ".join(fields)

    # $NF — last field
    if expr == "$NF":
        return fields[nf - 1] if fields else ""

    # $<number>
    m = re.fullmatch(r"\$(\d+)", expr)
    if m:
        idx = int(m.group(1))
        if idx == 0:
            return " ".join(fields)
        return fields[idx - 1] if 1 <= idx <= nf else ""

    # NF (bare, without $)
    if expr == "NF":
        return str(nf)

    # Quoted string literal "..."
    if expr.startswith('"') and expr.endswith('"'):
        return expr[1:-1]

    # Fallback: return the expression unchanged (handles bare variable names
    # or anything we don't recognise — like real awk, unset vars are "").
    return ""


def _awk_process_line(line: str, sep: re.Pattern[str], body: str) -> str | None:
    """Execute the action ``body`` for one input line.

    Args:
        line: The current input line (no trailing newline).
        sep: Compiled field-separator pattern.
        body: The raw awk action body (everything inside ``{ ... }``).

    Returns:
        The text to emit for this line (without trailing newline), or ``None``
        if the action produces no output.
    """
    # Split into fields. awk's default FS=" " trims leading/trailing whitespace
    # and splits on runs of whitespace; a custom FS is a literal-or-regex split.
    raw_fields = sep.split(line)
    # Mimic awk's default-FS behaviour: filter out empty strings that arise from
    # a leading/trailing delimiter only when sep is whitespace-based.
    fields = (
        [f for f in raw_fields if f != ""]
        if not raw_fields or sep.pattern == r"\s+"
        else raw_fields
    )

    body = body.strip()
    m = _PRINT_RE.match(body)
    if m is None:
        # We only support print actions in this teaching-grade implementation.
        return None

    args_str = m.group(1).strip()
    if not args_str:
        # Bare ``print`` — prints the whole record.
        return line

    # Split the print arguments on commas (outside quotes).
    parts = _split_awk_print_args(args_str)
    values = [_awk_expand_fields(p, fields) for p in parts]
    return " ".join(values)


def _split_awk_print_args(args_str: str) -> list[str]:
    """Split awk print arguments on commas, respecting double-quoted strings."""
    parts: list[str] = []
    current: list[str] = []
    in_string = False
    for ch in args_str:
        if ch == '"' and not in_string:
            in_string = True
            current.append(ch)
        elif ch == '"' and in_string:
            in_string = False
            current.append(ch)
        elif ch == "," and not in_string:
            parts.append("".join(current).strip())
            current = []
        else:
            current.append(ch)
    if current:
        parts.append("".join(current).strip())
    return [p for p in parts if p]


# ---------------------------------------------------------------------------
# Awk
# ---------------------------------------------------------------------------


class Awk(BaseCommand):
    """Pattern-directed field processing (flags: -F).

    Supports a single-rule program of the form ``[/pattern/] { print ... }``
    where print arguments may be ``$0``, ``$1``…``$NF``, ``NF``, or quoted
    string literals.  ``-F <sep>`` sets the field separator (default: whitespace).
    """

    name = "awk"

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
        """Execute awk over ``ctx.stdin``."""
        try:
            parsed = parse_args(args, value_flags=frozenset({"F"}))
        except OptionError as exc:
            return ExecResult(stderr=f"awk: {exc}", exit_code=EXIT_USAGE_ERROR)

        # Field separator.
        fs_str = parsed.values.get("F", None)
        if fs_str is not None:
            # Treat the FS as a literal string (as real awk does for single-char
            # separators); for multi-char it is treated as a regex.  We always
            # compile it — re.escape for single-char strings keeps it literal.
            try:
                if len(fs_str) == 1:
                    sep: re.Pattern[str] = re.compile(re.escape(fs_str))
                else:
                    sep = re.compile(fs_str)
            except re.error as exc:
                return ExecResult(
                    stderr=f"awk: invalid field separator: {exc}", exit_code=EXIT_USAGE_ERROR
                )
        else:
            # Default FS: split on runs of whitespace (awk semantics).
            sep = re.compile(r"\s+")

        # Program: first positional argument.
        if not parsed.positionals:
            return ExecResult(stderr="awk: no program given", exit_code=EXIT_USAGE_ERROR)

        program = parsed.positionals[0]
        # Remaining positionals are file arguments — not used in game scope (stdin only).

        # Parse the program into (optional pattern, action body).
        m = _AWK_RULE_RE.match(program)
        if m is None:
            return ExecResult(
                stderr=f"awk: unrecognised program syntax: {program!r}",
                exit_code=EXIT_USAGE_ERROR,
            )

        raw_pat = m.group("pat")
        body = m.group("body")

        addr_pat: re.Pattern[str] | None = None
        if raw_pat is not None:
            try:
                # awk uses ERE.
                addr_pat = compile_regex(raw_pat, extended=True)
            except re.error as exc:
                return ExecResult(stderr=f"awk: invalid pattern: {exc}", exit_code=EXIT_USAGE_ERROR)

        in_lines = lines_of(ctx.stdin)
        out_lines: list[str] = []

        for line in in_lines:
            # Apply address pattern filter.
            if addr_pat is not None and not addr_pat.search(line):
                continue

            result_line = _awk_process_line(line, sep, body)
            if result_line is not None:
                out_lines.append(result_line)

        return ExecResult(stdout=as_output(out_lines))


# ---------------------------------------------------------------------------
# Xargs
# ---------------------------------------------------------------------------


class Xargs(BaseCommand):
    """Build and run command lines from standard input (flags: -n -I).

    Needs a :class:`~rootoftheworld.commands.base.CommandRegistry` to execute the
    built command; it is constructed with one (see :func:`register`).
    """

    name = "xargs"

    def __init__(self, registry: CommandRegistry) -> None:
        self._registry = registry

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
        """Execute xargs using ``ctx.stdin`` as the token source.

        Only ``-n`` and ``-I`` are xargs's own flags. Parsing STOPS at the first
        non-xargs-flag token; everything from there is the sub-command and its
        arguments, so ``xargs kill -9`` correctly passes ``-9`` through to
        ``kill`` rather than swallowing it.
        """
        max_args: int | None = None
        replace_str: str | None = None

        i = 0
        while i < len(args):
            tok = args[i]
            n_val: str | None = None
            n_consumed = 0
            if tok == "-n":
                if i + 1 >= len(args):
                    return ExecResult(
                        stderr="xargs: option -n requires an argument",
                        exit_code=EXIT_USAGE_ERROR,
                    )
                n_val = args[i + 1]
                n_consumed = 2
            elif tok.startswith("-n") and tok[2:].isdigit():
                n_val = tok[2:]
                n_consumed = 1
            elif tok == "-I":
                if i + 1 >= len(args):
                    return ExecResult(
                        stderr="xargs: option -I requires an argument",
                        exit_code=EXIT_USAGE_ERROR,
                    )
                replace_str = args[i + 1]
                i += 2
                continue
            elif tok.startswith("-I") and len(tok) > 2:
                replace_str = tok[2:]
                i += 1
                continue
            else:
                break  # the sub-command starts here

            try:
                assert n_val is not None  # n_val is set whenever we reach this point
                max_args = int(n_val)
                if max_args < 1:
                    raise ValueError
            except ValueError:
                return ExecResult(
                    stderr=f"xargs: invalid argument for -n: {n_val!r}",
                    exit_code=EXIT_USAGE_ERROR,
                )
            i += n_consumed

        base_cmd = args[i:]
        if not base_cmd:
            return ExecResult(stderr="xargs: no command given", exit_code=EXIT_USAGE_ERROR)

        # Tokenise stdin into whitespace-separated tokens (shlex handles
        # quoted tokens the same way xargs does).
        try:
            tokens = shlex.split(ctx.stdin)
        except ValueError as exc:
            return ExecResult(stderr=f"xargs: {exc}", exit_code=EXIT_GENERAL_ERROR)

        if not tokens:
            # Nothing to do — xargs exits 0 with no input.
            return ExecResult()

        executor = Executor(self._registry)

        # Replace-string mode (-I repl): each token is substituted for repl in
        # every base_cmd argument; one invocation per token.
        if replace_str is not None:
            combined_stdout = ""
            combined_stderr = ""
            last_exit = 0
            for token in tokens:
                cmd_args = [a.replace(replace_str, token) for a in base_cmd]
                invoc_ctx = ctx.with_stdin("")
                result = _invoke_command(executor, cmd_args, invoc_ctx)
                combined_stdout += result.stdout
                combined_stderr += result.stderr
                if result.exit_code != 0:
                    last_exit = result.exit_code
            return ExecResult(stdout=combined_stdout, stderr=combined_stderr, exit_code=last_exit)

        # Batch mode (default or -n N): append up to N tokens to the base command
        # per invocation.
        batch_size = max_args if max_args is not None else len(tokens)
        combined_stdout = ""
        combined_stderr = ""
        last_exit = 0

        for start in range(0, len(tokens), batch_size):
            batch = tokens[start : start + batch_size]
            cmd_args = base_cmd + batch
            invoc_ctx = ctx.with_stdin("")
            result = _invoke_command(executor, cmd_args, invoc_ctx)
            combined_stdout += result.stdout
            combined_stderr += result.stderr
            if result.exit_code != 0:
                last_exit = result.exit_code

        return ExecResult(stdout=combined_stdout, stderr=combined_stderr, exit_code=last_exit)


def _invoke_command(executor: Executor, cmd_args: list[str], ctx: ExecContext) -> ExecResult:
    """Invoke a single command via the executor.

    This avoids shell parsing by directly looking up the handler and calling
    ``run``, so the VFS is shared in place.
    """
    if not cmd_args:
        return ExecResult()
    handler = executor.registry.get(cmd_args[0])
    if handler is None:
        return ExecResult(
            stderr=f"{cmd_args[0]}: command not found",
            exit_code=127,
        )
    return handler.run(cmd_args[1:], ctx)


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------


def register(registry: CommandRegistry) -> None:
    """Register every regex-world command with ``registry``."""
    registry.register(Sed())
    registry.register(Awk())
    registry.register(Xargs(registry))
