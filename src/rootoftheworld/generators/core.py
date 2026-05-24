"""Procedural templates for Basic Commands (skill: "core").

Templates:

* :class:`ListWithHidden` — ``ls -a`` to see a hidden file plus a regular file.
* :class:`MakeDirectory` — ``mkdir <name>`` and verify a directory exists.
* :class:`PrintFile` — ``cat <file>`` and verify stdout contains the content.
* :class:`CopyToSubdir` — ``cp <src> <dst>/`` and verify both copies exist.
* :class:`NestedMkdir` — ``mkdir -p <a>/<b>/<c>`` and verify deep path.
* :class:`RecursiveRemove` — ``rm -r <dir>`` and verify the directory is gone.
* :class:`RenameFile` — ``mv <a> <b>`` and verify the old name is gone, new exists.
"""

from __future__ import annotations

from random import Random

from rootoftheworld.challenges.model import Challenge, TokenRule
from rootoftheworld.challenges.predicates import (
    all_of,
    file_absent,
    file_content_equals,
    file_exists,
    stdout_contains_all,
)
from rootoftheworld.generators.template import ChallengeTemplate, TemplateRegistry
from rootoftheworld.vfs.spec import VFSSpec

# ---------------------------------------------------------------------------
# Vocabulary pools
# ---------------------------------------------------------------------------

_FILENAMES = [
    "notes.txt",
    "log.txt",
    "data.csv",
    "readme.md",
    "config.ini",
    "output.txt",
    "report.txt",
    "plan.txt",
    "draft.txt",
    "summary.txt",
    "record.txt",
    "entry.txt",
    "list.txt",
    "memo.txt",
    "index.txt",
]
_HIDDEN_NAMES = [
    ".secret",
    ".env",
    ".cache",
    ".gitignore",
    ".profile",
    ".bashrc",
    ".history",
    ".htpasswd",
    ".lock",
    ".keep",
]
_DIRNAMES = [
    "archive",
    "backup",
    "docs",
    "src",
    "tmp",
    "work",
    "data",
    "out",
    "bin",
    "lib",
]
_CONTENTS = [
    "hello world",
    "the root endures",
    "old words linger",
    "keep moving forward",
    "data flows here",
    "trust the process",
    "remember this",
    "never forget",
    "save everything",
    "stay grounded",
]
_WORD_A = ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel"]
_WORD_B = ["inner", "deeper", "nested", "middle", "core", "base", "sub", "lower"]
_WORD_C = ["leaf", "end", "tip", "final", "last", "bottom", "deep", "sink"]
_DEST_NAMES = [
    "renamed.txt",
    "moved.txt",
    "copy.txt",
    "new.txt",
    "other.txt",
    "target.txt",
    "result.txt",
    "output.txt",
    "fresh.txt",
    "spare.txt",
]

_CWD = "/home/sojourner"


# ---------------------------------------------------------------------------
# Template implementations
# ---------------------------------------------------------------------------


class ListWithHidden:
    """Generate an ``ls -a`` challenge — a hidden file plus a regular file are present.

    Goal: stdout contains both the hidden filename and the regular filename.
    """

    id = "core.list_with_hidden"
    skill = "core"
    description = "ls -a to reveal a hidden file alongside a regular file"

    def generate(self, rng: Random) -> Challenge:
        """Produce a fresh list-hidden-files challenge.

        Args:
            rng: Seeded random source for all choices.

        Returns:
            A :class:`~rootoftheworld.challenges.model.Challenge` whose
            canonical is ``ls -a``.
        """
        filename = rng.choice(_FILENAMES)
        hidden = rng.choice(_HIDDEN_NAMES)
        content = rng.choice(_CONTENTS)
        seed_id = rng.randrange(10**6)

        return Challenge(
            id=f"{self.id}.{seed_id:06d}",
            prompt_en=(
                f"List every file here — including the hidden ones. "
                f"There is a regular file called `{filename}` and a hidden file."
            ),
            setup=VFSSpec.from_dict(
                {"/": {"home": {"sojourner": {filename: content, hidden: "hidden content"}}}}
            ),
            goal=stdout_contains_all([hidden, filename]),
            start_cwd=_CWD,
            required_tokens=[
                TokenRule(kind="flag", value="-a", description="use -a to show hidden files")
            ],
            canonical="ls -a",
            difficulty=1,
            hint="Hidden files begin with a dot; -a reveals them.",
        )


