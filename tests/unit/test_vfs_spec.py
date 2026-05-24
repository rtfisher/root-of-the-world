"""Tests for VFSSpec.from_dict and VFSSpec.build.

Covers: string entries (files), content-mapping entries (files with metadata),
symlink entries, directory entries (nested), process entries (Daemon Grove),
the optional "/" wrapper, calling build() twice yields independent filesystems,
and the empty spec.
"""

from __future__ import annotations

import pytest

from rootoftheworld.vfs import VFSSpec
from rootoftheworld.vfs.node import DEFAULT_FILE_MODE

# ------------------------------------------------------------------ #
# VFSSpec.from_dict
# ------------------------------------------------------------------ #


def test_from_dict_bare_mapping() -> None:
    spec = VFSSpec.from_dict({"home": {"user": {}}})
    assert "home" in spec.tree


def test_from_dict_with_slash_wrapper() -> None:
    spec = VFSSpec.from_dict({"/": {"home": {"user": {}}}})
    assert "home" in spec.tree


def test_from_dict_slash_wrapper_strips_the_slash_key() -> None:
    spec = VFSSpec.from_dict({"/": {"home": {}}})
    assert "/" not in spec.tree


def test_from_dict_bare_mapping_without_slash_key() -> None:
    spec = VFSSpec.from_dict({"proc": {}})
    assert "proc" in spec.tree


def test_empty_spec() -> None:
    spec = VFSSpec.empty()
    vfs = spec.build()
    assert list(vfs.root.children.keys()) == []


# ------------------------------------------------------------------ #
# VFSSpec.build — file entries
# ------------------------------------------------------------------ #


def test_build_string_value_creates_file() -> None:
    spec = VFSSpec.from_dict({"notes.txt": "remember the old words"})
    vfs = spec.build()
    node = vfs.resolve("/notes.txt", "/")
    assert node.is_file
    assert node.content == "remember the old words"


def test_build_content_mapping_creates_file() -> None:
    spec = VFSSpec.from_dict({".secret": {"content": "hush", "mode": 0o600}})
    vfs = spec.build()
    node = vfs.resolve("/.secret", "/")
    assert node.is_file
    assert node.content == "hush"
    assert node.mode == 0o600


def test_build_content_mapping_default_mode() -> None:
    spec = VFSSpec.from_dict({"f.txt": {"content": "data"}})
    vfs = spec.build()
    node = vfs.resolve("/f.txt", "/")
    assert node.mode == DEFAULT_FILE_MODE


def test_build_content_mapping_explicit_mtime() -> None:
    spec = VFSSpec.from_dict({"f.txt": {"content": "data", "mtime": 5.0}})
    vfs = spec.build()
    node = vfs.resolve("/f.txt", "/")
    assert node.mtime == 5.0


def test_build_content_mapping_explicit_owner() -> None:
    spec = VFSSpec.from_dict({"f.txt": {"content": "data", "owner": "root"}})
    vfs = spec.build()
    node = vfs.resolve("/f.txt", "/")
    assert node.owner == "root"


# ------------------------------------------------------------------ #
# VFSSpec.build — directory entries
# ------------------------------------------------------------------ #


def test_build_empty_mapping_creates_directory() -> None:
    spec = VFSSpec.from_dict({"chest": {}})
    vfs = spec.build()
    node = vfs.resolve("/chest", "/")
    assert node.is_dir
    assert node.children == {}


def test_build_nested_mapping_creates_directory_tree() -> None:
    spec = VFSSpec.from_dict({"home": {"sojourner": {"notes.txt": "hello", "subdir": {}}}})
    vfs = spec.build()
    assert vfs.exists("/home", "/")
    assert vfs.exists("/home/sojourner", "/")
    assert vfs.exists("/home/sojourner/notes.txt", "/")
    assert vfs.exists("/home/sojourner/subdir", "/")


