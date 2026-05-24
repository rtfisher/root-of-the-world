"""Stream-filter commands for World 2 — implemented by the commands-filters agent.

Commands: ``grep wc sort uniq head tail cut echo``.

These commands read :attr:`ExecContext.stdin` when given no file operands, which is
what makes pipelines work. ``grep`` supports ``-i -v -n -c -E`` (``-E`` selects
ERE via :mod:`rootoftheworld.commands._regex`). ``sort`` supports ``-n -r -u``;
``uniq`` supports ``-c -d``; ``head``/``tail`` support ``-n``; ``cut`` supports
``-d -f -c``; ``wc`` supports ``-l -w -c``.
"""

from __future__ import annotations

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
from rootoftheworld.vfs.errors import VFSError

# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

_DEFAULT_HEAD_TAIL_N = 10


def _expand_dash_number(args: list[str]) -> list[str]:
    """Rewrite POSIX-style ``-N`` shorthand into ``-n N`` for head / tail.

    Real ``head`` and ``tail`` accept three equivalent forms for the count:

    * ``head -n 3 file``  (POSIX)
    * ``head -n3 file``   (no space)
    * ``head -3 file``    (old-school shorthand — a bare ``-`` followed by digits)

    Our :func:`parse_args` handles the first two natively, but ``-3`` looks to
    it like a flag named ``3``. Pre-expanding the shorthand into ``-n 3`` lets
    the shared parser do its job and keeps the call sites simple.
    """
    out: list[str] = []
    for token in args:
        if len(token) >= 2 and token.startswith("-") and token[1:].isdigit():
            out.extend(["-n", token[1:]])
        else:
            out.append(token)
    return out


def _read_inputs(positionals: list[str], ctx: ExecContext) -> tuple[list[str], str | None]:
    """Return (lines, error_message) from stdin or named file operands.

    When ``positionals`` is empty, ``ctx.stdin`` is the input source — this is
    the canonical pipe-support contract. When file operands are given, each is
    read via ``ctx.vfs.read_file``; any VFS error is returned as an error message
    and lines up to that point are discarded so the caller can emit ``exit_code=1``.
    """
    if not positionals:
        return lines_of(ctx.stdin), None

    all_lines: list[str] = []
    for path in positionals:
        try:
            content = ctx.vfs.read_file(path, ctx.cwd)
        except VFSError as exc:
            return [], str(exc)
        all_lines.extend(lines_of(content))
    return all_lines, None


def _parse_int_value(raw: str, flag: str) -> tuple[int | None, str | None]:
    """Parse an integer option value; return (value, error_message)."""
    try:
        return int(raw), None
    except ValueError:
        return None, f"{flag}: invalid count -- '{raw}'"


# ---------------------------------------------------------------------------
# grep
# ---------------------------------------------------------------------------


class Grep(BaseCommand):
    """Print lines matching a pattern (flags: -i -v -n -c -E)."""

    name = "grep"

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:  # noqa: C901
        try:
            parsed = parse_args(args)
        except OptionError as exc:
            return ExecResult(stderr=f"grep: {exc}", exit_code=EXIT_USAGE_ERROR)

        if not parsed.positionals:
            return ExecResult(
                stderr="grep: usage: grep [-ivncE] PATTERN [FILE...]",
                exit_code=EXIT_USAGE_ERROR,
            )

        pattern_str = parsed.positionals[0]
        file_operands = parsed.positionals[1:]

        extended = parsed.has("E")
        ignore_case = parsed.has("i")
        invert = parsed.has("v")
        number = parsed.has("n")
        count_only = parsed.has("c")

        try:
            regex = compile_regex(pattern_str, extended=extended, ignore_case=ignore_case)
        except Exception as exc:
            return ExecResult(stderr=f"grep: invalid regex: {exc}", exit_code=EXIT_USAGE_ERROR)

        # Collect input lines (stdin or files).
        if not file_operands:
            input_lines = lines_of(ctx.stdin)
        else:
            input_lines = []
            for path in file_operands:
                try:
                    content = ctx.vfs.read_file(path, ctx.cwd)
                except VFSError as exc:
                    return ExecResult(stderr=f"grep: {exc}", exit_code=EXIT_GENERAL_ERROR)
                input_lines.extend(lines_of(content))

        matched: list[str] = []
        for lineno, line in enumerate(input_lines, start=1):
            hit = regex.search(line) is not None
            if invert:
                hit = not hit
            if not hit:
                continue
            if count_only:
                # In count mode we just accumulate; formatting happens below.
                matched.append(line)
                continue
            if number:
                matched.append(f"{lineno}:{line}")
            else:
                matched.append(line)

        if count_only:
            # grep -c always prints the count, regardless of -n/-v.
            count_lines = [str(len(matched))]
            return ExecResult(stdout=as_output(count_lines), exit_code=0 if matched else 1)

        exit_code = 0 if matched else 1
        return ExecResult(stdout=as_output(matched), exit_code=exit_code)

    def complete(self, partial: str, ctx: ExecContext) -> list[str]:
        return [f for f in ["-i", "-v", "-n", "-c", "-E"] if f.startswith(partial)]


