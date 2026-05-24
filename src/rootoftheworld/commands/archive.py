"""Archive & permission commands for World 3 — implemented by the commands-archive agent.

Commands: ``tar gzip gunzip find chmod du ln``.

Archives are metadata-level (ARCHITECTURE Open Question 4): ``tar -czf`` snapshots
nodes into a file's :attr:`Node.archive` payload and sets :attr:`Node.gzipped`;
``tar -xzf`` expands them. ``find`` supports ``-name -type`` and ``-exec ... {} \\;``
(the ``-exec`` feature is shared with the regex world). ``chmod`` accepts both
octal (``755``) and symbolic (``+x``, ``u+rw``) modes.
"""

from __future__ import annotations

import fnmatch
import re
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
from rootoftheworld.vfs.errors import VFSError
from rootoftheworld.vfs.node import Node

# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

#: Symbolic-mode pattern: e.g. ``u+rw``, ``go-w``, ``+x``, ``a=rx``.
_SYMBOLIC_MODE_RE = re.compile(r"^(?P<who>[ugoa]*)(?P<op>[+\-=])(?P<perms>[rwxXst]*)$")

#: Bit positions for permission characters.
_PERM_BITS = {"r": 4, "w": 2, "x": 1, "s": 0, "t": 0, "X": 1}

#: Who-mask shift offsets: user=6, group=3, other=0.
_WHO_SHIFTS = {"u": 6, "g": 3, "o": 0}


def _apply_symbolic_mode(current_mode: int, symbolic: str) -> int:
    """Compute a new mode integer from ``current_mode`` and a symbolic spec.

    Args:
        current_mode: The existing POSIX permission bits (low 9 bits used).
        symbolic: A single symbolic mode clause like ``+x``, ``u+rw``, ``go-w``,
            ``a=rx``.  Multiple comma-separated clauses are handled in
            :meth:`Chmod.run` by calling this function once per clause.

    Returns:
        The updated mode integer.

    Raises:
        OptionError: The symbolic string is not a recognised mode clause.
    """
    m = _SYMBOLIC_MODE_RE.match(symbolic)
    if m is None:
        raise OptionError(f"invalid mode: {symbolic!r}")

    who_str = m.group("who")
    op = m.group("op")
    perms_str = m.group("perms")

    # Determine which who-categories are targeted.  A bare +/-/= without a who
    # prefix defaults to ``a`` (all: user+group+other).
    if who_str == "" or who_str == "a":
        targets = ["u", "g", "o"]
    else:
        targets = list(who_str)

    # Build the 9-bit mask for the requested permission bits.
    perm_value = 0
    for perm in perms_str:
        if perm in ("s", "t"):
            # setuid/setgid/sticky — out-of-scope for a teaching game; ignore.
            continue
        if perm == "X":
            # Uppercase X: apply execute only if it's a directory or already
            # has execute set for any who.  Approximate: treat like x here.
            bit = 1
        else:
            bit = _PERM_BITS.get(perm, 0)
        for who in targets:
            perm_value |= bit << _WHO_SHIFTS[who]

    # Apply the operator.
    if op == "+":
        return current_mode | perm_value
    elif op == "-":
        return current_mode & ~perm_value
    else:  # "="
        # Clear the who-bits then set the perm_value.
        clear_mask = 0
        for who in targets:
            shift = _WHO_SHIFTS[who]
            clear_mask |= 0o7 << shift
        return (current_mode & ~clear_mask) | perm_value


def _parse_mode(mode_str: str, current_mode: int) -> int:
    """Parse an octal or symbolic mode string into an integer.

    Args:
        mode_str: Either an octal string (``755``, ``0644``) or one or more
            comma-separated symbolic clauses (``+x``, ``u+rw,go-w``).
        current_mode: The current mode, used only for symbolic modes.

    Returns:
        The new mode as an integer.

    Raises:
        OptionError: The mode string is not valid.
    """
    # Try octal first: must be digits only (optional leading 0).
    if re.fullmatch(r"0?[0-7]{1,4}", mode_str):
        return int(mode_str, 8)
    # Symbolic: may be comma-separated list of clauses.
    result = current_mode
    for clause in mode_str.split(","):
        clause = clause.strip()
        if clause:
            result = _apply_symbolic_mode(result, clause)
    return result


