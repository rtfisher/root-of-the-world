"""Tests for all VFS mutation operations: mkdir, create_file, write_file, remove,
move, copy, chmod, symlink, hardlink — including every VFSError path, mtime
stamping, and walk/list_dir/read_file queries.
"""

from __future__ import annotations

import pytest

from rootoftheworld.vfs import VFS, Node
from rootoftheworld.vfs.errors import (
    DirectoryNotEmpty,
    FileExists,
    IsADirectory,
    NotADirectory,
    PathNotFound,
)

# ------------------------------------------------------------------ #
# Helpers
# ------------------------------------------------------------------ #


def _base_vfs() -> VFS:
    vfs = VFS()
    vfs.mkdir("/home", "/")
    vfs.mkdir("/home/user", "/")
    vfs.write_file("/home/user/notes.txt", "/", "hello")
    return vfs


# ------------------------------------------------------------------ #
# Node.size
# ------------------------------------------------------------------ #


def test_file_size_is_content_len() -> None:
    node = Node.new_file("f.txt", "hello")
    assert node.size == 5


def test_file_size_empty() -> None:
    node = Node.new_file("f.txt")
    assert node.size == 0


def test_dir_size_is_4096() -> None:
    node = Node.new_dir("d")
    assert node.size == 4096


def test_symlink_size_is_zero_content() -> None:
    node = Node.new_symlink("link", "/target")
    # Symlinks have no content; size is len("") == 0.
    assert node.size == 0


# ------------------------------------------------------------------ #
# list_dir
# ------------------------------------------------------------------ #


def test_list_dir_returns_children() -> None:
    vfs = _base_vfs()
    entries = vfs.list_dir("/home/user", "/")
    names = {n.name for n in entries}
    assert "notes.txt" in names


def test_list_dir_on_file_raises_not_a_directory() -> None:
    vfs = _base_vfs()
    with pytest.raises(NotADirectory):
        vfs.list_dir("/home/user/notes.txt", "/")


def test_list_dir_follows_symlink() -> None:
    vfs = _base_vfs()
    vfs.symlink("/home/user", "/home/link", "/")
    entries = vfs.list_dir("/home/link", "/")
    names = {n.name for n in entries}
    assert "notes.txt" in names


def test_list_dir_missing_path_raises_path_not_found() -> None:
    vfs = VFS()
    with pytest.raises(PathNotFound):
        vfs.list_dir("/nonexistent", "/")


# ------------------------------------------------------------------ #
# read_file
# ------------------------------------------------------------------ #


def test_read_file_returns_content() -> None:
    vfs = _base_vfs()
    assert vfs.read_file("/home/user/notes.txt", "/") == "hello"


def test_read_file_on_dir_raises_is_a_directory() -> None:
    vfs = _base_vfs()
    with pytest.raises(IsADirectory):
        vfs.read_file("/home/user", "/")


def test_read_file_missing_raises_path_not_found() -> None:
    vfs = VFS()
    with pytest.raises(PathNotFound):
        vfs.read_file("/missing.txt", "/")


# ------------------------------------------------------------------ #
# walk
# ------------------------------------------------------------------ #


def test_walk_includes_start_node() -> None:
    vfs = _base_vfs()
    paths = [str(p) for p, _ in vfs.walk("/home/user", "/")]
    assert "/home/user" in paths


def test_walk_preorder_traversal() -> None:
    """Start node must appear before its children."""
    vfs = _base_vfs()
    results = list(vfs.walk("/home", "/"))
    path_strs = [str(p) for p, _ in results]
    assert path_strs.index("/home") < path_strs.index("/home/user")


def test_walk_yields_all_descendants() -> None:
    vfs = _base_vfs()
    vfs.mkdir("/home/user/subdir", "/")
    vfs.write_file("/home/user/subdir/deep.txt", "/", "deep")
    paths = [str(p) for p, _ in vfs.walk("/", "/")]
    assert "/home/user/notes.txt" in paths
    assert "/home/user/subdir/deep.txt" in paths


