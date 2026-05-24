"""Challenge template protocol and registry.

A :class:`ChallengeTemplate` is a factory that, given a seeded
:class:`random.Random`, produces a fresh :class:`~rootoftheworld.challenges.model.Challenge`
whose prompt, setup VFS, goal predicate, and canonical solution are all derived from
the same randomly-chosen parameters — guaranteeing self-consistency by construction.

:class:`TemplateRegistry` collects templates from all skill modules.
:func:`build_default_registry` wires every built-in template module.
"""

from __future__ import annotations

from random import Random
from typing import Protocol, runtime_checkable

from rootoftheworld.challenges.model import Challenge


@runtime_checkable
class ChallengeTemplate(Protocol):
    """Protocol satisfied by every concrete procedural challenge template.

    Attributes:
        id: Unique dot-separated identifier, e.g. ``"core.copy_to_subdir"``.
        skill: The skill family: ``"core"``, ``"filters"``, ``"archive"``,
            ``"process"``, or ``"regex"``.
        description: One-line developer-facing summary of what this template generates.
    """

    id: str
    skill: str
    description: str

    def generate(self, rng: Random) -> Challenge:
        """Produce a fresh :class:`Challenge` using ``rng`` for all random choices.

        The same seed must always produce the same challenge (deterministic).

        Args:
            rng: A seeded :class:`random.Random` instance.  All randomness must
                 flow through this object so challenges are reproducible.

        Returns:
            A fully-specified :class:`Challenge` whose goal predicate is satisfied
            by running its ``canonical`` on its ``setup`` VFS.
        """
        ...  # pragma: no cover


class TemplateRegistry:
    """Collects :class:`ChallengeTemplate` instances and allows skill-scoped queries."""

    def __init__(self) -> None:
        """Create an empty registry."""
        self._templates: list[ChallengeTemplate] = []

    def register(self, template: ChallengeTemplate) -> None:
        """Add ``template`` to the registry.

        Args:
            template: Any object satisfying :class:`ChallengeTemplate`.
        """
        self._templates.append(template)

    def for_skill(self, skill: str) -> list[ChallengeTemplate]:
        """Return all templates whose ``skill`` field matches ``skill``.

        Args:
            skill: One of ``"core"``, ``"filters"``, ``"archive"``,
                ``"process"``, ``"regex"``.

        Returns:
            A list (possibly empty) of matching templates, in registration order.
        """
        return [t for t in self._templates if t.skill == skill]

    def all(self) -> list[ChallengeTemplate]:
        """Return every registered template in registration order.

        Returns:
            A copy of the internal template list.
        """
        return list(self._templates)


def build_default_registry() -> TemplateRegistry:
    """Build a :class:`TemplateRegistry` populated with every built-in template.

    Imports each skill module and calls its ``register()`` function.

    Returns:
        A fully-populated :class:`TemplateRegistry`.
    """
    from rootoftheworld.generators import archive, core, filters, process, regex

    registry = TemplateRegistry()
    for module in (core, filters, archive, process, regex):
        module.register(registry)
    return registry