def test_build_nested_file_content_preserved() -> None:
    spec = VFSSpec.from_dict({"home": {"user": {"greeting.txt": "welcome"}}})
    vfs = spec.build()
    assert vfs.read_file("/home/user/greeting.txt", "/") == "welcome"


def test_build_nodes_get_mtime() -> None:
    """Every created node should have a non-zero mtime."""
    spec = VFSSpec.from_dict({"home": {"user": {"f.txt": "data"}}})
    vfs = spec.build()
    file_node = vfs.resolve("/home/user/f.txt", "/")
    dir_node = vfs.resolve("/home/user", "/")
    assert file_node.mtime > 0.0
    assert dir_node.mtime > 0.0


# ------------------------------------------------------------------ #
# VFSSpec.build — symlink entries
# ------------------------------------------------------------------ #


def test_build_symlink_entry_creates_symlink_node() -> None:
    spec = VFSSpec.from_dict(
        {
            "home": {
                "user": {
                    "notes.txt": "hello",
                    "shortcut": {"type": "symlink", "target": "notes.txt"},
                }
            }
        }
    )
    vfs = spec.build()
    node = vfs.resolve("/home/user/shortcut", "/", follow_symlinks=False)
    assert node.is_symlink
    assert node.symlink_target == "notes.txt"


def test_build_symlink_resolves_to_target_content() -> None:
    spec = VFSSpec.from_dict(
        {
            "home": {
                "user": {
                    "notes.txt": "hello",
                    "shortcut": {"type": "symlink", "target": "notes.txt"},
                }
            }
        }
    )
    vfs = spec.build()
    content = vfs.read_file("/home/user/shortcut", "/")
    assert content == "hello"


# ------------------------------------------------------------------ #
# VFSSpec.build — process entries (Daemon Grove)
# ------------------------------------------------------------------ #


def test_build_process_entry_creates_dir_with_process_info() -> None:
    spec = VFSSpec.from_dict(
        {
            "proc": {
                "4912": {
                    "type": "process",
                    "pid": 4912,
                    "command": "daemon-dragon --spawn",
                    "ignores": ["SIGTERM", "SIGINT"],
                }
            }
        }
    )
    vfs = spec.build()
    node = vfs.resolve("/proc/4912", "/")
    assert node.is_dir
    assert node.process is not None
    assert node.process.pid == 4912
    assert node.process.command == "daemon-dragon --spawn"
    assert "SIGTERM" in node.process.ignores
    assert "SIGINT" in node.process.ignores


def test_build_process_entry_auto_creates_cmdline_file() -> None:
    spec = VFSSpec.from_dict(
        {
            "proc": {
                "1031": {
                    "type": "process",
                    "pid": 1031,
                    "command": "torch-keeper",
                }
            }
        }
    )
    vfs = spec.build()
    cmdline_content = vfs.read_file("/proc/1031/cmdline", "/")
    assert cmdline_content == "torch-keeper"


def test_build_process_cmdline_is_readable() -> None:
    spec = VFSSpec.from_dict(
        {
            "proc": {
                "99": {
                    "type": "process",
                    "pid": 99,
                    "command": "my-daemon",
                }
            }
        }
    )
    vfs = spec.build()
    node = vfs.resolve("/proc/99/cmdline", "/", follow_symlinks=False)
    assert node.is_file
    # mode should be readable (0o444 as specified).
    assert node.mode == 0o444


def test_build_process_without_ignores_has_empty_frozenset() -> None:
    spec = VFSSpec.from_dict(
        {"proc": {"55": {"type": "process", "pid": 55, "command": "plain-daemon"}}}
    )
    vfs = spec.build()
    node = vfs.resolve("/proc/55", "/")
    assert node.process is not None
    assert node.process.ignores == frozenset()


