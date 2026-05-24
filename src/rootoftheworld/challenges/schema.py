"""Content-schema validation — implemented by the challenge-engine agent.

Every YAML file under ``content/`` is validated against these schemas at load
time. Validation failures raise :class:`SchemaError` with a path-qualified message
so content authors get an actionable error.
"""

from __future__ import annotations

from typing import Any

from rootoftheworld.challenges.predicates import PREDICATE_FACTORIES

#: Valid ``required_tokens`` kind values.
_VALID_TOKEN_KINDS = frozenset({"flag", "pipe", "min_stages", "command", "substring"})

#: Keys required in every balance.yaml mapping.
_REQUIRED_BALANCE_KEYS = frozenset(
    {
        "player_max_hp",
        "base_damage",
        "chip_damage",
        "torch_seconds",
        "torch_penalty_wrong",
        "player_hp_loss_on_torch_out",
        "speed_mult_min",
        "speed_mult_max",
        "elegance_min",
        "elegance_max",
        "combo_points_per_stage",
        "finisher_multiplier",
        "score_per_hp",
        "score_speed_bonus",
    }
)

#: Difficulty level names.
_DIFFICULTY_LEVELS = frozenset({"beginner", "medium", "hard"})

#: Keys required in a difficulty profile mapping.
_REQUIRED_DIFFICULTY_KEYS = frozenset(
    {
        "torch_multiplier",
        "enemy_hp_multiplier",
        "player_damage_multiplier",
        "hint_after_chips",
        "verbose_feedback",
    }
)


class SchemaError(Exception):
    """Raised when a content file violates its schema."""


# ------------------------------------------------------------------ #
# Internal helpers
# ------------------------------------------------------------------ #


def _require_key(data: dict[str, Any], key: str, context: str) -> None:
    """Raise :class:`SchemaError` if ``key`` is missing from ``data``."""
    if key not in data:
        raise SchemaError(f"{context}: missing required key {key!r}")


def _require_type(value: Any, expected: type | tuple[type, ...], context: str) -> None:
    """Raise :class:`SchemaError` if ``value`` is not of ``expected`` type."""
    if not isinstance(value, expected):
        raise SchemaError(f"{context}: expected {expected}, got {type(value).__name__} ({value!r})")


def _validate_setup_node(name: str, value: Any, context: str) -> None:
    """Recursively validate one node in a VFSSpec tree."""
    if isinstance(value, str):
        # Plain string → file. Always valid.
        return

    if not isinstance(value, dict):
        raise SchemaError(
            f"{context}/{name}: expected a string or mapping, got {type(value).__name__}"
        )

    node_type = value.get("type")

    if node_type == "symlink":
        if "target" not in value:
            raise SchemaError(f"{context}/{name}: symlink node missing 'target'")
        return

    if node_type == "process":
        if "pid" not in value:
            raise SchemaError(f"{context}/{name}: process node missing 'pid'")
        if "command" not in value:
            raise SchemaError(f"{context}/{name}: process node missing 'command'")
        return

    if "content" in value:
        # Explicit file mapping.
        return

    # Otherwise it's a directory — recurse into children (skip meta-keys).
    skip = {"type", "mode", "mtime", "owner", "group"}
    for child_name, child_value in value.items():
        if child_name in skip:
            continue
        _validate_setup_node(child_name, child_value, f"{context}/{name}")


def _validate_setup(setup: Any, context: str) -> None:
    """Validate a ``setup:`` block."""
    _require_type(setup, dict, f"{context}.setup")
    # Unwrap optional "/" wrapper.
    if set(setup.keys()) == {"/"} and isinstance(setup["/"], dict):
        children = setup["/"]
    else:
        children = setup
    for name, value in children.items():
        _validate_setup_node(name, value, context)


