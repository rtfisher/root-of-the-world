"""Procedural challenge generation for Rapid Fire mode.

This package provides:

* :class:`~rootoftheworld.generators.template.ChallengeTemplate` — a Protocol
  that every concrete template implements.
* :class:`~rootoftheworld.generators.template.TemplateRegistry` — collects all
  templates; ``build_default_registry()`` wires every skill module.
* :class:`~rootoftheworld.generators.pool.FixedPool` — wraps a static list of
  authored :class:`~rootoftheworld.challenges.model.Challenge` objects.
* :class:`~rootoftheworld.generators.pool.ProceduralPool` — picks a random
  template and instantiates a fresh challenge on every ``next()`` call.

Public surface re-exported here for convenient import.
"""

from __future__ import annotations

from rootoftheworld.generators.pool import ChallengePool, FixedPool, ProceduralPool
from rootoftheworld.generators.template import TemplateRegistry, build_default_registry

__all__ = [
    "ChallengePool",
    "FixedPool",
    "ProceduralPool",
    "TemplateRegistry",
    "build_default_registry",
]
