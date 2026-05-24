"""Procedural templates for Archives & Permissions (skill: "archive").

Templates:

* :class:`TarCreate` — ``tar -czf <archive> <dir>`` — goal: archive contains dir's files.
* :class:`TarExtract` — ``tar -xzf <archive>`` — goal: extracted files exist.
* :class:`ChmodOctal` — ``chmod <mode> <file>`` — goal: file has new mode.
* :class:`ChmodSymbolic` — ``chmod +x <file>`` — goal: file is executable.
* :class:`FindByName` — ``find . -name '<glob>'`` — goal: matching paths in stdout.
"""

from __future__ import annotations

from random import Random
from typing import Any

from rootoftheworld.challenges.model import Challenge, TokenRule
from rootoftheworld.challenges.predicates import (
    all_of,
    archive_contains,
    file_exists,
    node_mode_is,
    stdout_contains_all,
)
from rootoftheworld.generators.template import ChallengeTemplate, TemplateRegistry
from rootoftheworld.vfs.spec import VFSSpec
from rootoftheworld.vfs.vfs import VFS

# ---------------------------------------------------------------------------
# Vocabulary pools
# ---------------------------------------------------------------------------

_CWD = "/home/sojourner"

_DIRNAMES = [
    "project",
    "backup",
    "assets",
    "docs",
    "reports",
    "media",
    "config",
    "src",
    "data",
    "logs",
]
_FILENAMES = [
    "main.txt",
    "readme.txt",
    "notes.txt",
    "log.txt",
    "data.csv",
    "output.txt",
    "report.txt",
    "plan.txt",
    "index.txt",
    "draft.txt",
]
_SCRIPT_NAMES = [
    "run.sh",
    "start.sh",
    "deploy.sh",
    "build.sh",
    "test.sh",
    "setup.sh",
    "clean.sh",
    "check.sh",
    "install.sh",
    "launch.sh",
]
_CONTENTS = [
    "hello world",
    "data here",
    "root content",
    "line content",
    "main text",
    "inner data",
    "deep content",
    "info text",
]
_ARCHIVE_SUFFIXES = [
    "backup",
    "archive",
    "bundle",
    "snapshot",
    "release",
]
_GLOB_EXTS = [
    ("*.txt", ".txt"),
    ("*.csv", ".csv"),
    ("*.log", ".log"),
    ("*.md", ".md"),
]
_OCTAL_MODES = [0o755, 0o644, 0o600, 0o700, 0o444]


# ---------------------------------------------------------------------------
# Helper: a VFSSpec backed by a pre-built VFS (cloned on every build() call).
# ---------------------------------------------------------------------------


class _PrebuiltVFSSpec(VFSSpec):
    """A :class:`VFSSpec` whose ``build()`` returns a clone of a pre-built VFS.

    Used by :class:`TarExtract` to embed a pre-constructed archive node into
    the challenge setup without needing a YAML-serialisable archive grammar.

    This is a valid subclass because VFSSpec is not frozen: ``build()`` is
    overridden while the ``tree`` attribute is set to ``{}`` (unused).
    """

    def __init__(self, prebuilt: VFS) -> None:
        """Initialise with a pre-built VFS whose state will be cloned each time.

        Args:
            prebuilt: The reference VFS to clone on every :meth:`build` call.
        """
        super().__init__(tree={})
        self._prebuilt = prebuilt

    def build(self) -> VFS:
        """Return a deep, independent clone of the pre-built VFS.

        Returns:
            A :class:`~rootoftheworld.vfs.vfs.VFS` that shares no state with
            the reference or with any previous clone.
        """
        return self._prebuilt.clone()


def _make_archive_vfs(dirname: str, filenames: list[str], contents: list[str]) -> VFS:
    """Build a VFS containing a gzipped archive of ``dirname`` (no source dir).

    Creates the source directory with ``filenames``/``contents``, tars it up
    into ``<dirname>.tar.gz``, removes the source, and returns the resulting VFS.

    Args:
        dirname: The directory name to archive.
        filenames: List of filenames inside the directory.
        contents: Parallel list of file contents.

    Returns:
        A VFS at ``/home/sojourner/`` containing only ``<dirname>.tar.gz``.
    """
    from pathlib import PurePosixPath

    from rootoftheworld.commands import build_default_registry
    from rootoftheworld.commands.base import ExecContext
    from rootoftheworld.procs.table import ProcessTable
    from rootoftheworld.shell.executor import Executor

    children: dict[str, Any] = dict(zip(filenames, contents, strict=True))
    spec = VFSSpec.from_dict({"/": {"home": {"sojourner": {dirname: children}}}})
    vfs = spec.build()

    registry = build_default_registry()
    executor = Executor(registry)
    ctx = ExecContext(vfs=vfs, cwd=PurePosixPath(_CWD), procs=ProcessTable([]))
    executor.run_line(f"tar -czf {dirname}.tar.gz {dirname}", ctx)
    executor.run_line(f"rm -r {dirname}", ctx)
    return vfs


