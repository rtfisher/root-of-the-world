"""The in-memory virtual filesystem — the foundational layer (zero dependencies).

Public API::

    from rootoftheworld.vfs import VFS, Node, NodeType, VFSSpec
    from rootoftheworld.vfs.errors import VFSError, PathNotFound  # ...
"""

from __future__ import annotations

from rootoftheworld.vfs.node import (
    DEFAULT_DIR_MODE,
    DEFAULT_FILE_MODE,
    Node,
    NodeType,
    ProcessInfo,
)
from rootoftheworld.vfs.spec import VFSSpec
from rootoftheworld.vfs.vfs import VFS, PathLike

__all__ = [
    "VFS",
    "Node",
    "NodeType",
    "ProcessInfo",
    "VFSSpec",
    "PathLike",
    "DEFAULT_DIR_MODE",
    "DEFAULT_FILE_MODE",
]