def test_walk_single_file() -> None:
    vfs = _base_vfs()
    results = list(vfs.walk("/home/user/notes.txt", "/"))
    assert len(results) == 1
    assert results[0][1].name == "notes.txt"


# ------------------------------------------------------------------ #
# mkdir
# ------------------------------------------------------------------ #


def test_mkdir_creates_directory() -> None:
    vfs = VFS()
    vfs.mkdir("/new", "/")
    assert vfs.exists("/new", "/")
    node = vfs.resolve("/new", "/")
    assert node.is_dir


def test_mkdir_stamps_mtime() -> None:
    vfs = VFS()
    before = vfs._mtime_counter
    vfs.mkdir("/new", "/")
    node = vfs.resolve("/new", "/")
    assert node.mtime > before


def test_mkdir_sets_mode() -> None:
    vfs = VFS()
    vfs.mkdir("/secure", "/", mode=0o700)
    node = vfs.resolve("/secure", "/")
    assert node.mode == 0o700


def test_mkdir_existing_raises_file_exists() -> None:
    vfs = _base_vfs()
    with pytest.raises(FileExists):
        vfs.mkdir("/home/user", "/")


def test_mkdir_missing_parent_raises_path_not_found() -> None:
    vfs = VFS()
    with pytest.raises((PathNotFound, NotADirectory)):
        vfs.mkdir("/no/parent/here", "/")


def test_mkdir_parents_creates_intermediate_dirs() -> None:
    vfs = VFS()
    vfs.mkdir("/a/b/c", "/", parents=True)
    assert vfs.exists("/a", "/")
    assert vfs.exists("/a/b", "/")
    assert vfs.exists("/a/b/c", "/")


def test_mkdir_parents_does_not_raise_if_exists() -> None:
    vfs = _base_vfs()
    # Should not raise even though /home/user already exists.
    vfs.mkdir("/home/user", "/", parents=True)
    assert vfs.exists("/home/user", "/")


# ------------------------------------------------------------------ #
# create_file (touch semantics)
# ------------------------------------------------------------------ #


def test_create_file_creates_empty_file() -> None:
    vfs = _base_vfs()
    vfs.create_file("/home/user/new.txt", "/")
    node = vfs.resolve("/home/user/new.txt", "/")
    assert node.is_file
    assert node.content == ""


def test_create_file_stamps_mtime() -> None:
    vfs = VFS()
    vfs.mkdir("/tmp", "/")
    before = vfs._mtime_counter
    vfs.create_file("/tmp/f.txt", "/")
    node = vfs.resolve("/tmp/f.txt", "/")
    assert node.mtime > before


def test_create_file_existing_file_bumps_mtime() -> None:
    vfs = _base_vfs()
    node_before = vfs.resolve("/home/user/notes.txt", "/")
    old_mtime = node_before.mtime
    vfs.create_file("/home/user/notes.txt", "/")
    assert node_before.mtime > old_mtime


def test_create_file_existing_file_preserves_content() -> None:
    vfs = _base_vfs()
    vfs.create_file("/home/user/notes.txt", "/")
    assert vfs.read_file("/home/user/notes.txt", "/") == "hello"


def test_create_file_on_directory_raises_is_a_directory() -> None:
    vfs = _base_vfs()
    with pytest.raises(IsADirectory):
        vfs.create_file("/home/user", "/")


def test_create_file_sets_mode() -> None:
    vfs = VFS()
    vfs.mkdir("/tmp", "/")
    vfs.create_file("/tmp/secret.txt", "/", mode=0o600)
    node = vfs.resolve("/tmp/secret.txt", "/")
    assert node.mode == 0o600


# ------------------------------------------------------------------ #
# write_file
# ------------------------------------------------------------------ #


def test_write_file_creates_new_file() -> None:
    vfs = _base_vfs()
    vfs.write_file("/home/user/new.txt", "/", "content")
    assert vfs.read_file("/home/user/new.txt", "/") == "content"