# ---------------------------------------------------------------------------
# Template implementations
# ---------------------------------------------------------------------------


class TarCreate:
    """Generate a ``tar -czf <archive> <dir>`` challenge.

    Goal: the created archive contains the expected member paths.
    """

    id = "archive.tar_create"
    skill = "archive"
    description = "tar -czf <archive> <dir> — goal: archive contains expected members"

    def generate(self, rng: Random) -> Challenge:
        """Produce a fresh tar-create challenge.

        Args:
            rng: Seeded random source for all choices.

        Returns:
            A :class:`~rootoftheworld.challenges.model.Challenge` whose
            canonical is ``tar -czf <archive>.tar.gz <dir>``.
        """
        dirname = rng.choice(_DIRNAMES)
        suffix = rng.choice(_ARCHIVE_SUFFIXES)
        archive_name = f"{suffix}.tar.gz"
        n_files = rng.randint(2, 3)
        filenames = rng.sample(_FILENAMES, n_files)
        contents = [rng.choice(_CONTENTS) for _ in filenames]
        seed_id = rng.randrange(10**6)

        # Archive member keys are absolute paths with the leading / stripped.
        # tar from /home/sojourner archives: home/sojourner/<dirname> and its files.
        cwd_strip = _CWD.lstrip("/")  # "home/sojourner"
        expected_members = [f"{cwd_strip}/{dirname}"] + [
            f"{cwd_strip}/{dirname}/{fn}" for fn in filenames
        ]

        children: dict[str, Any] = dict(zip(filenames, contents, strict=True))

        return Challenge(
            id=f"{self.id}.{seed_id:06d}",
            prompt_en=(
                f"Create a gzipped tar archive called `{archive_name}` "
                f"containing the `{dirname}/` directory."
            ),
            setup=VFSSpec.from_dict({"/": {"home": {"sojourner": {dirname: children}}}}),
            goal=archive_contains(f"{_CWD}/{archive_name}", expected_members),
            start_cwd=_CWD,
            required_tokens=[
                TokenRule(kind="flag", value="-c", description="use -c to create an archive"),
                TokenRule(kind="flag", value="-z", description="use -z to gzip the archive"),
                TokenRule(kind="flag", value="-f", description="use -f to name the archive file"),
            ],
            canonical=f"tar -czf {archive_name} {dirname}",
            difficulty=3,
            hint=f"tar -czf {archive_name} {dirname} creates a gzipped archive.",
        )


class TarExtract:
    """Generate a ``tar -xzf <archive>`` challenge — extract a pre-existing archive.

    The setup VFS contains the archive file but not the source directory.
    Goal: the extracted files exist in the filesystem.

    The archive is named ``<dirname>.tar.gz`` (the same name that
    :func:`_make_archive_vfs` creates) so that the canonical exactly matches
    the file present in the setup.
    """

    id = "archive.tar_extract"
    skill = "archive"
    description = "tar -xzf <archive> — extract a pre-existing archive"

    def generate(self, rng: Random) -> Challenge:
        """Produce a fresh tar-extract challenge.

        Args:
            rng: Seeded random source for all choices.

        Returns:
            A :class:`~rootoftheworld.challenges.model.Challenge` whose
            canonical is ``tar -xzf <dirname>.tar.gz``.
        """
        dirname = rng.choice(_DIRNAMES)
        # The archive is named <dirname>.tar.gz — same as what _make_archive_vfs produces.
        archive_name = f"{dirname}.tar.gz"
        n_files = rng.randint(2, 3)
        filenames = rng.sample(_FILENAMES, n_files)
        contents = [rng.choice(_CONTENTS) for _ in filenames]
        seed_id = rng.randrange(10**6)

        # Build the pre-existing archive VFS.
        prebuilt_vfs = _make_archive_vfs(dirname, filenames, contents)

        return Challenge(
            id=f"{self.id}.{seed_id:06d}",
            prompt_en=(
                f"Extract the archive `{archive_name}` to restore " f"the `{dirname}/` directory."
            ),
            setup=_PrebuiltVFSSpec(prebuilt_vfs),
            goal=all_of(*(file_exists(f"{_CWD}/{dirname}/{fn}") for fn in filenames)),
            start_cwd=_CWD,
            required_tokens=[
                TokenRule(kind="flag", value="-x", description="use -x to extract the archive"),
                TokenRule(kind="flag", value="-f", description="use -f to name the archive file"),
            ],
            canonical=f"tar -xzf {archive_name}",
            difficulty=3,
            hint=f"tar -xzf {archive_name} extracts the archive.",
        )


