"""Tests for VFS path resolution: normalize, resolve, try_resolve, exists,
parent_and_name — covering relative, absolute, `.`, `..`, symlinks, loops,
and every error path.
"""

from __future__ import annotations

import pytest

from rootoftheworld.vfs import VFS
from rootoftheworld.vfs.errors import (
    InvalidPath,
    NotADirectory,
    PathNotFound,
    SymlinkLoop,
)

# ------------------------------------------------------------------ #
# Helpers
# ------------------------------------------------------------------ #


def _simple_vfs() -> VFS:
    """Builds a small, predictable VFS for path-resolution tests."""
    vfs = VFS()
    vfs.mkdir("/home", "/")
    vfs.mkdir("/home/user", "/")
    vfs.write_file("/home/user/notes.txt", "/", "hello")
    vfs.mkdir("/home/user/subdir", "/")
    vfs.write_file("/home/user/subdir/deep.txt", "/", "deep")
    return vfs


# ------------------------------------------------------------------ #
# normalize
# ------------------------------------------------------------------ #


def test_normalize_absolute_path_unchanged() -> None:
    vfs = VFS()
    assert vfs.normalize("/home/user", "/") == vfs.normalize("/home/user", "/home/other")


def test_normalize_relative_path_resolved_against_cwd() -> None:
    vfs = VFS()
    result = vfs.normalize("notes.txt", "/home/user")
    from pathlib import PurePosixPath

    assert result == PurePosixPath("/home/user/notes.txt")


def test_normalize_dot_is_collapsed() -> None:
    vfs = VFS()
    from pathlib import PurePosixPath

    assert vfs.normalize("/home/./user", "/") == PurePosixPath("/home/user")


def test_normalize_dotdot_is_collapsed() -> None:
    vfs = VFS()
    from pathlib import PurePosixPath

    assert vfs.normalize("/home/user/../other", "/") == PurePosixPath("/home/other")


def test_normalize_double_dotdot() -> None:
    vfs = VFS()
    from pathlib import PurePosixPath

    assert vfs.normalize("../../root", "/home/user") == PurePosixPath("/root")


def test_normalize_empty_path_raises_invalid_path() -> None:
    vfs = VFS()
    with pytest.raises(InvalidPath):
        vfs.normalize("", "/")


def test_normalize_root_path() -> None:
    vfs = VFS()
    from pathlib import PurePosixPath

    assert vfs.normalize("/", "/home") == PurePosixPath("/")


def test_normalize_relative_dot() -> None:
    vfs = VFS()
    from pathlib import PurePosixPath

    assert vfs.normalize(".", "/home/user") == PurePosixPath("/home/user")


# ------------------------------------------------------------------ #
# resolve — basic cases
# ------------------------------------------------------------------ #


def test_resolve_root() -> None:
    vfs = _simple_vfs()
    node = vfs.resolve("/", "/")
    assert node is vfs.root


def test_resolve_absolute_path_to_file() -> None:
    vfs = _simple_vfs()
    node = vfs.resolve("/home/user/notes.txt", "/")
    assert node.name == "notes.txt"
    assert node.content == "hello"


def test_resolve_absolute_path_to_dir() -> None:
    vfs = _simple_vfs()
    node = vfs.resolve("/home/user", "/")
    assert node.name == "user"
    assert node.is_dir


def test_resolve_relative_path() -> None:
    vfs = _simple_vfs()
    node = vfs.resolve("notes.txt", "/home/user")
    assert node.name == "notes.txt"


def test_resolve_dot_returns_cwd_node() -> None:
    vfs = _simple_vfs()
    node = vfs.resolve(".", "/home/user")
    assert node.name == "user"


def test_resolve_dotdot_returns_parent() -> None:
    vfs = _simple_vfs()
    node = vfs.resolve("..", "/home/user")
    assert node.name == "home"


def test_resolve_dotdot_at_root_stays_at_root() -> None:
    vfs = _simple_vfs()
    # PurePosixPath("/../..") collapses to "/", so resolving ".." from "/" gives root.
    node = vfs.resolve("../../../..", "/")
    assert node is vfs.root


# ------------------------------------------------------------------ #
# resolve — missing paths
# ------------------------------------------------------------------ #


def test_resolve_missing_component_raises_path_not_found() -> None:
    vfs = _simple_vfs()
    with pytest.raises(PathNotFound):
        vfs.resolve("/home/nobody", "/")


def test_resolve_missing_file_raises_path_not_found() -> None:
    vfs = _simple_vfs()
    with pytest.raises(PathNotFound):
        vfs.resolve("/home/user/missing.txt", "/")


def test_resolve_path_through_non_directory_raises_not_a_directory() -> None:
    vfs = _simple_vfs()
    with pytest.raises(NotADirectory):
        vfs.resolve("/home/user/notes.txt/inside", "/")


# ------------------------------------------------------------------ #
# resolve — symlinks
# ------------------------------------------------------------------ #


def test_resolve_terminal_symlink_followed_by_default() -> None:
    vfs = _simple_vfs()
    vfs.symlink("/home/user/notes.txt", "/home/user/link", "/")
    node = vfs.resolve("/home/user/link", "/")
    assert node.name == "notes.txt"
    assert node.is_file