def _validate_goal_spec(spec: Any, context: str) -> None:
    """Validate a ``goal:`` block recursively."""
    _require_type(spec, dict, context)
    _require_key(spec, "type", context)
    goal_type = spec["type"]
    if goal_type not in PREDICATE_FACTORIES:
        raise SchemaError(
            f"{context}.goal: unknown predicate type {goal_type!r}; "
            f"valid types: {sorted(PREDICATE_FACTORIES)}"
        )

    # Recursively validate nested goal specs for combinators.
    if goal_type in ("all_of", "any_of"):
        goals = spec.get("goals")
        if goals is None:
            raise SchemaError(f"{context}.goal[{goal_type}]: missing 'goals' list")
        _require_type(goals, list, f"{context}.goal[{goal_type}].goals")
        for i, sub in enumerate(goals):
            _validate_goal_spec(sub, f"{context}.goal[{goal_type}].goals[{i}]")

    elif goal_type == "negate":
        inner = spec.get("goal")
        if inner is None:
            raise SchemaError(f"{context}.goal[negate]: missing 'goal' mapping")
        _validate_goal_spec(inner, f"{context}.goal[negate].goal")


# ------------------------------------------------------------------ #
# Public validators
# ------------------------------------------------------------------ #


def validate_balance(data: dict[str, Any]) -> None:
    """Validate ``balance.yaml`` data. Raises :class:`SchemaError` on any problem."""
    _require_type(data, dict, "balance.yaml")
    for key in _REQUIRED_BALANCE_KEYS:
        _require_key(data, key, "balance.yaml")
        value = data[key]
        if not isinstance(value, (int, float)):
            raise SchemaError(
                f"balance.yaml: key {key!r} must be a number, got {type(value).__name__}"
            )
    # Numeric sanity checks.
    if data["elegance_min"] > data["elegance_max"]:
        raise SchemaError("balance.yaml: elegance_min must not exceed elegance_max")
    if data["speed_mult_min"] > data["speed_mult_max"]:
        raise SchemaError("balance.yaml: speed_mult_min must not exceed speed_mult_max")
    if data["base_damage"] <= 0:
        raise SchemaError("balance.yaml: base_damage must be positive")
    if data["chip_damage"] <= 0:
        raise SchemaError("balance.yaml: chip_damage must be positive")


def validate_curses(data: dict[str, Any]) -> None:
    """Validate ``curses.yaml`` data. Raises :class:`SchemaError` on any problem.

    Light structural check only — the curse-system agent owns detailed validation.
    Each entry must have ``id`` and ``pattern`` keys; the top-level key ``curses``
    must be a list.
    """
    _require_type(data, dict, "curses.yaml")
    _require_key(data, "curses", "curses.yaml")
    curses_list = data["curses"]
    _require_type(curses_list, list, "curses.yaml.curses")
    for i, entry in enumerate(curses_list):
        ctx = f"curses.yaml.curses[{i}]"
        _require_type(entry, dict, ctx)
        _require_key(entry, "id", ctx)
        _require_key(entry, "pattern", ctx)