def test_write_file_overwrites_existing_content() -> None:
    vfs = _base_vfs()
    vfs.write_file("/home/user/notes.txt", "/", "new data")
    assert vfs.read_file("/home/user/notes.txt", "/") == "new data"


def test_write_file_append_concatenates() -> None:
    vfs = _base_vfs()
    vfs.write_file("/home/user/notes.txt", "/", " world", append=True)
    assert vfs.read_file("/home/user/notes.txt", "/") == "hello world"


def test_write_file_stamps_mtime() -> None:
    vfs = _base_vfs()
    old_mtime = vfs.resolve("/home/user/notes.txt", "/").mtime
    vfs.write_file("/home/user/notes.txt", "/", "updated")
    new_mtime = vfs.resolve("/home/user/notes.txt", "/").mtime
    assert new_mtime > old_mtime


def test_write_file_on_dir_raises_is_a_directory() -> None:
    vfs = _base_vfs()
    with pytest.raises(IsADirectory):
        vfs.write_file("/home/user", "/", "data")


def test_write_file_missing_parent_raises_path_not_found() -> None:
    vfs = VFS()
    with pytest.raises((PathNotFound, NotADirectory)):
        vfs.write_file("/no/parent/file.txt", "/", "data")


# ------------------------------------------------------------------ #
# remove
# ------------------------------------------------------------------ #


def test_remove_file() -> None:
    vfs = _base_vfs()
    vfs.remove("/home/user/notes.txt", "/")
    assert not vfs.exists("/home/user/notes.txt", "/")


def test_remove_stamps_parent_mtime() -> None:
    vfs = _base_vfs()
    parent = vfs.resolve("/home/user", "/")
    old_mtime = parent.mtime
    vfs.remove("/home/user/notes.txt", "/")
    assert parent.mtime > old_mtime


def test_remove_empty_dir_without_recursive_raises_is_a_directory() -> None:
    vfs = _base_vfs()
    vfs.mkdir("/home/user/emptydir", "/")
    with pytest.raises(IsADirectory):
        vfs.remove("/home/user/emptydir", "/")


def test_remove_nonempty_dir_without_recursive_raises_directory_not_empty() -> None:
    vfs = _base_vfs()
    with pytest.raises((DirectoryNotEmpty, IsADirectory)):
        vfs.remove("/home/user", "/")


def test_remove_nonempty_dir_recursive() -> None:
    vfs = _base_vfs()
    vfs.remove("/home/user", "/", recursive=True)
    assert not vfs.exists("/home/user", "/")


def test_remove_missing_path_raises_path_not_found() -> None:
    vfs = VFS()
    with pytest.raises(PathNotFound):
        vfs.remove("/nonexistent.txt", "/")


def test_remove_symlink_removes_link_not_target() -> None:
    vfs = _base_vfs()
    vfs.symlink("/home/user/notes.txt", "/home/user/link", "/")
    vfs.remove("/home/user/link", "/")
    assert not vfs.exists("/home/user/link", "/")
    assert vfs.exists("/home/user/notes.txt", "/")


# ------------------------------------------------------------------ #
# move
# ------------------------------------------------------------------ #


def test_move_renames_file() -> None:
    vfs = _base_vfs()
    vfs.move("/home/user/notes.txt", "/home/user/renamed.txt", "/")
    assert vfs.exists("/home/user/renamed.txt", "/")
    assert not vfs.exists("/home/user/notes.txt", "/")


def test_move_preserves_content() -> None:
    vfs = _base_vfs()
    vfs.move("/home/user/notes.txt", "/home/user/copy.txt", "/")
    assert vfs.read_file("/home/user/copy.txt", "/") == "hello"


def test_move_into_existing_directory() -> None:
    vfs = _base_vfs()
    vfs.mkdir("/home/user/dest", "/")
    vfs.move("/home/user/notes.txt", "/home/user/dest", "/")
    assert vfs.exists("/home/user/dest/notes.txt", "/")
    assert not vfs.exists("/home/user/notes.txt", "/")