class MakeDirectory:
    """Generate a ``mkdir <name>`` challenge — create a new directory.

    Goal: the named directory exists in the filesystem.
    """

    id = "core.make_directory"
    skill = "core"
    description = "mkdir <name> to create a new directory"

    def generate(self, rng: Random) -> Challenge:
        """Produce a fresh make-directory challenge.

        Args:
            rng: Seeded random source for all choices.

        Returns:
            A :class:`~rootoftheworld.challenges.model.Challenge` whose
            canonical is ``mkdir <name>``.
        """
        dirname = rng.choice(_DIRNAMES)
        seed_id = rng.randrange(10**6)

        return Challenge(
            id=f"{self.id}.{seed_id:06d}",
            prompt_en=f"Create a new directory called `{dirname}` in your current directory.",
            setup=VFSSpec.from_dict({"/": {"home": {"sojourner": {}}}}),
            goal=file_exists(f"{_CWD}/{dirname}"),
            start_cwd=_CWD,
            canonical=f"mkdir {dirname}",
            difficulty=1,
            hint="mkdir creates a new directory.",
        )


class PrintFile:
    """Generate a ``cat <file>`` challenge — print a file's content to stdout.

    Goal: stdout contains the file's content.
    """

    id = "core.print_file"
    skill = "core"
    description = "cat <file> to print its content to stdout"

    def generate(self, rng: Random) -> Challenge:
        """Produce a fresh print-file challenge.

        Args:
            rng: Seeded random source for all choices.

        Returns:
            A :class:`~rootoftheworld.challenges.model.Challenge` whose
            canonical is ``cat <file>``.
        """
        filename = rng.choice(_FILENAMES)
        content = rng.choice(_CONTENTS)
        seed_id = rng.randrange(10**6)

        return Challenge(
            id=f"{self.id}.{seed_id:06d}",
            prompt_en=f"Print the contents of `{filename}` to the screen.",
            setup=VFSSpec.from_dict({"/": {"home": {"sojourner": {filename: content}}}}),
            goal=stdout_contains_all([content]),
            start_cwd=_CWD,
            canonical=f"cat {filename}",
            difficulty=1,
            hint="cat prints a file's contents.",
        )


class CopyToSubdir:
    """Generate a ``cp <src> <dst>/`` challenge — copy a file into a subdirectory.

    Goal: both the original source and the copy in the destination dir exist.
    """

    id = "core.copy_to_subdir"
    skill = "core"
    description = "cp <src> <dst>/ leaving the original in place"

    def generate(self, rng: Random) -> Challenge:
        """Produce a fresh copy-to-subdirectory challenge.

        Args:
            rng: Seeded random source for all choices.

        Returns:
            A :class:`~rootoftheworld.challenges.model.Challenge` whose
            canonical is ``cp <src> <dst>/``.
        """
        filename = rng.choice(_FILENAMES)
        dirname = rng.choice(_DIRNAMES)
        content = rng.choice(_CONTENTS)
        seed_id = rng.randrange(10**6)

        return Challenge(
            id=f"{self.id}.{seed_id:06d}",
            prompt_en=(
                f"Copy `{filename}` into the `{dirname}/` directory. " f"The original must remain."
            ),
            setup=VFSSpec.from_dict(
                {"/": {"home": {"sojourner": {filename: content, dirname: {}}}}}
            ),
            goal=all_of(
                file_exists(f"{_CWD}/{filename}"),
                file_exists(f"{_CWD}/{dirname}/{filename}"),
            ),
            start_cwd=_CWD,
            canonical=f"cp {filename} {dirname}/",
            difficulty=2,
            hint="cp source destination copies a file.",
        )