def validate_challenge(data: dict[str, Any]) -> None:
    """Validate one challenge mapping. Raises :class:`SchemaError` on any problem.

    Checks required keys, that the goal ``type`` is a known predicate, that
    ``required_tokens`` kinds are valid, and that the ``setup`` tree is well formed.
    """
    _require_type(data, dict, "challenge")

    for key in ("id", "prompt_en", "goal", "setup"):
        _require_key(data, key, f"challenge {data.get('id', '?')!r}")

    ctx = f"challenge {data['id']!r}"

    # difficulty must be an int 1..5
    difficulty = data.get("difficulty", 1)
    if not isinstance(difficulty, int) or not (1 <= difficulty <= 5):
        raise SchemaError(f"{ctx}: difficulty must be an integer 1..5, got {difficulty!r}")

    # start_cwd must be a string if present.
    if "start_cwd" in data:
        _require_type(data["start_cwd"], str, f"{ctx}.start_cwd")

    # canonical must be a string if present.
    if "canonical" in data and data["canonical"] is not None:
        _require_type(data["canonical"], str, f"{ctx}.canonical")

    # hint must be a string if present.
    if "hint" in data:
        _require_type(data["hint"], str, f"{ctx}.hint")

    # is_finisher / finisher_min_stages.
    if "is_finisher" in data:
        _require_type(data["is_finisher"], bool, f"{ctx}.is_finisher")
    if "finisher_min_stages" in data:
        _require_type(data["finisher_min_stages"], int, f"{ctx}.finisher_min_stages")

    # required_tokens — each entry must have a valid kind.
    tokens = data.get("required_tokens", [])
    _require_type(tokens, list, f"{ctx}.required_tokens")
    for i, rule in enumerate(tokens):
        rule_ctx = f"{ctx}.required_tokens[{i}]"
        _require_type(rule, dict, rule_ctx)
        _require_key(rule, "kind", rule_ctx)
        if rule["kind"] not in _VALID_TOKEN_KINDS:
            raise SchemaError(
                f"{rule_ctx}: unknown token kind {rule['kind']!r}; "
                f"valid kinds: {sorted(_VALID_TOKEN_KINDS)}"
            )

    # goal — must be a valid goal spec.
    _validate_goal_spec(data["goal"], ctx)

    # setup — must be a well-formed VFSSpec.
    _validate_setup(data["setup"], ctx)


def validate_difficulty(data: dict[str, Any]) -> None:
    """Validate ``difficulty.yaml`` data. Raises :class:`SchemaError` on any problem."""
    _require_type(data, dict, "difficulty.yaml")
    for level in _DIFFICULTY_LEVELS:
        if level not in data:
            raise SchemaError(f"difficulty.yaml: missing difficulty level {level!r}")
        profile = data[level]
        _require_type(profile, dict, f"difficulty.yaml.{level}")
        for key in _REQUIRED_DIFFICULTY_KEYS:
            _require_key(profile, key, f"difficulty.yaml.{level}")


def validate_world(data: dict[str, Any]) -> None:
    """Validate one world file (rooms, enemies, embedded challenges).

    Raises :class:`SchemaError` on any problem.
    """
    _require_type(data, dict, "world")

    for key in ("id", "index", "name", "rooms"):
        _require_key(data, key, f"world {data.get('id', '?')!r}")

    ctx = f"world {data['id']!r}"

    _require_type(data["index"], int, f"{ctx}.index")
    _require_type(data["name"], str, f"{ctx}.name")
    _require_type(data["rooms"], list, f"{ctx}.rooms")

    # Optional world-level keys.
    if "optional" in data:
        _require_type(data["optional"], bool, f"{ctx}.optional")
    if "unlock_after" in data:
        _require_type(data["unlock_after"], str, f"{ctx}.unlock_after")

    for i, room in enumerate(data["rooms"]):
        room_ctx = f"{ctx}.rooms[{i}]"
        _require_type(room, dict, room_ctx)
        for key in ("id", "name", "enemy"):
            _require_key(room, key, room_ctx)
        _validate_enemy(room["enemy"], f"{room_ctx}.enemy")


def _validate_enemy(enemy: Any, context: str) -> None:
    """Validate an enemy block (including its challenges)."""
    _require_type(enemy, dict, context)
    for key in ("id", "name", "max_hp", "challenges"):
        _require_key(enemy, key, context)
    _require_type(enemy["max_hp"], (int, float), f"{context}.max_hp")
    _require_type(enemy["challenges"], list, f"{context}.challenges")

    if "resolution" in enemy:
        valid_resolutions = {"defeat", "redemption"}
        if enemy["resolution"] not in valid_resolutions:
            raise SchemaError(
                f"{context}.resolution: must be one of {sorted(valid_resolutions)}, "
                f"got {enemy['resolution']!r}"
            )

    for _i, challenge in enumerate(enemy["challenges"]):
        validate_challenge(challenge)
