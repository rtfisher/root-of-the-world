"""Unit tests for the generator pool implementations.

Contracts verified:

* :class:`FixedPool` — samples without immediate repeats; ``name()`` includes
  "fixed"; raises when empty.
* :class:`ProceduralPool` — ``next()`` returns different challenges across
  seeds; no immediate template repeat; ``name()`` includes "procedural".
* Both expose the :class:`ChallengePool` Protocol.
* :func:`build_default_registry` exposes all 5 skills.
"""

from __future__ import annotations

from random import Random

import pytest

from rootoftheworld.challenges.model import Challenge
from rootoftheworld.challenges.predicates import exit_code_is
from rootoftheworld.generators import build_default_registry
from rootoftheworld.generators.pool import ChallengePool, FixedPool, ProceduralPool
from rootoftheworld.vfs.spec import VFSSpec

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_SETUP = VFSSpec.from_dict({"/": {"home": {"sojourner": {}}}})


def _make_challenge(cid: str) -> Challenge:
    """Build a minimal challenge with the given id."""
    return Challenge(
        id=cid,
        prompt_en=f"Task {cid}",
        setup=_SETUP,
        goal=exit_code_is(0),
        canonical="pwd",
    )


def _challenges(n: int) -> list[Challenge]:
    return [_make_challenge(f"c{i}") for i in range(n)]


# ---------------------------------------------------------------------------
# FixedPool
# ---------------------------------------------------------------------------


class TestFixedPool:
    def test_name_includes_fixed(self) -> None:
        pool = FixedPool(_challenges(3), "My Skill")
        assert "fixed" in pool.name().lower()
        assert "My Skill" in pool.name()

    def test_name_method_present(self) -> None:
        pool = FixedPool(_challenges(2), "Skill")
        assert isinstance(pool.name(), str)

    def test_next_returns_challenges(self) -> None:
        pool = FixedPool(_challenges(3), "Skill")
        rng = Random(0)
        c = pool.next(rng)
        assert isinstance(c, Challenge)

    def test_no_immediate_repeat_after_wraparound(self) -> None:
        """After exhausting the pool, the reshuffled first item must not equal
        the last item from the previous pass."""
        challenges = _challenges(5)
        pool = FixedPool(challenges, "Skill")
        rng = Random(1)
        seen: list[str] = []
        for _ in range(15):
            seen.append(pool.next(rng).id)
        # Check no two consecutive ids are equal.
        for a, b in zip(seen, seen[1:], strict=False):
            assert a != b, f"Immediate repeat: {a!r} appeared twice in a row"

    def test_all_challenges_reachable(self) -> None:
        """Every authored challenge must appear at least once across many draws."""
        n = 4
        challenges = _challenges(n)
        pool = FixedPool(challenges, "Skill")
        rng = Random(42)
        ids: set[str] = set()
        for _ in range(n * 5):
            ids.add(pool.next(rng).id)
        expected = {c.id for c in challenges}
        assert ids == expected

    def test_empty_pool_raises(self) -> None:
        pool = FixedPool([], "Skill")
        with pytest.raises(RuntimeError):
            pool.next(Random(0))

    def test_satisfies_protocol(self) -> None:
        pool = FixedPool(_challenges(2), "Skill")
        assert isinstance(pool, ChallengePool)


# ---------------------------------------------------------------------------
# ProceduralPool
# ---------------------------------------------------------------------------


class TestProceduralPool:
    def _make_pool(self, skill: str = "core") -> ProceduralPool:
        registry = build_default_registry()
        templates = registry.for_skill(skill)
        assert templates, f"No templates for skill {skill!r}"
        return ProceduralPool(templates, skill.capitalize())

    def test_name_includes_procedural(self) -> None:
        pool = self._make_pool("core")
        assert "procedural" in pool.name().lower()

    def test_next_returns_challenge(self) -> None:
        pool = self._make_pool("core")
        c = pool.next(Random(0))
        assert isinstance(c, Challenge)

    def test_different_seeds_yield_different_challenges(self) -> None:
        """Two different seeds must produce at least one differing challenge."""
        pool1 = self._make_pool("core")
        pool2 = self._make_pool("core")
        ids_a = [pool1.next(Random(i)).id for i in range(10)]
        ids_b = [pool2.next(Random(i + 1000)).id for i in range(10)]
        # They should differ (very unlikely to match by chance given distinct seeds).
        assert ids_a != ids_b

    def test_no_immediate_template_repeat_when_multiple(self) -> None:
        """The same template must not be chosen twice in a row (when >1 available)."""
        registry = build_default_registry()
        templates = registry.for_skill("core")
        assert len(templates) > 1, "Need >1 template for this test"
        pool = ProceduralPool(templates, "Core")
        rng = Random(7)
        # Extract template ids from challenge id prefixes.
        prefix_seq: list[str] = []
        for _ in range(20):
            c = pool.next(rng)
            # The template id prefix is everything before the last dot-segment.
            prefix = ".".join(c.id.split(".")[:-1])
            prefix_seq.append(prefix)
        # No two consecutive same template.
        for a, b in zip(prefix_seq, prefix_seq[1:], strict=False):
            assert a != b, f"Immediate template repeat: {a!r} appeared twice in a row"

    def test_empty_pool_raises(self) -> None:
        pool = ProceduralPool([], "Skill")
        with pytest.raises(RuntimeError):
            pool.next(Random(0))

    def test_satisfies_protocol(self) -> None:
        pool = self._make_pool("core")
        assert isinstance(pool, ChallengePool)

    def test_all_skills_have_templates(self) -> None:
        """Every expected skill has at least one template registered."""
        registry = build_default_registry()
        for skill in ("core", "filters", "archive", "process", "regex"):
            assert len(registry.for_skill(skill)) > 0, f"No templates for skill {skill!r}"

    def test_registry_all_returns_all_templates(self) -> None:
        registry = build_default_registry()
        all_templates = registry.all()
        assert len(all_templates) >= 24  # 7+5+5+4+3 minimum
        skills = {t.skill for t in all_templates}
        assert skills == {"core", "filters", "archive", "process", "regex"}