def test_resolve_terminal_symlink_not_followed_when_flag_false() -> None:
    vfs = _simple_vfs()
    vfs.symlink("/home/user/notes.txt", "/home/user/link", "/")
    node = vfs.resolve("/home/user/link", "/", follow_symlinks=False)
    assert node.is_symlink
    assert node.symlink_target == "/home/user/notes.txt"


def test_resolve_intermediate_symlink_always_followed() -> None:
    """Intermediate symlinks are always dereferenced regardless of follow_symlinks."""
    vfs = _simple_vfs()
    # Create a symlink to a directory, then resolve a path through it.
    vfs.symlink("/home/user/subdir", "/home/user/sublink", "/")
    # Resolve through the intermediate symlink — should find deep.txt
    node = vfs.resolve("/home/user/sublink/deep.txt", "/", follow_symlinks=False)
    assert node.name == "deep.txt"


def test_resolve_relative_symlink_target() -> None:
    vfs = _simple_vfs()
    # Create a relative symlink within the same directory.
    vfs.symlink("notes.txt", "/home/user/link", "/")
    node = vfs.resolve("/home/user/link", "/")
    assert node.name == "notes.txt"


def test_resolve_symlink_to_directory() -> None:
    vfs = _simple_vfs()
    vfs.symlink("/home/user", "/home/userlink", "/")
    node = vfs.resolve("/home/userlink", "/")
    assert node.name == "user"
    assert node.is_dir


def test_resolve_symlink_loop_raises_symlink_loop() -> None:
    vfs = VFS()
    vfs.mkdir("/tmp", "/")
    # Create a cyclic symlink pair: a -> b, b -> a.
    vfs.symlink("/tmp/b", "/tmp/a", "/")
    vfs.symlink("/tmp/a", "/tmp/b", "/")
    with pytest.raises(SymlinkLoop):
        vfs.resolve("/tmp/a", "/")


def test_resolve_symlink_chain_within_depth_limit_succeeds() -> None:
    """A chain that stays within SYMLINK_MAX_DEPTH should resolve fine."""
    vfs = VFS()
    vfs.mkdir("/chain", "/")
    vfs.write_file("/chain/target.txt", "/", "found")
    # Build a chain of 5 symlinks.
    vfs.symlink("/chain/target.txt", "/chain/link1", "/")
    vfs.symlink("/chain/link1", "/chain/link2", "/")
    vfs.symlink("/chain/link2", "/chain/link3", "/")
    node = vfs.resolve("/chain/link3", "/")
    assert node.name == "target.txt"


# ------------------------------------------------------------------ #
# try_resolve
# ------------------------------------------------------------------ #


def test_try_resolve_existing_path_returns_node() -> None:
    vfs = _simple_vfs()
    node = vfs.try_resolve("/home/user/notes.txt", "/")
    assert node is not None
    assert node.name == "notes.txt"


def test_try_resolve_missing_path_returns_none() -> None:
    vfs = _simple_vfs()
    node = vfs.try_resolve("/home/nobody", "/")
    assert node is None


def test_try_resolve_symlink_loop_returns_none() -> None:
    vfs = VFS()
    vfs.mkdir("/tmp", "/")
    vfs.symlink("/tmp/b", "/tmp/a", "/")
    vfs.symlink("/tmp/a", "/tmp/b", "/")
    result = vfs.try_resolve("/tmp/a", "/")
    assert result is None


# ------------------------------------------------------------------ #
# exists
# ------------------------------------------------------------------ #


def test_exists_returns_true_for_existing_node() -> None:
    vfs = _simple_vfs()
    assert vfs.exists("/home/user/notes.txt", "/") is True


def test_exists_returns_true_for_directory() -> None:
    vfs = _simple_vfs()
    assert vfs.exists("/home/user", "/") is True


def test_exists_returns_false_for_missing_path() -> None:
    vfs = _simple_vfs()
    assert vfs.exists("/home/nobody", "/") is False


def test_exists_returns_true_for_symlink_target() -> None:
    vfs = _simple_vfs()
    vfs.symlink("/home/user/notes.txt", "/home/user/link", "/")
    assert vfs.exists("/home/user/link", "/") is True


# ------------------------------------------------------------------ #
# parent_and_name
# ------------------------------------------------------------------ #


def test_parent_and_name_existing_file() -> None:
    vfs = _simple_vfs()
    parent, name = vfs.parent_and_name("/home/user/notes.txt", "/")
    assert name == "notes.txt"
    assert parent.name == "user"


def test_parent_and_name_nonexistent_target_works_if_parent_exists() -> None:
    vfs = _simple_vfs()
    parent, name = vfs.parent_and_name("/home/user/new.txt", "/")
    assert name == "new.txt"
    assert parent.name == "user"


def test_parent_and_name_missing_parent_raises_path_not_found() -> None:
    vfs = _simple_vfs()
    with pytest.raises(PathNotFound):
        vfs.parent_and_name("/missing/dir/file.txt", "/")


def test_parent_and_name_root_raises_invalid_path() -> None:
    vfs = VFS()
    with pytest.raises(InvalidPath):
        vfs.parent_and_name("/", "/")


def test_parent_and_name_relative_path() -> None:
    vfs = _simple_vfs()
    parent, name = vfs.parent_and_name("notes.txt", "/home/user")
    assert name == "notes.txt"
    assert parent.name == "user"