def test_move_directory() -> None:
    vfs = _base_vfs()
    vfs.mkdir("/home/archive", "/")
    vfs.move("/home/user", "/home/archive", "/")
    assert vfs.exists("/home/archive/user", "/")
    assert not vfs.exists("/home/user", "/")


def test_move_stamps_parent_mtime() -> None:
    vfs = _base_vfs()
    src_parent = vfs.resolve("/home/user", "/")
    old_mtime = src_parent.mtime
    vfs.move("/home/user/notes.txt", "/home/user/renamed.txt", "/")
    # Both src_parent (which is also dst_parent here) mtime should be updated.
    assert src_parent.mtime > old_mtime


# ------------------------------------------------------------------ #
# copy
# ------------------------------------------------------------------ #


def test_copy_creates_independent_file() -> None:
    vfs = _base_vfs()
    vfs.copy("/home/user/notes.txt", "/home/user/copy.txt", "/")
    assert vfs.read_file("/home/user/copy.txt", "/") == "hello"
    # Verify independence: modify original.
    vfs.write_file("/home/user/notes.txt", "/", "changed")
    assert vfs.read_file("/home/user/copy.txt", "/") == "hello"


def test_copy_file_to_existing_dir() -> None:
    vfs = _base_vfs()
    vfs.mkdir("/home/backup", "/")
    vfs.copy("/home/user/notes.txt", "/home/backup", "/")
    assert vfs.exists("/home/backup/notes.txt", "/")
    assert vfs.exists("/home/user/notes.txt", "/")


def test_copy_directory_without_recursive_raises_is_a_directory() -> None:
    vfs = _base_vfs()
    with pytest.raises(IsADirectory):
        vfs.copy("/home/user", "/home/user_copy", "/")


def test_copy_directory_recursive() -> None:
    vfs = _base_vfs()
    vfs.copy("/home/user", "/home/user_copy", "/", recursive=True)
    assert vfs.exists("/home/user_copy", "/")
    assert vfs.exists("/home/user_copy/notes.txt", "/")


def test_copy_stamps_dst_mtime() -> None:
    vfs = _base_vfs()
    before = vfs._mtime_counter
    vfs.copy("/home/user/notes.txt", "/home/user/copy.txt", "/")
    node = vfs.resolve("/home/user/copy.txt", "/")
    assert node.mtime > before


# ------------------------------------------------------------------ #
# chmod
# ------------------------------------------------------------------ #


def test_chmod_sets_mode() -> None:
    vfs = _base_vfs()
    vfs.chmod("/home/user/notes.txt", "/", 0o600)
    node = vfs.resolve("/home/user/notes.txt", "/")
    assert node.mode == 0o600


def test_chmod_stamps_mtime() -> None:
    vfs = _base_vfs()
    old_mtime = vfs.resolve("/home/user/notes.txt", "/").mtime
    vfs.chmod("/home/user/notes.txt", "/", 0o600)
    new_mtime = vfs.resolve("/home/user/notes.txt", "/").mtime
    assert new_mtime > old_mtime


def test_chmod_recursive_applies_to_subtree() -> None:
    vfs = _base_vfs()
    vfs.mkdir("/home/user/subdir", "/")
    vfs.write_file("/home/user/subdir/deep.txt", "/", "data")
    vfs.chmod("/home/user", "/", 0o700, recursive=True)
    user_node = vfs.resolve("/home/user", "/")
    deep_node = vfs.resolve("/home/user/subdir/deep.txt", "/")
    assert user_node.mode == 0o700
    assert deep_node.mode == 0o700


def test_chmod_non_recursive_does_not_touch_children() -> None:
    vfs = _base_vfs()
    original_mode = vfs.resolve("/home/user/notes.txt", "/").mode
    vfs.chmod("/home/user", "/", 0o700, recursive=False)
    child_mode = vfs.resolve("/home/user/notes.txt", "/").mode
    assert child_mode == original_mode


def test_chmod_missing_path_raises_path_not_found() -> None:
    vfs = VFS()
    with pytest.raises(PathNotFound):
        vfs.chmod("/ghost.txt", "/", 0o644)