def _human_size(n: int) -> str:
    """Format ``n`` bytes as a human-readable string (e.g. ``4.0K``, ``1.5M``).

    Matches GNU ``du -h`` style: uses 1 K = 1024.
    """
    if n < 1024:
        return f"{n}B"
    value = float(n)
    for suffix in ("K", "M", "G", "T"):
        value /= 1024.0
        if value < 1024.0 or suffix == "T":
            if value == int(value):
                return f"{int(value)}{suffix}"
            return f"{value:.1f}{suffix}"
    return str(n)  # fallback, unreachable in practice


def _subtree_size(node: Node) -> int:
    """Compute the total size (in bytes) of ``node`` and all its descendants."""
    total = node.size
    if node.is_dir:
        for child in node.children.values():
            total += _subtree_size(child)
    return total


# ---------------------------------------------------------------------------
# Command implementations
# ---------------------------------------------------------------------------


class Tar(BaseCommand):
    """Create and extract archives (flags: -c -x -t -z -v -f).

    Archive model (ARCHITECTURE §5 Q4): a ``tar -czf out.tar.gz <paths>`` creates
    a regular FILE node whose :attr:`Node.archive` dict maps each archived path
    string to a deep-cloned snapshot :class:`Node`, and sets :attr:`Node.gzipped`
    when the ``z`` flag is present.  ``tar -xzf`` re-materialises those nodes into
    the VFS.  ``tar -tf`` lists archive members.  No real codec runs.
    """

    name = "tar"

    def run(
        self, args: list[str], ctx: ExecContext
    ) -> ExecResult:  # noqa: C901 — intentionally branchy
        """Execute tar.

        Parses ``-czf``, ``-xzf``, ``-tzf``, ``-v``, long forms.  The archive
        filename is the argument to ``-f``; remaining positionals are paths to
        archive (for ``-c``) or (optionally) paths to extract (for ``-x``).
        """
        try:
            parsed = parse_args(
                args,
                value_flags=frozenset({"f"}),
            )
        except OptionError as exc:
            return ExecResult(stderr=f"tar: {exc}", exit_code=EXIT_USAGE_ERROR)

        flags = parsed.flags
        archive_path = parsed.values.get("f", "")
        positionals = parsed.positionals
        verbose = "v" in flags
        use_gzip = "z" in flags

        # Determine the operation mode: create (-c), extract (-x), or list (-t).
        modes = [m for m in ("c", "x", "t") if m in flags]
        if len(modes) != 1:
            return ExecResult(
                stderr="tar: you must specify one of -c, -x, -t",
                exit_code=EXIT_USAGE_ERROR,
            )
        mode = modes[0]

        if not archive_path:
            return ExecResult(
                stderr="tar: option -f requires an archive filename",
                exit_code=EXIT_USAGE_ERROR,
            )

        # ---- create ---------------------------------------------------------
        if mode == "c":
            if not positionals:
                return ExecResult(
                    stderr="tar: no paths specified for archive creation",
                    exit_code=EXIT_USAGE_ERROR,
                )

            archive_payload: dict[str, Node] = {}
            verbose_lines: list[str] = []

            for src_path in positionals:
                try:
                    # Walk the path so directories are archived recursively.
                    for abs_p, node in ctx.vfs.walk(src_path, ctx.cwd):
                        arcname = str(abs_p).lstrip("/")
                        archive_payload[arcname] = node.clone()
                        if verbose:
                            verbose_lines.append(arcname)
                except VFSError as exc:
                    return ExecResult(stderr=f"tar: {exc.message}", exit_code=EXIT_GENERAL_ERROR)

            # Create the archive file node in the VFS.
            try:
                archive_node = ctx.vfs.write_file(archive_path, ctx.cwd, "")
                archive_node.archive = archive_payload
                archive_node.gzipped = use_gzip
                archive_node.mtime = ctx.vfs.next_mtime()
            except VFSError as exc:
                return ExecResult(stderr=f"tar: {exc.message}", exit_code=EXIT_GENERAL_ERROR)

            stdout = as_output(verbose_lines) if verbose else ""
            return ExecResult(stdout=stdout)

        # ---- list -----------------------------------------------------------
        if mode == "t":
            try:
                arc_node = ctx.vfs.resolve(archive_path, ctx.cwd)
            except VFSError as exc:
                return ExecResult(stderr=f"tar: {exc.message}", exit_code=EXIT_GENERAL_ERROR)
            if arc_node.archive is None:
                return ExecResult(
                    stderr=f"tar: {archive_path}: not an archive",
                    exit_code=EXIT_GENERAL_ERROR,
                )
            lines = sorted(arc_node.archive.keys())
            return ExecResult(stdout=as_output(lines))

        # ---- extract --------------------------------------------------------
        # mode == "x"
        try:
            arc_node = ctx.vfs.resolve(archive_path, ctx.cwd)
        except VFSError as exc:
            return ExecResult(stderr=f"tar: {exc.message}", exit_code=EXIT_GENERAL_ERROR)
        if arc_node.archive is None:
            return ExecResult(
                stderr=f"tar: {archive_path}: not an archive",
                exit_code=EXIT_GENERAL_ERROR,
            )

        # Determine which members to extract: all, or a subset named in positionals.
        if positionals:
            members = {k: v for k, v in arc_node.archive.items() if k in positionals}
        else:
            members = arc_node.archive

        verbose_lines = []
        for arcname, snap_node in members.items():
            # arcname is an absolute path with the leading "/" stripped
            # (e.g. "home/sojourner/notes.txt").  Restore the leading slash so
            # that the VFS resolves it from root, not from cwd.
            target_path = "/" + arcname
            try:
                if snap_node.is_dir:
                    ctx.vfs.mkdir(target_path, ctx.cwd, parents=True, mode=snap_node.mode)
                else:
                    # Ensure parent directories exist.
                    parent_path_str = str(PurePosixPath(target_path).parent)
                    try:
                        ctx.vfs.mkdir(parent_path_str, ctx.cwd, parents=True)
                    except VFSError:
                        # Parent already exists — fine.
                        pass
                    # Write or overwrite the file.
                    restored = ctx.vfs.write_file(
                        target_path, ctx.cwd, snap_node.content, mode=snap_node.mode
                    )
                    restored.archive = (
                        {k: v.clone() for k, v in snap_node.archive.items()}
                        if snap_node.archive is not None
                        else None
                    )
                    restored.gzipped = snap_node.gzipped
            except VFSError:
                # If the directory already exists (FileExists from mkdir -p),
                # that is fine — just skip.
                pass
            if verbose:
                verbose_lines.append(arcname)

        stdout = as_output(verbose_lines) if verbose else ""
        return ExecResult(stdout=stdout)


