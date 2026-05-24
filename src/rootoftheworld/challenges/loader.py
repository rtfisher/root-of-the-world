"""Challenge loading — implemented by the challenge-engine agent.

Turns validated content mappings into in-memory :class:`Challenge` objects, wiring
the declarative goal spec into a callable predicate via
:func:`rootoftheworld.challenges.predicates.build_predicate`.
"""

from __future__ import annotations

from typing import Any

from rootoftheworld.challenges.model import Challenge, TokenRule
from rootoftheworld.challenges.predicates import build_predicate
from rootoftheworld.procs.spec import ProcessTableSpec
from rootoftheworld.vfs.spec import VFSSpec


def load_challenge(data: dict[str, Any]) -> Challenge:
    """Build a :class:`Challenge` from a validated content mapping.

    ``data`` must already have passed
    :func:`rootoftheworld.challenges.schema.validate_challenge`.
    """
    # ── Identity & presentation ─────────────────────────────────────────────
    challenge_id = str(data["id"])
    prompt_en = str(data["prompt_en"])
    difficulty = int(data.get("difficulty", 1))
    start_cwd = str(data.get("start_cwd", "/home/sojourner"))
    canonical = data.get("canonical")
    hint = str(data.get("hint", ""))
    is_finisher = bool(data.get("is_finisher", False))
    finisher_min_stages = int(data.get("finisher_min_stages", 3))

    # ── Filesystem setup ────────────────────────────────────────────────────
    setup_data: dict[str, Any] = data.get("setup", {})
    setup = VFSSpec.from_dict(setup_data)

    # ── Process-table setup ─────────────────────────────────────────────────
    # ``proc_setup`` in content is a list of process-entry dicts; may be absent.
    proc_setup = ProcessTableSpec.from_data(data.get("proc_setup"))

    # ── Required tokens (armor) ─────────────────────────────────────────────
    required_tokens: list[TokenRule] = []
    for rule_data in data.get("required_tokens", []):
        required_tokens.append(
            TokenRule(
                kind=str(rule_data["kind"]),
                value=str(rule_data.get("value", "")),
                description=str(rule_data.get("description", "")),
            )
        )

    # ── Goal predicate ──────────────────────────────────────────────────────
    goal = build_predicate(data["goal"])

    return Challenge(
        id=challenge_id,
        prompt_en=prompt_en,
        setup=setup,
        goal=goal,
        proc_setup=proc_setup,
        start_cwd=start_cwd,
        required_tokens=required_tokens,
        canonical=canonical,
        difficulty=difficulty,
        hint=hint,
        is_finisher=is_finisher,
        finisher_min_stages=finisher_min_stages,
    )
