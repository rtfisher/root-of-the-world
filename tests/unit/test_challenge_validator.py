"""Unit tests for the challenge validator (validator.py).

Key contract tests (ARCHITECTURE principle 1 — validate by effect):
- Multiple distinct valid commands all pass one goal predicate.
- Near-misses (wrong effect) fail.
- required_tokens gating yields chip vs. full hit correctly.
- Curses are caught BEFORE any execution.
- score_elegance: structural comparison, flag unbundling, min floor.
"""

from __future__ import annotations

import pytest

from rootoftheworld.challenges.model import Challenge, TokenRule, Verdict
from rootoftheworld.challenges.predicates import (
    exit_code_is,
    file_exists,
    process_absent,
    stdout_contains,
    stdout_contains_all,
)
from rootoftheworld.challenges.validator import Validator, score_elegance
from rootoftheworld.commands import build_default_registry
from rootoftheworld.curses import CurseBook
from rootoftheworld.procs.spec import ProcessTableSpec
from rootoftheworld.shell.executor import Executor
from rootoftheworld.vfs.spec import VFSSpec

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def registry():  # type: ignore[no-untyped-def]
    return build_default_registry()


@pytest.fixture(scope="module")
def executor(registry):  # type: ignore[no-untyped-def]
    return Executor(registry)


@pytest.fixture(scope="module")
def empty_curse_book() -> CurseBook:
    return CurseBook([])


@pytest.fixture(scope="module")
def bundled_curse_book() -> CurseBook:
    return CurseBook.load()


@pytest.fixture(scope="module")
def validator(executor, empty_curse_book):  # type: ignore[no-untyped-def]
    return Validator(executor, empty_curse_book)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _ls_a_challenge() -> Challenge:
    """'List files including hidden' challenge used repeatedly in principle-1 tests."""
    return Challenge(
        id="test_ls_a",
        prompt_en="List every file here, including the hidden ones.",
        setup=VFSSpec.from_dict(
            {"/": {"home": {"sojourner": {"notes.txt": "hi", ".secret": "hush"}}}}
        ),
        goal=stdout_contains_all([".secret", "notes.txt"]),
        start_cwd="/home/sojourner",
        required_tokens=[TokenRule(kind="flag", value="-a", description="use -a")],
        canonical="ls -a",
    )


def _mkdir_challenge() -> Challenge:
    """'Create a directory named castle' challenge."""
    return Challenge(
        id="test_mkdir",
        prompt_en="Create a directory named castle.",
        setup=VFSSpec.from_dict({"/": {"home": {"sojourner": {}}}}),
        goal=file_exists("/home/sojourner/castle"),
        start_cwd="/home/sojourner",
        canonical="mkdir castle",
    )


# ---------------------------------------------------------------------------
# score_elegance
# ---------------------------------------------------------------------------


class TestScoreElegance:
    def test_exact_match_returns_max(self) -> None:
        score = score_elegance("ls -a", "ls -a")
        assert score == 1.5

    def test_flag_unbundling_equivalent(self) -> None:
        """ls -lah and ls -l -a -h are structurally identical → max score."""
        score = score_elegance("ls -lah", "ls -l -a -h")
        assert score == 1.5

    def test_flag_order_irrelevant(self) -> None:
        """ls -al and ls -la → structurally equal."""
        assert score_elegance("ls -al", "ls -la") == 1.5

    def test_none_canonical_returns_max(self) -> None:
        """No canonical → every answer is maximally elegant."""
        score = score_elegance("some random thing", None)
        assert score == 1.5

    def test_extra_flag_reduces_score(self) -> None:
        score = score_elegance("ls -la", "ls -a")
        assert score < 1.5

    def test_floor_never_below_min(self) -> None:
        """A completely different command still returns elegance_min."""
        score = score_elegance("find . -name '*.txt' | head -20", "ls -a")
        assert score >= 1.0

    def test_custom_min_max(self) -> None:
        score = score_elegance("ls -a", "ls -a", elegance_min=0.5, elegance_max=2.0)
        assert score == 2.0

    def test_extra_pipeline_stage_reduces_score(self) -> None:
        score_one_stage = score_elegance("ls -a", "ls -a")
        score_two_stage = score_elegance("ls -a | cat", "ls -a")
        assert score_two_stage < score_one_stage

    def test_score_always_in_range(self) -> None:
        inputs = ["ls", "ls -la", "find . | grep txt | wc -l", "cat file.txt"]
        for inp in inputs:
            s = score_elegance(inp, "ls -a")
            assert 1.0 <= s <= 1.5, f"score {s} out of [1.0, 1.5] for {inp!r}"