class Gzip(BaseCommand):
    """Compress a file (sets the gzipped metadata flag, appends .gz).

    No real codec runs — gzip is purely a metadata operation on the VFS node.
    The file is renamed from ``name`` to ``name.gz``.
    """

    name = "gzip"

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
        try:
            parsed = parse_args(args)
        except OptionError as exc:
            return ExecResult(stderr=f"gzip: {exc}", exit_code=EXIT_USAGE_ERROR)

        if not parsed.positionals:
            return ExecResult(
                stderr="gzip: missing operand",
                exit_code=EXIT_USAGE_ERROR,
            )

        stderr_lines: list[str] = []
        overall_ok = True

        for path_str in parsed.positionals:
            try:
                node = ctx.vfs.resolve(path_str, ctx.cwd)
            except VFSError as exc:
                stderr_lines.append(f"gzip: {exc.message}")
                overall_ok = False
                continue

            if node.is_dir:
                stderr_lines.append(f"gzip: {path_str}: is a directory -- skipping")
                overall_ok = False
                continue

            if node.gzipped or node.name.endswith(".gz"):
                stderr_lines.append(f"gzip: {path_str}: already gzipped -- skipping")
                overall_ok = False
                continue

            # Set the gzipped flag and rename by appending .gz.
            node.gzipped = True
            new_name = node.name + ".gz"
            abs_path = ctx.vfs.normalize(path_str, ctx.cwd)
            parent_path = abs_path.parent
            try:
                parent = ctx.vfs.resolve(parent_path, ctx.cwd)
                # Remove under the old name, insert under the new name.
                del parent.children[node.name]
                node.name = new_name
                node.mtime = ctx.vfs.next_mtime()
                parent.children[new_name] = node
                parent.mtime = node.mtime
            except VFSError as exc:
                stderr_lines.append(f"gzip: {exc.message}")
                overall_ok = False

        stderr = as_output(stderr_lines) if stderr_lines else ""
        return ExecResult(
            stderr=stderr,
            exit_code=0 if overall_ok else EXIT_GENERAL_ERROR,
        )


