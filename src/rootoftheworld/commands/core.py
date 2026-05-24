"""Core filesystem commands for World 1 — implemented by the commands-core agent.

Commands: ``pwd ls cd mkdir touch cat cp mv rm``.

Each handler's ``run`` must mirror coreutils behaviour for its supported flag
subset, write shell-accurate ``stderr`` on error, and return the right exit code.
``ls`` supports at least ``-a -l -h -t -r -R``; ``rm``/``cp`` support ``-r``;
``mkdir`` supports ``-p``. ``cd`` reports its target via ``ExecResult.new_cwd``.
"""

from __future__ import annotations

import math
from pathlib import PurePosixPath

from rootoftheworld.commands._util import OptionError, as_output, parse_args
from rootoftheworld.commands.base import (
    EXIT_GENERAL_ERROR,
    EXIT_USAGE_ERROR,
    BaseCommand,
    CommandRegistry,
    ExecContext,
    ExecResult,
)
from rootoftheworld.vfs.errors import (
    IsADirectory,
    NotADirectory,
    PathNotFound,
    VFSError,
)
from rootoftheworld.vfs.node import Node, NodeType


def _format_mode(node: Node) -> str:
    """Render a node's mode bits as a 10-character ls-style permission string.

    First character is 'd' for directory, 'l' for symlink, '-' for file.
    The remaining nine characters encode owner/group/other rwx bits.
    """
    if node.ntype is NodeType.DIR:
        kind = "d"
    elif node.ntype is NodeType.SYMLINK:
        kind = "l"
    else:
        kind = "-"

    m = node.mode
    bits = ""
    for shift in (6, 3, 0):
        triple = (m >> shift) & 0o7
        bits += "r" if triple & 4 else "-"
        bits += "w" if triple & 2 else "-"
        bits += "x" if triple & 1 else "-"
    return kind + bits


def _human_readable(size: int) -> str:
    """Convert a byte count to a human-readable string (e.g. '4.0K', '1.5M').

    Matches the coreutils ``-h`` convention: suffix K/M/G/T; one decimal place
    for values <10 of that unit, otherwise no decimal.  Values <1024 are shown
    as plain integers with no suffix.
    """
    if size < 1024:
        return str(size)
    for suffix in ("K", "M", "G", "T", "P", "E"):
        size_f = size / 1024
        if size_f < 1024 or suffix == "E":
            if size_f < 10:
                return f"{size_f:.1f}{suffix}"
            return f"{int(math.ceil(size_f)) if size_f == int(size_f) else int(size_f)}{suffix}"
        size = int(size_f * 1024) // 1024 * 1024 + (size % 1024)
        size = int(size_f * 1024)
    return str(size)


def _ls_long_line(node: Node, name: str, *, human: bool = False) -> str:
    """Format a single directory entry in ``ls -l`` style.

    Output columns: permissions nlink owner group size mtime name
    The mtime is a monotonic float stamp printed as an integer to keep output
    deterministic and testable (no real wall-clock dependency).
    """
    mode_str = _format_mode(node)
    nlink = node.nlink
    owner = node.owner
    group = node.group
    size = node.size
    size_str = _human_readable(size) if human else str(size)
    mtime_str = str(int(node.mtime))

    suffix = ""
    if node.is_symlink and node.symlink_target is not None:
        suffix = f" -> {node.symlink_target}"

    return f"{mode_str} {nlink} {owner} {group} {size_str} {mtime_str} {name}{suffix}"


class Pwd(BaseCommand):
    """Print the current working directory."""

    name = "pwd"

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
        # pwd ignores arguments in all common coreutils implementations.
        return ExecResult(stdout=str(ctx.cwd) + "\n")