# ---------------------------------------------------------------------------
# wc
# ---------------------------------------------------------------------------


class Wc(BaseCommand):
    """Count lines, words, and bytes (flags: -l -w -c)."""

    name = "wc"

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
        try:
            parsed = parse_args(args)
        except OptionError as exc:
            return ExecResult(stderr=f"wc: {exc}", exit_code=EXIT_USAGE_ERROR)

        count_lines = parsed.has("l")
        count_words = parsed.has("w")
        count_bytes = parsed.has("c")

        # Default: show all three counts when no flags specified.
        show_all = not (count_lines or count_words or count_bytes)

        input_lines, error = _read_inputs(parsed.positionals, ctx)
        if error is not None:
            return ExecResult(stderr=f"wc: {error}", exit_code=EXIT_GENERAL_ERROR)

        text = as_output(input_lines)
        nl_count = text.count("\n")
        word_count = len(text.split())
        byte_count = len(text.encode())

        parts: list[str] = []
        if show_all or count_lines:
            parts.append(f"{nl_count:>8}")
        if show_all or count_words:
            parts.append(f"{word_count:>8}")
        if show_all or count_bytes:
            parts.append(f"{byte_count:>8}")

        return ExecResult(stdout="".join(parts).rstrip() + "\n")

    def complete(self, partial: str, ctx: ExecContext) -> list[str]:
        return [f for f in ["-l", "-w", "-c"] if f.startswith(partial)]


# ---------------------------------------------------------------------------
# sort
# ---------------------------------------------------------------------------


class Sort(BaseCommand):
    """Sort lines of text (flags: -n -r -u)."""

    name = "sort"

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
        try:
            parsed = parse_args(args)
        except OptionError as exc:
            return ExecResult(stderr=f"sort: {exc}", exit_code=EXIT_USAGE_ERROR)

        numeric = parsed.has("n")
        reverse = parsed.has("r")
        unique = parsed.has("u")

        input_lines, error = _read_inputs(parsed.positionals, ctx)
        if error is not None:
            return ExecResult(stderr=f"sort: {error}", exit_code=EXIT_GENERAL_ERROR)

        def sort_key(line: str) -> float | str:
            if numeric:
                # Numeric sort: strip leading whitespace, parse the leading number.
                stripped = line.lstrip()
                # Extract a numeric prefix (including sign/decimal).
                num_str = ""
                for ch in stripped:
                    if ch in "0123456789.-+" or (not num_str and ch in "-+"):
                        num_str += ch
                    else:
                        break
                try:
                    return float(num_str) if num_str else 0.0
                except ValueError:
                    return 0.0
            return line

        sorted_lines = sorted(input_lines, key=sort_key, reverse=reverse)

        if unique:
            # Deduplicate while preserving the sorted order (same as coreutils sort -u).
            seen: set[str] = set()
            deduped: list[str] = []
            for line in sorted_lines:
                if line not in seen:
                    seen.add(line)
                    deduped.append(line)
            sorted_lines = deduped

        return ExecResult(stdout=as_output(sorted_lines))

    def complete(self, partial: str, ctx: ExecContext) -> list[str]:
        return [f for f in ["-n", "-r", "-u"] if f.startswith(partial)]


# ---------------------------------------------------------------------------
# uniq
# ---------------------------------------------------------------------------