class Gunzip(BaseCommand):
    """Decompress a .gz file (clears gzipped flag, strips .gz suffix).

    Like :class:`Gzip`, no real codec runs — this is a metadata-only operation.
    """

    name = "gunzip"

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
        try:
            parsed = parse_args(args)
        except OptionError as exc:
            return ExecResult(stderr=f"gunzip: {exc}", exit_code=EXIT_USAGE_ERROR)

        if not parsed.positionals:
            return ExecResult(
                stderr="gunzip: missing operand",
                exit_code=EXIT_USAGE_ERROR,
            )

        stderr_lines: list[str] = []
        overall_ok = True

        for path_str in parsed.positionals:
            try:
                node = ctx.vfs.resolve(path_str, ctx.cwd)
            except VFSError as exc:
                stderr_lines.append(f"gunzip: {exc.message}")
                overall_ok = False
                continue

            if node.is_dir:
                stderr_lines.append(f"gunzip: {path_str}: is a directory -- skipping")
                overall_ok = False
                continue

            if not node.gzipped and not node.name.endswith(".gz"):
                stderr_lines.append(f"gunzip: {path_str}: not in gzip format -- skipping")
                overall_ok = False
                continue

            # Clear the gzipped flag and strip the .gz suffix if present.
            node.gzipped = False
            new_name = node.name[:-3] if node.name.endswith(".gz") else node.name
            abs_path = ctx.vfs.normalize(path_str, ctx.cwd)
            parent_path = abs_path.parent
            try:
                parent = ctx.vfs.resolve(parent_path, ctx.cwd)
                del parent.children[node.name]
                node.name = new_name
                node.mtime = ctx.vfs.next_mtime()
                parent.children[new_name] = node
                parent.mtime = node.mtime
            except VFSError as exc:
                stderr_lines.append(f"gunzip: {exc.message}")
                overall_ok = False

        stderr = as_output(stderr_lines) if stderr_lines else ""
        return ExecResult(
            stderr=stderr,
            exit_code=0 if overall_ok else EXIT_GENERAL_ERROR,
        )


