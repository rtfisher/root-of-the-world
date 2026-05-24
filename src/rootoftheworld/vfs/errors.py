"""Virtual-filesystem error types.

Every :class:`VFSError` carries a POSIX-flavoured ``message`` so that command
handlers can render shell-accurate ``stderr`` lines. Command handlers are expected
to catch :class:`VFSError`, write ``f"{cmd}: {err.message}"`` to stderr, and return
a non-zero exit code.

These names deliberately avoid shadowing Python builtins (``PermissionError`` etc.).
"""

from __future__ import annotations


class VFSError(Exception):
    """Base class for all virtual-filesystem errors."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class PathNotFound(VFSError):
    """A path or one of its components does not exist."""


class NotADirectory(VFSError):
    """A path component expected to be a directory is not one."""


class IsADirectory(VFSError):
    """A path expected to be a file is a directory."""


class PermissionDenied(VFSError):
    """The node's permission bits forbid the requested operation."""


class FileExists(VFSError):
    """The target path already exists and the operation forbids clobbering."""


class DirectoryNotEmpty(VFSError):
    """A non-recursive removal was attempted on a non-empty directory."""


class InvalidPath(VFSError):
    """The path string is malformed (e.g. empty, or an illegal component)."""


class SymlinkLoop(VFSError):
    """Symlink resolution exceeded the maximum depth (a loop)."""