# ---------------------------------------------------------------------------
# Principle 1 — multiple distinct valid commands pass one goal
# ---------------------------------------------------------------------------


class TestPrincipleOneMultipleValidCommands:
    """The same hidden-files goal must be satisfied by several equivalent ls forms."""

    @pytest.mark.parametrize(
        "raw_input",
        [
            "ls -a",
            "ls -la",
            "ls -al",
            "ls -lah",
        ],
    )
    def test_valid_ls_forms_pass(self, validator: Validator, raw_input: str) -> None:
        """All short-flag forms of ls -a must satisfy the hidden-files goal.

        Note: ls --all is NOT tested here because the game's ls implementation only
        supports short flags. The principle-1 contract is satisfied by short-flag
        variants (ls -a, ls -la, ls -al, ls -lah) all passing the same goal predicate.
        """
        challenge = _ls_a_challenge()
        verdict = validator.evaluate(raw_input, challenge)
        assert verdict.goal_met is True, f"{raw_input!r} should satisfy the goal; verdict={verdict}"

    @pytest.mark.parametrize(
        "raw_input",
        [
            "ls",  # no -a → .secret not shown by default
            "echo hello",  # completely wrong command
            "pwd",  # does nothing to the listing
        ],
    )
    def test_near_misses_fail(self, validator: Validator, raw_input: str) -> None:
        challenge = _ls_a_challenge()
        verdict = validator.evaluate(raw_input, challenge)
        assert (
            verdict.goal_met is False
        ), f"{raw_input!r} should NOT satisfy the goal; verdict={verdict}"


# ---------------------------------------------------------------------------
# required_tokens: chip vs. full hit
# ---------------------------------------------------------------------------


class TestRequiredTokens:
    def test_full_hit_when_tokens_met(self, validator: Validator) -> None:
        challenge = _ls_a_challenge()
        verdict = validator.evaluate("ls -a", challenge)
        assert verdict.goal_met is True
        assert verdict.required_tokens_met is True
        assert verdict.is_full_hit is True
        assert verdict.is_chip_hit is False

    def test_chip_hit_when_token_missing(self, validator: Validator) -> None:
        """A command that meets the goal but misses the armor rule → chip hit.

        We use a challenge that has a 'command' token rule requiring 'find', and
        satisfy the goal with 'ls -a' which doesn't use 'find'. The goal predicate
        checks for effect (hidden files visible), but the armor rule is violated.
        """
        challenge = Challenge(
            id="test_chip",
            prompt_en="List hidden files using find.",
            setup=VFSSpec.from_dict(
                {"/": {"home": {"sojourner": {"notes.txt": "hi", ".secret": "hush"}}}}
            ),
            # Goal: stdout contains ".secret" (achievable with ls -a or find)
            goal=stdout_contains(".secret"),
            start_cwd="/home/sojourner",
            # Armor requires 'find' command — not satisfied by 'ls -a'.
            required_tokens=[TokenRule(kind="command", value="find", description="use find")],
            canonical="find . -name '.*'",
        )
        # ls -a satisfies the goal (shows .secret in output) but does not use find.
        verdict = validator.evaluate("ls -a", challenge)
        assert verdict.goal_met is True
        # 'find' command rule not satisfied → chip hit
        assert verdict.required_tokens_met is False
        assert verdict.is_chip_hit is True
        assert verdict.is_full_hit is False

    def test_miss_when_goal_not_met(self, validator: Validator) -> None:
        challenge = _ls_a_challenge()
        verdict = validator.evaluate("echo noop", challenge)
        assert verdict.goal_met is False
        assert verdict.is_full_hit is False
        assert verdict.is_chip_hit is False

    def test_missing_tokens_listed(self, validator: Validator) -> None:
        challenge = _ls_a_challenge()
        verdict = validator.evaluate("ls --all", challenge)
        # The -a flag rule must appear in missing_tokens.
        assert len(verdict.missing_tokens) == 1
        assert verdict.missing_tokens[0].value == "-a"

    def test_no_tokens_challenge(self, validator: Validator) -> None:
        """A challenge with no required_tokens: goal_met → full hit automatically."""
        challenge = _mkdir_challenge()
        verdict = validator.evaluate("mkdir castle", challenge)
        assert verdict.goal_met is True
        assert verdict.required_tokens_met is True
        assert verdict.is_full_hit is True

    def test_pipe_token_rule(self, validator: Validator) -> None:
        """The 'pipe' kind requires a | in the command."""
        challenge = Challenge(
            id="test_pipe",
            prompt_en="Find and count hidden files.",
            setup=VFSSpec.from_dict({"/": {"home": {"sojourner": {"a.txt": "x"}}}}),
            goal=exit_code_is(0),
            start_cwd="/home/sojourner",
            required_tokens=[TokenRule(kind="pipe", value="", description="use a pipe")],
            canonical="ls | wc -l",
        )
        verdict_with_pipe = validator.evaluate("ls | wc -l", challenge)
        verdict_without_pipe = validator.evaluate("ls", challenge)
        assert verdict_with_pipe.required_tokens_met is True
        assert verdict_without_pipe.required_tokens_met is False

    def test_command_token_rule(self, validator: Validator) -> None:
        """The 'command' kind requires a specific command name."""
        challenge = Challenge(
            id="test_cmd_token",
            prompt_en="Use find to list files.",
            setup=VFSSpec.from_dict({"/": {"home": {"sojourner": {"a.txt": "x"}}}}),
            goal=exit_code_is(0),
            start_cwd="/home/sojourner",
            required_tokens=[TokenRule(kind="command", value="find", description="use find")],
            canonical="find .",
        )
        assert validator.evaluate("find .", challenge).required_tokens_met is True
        assert validator.evaluate("ls", challenge).required_tokens_met is False

    def test_min_stages_token_rule(self, validator: Validator) -> None:
        """The 'min_stages' kind requires at least N pipeline stages."""
        challenge = Challenge(
            id="test_stages",
            prompt_en="Count files with a pipe.",
            setup=VFSSpec.from_dict({"/": {"home": {"sojourner": {"a.txt": "x"}}}}),
            goal=exit_code_is(0),
            start_cwd="/home/sojourner",
            required_tokens=[TokenRule(kind="min_stages", value="2", description="use 2 stages")],
            canonical="ls | wc -l",
        )
        assert validator.evaluate("ls | wc -l", challenge).required_tokens_met is True
        assert validator.evaluate("ls", challenge).required_tokens_met is False