class Find(BaseCommand):
    """Search the directory tree (predicates: -name -type; action: -exec ... {} \\;).

    Supports:
    - ``-name <glob>`` — match the node's basename against a shell glob.
    - ``-type f`` — files only; ``-type d`` — directories only.
    - ``-exec <cmd> [args...] {} \\;`` — run ``cmd`` once for each match,
      replacing ``{}`` with the matched path.  The command is invoked via the
      command registry on ``ctx``.

    When no action is specified, matching paths are printed to stdout.
    """

    name = "find"

    def __init__(self, registry: CommandRegistry) -> None:
        """Create the handler with the registry used to run ``-exec`` commands."""
        self._registry = registry

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:  # noqa: C901
        """Execute find."""
        # ---- manual argument parsing ----------------------------------------
        # parse_args cannot handle -exec ... {} \; well, so we parse manually.
        start_paths: list[str] = []
        name_glob: str | None = None
        type_filter: str | None = None  # "f" or "d"
        exec_args: list[str] = []  # everything between -exec and \;

        i = 0
        while i < len(args):
            tok = args[i]
            if tok == "-name":
                if i + 1 >= len(args):
                    return ExecResult(
                        stderr="find: missing argument to -name",
                        exit_code=EXIT_USAGE_ERROR,
                    )
                name_glob = args[i + 1]
                i += 2
            elif tok == "-type":
                if i + 1 >= len(args):
                    return ExecResult(
                        stderr="find: missing argument to -type",
                        exit_code=EXIT_USAGE_ERROR,
                    )
                type_arg = args[i + 1]
                if type_arg not in ("f", "d"):
                    return ExecResult(
                        stderr=f"find: unknown type: {type_arg!r}",
                        exit_code=EXIT_USAGE_ERROR,
                    )
                type_filter = type_arg
                i += 2
            elif tok == "-exec":
                # Collect everything up to \; (or ; as a standalone token).
                i += 1
                while i < len(args):
                    if args[i] in (r"\;", ";"):
                        i += 1
                        break
                    exec_args.append(args[i])
                    i += 1
            elif tok.startswith("-"):
                return ExecResult(
                    stderr=f"find: unknown predicate: {tok!r}",
                    exit_code=EXIT_USAGE_ERROR,
                )
            else:
                start_paths.append(tok)
                i += 1

        # Default start path is "." (current directory).
        if not start_paths:
            start_paths = ["."]

        # ---- walk and filter -----------------------------------------------
        output_lines: list[str] = []
        stderr_lines: list[str] = []
        exec_stderr_acc: list[str] = []
        overall_ok = True

        # The registry used to run -exec sub-commands, injected at construction.
        registry = self._registry

        for start in start_paths:
            try:
                for abs_path, node in ctx.vfs.walk(start, ctx.cwd):
                    path_str = str(abs_path)

                    # Apply -name predicate.
                    if name_glob is not None:
                        if not fnmatch.fnmatch(node.name, name_glob):
                            continue

                    # Apply -type predicate.
                    if type_filter is not None:
                        if type_filter == "f" and not node.is_file:
                            continue
                        if type_filter == "d" and not node.is_dir:
                            continue

                    # Action: -exec or print.
                    if exec_args:
                        # Replace {} with the matched path, then dispatch.
                        cmd_argv = [path_str if a == "{}" else a for a in exec_args]
                        cmd_name = cmd_argv[0]
                        handler = registry.get(cmd_name) if registry else None
                        if handler is None:
                            exec_stderr_acc.append(f"find: {cmd_name}: command not found")
                            overall_ok = False
                        else:
                            sub_result = handler.run(cmd_argv[1:], ctx)
                            if sub_result.stdout:
                                output_lines.append(sub_result.stdout.rstrip("\n"))
                            if sub_result.stderr:
                                exec_stderr_acc.append(sub_result.stderr.rstrip("\n"))
                            if sub_result.exit_code != 0:
                                overall_ok = False
                    else:
                        output_lines.append(path_str)
            except VFSError as exc:
                stderr_lines.append(f"find: {exc.message}")
                overall_ok = False

        all_stderr = stderr_lines + exec_stderr_acc
        stdout = as_output(output_lines) if output_lines else ""
        stderr = as_output(all_stderr) if all_stderr else ""
        return ExecResult(
            stdout=stdout,
            stderr=stderr,
            exit_code=0 if overall_ok else EXIT_GENERAL_ERROR,
        )


