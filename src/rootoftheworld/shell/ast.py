"""The parsed-command abstract syntax tree.

A line of shell input becomes a :class:`Pipeline` of one or more :class:`Stage`
objects joined by ``|``. Each stage is an ``argv`` list plus its redirects.

CONTRACT (frozen): these dataclasses are the seam between the parser and the
executor. Field names and types are fixed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class RedirectKind(Enum):
    """The three supported redirection operators."""

    STDOUT_TRUNCATE = ">"
    STDOUT_APPEND = ">>"
    STDIN = "<"


@dataclass(frozen=True)
class Redirect:
    """A single redirection attached to a stage.

    Attributes:
        kind: Which operator (``>``, ``>>``, ``<``).
        target: The path token the operator points at (quotes already resolved).
    """

    kind: RedirectKind
    target: str


@dataclass(frozen=True)
class Stage:
    """One command in a pipeline.

    Attributes:
        argv: The command name followed by its arguments. Quotes and escapes are
            already resolved; ``argv[0]`` is the command name. Never empty.
        redirects: Redirections applied to this stage, in source order.
    """

    argv: list[str]
    redirects: list[Redirect] = field(default_factory=list)

    @property
    def command(self) -> str:
        """The command name (``argv[0]``)."""
        return self.argv[0]


@dataclass(frozen=True)
class Pipeline:
    """A full parsed command line: one or more stages joined by ``|``.

    Attributes:
        stages: The pipeline stages, left to right. Never empty.
        raw: The original input string, verbatim (used for elegance scoring and
            required-token matching).
        background: True when the line ended with ``&`` — the executor spawns it
            into the process table instead of running it in the foreground.
    """

    stages: list[Stage]
    raw: str
    background: bool = False

    @property
    def stage_count(self) -> int:
        """Number of stages — i.e. ``1 + (number of pipes)``."""
        return len(self.stages)


@dataclass(frozen=True)
class CommandList:
    """A sequence of pipelines chained by short-circuit operators (``&&``).

    A line like ``mkdir foo && cd foo && ls`` parses into three :class:`Pipeline`
    objects with operators ``["&&", "&&"]`` between them. The executor runs them
    in order, halting on the first non-zero exit code (short-circuit AND).

    A single pipeline (no ``&&``) yields ``CommandList(pipelines=[p], operators=[])``.

    Attributes:
        pipelines: One or more pipelines, in order. Never empty.
        operators: The operators *between* pipelines, length ``len(pipelines) - 1``.
            Currently only ``"&&"`` is supported.
        raw: The original input string, verbatim.
    """

    pipelines: list[Pipeline]
    operators: list[str]
    raw: str

    @property
    def last_pipeline(self) -> Pipeline:
        """The final pipeline — the one whose effect the goal predicate judges."""
        return self.pipelines[-1]

    @property
    def total_stage_count(self) -> int:
        """Sum of stage counts across every pipeline."""
        return sum(p.stage_count for p in self.pipelines)
