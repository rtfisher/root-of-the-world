"""Declarative filesystem specifications for content authors.

A :class:`VFSSpec` is the YAML-friendly description of a starting filesystem. The
challenge loader builds one from content data; :meth:`VFSSpec.build` materialises a
fresh :class:`VFS` from it. See ``CONTENT.md`` for the authoring format.

Spec format (a nested mapping)::

    /:
      home:
        sojourner:
          notes.txt: "remember the old words"      # str  -> file
          .secret:   {content: "hidden", mode: 0o600}
          chest:     {}                            # empty mapping -> dir
          tower: {type: dir, children: {...}}
          link:  {type: symlink, target: notes.txt}
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from rootoftheworld.vfs.node import DEFAULT_DIR_MODE, DEFAULT_FILE_MODE, Node, NodeType, ProcessInfo
from rootoftheworld.vfs.vfs import VFS


@dataclass
class VFSSpec:
    """A declarative, serialisable description of a filesystem tree.

    Attributes:
        tree: The raw nested mapping describing the root's children (see module
            docstring for the grammar).
    """

    tree: dict[str, Any]

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> VFSSpec:
        """Build a spec from parsed YAML/JSON content data.

        Accepts either a mapping whose single key is ``"/"`` or a bare mapping of
        root-level entries.
        """
        # If the mapping has a single "/" key, unwrap it to get root-level entries.
        if set(data.keys()) == {"/"} and isinstance(data["/"], dict):
            return cls(tree=data["/"])
        return cls(tree=data)

    @classmethod
    def empty(cls) -> VFSSpec:
        """A spec describing just an empty root directory."""
        return cls(tree={})

    def build(self) -> VFS:
        """Materialise a fresh, independent :class:`VFS` from this spec.

        Calling ``build()`` twice yields two filesystems that share no nodes.
        """
        vfs = VFS()
        _populate_dir(vfs.root, self.tree, vfs)
        return vfs


def _populate_dir(parent: Node, entries: dict[str, Any], vfs: VFS) -> None:
    """Recursively populate a directory node from a spec mapping.

    Args:
        parent: The directory node to fill with children.
        entries: The spec mapping whose keys are entry names and whose values
            describe each entry's type and content (see CONTENT.md).
        vfs: Used to obtain monotonic mtimes for each created node.
    """
    for name, value in entries.items():
        child = _build_node(name, value, vfs)
        parent.children[name] = child


def _build_node(name: str, value: Any, vfs: VFS) -> Node:
    """Construct a single :class:`Node` from a spec entry.

    Grammar (from CONTENT.md):
    - ``str`` → regular file whose content is the string.
    - ``dict`` with ``content`` key → regular file (may also have ``mode``, ``mtime``,
      ``owner``).
    - ``dict`` with ``type: symlink`` → symlink node (requires ``target``).
    - ``dict`` with ``type: process`` → directory node with :class:`ProcessInfo`; a
      readable ``cmdline`` file is auto-created inside it.
    - Any other ``dict`` (including ``{}``) → directory whose children are the dict.
    """
    if isinstance(value, str):
        # Plain string → file with that content.
        node = Node.new_file(name, content=value)
        node.mtime = vfs.next_mtime()
        return node

    if isinstance(value, dict):
        node_type = value.get("type")

        if node_type == "symlink":
            target = value.get("target", "")
            node = Node.new_symlink(name, target=str(target))
            node.mtime = vfs.next_mtime()
            return node

        if node_type == "process":
            # Process directory: carries ProcessInfo and an auto-created cmdline file.
            pid = int(value.get("pid", 0))
            command = str(value.get("command", ""))
            ignores_raw = value.get("ignores", [])
            ignores = frozenset(str(s) for s in ignores_raw)
            process_info = ProcessInfo(pid=pid, command=command, ignores=ignores)

            node = Node(
                name=name,
                ntype=NodeType.DIR,
                mode=DEFAULT_DIR_MODE,
                mtime=vfs.next_mtime(),
                process=process_info,
            )
            # Auto-create a readable cmdline file inside the process directory.
            cmdline_node = Node.new_file("cmdline", content=command, mode=0o444)
            cmdline_node.mtime = vfs.next_mtime()
            node.children["cmdline"] = cmdline_node
            return node

        if "content" in value:
            # Mapping with explicit content key → file.
            content = str(value.get("content", ""))
            mode = int(value.get("mode", DEFAULT_FILE_MODE))
            mtime = float(value.get("mtime", 0.0))
            owner = str(value.get("owner", "sojourner"))
            node = Node.new_file(name, content=content, mode=mode)
            # Use explicit mtime if provided, otherwise issue a fresh one.
            node.mtime = mtime if mtime != 0.0 else vfs.next_mtime()
            node.owner = owner
            return node

        # Any other mapping (including empty) → directory; recurse.
        node = Node.new_dir(name)
        node.mtime = vfs.next_mtime()
        # Recurse into nested entries (skip meta-keys like 'type' if present).
        children_entries = {
            k: v for k, v in value.items() if k not in ("type", "mode", "mtime", "owner", "group")
        }
        _populate_dir(node, children_entries, vfs)
        return node

    # Fallback: treat any other value as a string (coerce).
    node = Node.new_file(name, content=str(value))
    node.mtime = vfs.next_mtime()
    return node