# ---------------------------------------------------------------------------
# Curse pre-emption — curses caught before execution
# ---------------------------------------------------------------------------


class TestCursePremption:
    def test_curse_returns_is_curse_true(
        self, executor: Executor, bundled_curse_book: CurseBook
    ) -> None:
        v = Validator(executor, bundled_curse_book)
        challenge = _ls_a_challenge()
        verdict = v.evaluate("rm -rf /", challenge)
        assert verdict.is_curse is True
        assert verdict.curse_id == "rm_rf_root"

    def test_curse_goal_not_evaluated(
        self, executor: Executor, bundled_curse_book: CurseBook
    ) -> None:
        """When a curse is detected, goal_met must remain False (no execution)."""
        v = Validator(executor, bundled_curse_book)
        challenge = _ls_a_challenge()
        verdict = v.evaluate("rm -rf /", challenge)
        assert verdict.goal_met is False
        assert verdict.result is None

    def test_curse_does_not_mutate_vfs(
        self, executor: Executor, bundled_curse_book: CurseBook
    ) -> None:
        """The VFS from challenge setup must never be touched when a curse is detected."""
        v = Validator(executor, bundled_curse_book)
        # Use a challenge that would create a file if it ran.
        challenge = Challenge(
            id="test_no_exec",
            prompt_en="Create something.",
            setup=VFSSpec.from_dict({"/": {"home": {"sojourner": {}}}}),
            goal=file_exists("/home/sojourner/created.txt"),
            start_cwd="/home/sojourner",
        )
        verdict = v.evaluate("rm -rf /", challenge)
        assert verdict.is_curse is True
        # No execution happened; result is None.
        assert verdict.result is None

    def test_safe_command_not_flagged(self, validator: Validator) -> None:
        challenge = _ls_a_challenge()
        verdict = validator.evaluate("ls -a", challenge)
        assert verdict.is_curse is False


# ---------------------------------------------------------------------------
# Parse errors
# ---------------------------------------------------------------------------


class TestParseErrors:
    def test_empty_input_parse_error(self, validator: Validator) -> None:
        verdict = validator.evaluate("", _ls_a_challenge())
        assert verdict.parsed is False

    def test_unterminated_quote(self, validator: Validator) -> None:
        verdict = validator.evaluate("ls 'unclosed", _ls_a_challenge())
        assert verdict.parsed is False

    def test_trailing_pipe(self, validator: Validator) -> None:
        verdict = validator.evaluate("ls -a |", _ls_a_challenge())
        assert verdict.parsed is False

    def test_parse_error_goal_not_met(self, validator: Validator) -> None:
        verdict = validator.evaluate("", _ls_a_challenge())
        assert verdict.goal_met is False