# ------------------------------------------------------------------ #
# symlink
# ------------------------------------------------------------------ #


def test_symlink_creates_symlink_node() -> None:
    vfs = _base_vfs()
    vfs.symlink("/home/user/notes.txt", "/home/user/link", "/")
    node = vfs.resolve("/home/user/link", "/", follow_symlinks=False)
    assert node.is_symlink
    assert node.symlink_target == "/home/user/notes.txt"


def test_symlink_resolves_through() -> None:
    vfs = _base_vfs()
    vfs.symlink("/home/user/notes.txt", "/home/user/link", "/")
    content = vfs.read_file("/home/user/link", "/")
    assert content == "hello"


def test_symlink_stamps_mtime() -> None:
    vfs = _base_vfs()
    before = vfs._mtime_counter
    vfs.symlink("/home/user/notes.txt", "/home/user/link", "/")
    node = vfs.resolve("/home/user/link", "/", follow_symlinks=False)
    assert node.mtime > before


def test_symlink_existing_path_raises_file_exists() -> None:
    vfs = _base_vfs()
    with pytest.raises(FileExists):
        vfs.symlink("/home/user/notes.txt", "/home/user/notes.txt", "/")


def test_symlink_missing_parent_raises_path_not_found() -> None:
    vfs = VFS()
    with pytest.raises((PathNotFound, NotADirectory)):
        vfs.symlink("/target", "/no/parent/link", "/")


# ------------------------------------------------------------------ #
# hardlink
# ------------------------------------------------------------------ #


def test_hardlink_creates_independent_copy() -> None:
    vfs = _base_vfs()
    vfs.hardlink("/home/user/notes.txt", "/home/user/hard", "/")
    assert vfs.read_file("/home/user/hard", "/") == "hello"


def test_hardlink_independence_of_content() -> None:
    """Since hardlinks copy content (simplified), mutations are independent."""
    vfs = _base_vfs()
    vfs.hardlink("/home/user/notes.txt", "/home/user/hard", "/")
    vfs.write_file("/home/user/hard", "/", "changed")
    # Original is NOT changed — simplified implementation, no shared inode.
    assert vfs.read_file("/home/user/notes.txt", "/") == "hello"


def test_hardlink_bumps_nlink_on_both() -> None:
    vfs = _base_vfs()
    original = vfs.resolve("/home/user/notes.txt", "/")
    original.nlink = 1
    vfs.hardlink("/home/user/notes.txt", "/home/user/hard", "/")
    hard = vfs.resolve("/home/user/hard", "/")
    # Both nlink should now be 2.
    assert hard.nlink == 2
    assert original.nlink == 2


def test_hardlink_to_directory_raises_is_a_directory() -> None:
    vfs = _base_vfs()
    with pytest.raises(IsADirectory):
        vfs.hardlink("/home/user", "/home/dirlink", "/")


def test_hardlink_existing_link_path_raises_file_exists() -> None:
    vfs = _base_vfs()
    with pytest.raises(FileExists):
        vfs.hardlink("/home/user/notes.txt", "/home/user/notes.txt", "/")


def test_hardlink_missing_target_raises_path_not_found() -> None:
    vfs = VFS()
    vfs.mkdir("/tmp", "/")
    with pytest.raises(PathNotFound):
        vfs.hardlink("/ghost.txt", "/tmp/link", "/")


# ------------------------------------------------------------------ #
# mtime monotonicity
# ------------------------------------------------------------------ #


def test_next_mtime_is_strictly_increasing() -> None:
    vfs = VFS()
    timestamps = [vfs.next_mtime() for _ in range(10)]
    for a, b in zip(timestamps, timestamps[1:], strict=False):
        assert b > a


def test_mutations_stamp_mtime_in_order() -> None:
    vfs = VFS()
    vfs.mkdir("/a", "/")
    vfs.mkdir("/b", "/")
    a_mtime = vfs.resolve("/a", "/").mtime
    b_mtime = vfs.resolve("/b", "/").mtime
    assert b_mtime > a_mtime