class ChmodOctal:
    """Generate a ``chmod <mode> <file>`` challenge — set permissions with octal notation.

    Goal: the file has the new permission mode.
    """

    id = "archive.chmod_octal"
    skill = "archive"
    description = "chmod <mode> <file> to set permissions with an octal mode"

    def generate(self, rng: Random) -> Challenge:
        """Produce a fresh chmod-octal challenge.

        Args:
            rng: Seeded random source for all choices.

        Returns:
            A :class:`~rootoftheworld.challenges.model.Challenge` whose
            canonical is ``chmod <mode> <file>``.
        """
        filename = rng.choice(_SCRIPT_NAMES)
        mode = rng.choice(_OCTAL_MODES)
        mode_str = f"{mode:o}"  # e.g. "755"
        seed_id = rng.randrange(10**6)

        return Challenge(
            id=f"{self.id}.{seed_id:06d}",
            prompt_en=(f"Set the permissions of `{filename}` to octal `{mode_str}`."),
            setup=VFSSpec.from_dict({"/": {"home": {"sojourner": {filename: "#!/bin/sh"}}}}),
            goal=node_mode_is(f"{_CWD}/{filename}", mode),
            start_cwd=_CWD,
            canonical=f"chmod {mode_str} {filename}",
            difficulty=2,
            hint=f"chmod {mode_str} sets the permission bits in octal.",
        )


class ChmodSymbolic:
    """Generate a ``chmod +x <file>`` challenge — add execute permission.

    The file starts at mode 0o644; the goal is mode 0o755.
    """

    id = "archive.chmod_symbolic"
    skill = "archive"
    description = "chmod +x <file> to add execute permission"

    def generate(self, rng: Random) -> Challenge:
        """Produce a fresh chmod-symbolic challenge.

        Args:
            rng: Seeded random source for all choices.

        Returns:
            A :class:`~rootoftheworld.challenges.model.Challenge` whose
            canonical is ``chmod +x <file>``.
        """
        filename = rng.choice(_SCRIPT_NAMES)
        seed_id = rng.randrange(10**6)

        return Challenge(
            id=f"{self.id}.{seed_id:06d}",
            prompt_en=(f"Make `{filename}` executable using symbolic mode (`+x`)."),
            setup=VFSSpec.from_dict(
                {"/": {"home": {"sojourner": {filename: {"content": "#!/bin/sh", "mode": 0o644}}}}}
            ),
            # chmod +x on a 644 file sets all execute bits: 644 | 0o111 = 755.
            goal=node_mode_is(f"{_CWD}/{filename}", 0o755),
            start_cwd=_CWD,
            required_tokens=[
                TokenRule(
                    kind="substring", value="+x", description="use +x to add execute permission"
                )
            ],
            canonical=f"chmod +x {filename}",
            difficulty=2,
            hint="chmod +x adds execute permission for everyone.",
        )


class FindByName:
    """Generate a ``find . -name '<glob>'`` challenge — locate matching files.

    Goal: stdout contains all matching absolute paths.
    """

    id = "archive.find_by_name"
    skill = "archive"
    description = "find . -name '<glob>' to locate files by extension"

    def generate(self, rng: Random) -> Challenge:
        """Produce a fresh find-by-name challenge.

        Args:
            rng: Seeded random source for all choices.

        Returns:
            A :class:`~rootoftheworld.challenges.model.Challenge` whose
            canonical is ``find . -name '<glob>'``.
        """
        dirname = rng.choice(_DIRNAMES)
        glob_ext, ext = rng.choice(_GLOB_EXTS)
        n_match = rng.randint(2, 3)
        n_non = rng.randint(1, 2)
        seed_id = rng.randrange(10**6)

        # Build matching and non-matching filenames.
        matching = [f"file{i}{ext}" for i in range(1, n_match + 1)]
        non_matching = [f"file{i}.dat" for i in range(1, n_non + 1)]

        dir_content: dict[str, Any] = {fn: "x" for fn in matching + non_matching}

        # find outputs absolute paths; from /home/sojourner the subdir is visible.
        expected_paths = [f"{_CWD}/{dirname}/{fn}" for fn in matching]

        return Challenge(
            id=f"{self.id}.{seed_id:06d}",
            prompt_en=(f"Find all files matching `{glob_ext}` inside the `{dirname}/` directory."),
            setup=VFSSpec.from_dict({"/": {"home": {"sojourner": {dirname: dir_content}}}}),
            goal=stdout_contains_all(expected_paths),
            start_cwd=_CWD,
            required_tokens=[
                TokenRule(kind="command", value="find", description="use find"),
                TokenRule(
                    kind="substring", value="-name", description="use -name to filter by name"
                ),
            ],
            canonical=f"find {dirname} -name '{glob_ext}'",
            difficulty=3,
            hint=f"find {dirname} -name '{glob_ext}' searches for files matching the pattern.",
        )


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

_TEMPLATES: list[ChallengeTemplate] = [
    TarCreate(),
    TarExtract(),
    ChmodOctal(),
    ChmodSymbolic(),
    FindByName(),
]


def register(registry: TemplateRegistry) -> None:
    """Register all archive templates into ``registry``.

    Args:
        registry: The :class:`~rootoftheworld.generators.template.TemplateRegistry`
            to populate.
    """
    for template in _TEMPLATES:
        registry.register(template)
