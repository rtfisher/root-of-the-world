"""Challenge data model — the frozen contract between content, validator, and combat.

A :class:`Challenge` is one English puzzle. Its :attr:`Challenge.goal` is a
*callable predicate* over the execution effect; content files store goals
declaratively and the loader builds the callable (see :mod:`predicates`,
:mod:`loader`).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from rootoftheworld.commands.base import ExecResult
from rootoftheworld.procs.spec import ProcessTableSpec
from rootoftheworld.procs.table import ProcessTable
from rootoftheworld.vfs.spec import VFSSpec
from rootoftheworld.vfs.vfs import VFS


@dataclass
class GoalInput:
    """Everything a goal predicate may inspect about one command attempt.

    Attributes:
        result: The :class:`ExecResult` of running the player's command/pipeline.
        vfs_before: A clone of the room's filesystem *before* execution.
        vfs_after: The filesystem *after* execution (mutated in place).
        cwd: The working directory after execution (``cd`` may have changed it).
        procs_before: A clone of the room's process table *before* execution.
        procs_after: The process table *after* execution (mutated in place).
    """

    result: ExecResult
    vfs_before: VFS
    vfs_after: VFS
    cwd: PurePosixPath
    procs_before: ProcessTable
    procs_after: ProcessTable


#: A goal predicate: given the effect of a command, decide whether the goal is met.
GoalPredicate = Callable[[GoalInput], bool]


@dataclass(frozen=True)
class TokenRule:
    """An "armor" rule: a token the command must contain to land a *full* hit.

    Attributes:
        kind: One of ``"flag"`` (a short/long flag, e.g. ``-a``/``--all``),
            ``"pipe"`` (the command must contain ``|``), ``"min_stages"``
            (``value`` is an int: at least that many pipeline stages),
            ``"command"`` (``value`` names a command that must appear),
            or ``"substring"`` (``value`` must appear in the raw input).
        value: The rule's parameter (see ``kind``).
        description: Human-readable hint shown when the player keeps chipping.
    """

    kind: str
    value: str = ""
    description: str = ""


@dataclass
class Challenge:
    """One English-instruction puzzle.

    Attributes:
        id: Unique identifier.
        prompt_en: The plain-English instruction shown in the left panel.
        setup: Declarative starting filesystem; cloned fresh per attempt.
        proc_setup: Declarative starting process table; cloned fresh per attempt.
        goal: Predicate deciding whether an attempt accomplished the task.
        start_cwd: Working directory the attempt starts in.
        required_tokens: "Armor" rules; all must hold for a full (non-chip) hit.
        canonical: The idiomatic reference solution, used for elegance scoring.
        difficulty: 1..5, escalating within a world.
        hint: Optional hint surfaced after repeated chip damage.
        is_finisher: True for a boss phase that demands a finisher pipeline.
        finisher_min_stages: Minimum pipeline stages a finisher must have.
    """

    id: str
    prompt_en: str
    setup: VFSSpec
    goal: GoalPredicate
    proc_setup: ProcessTableSpec = field(default_factory=ProcessTableSpec.empty)
    start_cwd: str = "/home/sojourner"
    required_tokens: list[TokenRule] = field(default_factory=list)
    canonical: str | None = None
    difficulty: int = 1
    hint: str = ""
    is_finisher: bool = False
    finisher_min_stages: int = 3


@dataclass
class Verdict:
    """The validator's full judgement of one submitted command.

    Attributes:
        raw_input: The exact string the player submitted.
        is_curse: True if a forbidden curse was detected (execution skipped).
        curse_id: The curse identifier when :attr:`is_curse` is set.
        parsed: False if the input failed to parse.
        parse_error: The parse-error message when :attr:`parsed` is False.
        result: The execution result (``None`` for curses / parse failures).
        goal_met: True if the goal predicate accepted the effect.
        required_tokens_met: True if every armor rule held (full hit vs. chip).
        missing_tokens: Armor rules that were *not* satisfied (for hints).
        elegance: Elegance multiplier in ``[elegance_min, elegance_max]``.
        stage_count: Number of pipeline stages in the submission.
    """

    raw_input: str
    is_curse: bool = False
    curse_id: str | None = None
    parsed: bool = True
    parse_error: str | None = None
    result: ExecResult | None = None
    goal_met: bool = False
    required_tokens_met: bool = False
    missing_tokens: list[TokenRule] = field(default_factory=list)
    elegance: float = 1.0
    stage_count: int = 1

    @property
    def is_full_hit(self) -> bool:
        """True when the goal was met *and* all armor rules were satisfied."""
        return self.goal_met and self.required_tokens_met and not self.is_curse

    @property
    def is_chip_hit(self) -> bool:
        """True when the goal was met but armor rules were not (chip damage only)."""
        return self.goal_met and not self.required_tokens_met and not self.is_curse
