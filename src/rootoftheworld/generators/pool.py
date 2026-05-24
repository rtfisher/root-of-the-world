"""Challenge pool abstractions for Rapid Fire mode.

Pools are the source of challenges consumed by
:class:`~rootoftheworld.ui.screens.RapidFireArenaScreen`.  Two implementations:

* :class:`FixedPool` — wraps a static list of authored challenges, sampling
  without immediate repeats (mirrors the existing arena behaviour).
* :class:`ProceduralPool` — picks a random template and generates a fresh
  challenge on every :meth:`next` call, producing an infinite non-repeating
  stream.

Both satisfy the :class:`ChallengePool` Protocol.
"""

from __future__ import annotations

from random import Random
from typing import Protocol, runtime_checkable

from rootoftheworld.challenges.model import Challenge
from rootoftheworld.generators.template import ChallengeTemplate


@runtime_checkable
class ChallengePool(Protocol):
    """Protocol for objects that supply challenges one at a time.

    Attributes exposed via methods only; both implementations share the same
    two-method surface so callers are agnostic about the source.
    """

    def next(self, rng: Random) -> Challenge:
        """Return the next challenge.

        Args:
            rng: A :class:`random.Random` instance used to drive any selection
                 or generation.  Callers may pass the arena's own rng so that
                 two sessions with the same seed produce the same sequence.

        Returns:
            A :class:`~rootoftheworld.challenges.model.Challenge`.
        """
        ...  # pragma: no cover

    def name(self) -> str:
        """Return a short human-readable name for UI display (e.g. header line).

        Returns:
            A descriptive string such as ``"Basic Commands — fixed"``.
        """
        ...  # pragma: no cover


class FixedPool:
    """A pool backed by a static list of pre-authored challenges.

    Samples in a shuffled order without immediate repeats.  When the list is
    exhausted it reshuffles and starts again, ensuring the same challenge is
    never presented twice in a row.

    This is the backwards-compatible pool used when no procedural templates are
    available for a skill, or when the caller explicitly wants authored content.
    """

    def __init__(self, challenges: list[Challenge], pool_name: str) -> None:
        """Create a fixed pool.

        Args:
            challenges: The complete set of authored challenges.  Callers must
                provide at least one entry; passing an empty list causes
                :meth:`next` to raise :exc:`RuntimeError`.
            pool_name: Human-readable name returned by :meth:`name`.
        """
        self._challenges: list[Challenge] = list(challenges)
        self._pool_name: str = pool_name
        # Iteration state — start with an unshuffled list; first shuffle happens
        # at index-wraparound so the caller controls the rng during the first pass.
        self._index: int = 0
        self._last_id: str | None = None
        # Copy so we can shuffle in place without mutating the caller's list.
        self._order: list[Challenge] = list(challenges)

    def next(self, rng: Random) -> Challenge:
        """Return the next challenge, reshuffling when the list is exhausted.

        Guarantees no immediate repeat: if the reshuffled first item equals the
        last played challenge, it is swapped with the second.

        Args:
            rng: Used for shuffling on each new pass.

        Returns:
            A :class:`~rootoftheworld.challenges.model.Challenge`.

        Raises:
            RuntimeError: If the pool was initialised with an empty list.
        """
        if not self._order:
            raise RuntimeError("FixedPool is empty — no challenges to draw from")

        challenge = self._order[self._index]
        self._index += 1

        if self._index >= len(self._order):
            # Reshuffle for the next pass.
            rng.shuffle(self._order)
            self._index = 0
            # Avoid immediate repeat with the last challenge from the previous pass.
            if len(self._order) > 1 and self._order[0].id == self._last_id:
                self._order[0], self._order[1] = self._order[1], self._order[0]

        self._last_id = challenge.id
        return challenge

    def name(self) -> str:
        """Return the pool's display name.

        Returns:
            The ``pool_name`` passed to the constructor, suffixed with
            ``" — fixed"`` to distinguish it from procedural pools.
        """
        return f"{self._pool_name} — fixed"


class ProceduralPool:
    """A pool that generates fresh challenges from registered templates.

    On each :meth:`next` call it picks a random template from its list and
    calls :meth:`~rootoftheworld.generators.template.ChallengeTemplate.generate`
    with the caller-supplied :class:`random.Random`.  Because templates derive
    every value from their ``rng``, the sequence is deterministic per seed.

    Immediate-repeat avoidance is template-level (not id-level) since each
    generated challenge gets a unique id encoding the rng state.
    """

    def __init__(self, templates: list[ChallengeTemplate], pool_name: str) -> None:
        """Create a procedural pool.

        Args:
            templates: The templates available for selection.  Must contain at
                least one entry; passing an empty list causes :meth:`next` to
                raise :exc:`RuntimeError`.
            pool_name: Human-readable name returned by :meth:`name`.
        """
        self._templates: list[ChallengeTemplate] = list(templates)
        self._pool_name: str = pool_name
        self._last_template_id: str | None = None

    def next(self, rng: Random) -> Challenge:
        """Pick a random template and generate a fresh challenge.

        Avoids selecting the same template twice in a row (when more than one
        template is available) by building a candidate pool that excludes the
        last-used template.

        Args:
            rng: Used both for template selection and passed through to the
                 chosen template's :meth:`generate` call.

        Returns:
            A freshly-generated :class:`~rootoftheworld.challenges.model.Challenge`.

        Raises:
            RuntimeError: If the pool was initialised with an empty template list.
        """
        if not self._templates:
            raise RuntimeError("ProceduralPool has no templates")

        # Build candidate list excluding the last template (no-repeat), unless
        # there's only one template.
        if len(self._templates) > 1 and self._last_template_id is not None:
            candidates = [t for t in self._templates if t.id != self._last_template_id]
        else:
            candidates = list(self._templates)

        template = rng.choice(candidates)
        self._last_template_id = template.id
        return template.generate(rng)

    def name(self) -> str:
        """Return the pool's display name.

        Returns:
            The ``pool_name`` passed to the constructor, suffixed with
            ``" — procedural"`` to distinguish it from fixed pools.
        """
        return f"{self._pool_name} — procedural"
