"""The virtual-filesystem node — the single building block of the in-memory tree.

A :class:`Node` is a directory, a regular file, or a symbolic link. Archives
(see ``tar``/``gzip``) are modelled as regular files carrying an :attr:`archive`
payload of snapshot nodes rather than real compressed bytes.

Running processes (World 4's Daemon Grove) are modelled the Unix way — as
directories under ``/proc``. A process directory carries a :class:`ProcessInfo`
in :attr:`Node.process`; ``ps``/``kill``/``pgrep`` operate on those nodes. See
``ARCHITECTURE.md`` §5.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

DEFAULT_FILE_MODE = 0o644
DEFAULT_DIR_MODE = 0o755
DEFAULT_OWNER = "sojourner"
DEFAULT_GROUP = "sojourner"


class NodeType(Enum):
    """The three kinds of filesystem node."""

    DIR = "dir"
    FILE = "file"
    SYMLINK = "symlink"


@dataclass(frozen=True)
class ProcessInfo:
    """Metadata for a running process, carried by its ``/proc/<pid>`` directory node.

    Immutable, so :meth:`Node.clone` may share it freely.

    Attributes:
        pid: The process identifier.
        command: The process command line (its "true name").
        ignores: Signal names this process ignores, e.g. ``frozenset({"SIGTERM",
            "SIGINT"})``. ``SIGKILL`` (``kill -9``) can never be ignored — that is
            what makes it the one unanswerable signal.
    """

    pid: int
    command: str
    ignores: frozenset[str] = frozenset()


@dataclass
class Node:
    """A single entry in the virtual filesystem.

    Attributes:
        name: Basename of this entry (no slashes). The VFS root is named ``"/"``.
        ntype: Whether this is a directory, file, or symlink.
        content: File contents (FILE only); empty for other node types.
        children: Child nodes keyed by basename (DIR only).
        symlink_target: Raw target path string (SYMLINK only).
        mode: POSIX permission bits, e.g. ``0o644``.
        owner: Owning username.
        group: Owning group name.
        mtime: Modification time as a float; injected, never wall-clock.
        nlink: Hard-link count (cosmetic; see ARCHITECTURE Open Question 1).
        archive: For archive files: maps archived path -> snapshot Node. ``None``
            for ordinary files. The presence of this dict marks a node as an archive.
        gzipped: ``True`` when a file/archive has been gzip-compressed (a metadata
            flag — no real codec runs).
        process: For a ``/proc/<pid>`` directory: the running process's metadata.
            ``None`` for ordinary directories.
    """

    name: str
    ntype: NodeType
    content: str = ""
    children: dict[str, Node] = field(default_factory=dict)
    symlink_target: str | None = None
    mode: int = DEFAULT_FILE_MODE
    owner: str = DEFAULT_OWNER
    group: str = DEFAULT_GROUP
    mtime: float = 0.0
    nlink: int = 1
    archive: dict[str, Node] | None = None
    gzipped: bool = False
    process: ProcessInfo | None = None

    @property
    def is_dir(self) -> bool:
        """True when this node is a directory."""
        return self.ntype is NodeType.DIR

    @property
    def is_file(self) -> bool:
        """True when this node is a regular file."""
        return self.ntype is NodeType.FILE

    @property
    def is_symlink(self) -> bool:
        """True when this node is a symbolic link."""
        return self.ntype is NodeType.SYMLINK

    @property
    def is_archive(self) -> bool:
        """True when this file node carries a ``tar`` archive payload."""
        return self.archive is not None

    @property
    def is_process(self) -> bool:
        """True when this directory node represents a running process."""
        return self.process is not None

    @property
    def size(self) -> int:
        """Byte size of the node.

        Files report ``len(content)``; directories report a conventional 4096.
        """
        if self.ntype is NodeType.DIR:
            return 4096
        return len(self.content)

    def clone(self) -> Node:
        """Return a deep, fully independent copy of this node and its subtree.

        Mutating the copy — or any descendant, child dict, or archive payload —
        must never affect the original. This is run on every challenge attempt
        and is correctness-critical.

        ``ProcessInfo`` is frozen/immutable and may be shared across clones.
        """
        # Deep-copy children recursively so that mutating the clone's subtree
        # never bleeds through to the original.
        cloned_children = {name: child.clone() for name, child in self.children.items()}

        # Deep-copy the archive payload so that mutations to an extracted
        # archive on the clone cannot affect the original's snapshot nodes.
        cloned_archive: dict[str, Node] | None = None
        if self.archive is not None:
            cloned_archive = {path: node.clone() for path, node in self.archive.items()}

        # ProcessInfo is frozen (immutable dataclass) — safe to share.
        return Node(
            name=self.name,
            ntype=self.ntype,
            content=self.content,
            children=cloned_children,
            symlink_target=self.symlink_target,
            mode=self.mode,
            owner=self.owner,
            group=self.group,
            mtime=self.mtime,
            nlink=self.nlink,
            archive=cloned_archive,
            gzipped=self.gzipped,
            process=self.process,  # shared: frozen dataclass
        )

    @classmethod
    def new_dir(cls, name: str, *, mode: int = DEFAULT_DIR_MODE) -> Node:
        """Construct an empty directory node."""
        return cls(name=name, ntype=NodeType.DIR, mode=mode)

    @classmethod
    def new_file(cls, name: str, content: str = "", *, mode: int = DEFAULT_FILE_MODE) -> Node:
        """Construct a regular file node."""
        return cls(name=name, ntype=NodeType.FILE, content=content, mode=mode)

    @classmethod
    def new_symlink(cls, name: str, target: str) -> Node:
        """Construct a symbolic-link node pointing at ``target``."""
        return cls(name=name, ntype=NodeType.SYMLINK, symlink_target=target)