class NestedMkdir:
    """Generate a ``mkdir -p <a>/<b>/<c>`` challenge — create nested directories.

    Goal: the deepest nested directory exists.
    """

    id = "core.nested_mkdir"
    skill = "core"
    description = "mkdir -p <a>/<b>/<c> to create nested directories in one command"

    def generate(self, rng: Random) -> Challenge:
        """Produce a fresh nested-mkdir challenge.

        Args:
            rng: Seeded random source for all choices.

        Returns:
            A :class:`~rootoftheworld.challenges.model.Challenge` whose
            canonical is ``mkdir -p <a>/<b>/<c>``.
        """
        a = rng.choice(_WORD_A)
        b = rng.choice(_WORD_B)
        c = rng.choice(_WORD_C)
        seed_id = rng.randrange(10**6)

        return Challenge(
            id=f"{self.id}.{seed_id:06d}",
            prompt_en=f"Create the nested directory path `{a}/{b}/{c}` in one command.",
            setup=VFSSpec.from_dict({"/": {"home": {"sojourner": {}}}}),
            goal=file_exists(f"{_CWD}/{a}/{b}/{c}"),
            start_cwd=_CWD,
            required_tokens=[
                TokenRule(
                    kind="flag", value="-p", description="use -p to create parent directories"
                )
            ],
            canonical=f"mkdir -p {a}/{b}/{c}",
            difficulty=3,
            hint="mkdir -p creates all parent directories as needed.",
        )


class RecursiveRemove:
    """Generate a ``rm -r <dir>`` challenge — remove a directory and its contents.

    Goal: the named directory is absent from the filesystem.
    """

    id = "core.recursive_remove"
    skill = "core"
    description = "rm -r <dir> to remove a directory tree"

    def generate(self, rng: Random) -> Challenge:
        """Produce a fresh recursive-remove challenge.

        Args:
            rng: Seeded random source for all choices.

        Returns:
            A :class:`~rootoftheworld.challenges.model.Challenge` whose
            canonical is ``rm -r <dir>``.
        """
        dirname = rng.choice(_DIRNAMES)
        inner_file = rng.choice(_FILENAMES)
        content = rng.choice(_CONTENTS)
        seed_id = rng.randrange(10**6)

        return Challenge(
            id=f"{self.id}.{seed_id:06d}",
            prompt_en=f"Remove the `{dirname}/` directory and everything inside it.",
            setup=VFSSpec.from_dict(
                {
                    "/": {
                        "home": {
                            "sojourner": {
                                dirname: {
                                    inner_file: content,
                                    "sub": {"junk.tmp": "waste"},
                                }
                            }
                        }
                    }
                }
            ),
            goal=file_absent(f"{_CWD}/{dirname}"),
            start_cwd=_CWD,
            required_tokens=[
                TokenRule(
                    kind="flag", value="-r", description="use -r to remove directories recursively"
                )
            ],
            canonical=f"rm -r {dirname}",
            difficulty=2,
            hint="rm -r removes a directory and its contents recursively.",
        )


class RenameFile:
    """Generate a ``mv <a> <b>`` challenge — rename a file.

    Goal: the old name is absent AND the new name exists with the same content.
    """

    id = "core.rename"
    skill = "core"
    description = "mv <a> <b> to rename a file"

    def generate(self, rng: Random) -> Challenge:
        """Produce a fresh rename challenge.

        Args:
            rng: Seeded random source for all choices.

        Returns:
            A :class:`~rootoftheworld.challenges.model.Challenge` whose
            canonical is ``mv <src> <dst>``.
        """
        src = rng.choice(_FILENAMES)
        dst = rng.choice(_DEST_NAMES)
        # Ensure src and dst differ.
        while dst == src:
            dst = rng.choice(_DEST_NAMES)
        content = rng.choice(_CONTENTS)
        seed_id = rng.randrange(10**6)

        return Challenge(
            id=f"{self.id}.{seed_id:06d}",
            prompt_en=f"Rename `{src}` to `{dst}`.",
            setup=VFSSpec.from_dict({"/": {"home": {"sojourner": {src: content}}}}),
            goal=all_of(
                file_absent(f"{_CWD}/{src}"),
                file_content_equals(f"{_CWD}/{dst}", content),
            ),
            start_cwd=_CWD,
            canonical=f"mv {src} {dst}",
            difficulty=2,
            hint="mv renames (moves) a file.",
        )


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

_TEMPLATES: list[ChallengeTemplate] = [
    ListWithHidden(),
    MakeDirectory(),
    PrintFile(),
    CopyToSubdir(),
    NestedMkdir(),
    RecursiveRemove(),
    RenameFile(),
]


def register(registry: TemplateRegistry) -> None:
    """Register all core templates into ``registry``.

    Args:
        registry: The :class:`~rootoftheworld.generators.template.TemplateRegistry`
            to populate.
    """
    for template in _TEMPLATES:
        registry.register(template)