class Chmod(BaseCommand):
    """Change file mode bits (octal or symbolic; flag: -R).

    Accepts both:
    - Octal strings: ``755``, ``644``, ``0755``.
    - Symbolic strings: ``+x``, ``u+rw``, ``go-w``, ``a=rx``.
      Multiple clauses are comma-separated.
    """

    name = "chmod"

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
        try:
            parsed = parse_args(args)
        except OptionError as exc:
            return ExecResult(stderr=f"chmod: {exc}", exit_code=EXIT_USAGE_ERROR)

        recursive = parsed.has("R")
        positionals = parsed.positionals

        if len(positionals) < 2:
            return ExecResult(
                stderr="chmod: missing operand",
                exit_code=EXIT_USAGE_ERROR,
            )

        mode_str = positionals[0]
        paths = positionals[1:]

        stderr_lines: list[str] = []
        overall_ok = True

        for path_str in paths:
            try:
                node = ctx.vfs.resolve(path_str, ctx.cwd)
                new_mode = _parse_mode(mode_str, node.mode)
                ctx.vfs.chmod(path_str, ctx.cwd, new_mode, recursive=recursive)
            except OptionError as exc:
                stderr_lines.append(f"chmod: {exc}")
                overall_ok = False
            except VFSError as exc:
                stderr_lines.append(f"chmod: {exc.message}")
                overall_ok = False

        stderr = as_output(stderr_lines) if stderr_lines else ""
        return ExecResult(
            stderr=stderr,
            exit_code=0 if overall_ok else EXIT_GENERAL_ERROR,
        )


class Du(BaseCommand):
    """Estimate file-space usage (flags: -h -s).

    ``-h``: human-readable sizes.
    ``-s``: summary only (single line per argument, no per-file lines).
    """

    name = "du"

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
        try:
            parsed = parse_args(args)
        except OptionError as exc:
            return ExecResult(stderr=f"du: {exc}", exit_code=EXIT_USAGE_ERROR)

        human = parsed.has("h")
        summary = parsed.has("s")
        paths = parsed.positionals if parsed.positionals else ["."]

        def fmt(n: int) -> str:
            return _human_size(n) if human else str(n)

        output_lines: list[str] = []
        stderr_lines: list[str] = []
        overall_ok = True

        for path_str in paths:
            try:
                if summary:
                    # -s: emit one line with the total size of the whole subtree.
                    root_node = ctx.vfs.resolve(path_str, ctx.cwd)
                    total = _subtree_size(root_node)
                    abs_path = ctx.vfs.normalize(path_str, ctx.cwd)
                    output_lines.append(f"{fmt(total)}\t{abs_path}")
                else:
                    # No -s: emit a line per node in the tree (pre-order).
                    for abs_path, node in ctx.vfs.walk(path_str, ctx.cwd):
                        size = _subtree_size(node) if node.is_dir else node.size
                        output_lines.append(f"{fmt(size)}\t{abs_path}")
            except VFSError as exc:
                stderr_lines.append(f"du: {exc.message}")
                overall_ok = False

        stdout = as_output(output_lines) if output_lines else ""
        stderr = as_output(stderr_lines) if stderr_lines else ""
        return ExecResult(
            stdout=stdout,
            stderr=stderr,
            exit_code=0 if overall_ok else EXIT_GENERAL_ERROR,
        )


class Ln(BaseCommand):
    """Create links between files (flag: -s for symbolic).

    Default is a hard link (copies content, bumps ``nlink`` cosmetically).
    With ``-s``, creates a symbolic link at ``linkpath`` pointing to ``target``.

    Usage: ``ln [-s] target linkpath``
    """

    name = "ln"

    def run(self, args: list[str], ctx: ExecContext) -> ExecResult:
        try:
            parsed = parse_args(args)
        except OptionError as exc:
            return ExecResult(stderr=f"ln: {exc}", exit_code=EXIT_USAGE_ERROR)

        symbolic = parsed.has("s")
        positionals = parsed.positionals

        if len(positionals) < 2:
            return ExecResult(
                stderr="ln: missing operand",
                exit_code=EXIT_USAGE_ERROR,
            )

        target = positionals[0]
        linkpath = positionals[1]

        try:
            if symbolic:
                ctx.vfs.symlink(target, linkpath, ctx.cwd)
            else:
                ctx.vfs.hardlink(target, linkpath, ctx.cwd)
        except VFSError as exc:
            return ExecResult(stderr=f"ln: {exc.message}", exit_code=EXIT_GENERAL_ERROR)

        return ExecResult()


def register(registry: CommandRegistry) -> None:
    """Register every archive/permission command with ``registry``."""
    for command in (Tar, Gzip, Gunzip, Chmod, Du, Ln):
        registry.register(command())
    registry.register(Find(registry))
