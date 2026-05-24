"""Challenges: the English-instruction puzzles and the effect-based validator.

The cardinal rule (ARCHITECTURE principle 1): the validator judges a command by
*executing it and inspecting the effect*, never by string-matching the input.
"""

from __future__ import annotations

from rootoftheworld.challenges.model import (
    Challenge,
    GoalInput,
    GoalPredicate,
    TokenRule,
    Verdict,
)
from rootoftheworld.challenges.validator import Validator

__all__ = [
    "Challenge",
    "GoalInput",
    "GoalPredicate",
    "TokenRule",
    "Verdict",
    "Validator",
]
