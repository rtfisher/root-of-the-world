"""The virtual filesystem: path resolution and POSIX-style operations.

``VFS`` is the foundational layer with zero dependencies on the rest of the game.
Command handlers operate the filesystem *exclusively* through these methods, so
that POSIX semantics — path resolution, permission checks, error reporting — live
in exactly one place and are tested once.

CONTRACT (frozen): method names, signatures, and the ``VFSError`` raised on each
failure mode are part of the public contract. Implementations may change freely.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import PurePosixPath

from rootoftheworld.vfs.errors import (
    DirectoryNotEmpty,
    FileExists,
    InvalidPath,
    IsADirectory,
    NotADirectory,
    PathNotFound,
    SymlinkLoop,
)
from rootoftheworld.vfs.node import DEFAULT_DIR_MODE, DEFAULT_FILE_MODE, Node

#: A path argument: either a string or an already-parsed POSIX path.
PathLike = str | PurePosixPath

#: Maximum symlink hops before :class:`~rootoftheworld.vfs.errors.SymlinkLoop` is raised.
SYMLINK_MAX_DEPTH = 32


class VFS:
    """An in-memory POSIX-like filesystem.

    The tree is a graph of :class:`Node` objects rooted at a directory named ``"/"``.
    All paths are POSIX. ``cwd`` is always supplied by the caller (the shell session);
    the VFS itself is stateless apart from the tree and an mtime counter.
    """

    def __init__(self, root: Node | None = None) -> None:
        """Create a VFS. With no ``root``, starts as an empty root directory."""
        self._root: Node = root if root is not None else Node.new_dir("/")
        self._mtime_counter: float = 1.0

    @property
    def root(self) -> Node:
        """The root directory node."""
        return self._root

    def next_mtime(self) -> float:
        """Return a fresh, monotonically increasing modification timestamp.

        Mutating operations stamp affected nodes with this so that ``ls -t`` has a
        deterministic ordering without any wall-clock dependency.
        """
        self._mtime_counter += 1.0
        return self._mtime_counter

    # ------------------------------------------------------------------ #
    # cloning
    # ------------------------------------------------------------------ #
    def clone(self) -> VFS:
        """Return a deep, independent copy of the whole filesystem.

        The validator calls this once per challenge attempt; mutating the clone
        must never touch the original.
        """
        cloned = VFS(root=self._root.clone())
        # Preserve the mtime counter so the clone issues timestamps that never
        # collide with those already present in the tree.
        cloned._mtime_counter = self._mtime_counter
        return cloned

    # ------------------------------------------------------------------ #
    # path resolution
    # ------------------------------------------------------------------ #
    def normalize(self, path: PathLike, cwd: PathLike) -> PurePosixPath:
        """Resolve ``path`` against ``cwd`` into an absolute, collapsed POSIX path.

        Collapses ``.`` and ``..`` lexically (no symlink following). Does not check
        existence. Raises :class:`InvalidPath` for an empty path.
        """
        p = str(path)
        if not p:
            raise InvalidPath("path is empty")

        if not p.startswith("/"):
            # Make relative path absolute by joining with cwd.
            p = str(PurePosixPath(str(cwd)) / p)

        # PurePosixPath does NOT collapse ".." — we must do it manually.
        parts: list[str] = []
        for component in PurePosixPath(p).parts:
            if component == "/":
                parts = ["/"]
            elif component == "..":
                # Pop the last component (can't go above root).
                if len(parts) > 1:
                    parts.pop()
            elif component != ".":
                parts.append(component)

        if not parts:
            parts = ["/"]

        # Reconstruct: PurePosixPath("/", "home", "user") == /home/user
        return PurePosixPath(*parts)

    def resolve(self, path: PathLike, cwd: PathLike, *, follow_symlinks: bool = True) -> Node:
        """Resolve ``path`` to a :class:`Node`.

        Args:
            path: Absolute or relative path.
            cwd: Directory that relative paths resolve against.
            follow_symlinks: If True, a terminal symlink is dereferenced.
                Intermediate symlinks are always followed.

        Raises:
            PathNotFound: A component does not exist.
            NotADirectory: A non-final component is not a directory.
            SymlinkLoop: Symlink depth exceeded :data:`SYMLINK_MAX_DEPTH`.
        """
        abs_path = self.normalize(path, cwd)
        return self._resolve_path(abs_path, follow_symlinks=follow_symlinks, depth=0)

    def _resolve_path(self, abs_path: PurePosixPath, *, follow_symlinks: bool, depth: int) -> Node:
        """Internal recursive resolver that tracks symlink depth."""
        if depth > SYMLINK_MAX_DEPTH:
            raise SymlinkLoop(f"symlink loop detected (depth > {SYMLINK_MAX_DEPTH})")

        parts = abs_path.parts  # ('/', 'home', 'user', 'file')
        # Start at root; root is the only node named "/".
        node = self._root

        for i, part in enumerate(parts):
            if part == "/":
                # Root part — already at root.
                continue

            is_last = i == len(parts) - 1

            if not node.is_dir:
                # Intermediate component is not a directory.
                raise NotADirectory(f"not a directory: {part}")

            if part not in node.children:
                raise PathNotFound(f"no such file or directory: {abs_path}")

            child = node.children[part]

            if child.is_symlink:
                if is_last and not follow_symlinks:
                    # Caller wants the symlink node itself.
                    return child

                # Follow the symlink — build the resolved target path.
                target = child.symlink_target or ""
                if not target:
                    raise PathNotFound(f"broken symlink (empty target): {abs_path}")

                # Resolve target relative to the symlink's parent directory.
                parent_path = abs_path.parents[len(parts) - 1 - i]
                target_path = self.normalize(target, parent_path)

                # If there are remaining path parts after the symlink, append them.
                remaining = parts[i + 1 :]
                if remaining:
                    target_path = PurePosixPath(*([str(target_path)] + list(remaining)))

                return self._resolve_path(
                    target_path,
                    follow_symlinks=follow_symlinks,
                    depth=depth + 1,
                )

            node = child

        return node

    def try_resolve(
        self, path: PathLike, cwd: PathLike, *, follow_symlinks: bool = True
    ) -> Node | None:
        """Like :meth:`resolve` but returns ``None`` instead of raising on absence."""
        try:
            return self.resolve(path, cwd, follow_symlinks=follow_symlinks)
        except (PathNotFound, NotADirectory, SymlinkLoop):
            return None

    def exists(self, path: PathLike, cwd: PathLike) -> bool:
        """Return whether ``path`` resolves to an existing node."""
        return self.try_resolve(path, cwd) is not None

    def parent_and_name(self, path: PathLike, cwd: PathLike) -> tuple[Node, str]:
        """Return ``(parent_directory_node, basename)`` for ``path``.

        The parent must exist and be a directory; the basename need not exist.
        Useful for create/move/copy targets.
        """
        abs_path = self.normalize(path, cwd)
        parent_path = abs_path.parent
        name = abs_path.name

        if not name:
            # Edge case: path is "/" — no parent to speak of.
            raise InvalidPath(f"cannot decompose path: {path}")

        parent = self.resolve(parent_path, cwd, follow_symlinks=True)
        if not parent.is_dir:
            raise NotADirectory(f"not a directory: {parent_path}")

        return parent, name

    # ------------------------------------------------------------------ #
    # queries
    # ------------------------------------------------------------------ #
    def list_dir(self, path: PathLike, cwd: PathLike) -> list[Node]:
        """Return the child nodes of the directory at ``path`` (unsorted)."""
        node = self.resolve(path, cwd, follow_symlinks=True)
        if not node.is_dir:
            raise NotADirectory(f"not a directory: {path}")
        return list(node.children.values())

    def read_file(self, path: PathLike, cwd: PathLike) -> str:
        """Return the contents of the file at ``path``.

        Raises :class:`IsADirectory` if ``path`` is a directory.
        """
        node = self.resolve(path, cwd, follow_symlinks=True)
        if node.is_dir:
            raise IsADirectory(f"is a directory: {path}")
        return node.content

    def walk(self, path: PathLike, cwd: PathLike) -> Iterator[tuple[PurePosixPath, Node]]:
        """Yield ``(absolute_path, node)`` for ``path`` and every descendant.

        Pre-order traversal; the starting node is yielded first. Powers ``find``.
        """
        abs_path = self.normalize(path, cwd)
        node = self.resolve(abs_path, cwd, follow_symlinks=True)

        def _walk(
            current_path: PurePosixPath, current_node: Node
        ) -> Iterator[tuple[PurePosixPath, Node]]:
            yield current_path, current_node
            if current_node.is_dir:
                for child_name, child_node in current_node.children.items():
                    child_path = current_path / child_name
                    yield from _walk(child_path, child_node)

        yield from _walk(abs_path, node)

    # ------------------------------------------------------------------ #
    # mutations (stamp affected nodes via next_mtime())
    # ------------------------------------------------------------------ #
    def mkdir(
        self,
        path: PathLike,
        cwd: PathLike,
        *,
        parents: bool = False,
        mode: int = DEFAULT_DIR_MODE,
    ) -> Node:
        """Create a directory. ``parents=True`` creates missing ancestors (``mkdir -p``).

        Raises :class:`FileExists` if the target exists and ``parents`` is False.
        """
        abs_path = self.normalize(path, cwd)
        parts = abs_path.parts  # ('/', 'home', 'user', 'newdir')

        if parents:
            # Walk from root, creating any missing intermediate directories.
            node = self._root
            node.mtime = self.next_mtime()
            for part in parts:
                if part == "/":
                    continue
                if part not in node.children:
                    new_dir = Node.new_dir(part, mode=mode)
                    new_dir.mtime = self.next_mtime()
                    node.children[part] = new_dir
                child = node.children[part]
                if not child.is_dir:
                    raise NotADirectory(f"not a directory: {part}")
                node = child
            return node
        else:
            parent, name = self.parent_and_name(abs_path, cwd)
            if name in parent.children:
                raise FileExists(f"cannot create directory '{abs_path}': file exists")
            new_dir = Node.new_dir(name, mode=mode)
            ts = self.next_mtime()
            new_dir.mtime = ts
            parent.children[name] = new_dir
            parent.mtime = ts
            return new_dir

    def create_file(self, path: PathLike, cwd: PathLike, *, mode: int = DEFAULT_FILE_MODE) -> Node:
        """Create an empty file, or bump the mtime if it already exists (``touch``)."""
        existing = self.try_resolve(path, cwd, follow_symlinks=True)
        ts = self.next_mtime()

        if existing is not None:
            # File already exists — just update mtime (touch semantics).
            if existing.is_dir:
                raise IsADirectory(f"is a directory: {path}")
            existing.mtime = ts
            return existing

        # Create a new empty file.
        parent, name = self.parent_and_name(path, cwd)
        new_file = Node.new_file(name, mode=mode)
        new_file.mtime = ts
        parent.children[name] = new_file
        parent.mtime = ts
        return new_file

    def write_file(
        self,
        path: PathLike,
        cwd: PathLike,
        content: str,
        *,
        append: bool = False,
        mode: int = DEFAULT_FILE_MODE,
    ) -> Node:
        """Write ``content`` to a file, creating it if needed.

        ``append=True`` concatenates instead of truncating (powers ``>>``).
        """
        existing = self.try_resolve(path, cwd, follow_symlinks=True)
        ts = self.next_mtime()

        if existing is not None:
            if existing.is_dir:
                raise IsADirectory(f"is a directory: {path}")
            # Write to existing file.
            existing.content = (existing.content + content) if append else content
            existing.mtime = ts
            return existing

        # Create new file with given content.
        parent, name = self.parent_and_name(path, cwd)
        new_file = Node.new_file(name, content=content, mode=mode)
        new_file.mtime = ts
        parent.children[name] = new_file
        parent.mtime = ts
        return new_file

    def remove(self, path: PathLike, cwd: PathLike, *, recursive: bool = False) -> None:
        """Remove a node. ``recursive=True`` allows removing a non-empty directory.

        Raises :class:`DirectoryNotEmpty` for a non-empty dir when not recursive,
        and :class:`IsADirectory` for a directory when not recursive.
        """
        # Resolve the node without following the terminal symlink so we can
        # remove symlinks themselves rather than their targets.
        node = self.resolve(path, cwd, follow_symlinks=False)

        if node.is_dir and not recursive:
            if node.children:
                raise DirectoryNotEmpty(f"directory not empty: {path}")
            # Empty dir — still, rm without -r is an error on directories in POSIX.
            raise IsADirectory(f"is a directory: {path}")

        parent, name = self.parent_and_name(path, cwd)
        del parent.children[name]
        parent.mtime = self.next_mtime()

    def move(self, src: PathLike, dst: PathLike, cwd: PathLike) -> None:
        """Move/rename ``src`` to ``dst`` (``mv``).

        If ``dst`` is an existing directory, ``src`` is moved inside it.
        If ``dst`` is an existing non-directory, it is replaced.
        """
        abs_src = self.normalize(src, cwd)
        abs_dst = self.normalize(dst, cwd)

        src_node = self.resolve(abs_src, cwd, follow_symlinks=False)
        src_parent, src_name = self.parent_and_name(abs_src, cwd)

        # If dst is an existing directory, move src into it.
        dst_existing = self.try_resolve(abs_dst, cwd, follow_symlinks=True)
        if dst_existing is not None and dst_existing.is_dir:
            dst_parent = dst_existing
            dst_name = abs_src.name
        else:
            dst_parent, dst_name = self.parent_and_name(abs_dst, cwd)

        ts = self.next_mtime()
        # Remove from source parent.
        del src_parent.children[src_name]
        src_parent.mtime = ts

        # Rename the node and place in destination.
        src_node.name = dst_name
        dst_parent.children[dst_name] = src_node
        dst_parent.mtime = ts

    def copy(self, src: PathLike, dst: PathLike, cwd: PathLike, *, recursive: bool = False) -> None:
        """Copy ``src`` to ``dst`` (``cp``). ``recursive=True`` copies directories."""
        abs_src = self.normalize(src, cwd)
        abs_dst = self.normalize(dst, cwd)

        src_node = self.resolve(abs_src, cwd, follow_symlinks=True)

        if src_node.is_dir and not recursive:
            raise IsADirectory(f"omitting directory: {src}")

        # If dst is an existing directory, copy src inside it.
        dst_existing = self.try_resolve(abs_dst, cwd, follow_symlinks=True)
        if dst_existing is not None and dst_existing.is_dir:
            dst_parent = dst_existing
            dst_name = abs_src.name
        else:
            dst_parent, dst_name = self.parent_and_name(abs_dst, cwd)

        cloned = src_node.clone()
        cloned.name = dst_name
        cloned.mtime = self.next_mtime()
        dst_parent.children[dst_name] = cloned
        dst_parent.mtime = cloned.mtime

    def chmod(self, path: PathLike, cwd: PathLike, mode: int, *, recursive: bool = False) -> None:
        """Set permission bits on a node (and its subtree if ``recursive``)."""
        node = self.resolve(path, cwd, follow_symlinks=True)
        ts = self.next_mtime()

        def _apply(n: Node) -> None:
            n.mode = mode
            n.mtime = ts
            if recursive and n.is_dir:
                for child in n.children.values():
                    _apply(child)

        _apply(node)

    def symlink(self, target: str, linkpath: PathLike, cwd: PathLike) -> Node:
        """Create a symbolic link at ``linkpath`` pointing at the raw string ``target``."""
        parent, name = self.parent_and_name(linkpath, cwd)
        if name in parent.children:
            raise FileExists(f"file exists: {linkpath}")
        link_node = Node.new_symlink(name, target)
        link_node.mtime = self.next_mtime()
        parent.children[name] = link_node
        parent.mtime = link_node.mtime
        return link_node

    def hardlink(self, target: PathLike, linkpath: PathLike, cwd: PathLike) -> Node:
        """Create a hard link at ``linkpath`` to the file at ``target``.

        See ARCHITECTURE Open Question 1: hard links copy content and track
        ``nlink`` cosmetically rather than truly sharing an inode.
        """
        target_node = self.resolve(target, cwd, follow_symlinks=True)
        if target_node.is_dir:
            raise IsADirectory(f"hard link to directory not allowed: {target}")

        parent, name = self.parent_and_name(linkpath, cwd)
        if name in parent.children:
            raise FileExists(f"file exists: {linkpath}")

        # Deep-copy the content node; cosmetically bump nlink on both.
        link_node = target_node.clone()
        link_node.name = name
        ts = self.next_mtime()
        link_node.mtime = ts
        # Cosmetically bump nlink on both (simplified — no shared inode).
        link_node.nlink = target_node.nlink + 1
        target_node.nlink = link_node.nlink

        parent.children[name] = link_node
        parent.mtime = ts
        return link_node