class Ls(BaseCommand):
    """List directory contents (flags: -a -l -h -t -r -R)."""

    name = "ls"

    _LS_FLAGS = frozenset({"a", "l", "h", "t", "r", "R", "A", "1"})

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
        try:
            parsed = parse_args(args)
        except OptionError as exc:
            return ExecResult(stderr=f"ls: {exc}", exit_code=EXIT_USAGE_ERROR)

        unknown = parsed.flags - self._LS_FLAGS
        if unknown:
            flag = sorted(unknown)[0]
            return ExecResult(
                stderr=f"ls: invalid option -- '{flag}'",
                exit_code=EXIT_USAGE_ERROR,
            )

        show_hidden = parsed.has("a", "A")
        long_fmt = parsed.has("l")
        human = parsed.has("h")
        sort_by_time = parsed.has("t")
        reverse = parsed.has("r")
        recursive = parsed.has("R")

        targets = parsed.positionals if parsed.positionals else [str(ctx.cwd)]

        # Collect output lines across all targets.
        all_lines: list[str] = []
        errors: list[str] = []
        exit_code = 0

        def _list_dir(path: str, prefix: str | None) -> list[str]:
            """Return formatted lines for one directory, optionally with a header."""
            try:
                entries: list[Node] = ctx.vfs.list_dir(path, ctx.cwd)
            except PathNotFound as exc:
                errors.append(f"ls: cannot access '{path}': {exc.message}")
                return []
            except NotADirectory:
                # Caller handles non-directory targets directly.
                errors.append(f"ls: cannot access '{path}': not a directory")
                return []
            except VFSError as exc:
                errors.append(f"ls: {exc.message}")
                return []

            # Filter hidden files unless -a.
            if not show_hidden:
                entries = [e for e in entries if not e.name.startswith(".")]

            # Sorting: default alphabetical, or by mtime when -t.
            if sort_by_time:
                entries.sort(key=lambda n: n.mtime, reverse=not reverse)
            else:
                entries.sort(key=lambda n: n.name.lower(), reverse=reverse)

            result_lines: list[str] = []
            if prefix is not None:
                result_lines.append(prefix)

            for entry in entries:
                if long_fmt:
                    result_lines.append(_ls_long_line(entry, entry.name, human=human))
                else:
                    result_lines.append(entry.name)

            return result_lines

        # Separate file targets from directory targets.
        file_targets: list[str] = []
        dir_targets: list[str] = []

        for target in targets:
            try:
                node = ctx.vfs.resolve(target, ctx.cwd)
                if node.is_dir:
                    dir_targets.append(target)
                else:
                    file_targets.append(target)
            except VFSError as exc:
                errors.append(f"ls: cannot access '{target}': {exc.message}")
                exit_code = EXIT_GENERAL_ERROR

        # Files first (sorted), no header.
        if file_targets:
            file_nodes: list[tuple[str, Node]] = []
            for ft in file_targets:
                try:
                    n = ctx.vfs.resolve(ft, ctx.cwd)
                    file_nodes.append((ft, n))
                except VFSError:
                    pass

            if sort_by_time:
                file_nodes.sort(key=lambda x: x[1].mtime, reverse=not reverse)
            else:
                file_nodes.sort(key=lambda x: x[0].lower(), reverse=reverse)

            for fname, fnode in file_nodes:
                if long_fmt:
                    all_lines.append(_ls_long_line(fnode, fname, human=human))
                else:
                    all_lines.append(fname)

        # Directories: show header when multiple targets or recursive.
        multi = len(dir_targets) + len(file_targets) > 1
        for _i, dt in enumerate(dir_targets):
            # Add blank separator between sections.
            if all_lines and (multi or recursive):
                all_lines.append("")

            header: str | None = None
            if multi or recursive:
                header = f"{dt}:"

            lines = _list_dir(dt, header)
            all_lines.extend(lines)

            if recursive:
                # Walk subdirectories.
                try:
                    entries = ctx.vfs.list_dir(dt, ctx.cwd)
                except VFSError:
                    entries = []

                if not show_hidden:
                    entries = [e for e in entries if not e.name.startswith(".")]

                sub_dirs = [e for e in entries if e.is_dir]
                if sort_by_time:
                    sub_dirs.sort(key=lambda n: n.mtime, reverse=not reverse)
                else:
                    sub_dirs.sort(key=lambda n: n.name.lower(), reverse=reverse)

                for sub in sub_dirs:
                    # Construct full sub-path.
                    try:
                        abs_dt = str(ctx.vfs.normalize(dt, ctx.cwd))
                    except VFSError:
                        abs_dt = dt
                    sub_path = str(PurePosixPath(abs_dt) / sub.name)
                    all_lines.append("")
                    sub_lines = _list_dir(sub_path, f"{sub_path}:")
                    all_lines.extend(sub_lines)

        if errors:
            exit_code = EXIT_GENERAL_ERROR

        return ExecResult(
            stdout=as_output(all_lines),
            stderr="\n".join(errors) + ("\n" if errors else ""),
            exit_code=exit_code,
        )

    def complete(self, partial: str, ctx: ExecContext) -> list[str]:
        """Suggest ls flags for partial tokens starting with '-'."""
        all_flags = ["-a", "-l", "-h", "-t", "-r", "-R", "-A", "-1", "-la", "-lh", "-lt"]
        if partial.startswith("-"):
            return [f for f in all_flags if f.startswith(partial)]
        return []