class Uniq(BaseCommand):
    """Filter adjacent duplicate lines (flags: -c -d)."""

    name = "uniq"

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
        try:
            parsed = parse_args(args)
        except OptionError as exc:
            return ExecResult(stderr=f"uniq: {exc}", exit_code=EXIT_USAGE_ERROR)

        count_prefix = parsed.has("c")
        # -d: only print lines that have a duplicate (appear more than once adjacently).
        duplicates_only = parsed.has("d")

        input_lines, error = _read_inputs(parsed.positionals, ctx)
        if error is not None:
            return ExecResult(stderr=f"uniq: {error}", exit_code=EXIT_GENERAL_ERROR)

        if not input_lines:
            return ExecResult(stdout="")

        # Build runs of adjacent identical lines.
        runs: list[tuple[int, str]] = []
        current = input_lines[0]
        run_len = 1
        for line in input_lines[1:]:
            if line == current:
                run_len += 1
            else:
                runs.append((run_len, current))
                current = line
                run_len = 1
        runs.append((run_len, current))

        output_lines: list[str] = []
        for count, line in runs:
            if duplicates_only and count < 2:
                continue
            if count_prefix:
                # coreutils format: "%7d %s" (7-wide right-justified count, space, then line).
                output_lines.append(f"{count:7} {line}")
            else:
                output_lines.append(line)

        return ExecResult(stdout=as_output(output_lines))

    def complete(self, partial: str, ctx: ExecContext) -> list[str]:
        return [f for f in ["-c", "-d"] if f.startswith(partial)]


# ---------------------------------------------------------------------------
# head
# ---------------------------------------------------------------------------


class Head(BaseCommand):
    """Print the first lines of input (flag: -n)."""

    name = "head"

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
        args = _expand_dash_number(args)  # allow "head -3 file" shorthand
        try:
            parsed = parse_args(args, value_flags=frozenset({"n"}))
        except OptionError as exc:
            return ExecResult(stderr=f"head: {exc}", exit_code=EXIT_USAGE_ERROR)

        n = _DEFAULT_HEAD_TAIL_N
        if parsed.has("n"):
            value, err = _parse_int_value(parsed.values["n"], "head -n")
            if err is not None:
                return ExecResult(stderr=f"head: {err}", exit_code=EXIT_USAGE_ERROR)
            assert value is not None
            if value < 0:
                return ExecResult(
                    stderr=f"head: invalid number of lines: '{parsed.values['n']}'",
                    exit_code=EXIT_USAGE_ERROR,
                )
            n = value

        input_lines, error = _read_inputs(parsed.positionals, ctx)
        if error is not None:
            return ExecResult(stderr=f"head: {error}", exit_code=EXIT_GENERAL_ERROR)

        return ExecResult(stdout=as_output(input_lines[:n]))

    def complete(self, partial: str, ctx: ExecContext) -> list[str]:
        return ["-n"] if "-n".startswith(partial) else []


# ---------------------------------------------------------------------------
# tail
# ---------------------------------------------------------------------------


class Tail(BaseCommand):
    """Print the last lines of input (flag: -n)."""

    name = "tail"

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
        args = _expand_dash_number(args)  # allow "tail -3 file" shorthand
        try:
            parsed = parse_args(args, value_flags=frozenset({"n"}))
        except OptionError as exc:
            return ExecResult(stderr=f"tail: {exc}", exit_code=EXIT_USAGE_ERROR)

        n = _DEFAULT_HEAD_TAIL_N
        if parsed.has("n"):
            value, err = _parse_int_value(parsed.values["n"], "tail -n")
            if err is not None:
                return ExecResult(stderr=f"tail: {err}", exit_code=EXIT_USAGE_ERROR)
            assert value is not None
            if value < 0:
                return ExecResult(
                    stderr=f"tail: invalid number of lines: '{parsed.values['n']}'",
                    exit_code=EXIT_USAGE_ERROR,
                )
            n = value

        input_lines, error = _read_inputs(parsed.positionals, ctx)
        if error is not None:
            return ExecResult(stderr=f"tail: {error}", exit_code=EXIT_GENERAL_ERROR)

        result_lines = input_lines[-n:] if n > 0 else []
        return ExecResult(stdout=as_output(result_lines))

    def complete(self, partial: str, ctx: ExecContext) -> list[str]:
        return ["-n"] if "-n".startswith(partial) else []


# ---------------------------------------------------------------------------
# cut
# ---------------------------------------------------------------------------

_CUT_DEFAULT_DELIM = "\t"


def _apply_field_spec(spec: str, parts: list[str]) -> list[str]:
    """Apply a field/column spec to a list of split parts, returning selected items as a list."""
    selected: list[str] = []
    for raw_part in spec.split(","):
        raw_part = raw_part.strip()
        if "-" in raw_part:
            lo_s, hi_s = raw_part.split("-", 1)
            lo = int(lo_s) if lo_s else 1
            if hi_s == "":
                # Open-ended: take from lo to end.
                selected.extend(parts[lo - 1 :])
            else:
                hi = int(hi_s)
                selected.extend(parts[lo - 1 : hi])
        else:
            n = int(raw_part)
            if n - 1 < len(parts):
                selected.append(parts[n - 1])
    return selected


