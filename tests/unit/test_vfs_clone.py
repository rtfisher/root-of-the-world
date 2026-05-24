"""Tests for Node.clone() and VFS.clone() deep-independence guarantees.

The core invariant: mutating the clone — or any descendant, child dict, or archive
payload — must NEVER affect the original. This is correctness-critical because the
validator clones the setup VFS for every challenge attempt.
"""

from __future__ import annotations

from rootoftheworld.vfs import VFS, Node, ProcessInfo, VFSSpec

# ------------------------------------------------------------------ #
# Node.clone() — scalar field independence
# ------------------------------------------------------------------ #


def test_node_clone_returns_different_object() -> None:
    node = Node.new_file("a.txt", "hello")
    cloned = node.clone()
    assert cloned is not node


def test_node_clone_name_independent() -> None:
    node = Node.new_file("original.txt", "data")
    cloned = node.clone()
    cloned.name = "changed.txt"
    assert node.name == "original.txt"


def test_node_clone_content_independent() -> None:
    node = Node.new_file("f.txt", "original content")
    cloned = node.clone()
    cloned.content = "mutated content"
    assert node.content == "original content"


def test_node_clone_mode_independent() -> None:
    node = Node.new_file("f.txt", mode=0o644)
    cloned = node.clone()
    cloned.mode = 0o600
    assert node.mode == 0o644


def test_node_clone_mtime_independent() -> None:
    node = Node.new_file("f.txt")
    node.mtime = 10.0
    cloned = node.clone()
    cloned.mtime = 999.0
    assert node.mtime == 10.0


def test_node_clone_nlink_independent() -> None:
    node = Node.new_file("f.txt")
    node.nlink = 3
    cloned = node.clone()
    cloned.nlink = 7
    assert node.nlink == 3


def test_node_clone_gzipped_independent() -> None:
    node = Node.new_file("f.tar.gz")
    node.gzipped = True
    cloned = node.clone()
    cloned.gzipped = False
    assert node.gzipped is True


def test_node_clone_symlink_target_independent() -> None:
    node = Node.new_symlink("link", "/some/target")
    cloned = node.clone()
    cloned.symlink_target = "/other/target"
    assert node.symlink_target == "/some/target"


# ------------------------------------------------------------------ #
# Node.clone() — children dict independence
# ------------------------------------------------------------------ #


def test_node_clone_children_dict_is_new_dict() -> None:
    parent = Node.new_dir("dir")
    parent.children["child.txt"] = Node.new_file("child.txt", "data")
    cloned = parent.clone()
    assert cloned.children is not parent.children


def test_node_clone_adding_child_to_clone_doesnt_affect_original() -> None:
    parent = Node.new_dir("dir")
    cloned = parent.clone()
    cloned.children["new.txt"] = Node.new_file("new.txt", "injected")
    assert "new.txt" not in parent.children


def test_node_clone_removing_child_from_clone_doesnt_affect_original() -> None:
    parent = Node.new_dir("dir")
    parent.children["keep.txt"] = Node.new_file("keep.txt", "data")
    cloned = parent.clone()
    del cloned.children["keep.txt"]
    assert "keep.txt" in parent.children


def test_node_clone_mutating_child_content_doesnt_affect_original() -> None:
    parent = Node.new_dir("dir")
    child = Node.new_file("child.txt", "original")
    parent.children["child.txt"] = child
    cloned = parent.clone()
    cloned.children["child.txt"].content = "mutated"
    assert parent.children["child.txt"].content == "original"


def test_node_clone_deep_nested_directories_are_independent() -> None:
    root = Node.new_dir("root")
    lvl1 = Node.new_dir("a")
    lvl2 = Node.new_dir("b")
    leaf = Node.new_file("leaf.txt", "deep")
    lvl2.children["leaf.txt"] = leaf
    lvl1.children["b"] = lvl2
    root.children["a"] = lvl1

    cloned_root = root.clone()
    cloned_root.children["a"].children["b"].children["leaf.txt"].content = "changed"

    # Original is untouched.
    assert root.children["a"].children["b"].children["leaf.txt"].content == "deep"


# ------------------------------------------------------------------ #
# Node.clone() — archive payload independence
# ------------------------------------------------------------------ #


def test_node_clone_archive_is_new_dict_when_present() -> None:
    node = Node.new_file("archive.tar")
    archived = Node.new_file("inner.txt", "inside")
    node.archive = {"inner.txt": archived}
    cloned = node.clone()
    assert cloned.archive is not node.archive