class Cd(BaseCommand):
    """Change the working directory (reports the target via ExecResult.new_cwd)."""

    name = "cd"

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
        if len(args) == 0:
            # cd with no args goes to $HOME, or / if HOME not set.
            target = ctx.env.get("HOME", "/")
        elif len(args) == 1:
            target = args[0]
        else:
            return ExecResult(
                stderr="cd: too many arguments",
                exit_code=EXIT_USAGE_ERROR,
            )

        try:
            node = ctx.vfs.resolve(target, ctx.cwd)
        except PathNotFound as exc:
            return ExecResult(stderr=f"cd: {exc.message}", exit_code=EXIT_GENERAL_ERROR)
        except NotADirectory as exc:
            return ExecResult(stderr=f"cd: {exc.message}", exit_code=EXIT_GENERAL_ERROR)
        except VFSError as exc:
            return ExecResult(stderr=f"cd: {exc.message}", exit_code=EXIT_GENERAL_ERROR)

        if not node.is_dir:
            return ExecResult(
                stderr=f"cd: not a directory: {target}",
                exit_code=EXIT_GENERAL_ERROR,
            )

        new_cwd = ctx.vfs.normalize(target, ctx.cwd)
        return ExecResult(new_cwd=new_cwd)


class Mkdir(BaseCommand):
    """Create directories (flag: -p)."""

    name = "mkdir"

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
        try:
            parsed = parse_args(args)
        except OptionError as exc:
            return ExecResult(stderr=f"mkdir: {exc}", exit_code=EXIT_USAGE_ERROR)

        parents = parsed.has("p")

        if not parsed.positionals:
            return ExecResult(
                stderr="mkdir: missing operand",
                exit_code=EXIT_USAGE_ERROR,
            )

        exit_code = 0
        stderr_lines: list[str] = []

        for path in parsed.positionals:
            try:
                ctx.vfs.mkdir(path, ctx.cwd, parents=parents)
            except VFSError as exc:
                stderr_lines.append(f"mkdir: {exc.message}")
                exit_code = EXIT_GENERAL_ERROR

        return ExecResult(
            stderr="\n".join(stderr_lines) + ("\n" if stderr_lines else ""),
            exit_code=exit_code,
        )


class Touch(BaseCommand):
    """Create empty files or update mtimes."""

    name = "touch"

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
        try:
            parsed = parse_args(args)
        except OptionError as exc:
            return ExecResult(stderr=f"touch: {exc}", exit_code=EXIT_USAGE_ERROR)

        if not parsed.positionals:
            return ExecResult(
                stderr="touch: missing file operand",
                exit_code=EXIT_USAGE_ERROR,
            )

        exit_code = 0
        stderr_lines: list[str] = []

        for path in parsed.positionals:
            try:
                ctx.vfs.create_file(path, ctx.cwd)
            except IsADirectory as exc:
                stderr_lines.append(f"touch: {exc.message}")
                exit_code = EXIT_GENERAL_ERROR
            except VFSError as exc:
                stderr_lines.append(f"touch: {exc.message}")
                exit_code = EXIT_GENERAL_ERROR

        return ExecResult(
            stderr="\n".join(stderr_lines) + ("\n" if stderr_lines else ""),
            exit_code=exit_code,
        )


class Cat(BaseCommand):
    """Concatenate and print file contents."""

    name = "cat"

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
        try:
            parsed = parse_args(args)
        except OptionError as exc:
            return ExecResult(stderr=f"cat: {exc}", exit_code=EXIT_USAGE_ERROR)

        # If no file operands, read from stdin (enables piping).
        if not parsed.positionals:
            return ExecResult(stdout=ctx.stdin)

        exit_code = 0
        stdout_parts: list[str] = []
        stderr_lines: list[str] = []

        for path in parsed.positionals:
            if path == "-":
                # "-" means stdin in coreutils cat.
                stdout_parts.append(ctx.stdin)
                continue
            try:
                content = ctx.vfs.read_file(path, ctx.cwd)
                stdout_parts.append(content)
            except IsADirectory as exc:
                stderr_lines.append(f"cat: {exc.message}")
                exit_code = EXIT_GENERAL_ERROR
            except PathNotFound as exc:
                stderr_lines.append(f"cat: {exc.message}")
                exit_code = EXIT_GENERAL_ERROR
            except VFSError as exc:
                stderr_lines.append(f"cat: {exc.message}")
                exit_code = EXIT_GENERAL_ERROR

        return ExecResult(
            stdout="".join(stdout_parts),
            stderr="\n".join(stderr_lines) + ("\n" if stderr_lines else ""),
            exit_code=exit_code,
        )