def _apply_char_spec(spec: str, line: str) -> str:
    """Apply a character-position spec to a string, returning selected characters joined."""
    selected: list[str] = []
    for raw_part in spec.split(","):
        raw_part = raw_part.strip()
        if "-" in raw_part:
            lo_s, hi_s = raw_part.split("-", 1)
            lo = int(lo_s) if lo_s else 1
            if hi_s == "":
                selected.append(line[lo - 1 :])
            else:
                hi = int(hi_s)
                selected.append(line[lo - 1 : hi])
        else:
            n = int(raw_part)
            if n - 1 < len(line):
                selected.append(line[n - 1])
    return "".join(selected)


class Cut(BaseCommand):
    """Extract fields or character ranges from each line (flags: -d -f -c)."""

    name = "cut"

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:  # noqa: C901
        try:
            parsed = parse_args(args, value_flags=frozenset({"d", "f", "c"}))
        except OptionError as exc:
            return ExecResult(stderr=f"cut: {exc}", exit_code=EXIT_USAGE_ERROR)

        has_f = parsed.has("f")
        has_c_flag = parsed.has("c")

        if not has_f and not has_c_flag:
            return ExecResult(
                stderr="cut: you must specify a list of bytes, characters, or fields",
                exit_code=EXIT_USAGE_ERROR,
            )
        if has_f and has_c_flag:
            return ExecResult(
                stderr="cut: only one list may be specified",
                exit_code=EXIT_USAGE_ERROR,
            )

        delimiter = parsed.values.get("d", _CUT_DEFAULT_DELIM)
        # -d only meaningful with -f; if supplied without -f, coreutils ignores it.

        field_spec = parsed.values.get("f", "")
        char_spec = parsed.values.get("c", "")

        input_lines, error = _read_inputs(parsed.positionals, ctx)
        if error is not None:
            return ExecResult(stderr=f"cut: {error}", exit_code=EXIT_GENERAL_ERROR)

        output_lines: list[str] = []
        if has_f:
            if not field_spec:
                return ExecResult(
                    stderr="cut: -f: field list is empty",
                    exit_code=EXIT_USAGE_ERROR,
                )
            for line in input_lines:
                parts = line.split(delimiter)
                try:
                    selected = _apply_field_spec(field_spec, parts)
                except (ValueError, IndexError):
                    return ExecResult(
                        stderr=f"cut: invalid field list: '{field_spec}'",
                        exit_code=EXIT_USAGE_ERROR,
                    )
                output_lines.append(delimiter.join(selected))
        else:
            # -c: character mode
            if not char_spec:
                return ExecResult(
                    stderr="cut: -c: character list is empty",
                    exit_code=EXIT_USAGE_ERROR,
                )
            for line in input_lines:
                try:
                    output_lines.append(_apply_char_spec(char_spec, line))
                except (ValueError, IndexError):
                    return ExecResult(
                        stderr=f"cut: invalid character list: '{char_spec}'",
                        exit_code=EXIT_USAGE_ERROR,
                    )

        return ExecResult(stdout=as_output(output_lines))

    def complete(self, partial: str, ctx: ExecContext) -> list[str]:
        return [f for f in ["-d", "-f", "-c"] if f.startswith(partial)]


# ---------------------------------------------------------------------------
# echo
# ---------------------------------------------------------------------------


class Echo(BaseCommand):
    """Write arguments to standard output (flag: -n)."""

    name = "echo"

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
        # echo's -n is special: it is only recognised if the very first argument
        # is literally "-n". It does NOT use parse_args (flag bundling would
        # incorrectly swallow e.g. "-nt" as -n -t).
        no_newline = False
        text_args = args
        if args and args[0] == "-n":
            no_newline = True
            text_args = args[1:]

        output = " ".join(text_args)
        if not no_newline:
            output += "\n"
        return ExecResult(stdout=output)

    def complete(self, partial: str, ctx: ExecContext) -> list[str]:
        return ["-n"] if "-n".startswith(partial) else []


# ---------------------------------------------------------------------------
# Registry entry point
# ---------------------------------------------------------------------------


def register(registry: CommandRegistry) -> None:
    """Register every filter command with ``registry``."""
    for command in (Grep, Wc, Sort, Uniq, Head, Tail, Cut, Echo):
        registry.register(command())