# ---------------------------------------------------------------------------
# Verdict structure
# ---------------------------------------------------------------------------


class TestVerdictStructure:
    def test_verdict_is_instance(self, validator: Validator) -> None:
        verdict = validator.evaluate("ls -a", _ls_a_challenge())
        assert isinstance(verdict, Verdict)

    def test_raw_input_preserved(self, validator: Validator) -> None:
        raw = "ls -a"
        verdict = validator.evaluate(raw, _ls_a_challenge())
        assert verdict.raw_input == raw

    def test_stage_count_single(self, validator: Validator) -> None:
        verdict = validator.evaluate("ls -a", _ls_a_challenge())
        assert verdict.stage_count == 1

    def test_stage_count_pipeline(self, validator: Validator) -> None:
        challenge = Challenge(
            id="test_pipe_count",
            prompt_en="Pipe something.",
            setup=VFSSpec.from_dict({"/": {"home": {"sojourner": {"a.txt": "1"}}}}),
            goal=exit_code_is(0),
            start_cwd="/home/sojourner",
            canonical="ls | wc -l",
        )
        verdict = validator.evaluate("ls | wc -l", challenge)
        assert verdict.stage_count == 2

    def test_elegance_is_float(self, validator: Validator) -> None:
        verdict = validator.evaluate("ls -a", _ls_a_challenge())
        assert isinstance(verdict.elegance, float)
        assert 1.0 <= verdict.elegance <= 1.5

    def test_elegance_max_for_canonical(self, validator: Validator) -> None:
        verdict = validator.evaluate("ls -a", _ls_a_challenge())
        assert verdict.elegance == 1.5

    def test_elegance_less_for_verbose_equivalent(self, validator: Validator) -> None:
        """An equivalent but less idiomatic form should score below max."""
        verdict_canonical = validator.evaluate("ls -a", _ls_a_challenge())
        verdict_long = validator.evaluate("ls -la", _ls_a_challenge())
        # ls -la has an extra flag compared to canonical "ls -a" → lower elegance.
        assert verdict_long.elegance <= verdict_canonical.elegance


# ---------------------------------------------------------------------------
# Effect isolation — each attempt uses a fresh VFS clone
# ---------------------------------------------------------------------------


class TestEffectIsolation:
    def test_successive_attempts_independent(self, validator: Validator) -> None:
        """Two evaluate() calls on the same challenge must not share VFS state."""
        challenge = Challenge(
            id="test_isolation",
            prompt_en="Create a file named artifact.",
            setup=VFSSpec.from_dict({"/": {"home": {"sojourner": {}}}}),
            goal=file_exists("/home/sojourner/artifact"),
            start_cwd="/home/sojourner",
        )
        # First attempt: touch artifact (meets goal).
        v1 = validator.evaluate("touch artifact", challenge)
        # Second attempt: ls (does not create artifact).
        v2 = validator.evaluate("ls", challenge)
        assert v1.goal_met is True
        assert v2.goal_met is False


# ---------------------------------------------------------------------------
# Process-table integration in the validator
# ---------------------------------------------------------------------------


class TestValidatorProcessTable:
    def test_kill_makes_process_absent(self, validator: Validator) -> None:
        """kill -9 on a process should cause it to be absent in procs_after."""
        challenge = Challenge(
            id="test_kill",
            prompt_en="Kill PID 4912.",
            setup=VFSSpec.from_dict({"/": {"home": {"sojourner": {}}}}),
            proc_setup=ProcessTableSpec.from_data(
                [{"pid": 4912, "command": "daemon-dragon --spawn", "ignores": []}]
            ),
            goal=process_absent(4912),
            start_cwd="/home/sojourner",
            canonical="kill -9 4912",
        )
        verdict = validator.evaluate("kill -9 4912", challenge)
        assert verdict.goal_met is True

    def test_warded_process_survives_sigterm(self, validator: Validator) -> None:
        """A process ignoring SIGTERM must still be alive after kill (without -9)."""
        challenge = Challenge(
            id="test_ward",
            prompt_en="The dragon ignores SIGTERM.",
            setup=VFSSpec.from_dict({"/": {"home": {"sojourner": {}}}}),
            proc_setup=ProcessTableSpec.from_data(
                [{"pid": 4912, "command": "daemon-dragon --spawn", "ignores": ["SIGTERM"]}]
            ),
            goal=process_absent(4912),
            start_cwd="/home/sojourner",
        )
        # SIGTERM must fail to kill it → goal NOT met.
        verdict = validator.evaluate("kill -15 4912", challenge)
        assert verdict.goal_met is False