class Cp(BaseCommand):
    """Copy files and directories (flag: -r/-R)."""

    name = "cp"

    _CP_FLAGS = frozenset({"r", "R"})

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
        try:
            parsed = parse_args(args)
        except OptionError as exc:
            return ExecResult(stderr=f"cp: {exc}", exit_code=EXIT_USAGE_ERROR)

        unknown = parsed.flags - self._CP_FLAGS
        if unknown:
            flag = sorted(unknown)[0]
            return ExecResult(
                stderr=f"cp: invalid option -- '{flag}'",
                exit_code=EXIT_USAGE_ERROR,
            )

        recursive = parsed.has("r", "R")

        if len(parsed.positionals) < 2:
            return ExecResult(
                stderr="cp: missing file operand",
                exit_code=EXIT_USAGE_ERROR,
            )

        *sources, destination = parsed.positionals

        exit_code = 0
        stderr_lines: list[str] = []

        for src in sources:
            try:
                ctx.vfs.copy(src, destination, ctx.cwd, recursive=recursive)
            except IsADirectory as exc:
                stderr_lines.append(f"cp: {exc.message}")
                exit_code = EXIT_GENERAL_ERROR
            except VFSError as exc:
                stderr_lines.append(f"cp: {exc.message}")
                exit_code = EXIT_GENERAL_ERROR

        return ExecResult(
            stderr="\n".join(stderr_lines) + ("\n" if stderr_lines else ""),
            exit_code=exit_code,
        )


class Mv(BaseCommand):
    """Move/rename files and directories."""

    name = "mv"

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
        try:
            parsed = parse_args(args)
        except OptionError as exc:
            return ExecResult(stderr=f"mv: {exc}", exit_code=EXIT_USAGE_ERROR)

        if len(parsed.positionals) < 2:
            return ExecResult(
                stderr="mv: missing file operand",
                exit_code=EXIT_USAGE_ERROR,
            )

        *sources, destination = parsed.positionals

        exit_code = 0
        stderr_lines: list[str] = []

        for src in sources:
            try:
                ctx.vfs.move(src, destination, ctx.cwd)
            except VFSError as exc:
                stderr_lines.append(f"mv: {exc.message}")
                exit_code = EXIT_GENERAL_ERROR

        return ExecResult(
            stderr="\n".join(stderr_lines) + ("\n" if stderr_lines else ""),
            exit_code=exit_code,
        )


class Rm(BaseCommand):
    """Remove files and directories (flags: -r/-R, -f)."""

    name = "rm"

    _RM_FLAGS = frozenset({"r", "R", "f"})

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
        try:
            parsed = parse_args(args)
        except OptionError as exc:
            return ExecResult(stderr=f"rm: {exc}", exit_code=EXIT_USAGE_ERROR)

        unknown = parsed.flags - self._RM_FLAGS
        if unknown:
            flag = sorted(unknown)[0]
            return ExecResult(
                stderr=f"rm: invalid option -- '{flag}'",
                exit_code=EXIT_USAGE_ERROR,
            )

        recursive = parsed.has("r", "R")
        force = parsed.has("f")

        if not parsed.positionals:
            if force:
                # rm -f with no arguments is a no-op (coreutils behaviour).
                return ExecResult()
            return ExecResult(
                stderr="rm: missing operand",
                exit_code=EXIT_USAGE_ERROR,
            )

        exit_code = 0
        stderr_lines: list[str] = []

        for path in parsed.positionals:
            try:
                ctx.vfs.remove(path, ctx.cwd, recursive=recursive)
            except PathNotFound as exc:
                # -f suppresses "no such file" errors.
                if not force:
                    stderr_lines.append(f"rm: {exc.message}")
                    exit_code = EXIT_GENERAL_ERROR
            except VFSError as exc:
                stderr_lines.append(f"rm: {exc.message}")
                exit_code = EXIT_GENERAL_ERROR

        return ExecResult(
            stderr="\n".join(stderr_lines) + ("\n" if stderr_lines else ""),
            exit_code=exit_code,
        )


def register(registry: CommandRegistry) -> None:
    """Register every core command with ``registry``."""
    for command in (Pwd, Ls, Cd, Mkdir, Touch, Cat, Cp, Mv, Rm):
        registry.register(command())