def test_node_clone_archive_nodes_are_independent() -> None:
    node = Node.new_file("archive.tar")
    archived = Node.new_file("inner.txt", "original")
    node.archive = {"inner.txt": archived}
    cloned = node.clone()
    assert cloned.archive is not None
    cloned.archive["inner.txt"].content = "mutated"
    assert node.archive["inner.txt"].content == "original"


def test_node_clone_adding_to_archive_doesnt_affect_original() -> None:
    node = Node.new_file("archive.tar")
    node.archive = {}
    cloned = node.clone()
    assert cloned.archive is not None
    cloned.archive["new.txt"] = Node.new_file("new.txt", "injected")
    assert "new.txt" not in node.archive  # type: ignore[operator]


def test_node_clone_none_archive_stays_none() -> None:
    node = Node.new_file("plain.txt")
    assert node.archive is None
    cloned = node.clone()
    assert cloned.archive is None


# ------------------------------------------------------------------ #
# Node.clone() — ProcessInfo sharing (frozen, immutable)
# ------------------------------------------------------------------ #


def test_node_clone_process_info_is_shared() -> None:
    """ProcessInfo is frozen so it may safely be shared across clones."""
    pi = ProcessInfo(pid=42, command="daemon", ignores=frozenset({"SIGTERM"}))
    node = Node.new_dir("42")
    node.process = pi
    cloned = node.clone()
    # Shared reference is intentional and safe because ProcessInfo is frozen.
    assert cloned.process is pi


# ------------------------------------------------------------------ #
# VFS.clone() — full filesystem independence
# ------------------------------------------------------------------ #


def _make_vfs() -> VFS:
    """Create a small VFS for testing."""
    spec = VFSSpec.from_dict(
        {
            "home": {
                "sojourner": {
                    "notes.txt": "remember the old words",
                    "archive.tar": {"content": "data"},
                },
                "guest": {},
            }
        }
    )
    return spec.build()


def test_vfs_clone_returns_different_vfs_object() -> None:
    vfs = _make_vfs()
    cloned = vfs.clone()
    assert cloned is not vfs


def test_vfs_clone_root_is_different_object() -> None:
    vfs = _make_vfs()
    cloned = vfs.clone()
    assert cloned.root is not vfs.root


def test_vfs_clone_writing_to_clone_doesnt_affect_original() -> None:
    vfs = _make_vfs()
    cloned = vfs.clone()
    cloned.write_file("home/sojourner/notes.txt", "/", "MUTATED")
    # Original is untouched.
    assert vfs.read_file("home/sojourner/notes.txt", "/") == "remember the old words"


def test_vfs_clone_creating_file_in_clone_doesnt_affect_original() -> None:
    vfs = _make_vfs()
    cloned = vfs.clone()
    cloned.create_file("home/sojourner/new.txt", "/")
    assert not vfs.exists("home/sojourner/new.txt", "/")


def test_vfs_clone_removing_node_in_clone_doesnt_affect_original() -> None:
    vfs = _make_vfs()
    cloned = vfs.clone()
    cloned.remove("home/sojourner/notes.txt", "/")
    assert vfs.exists("home/sojourner/notes.txt", "/")


def test_vfs_clone_mtime_counter_is_copied() -> None:
    vfs = _make_vfs()
    original_ts = vfs.next_mtime()
    cloned = vfs.clone()
    cloned_ts = cloned.next_mtime()
    # The clone's counter starts from the same point, so they won't collide.
    assert cloned_ts > original_ts


def test_vfs_clone_mutating_nested_dir_in_clone_doesnt_affect_original() -> None:
    vfs = _make_vfs()
    cloned = vfs.clone()
    cloned.mkdir("home/sojourner/new_subdir", "/")
    assert not vfs.exists("home/sojourner/new_subdir", "/")


def test_vfs_clone_twice_yields_independent_filesystems() -> None:
    vfs = _make_vfs()
    c1 = vfs.clone()
    c2 = vfs.clone()
    c1.write_file("home/sojourner/notes.txt", "/", "clone1 version")
    c2.write_file("home/sojourner/notes.txt", "/", "clone2 version")
    assert vfs.read_file("home/sojourner/notes.txt", "/") == "remember the old words"
    assert c1.read_file("home/sojourner/notes.txt", "/") == "clone1 version"
    assert c2.read_file("home/sojourner/notes.txt", "/") == "clone2 version"