def test_build_process_info_is_frozen() -> None:
    spec = VFSSpec.from_dict({"proc": {"1": {"type": "process", "pid": 1, "command": "init"}}})
    vfs = spec.build()
    node = vfs.resolve("/proc/1", "/")
    assert node.process is not None
    # ProcessInfo is a frozen dataclass; attempting to set an attribute raises.
    with pytest.raises((AttributeError, TypeError)):
        node.process.pid = 999  # type: ignore[misc]


# ------------------------------------------------------------------ #
# VFSSpec.build — independence (calling build() twice)
# ------------------------------------------------------------------ #


def test_build_twice_yields_independent_filesystems() -> None:
    spec = VFSSpec.from_dict({"home": {"user": {"notes.txt": "hello"}}})
    vfs1 = spec.build()
    vfs2 = spec.build()
    # Mutate vfs1 — should not affect vfs2.
    vfs1.write_file("/home/user/notes.txt", "/", "changed")
    assert vfs2.read_file("/home/user/notes.txt", "/") == "hello"


def test_build_twice_root_nodes_are_different_objects() -> None:
    spec = VFSSpec.from_dict({"home": {}})
    vfs1 = spec.build()
    vfs2 = spec.build()
    assert vfs1.root is not vfs2.root


def test_build_twice_child_nodes_are_different_objects() -> None:
    spec = VFSSpec.from_dict({"home": {"user": {}}})
    vfs1 = spec.build()
    vfs2 = spec.build()
    home1 = vfs1.resolve("/home", "/")
    home2 = vfs2.resolve("/home", "/")
    assert home1 is not home2


# ------------------------------------------------------------------ #
# VFSSpec.build — the "/": wrapper form matches CONTENT.md examples
# ------------------------------------------------------------------ #


def test_build_slash_wrapped_spec() -> None:
    spec = VFSSpec.from_dict(
        {
            "/": {
                "home": {
                    "sojourner": {
                        "notes.txt": "remember the old words",
                        ".secret": {"content": "hush", "mode": 0o600},
                        "chest": {},
                        "tower": {
                            "spell.txt": "lumos",
                        },
                        "shortcut": {"type": "symlink", "target": "notes.txt"},
                    }
                }
            }
        }
    )
    vfs = spec.build()
    assert vfs.read_file("/home/sojourner/notes.txt", "/") == "remember the old words"
    assert vfs.read_file("/home/sojourner/.secret", "/") == "hush"
    assert vfs.resolve("/home/sojourner/.secret", "/").mode == 0o600
    assert vfs.exists("/home/sojourner/chest", "/")
    assert vfs.read_file("/home/sojourner/tower/spell.txt", "/") == "lumos"
    link = vfs.resolve("/home/sojourner/shortcut", "/", follow_symlinks=False)
    assert link.is_symlink
    assert vfs.read_file("/home/sojourner/shortcut", "/") == "remember the old words"


def test_build_proc_world4_example() -> None:
    """Example from CONTENT.md for the Daemon Grove setup."""
    spec = VFSSpec.from_dict(
        {
            "/": {
                "proc": {
                    "4912": {
                        "type": "process",
                        "pid": 4912,
                        "command": "daemon-dragon --spawn",
                        "ignores": ["SIGTERM", "SIGINT"],
                    },
                    "1031": {
                        "type": "process",
                        "pid": 1031,
                        "command": "torch-keeper",
                    },
                }
            }
        }
    )
    vfs = spec.build()
    dragon = vfs.resolve("/proc/4912", "/")
    assert dragon.process is not None
    assert dragon.process.pid == 4912
    assert "SIGTERM" in dragon.process.ignores

    keeper = vfs.resolve("/proc/1031", "/")
    assert keeper.process is not None
    assert keeper.process.ignores == frozenset()

    # Both cmdline files exist and are readable.
    assert vfs.read_file("/proc/4912/cmdline", "/") == "daemon-dragon --spawn"
    assert vfs.read_file("/proc/1031/cmdline", "/") == "torch-keeper"
