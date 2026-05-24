"""Unit tests for challenges/loader.py.

Tests that load_challenge correctly builds a Challenge from a validated
content mapping, including proc_setup wiring, TokenRule construction, and
goal predicate building.  A loaded challenge is smoke-tested by running its
canonical solution through a real Validator and verifying it passes.
"""

from __future__ import annotations

import pytest

from rootoftheworld.challenges.loader import load_challenge
from rootoftheworld.challenges.model import Challenge, TokenRule, Verdict
from rootoftheworld.challenges.validator import Validator
from rootoftheworld.commands import build_default_registry
from rootoftheworld.curses import CurseBook
from rootoftheworld.shell.executor import Executor

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def validator() -> Validator:
    registry = build_default_registry()
    executor = Executor(registry)
    curse_book = CurseBook([])
    return Validator(executor, curse_book)


# ---------------------------------------------------------------------------
# Minimal valid challenge data
# ---------------------------------------------------------------------------


def _minimal_data() -> dict:
    return {
        "id": "w1r1c1",
        "prompt_en": "List hidden files.",
        "difficulty": 1,
        "start_cwd": "/home/sojourner",
        "canonical": "ls -a",
        "hint": "Hidden files begin with a dot.",
        "required_tokens": [{"kind": "flag", "value": "-a", "description": "use -a"}],
        "setup": {
            "/": {
                "home": {
                    "sojourner": {
                        "notes.txt": "hi",
                        ".secret": "hush",
                    }
                }
            }
        },
        "goal": {"type": "stdout_contains_all", "items": [".secret", "notes.txt"]},
    }


# ---------------------------------------------------------------------------
# Basic field mapping
# ---------------------------------------------------------------------------


class TestLoadChallengeFields:
    def test_id(self) -> None:
        c = load_challenge(_minimal_data())
        assert c.id == "w1r1c1"

    def test_prompt_en(self) -> None:
        c = load_challenge(_minimal_data())
        assert c.prompt_en == "List hidden files."

    def test_difficulty(self) -> None:
        c = load_challenge(_minimal_data())
        assert c.difficulty == 1

    def test_start_cwd(self) -> None:
        c = load_challenge(_minimal_data())
        assert c.start_cwd == "/home/sojourner"

    def test_canonical(self) -> None:
        c = load_challenge(_minimal_data())
        assert c.canonical == "ls -a"

    def test_hint(self) -> None:
        c = load_challenge(_minimal_data())
        assert c.hint == "Hidden files begin with a dot."

    def test_is_finisher_default_false(self) -> None:
        c = load_challenge(_minimal_data())
        assert c.is_finisher is False

    def test_is_finisher_explicit(self) -> None:
        data = _minimal_data()
        data["is_finisher"] = True
        data["finisher_min_stages"] = 4
        c = load_challenge(data)
        assert c.is_finisher is True
        assert c.finisher_min_stages == 4

    def test_returns_challenge_instance(self) -> None:
        c = load_challenge(_minimal_data())
        assert isinstance(c, Challenge)


# ---------------------------------------------------------------------------
# required_tokens
# ---------------------------------------------------------------------------


class TestLoadTokenRules:
    def test_single_rule(self) -> None:
        c = load_challenge(_minimal_data())
        assert len(c.required_tokens) == 1
        rule = c.required_tokens[0]
        assert isinstance(rule, TokenRule)
        assert rule.kind == "flag"
        assert rule.value == "-a"
        assert rule.description == "use -a"

    def test_multiple_rules(self) -> None:
        data = _minimal_data()
        data["required_tokens"] = [
            {"kind": "flag", "value": "-a", "description": "use -a"},
            {"kind": "pipe", "value": "", "description": "use a pipe"},
        ]
        c = load_challenge(data)
        assert len(c.required_tokens) == 2
        assert c.required_tokens[0].kind == "flag"
        assert c.required_tokens[1].kind == "pipe"

    def test_no_tokens(self) -> None:
        data = _minimal_data()
        data["required_tokens"] = []
        c = load_challenge(data)
        assert c.required_tokens == []

    def test_token_missing_optional_fields(self) -> None:
        data = _minimal_data()
        data["required_tokens"] = [{"kind": "pipe"}]
        c = load_challenge(data)
        rule = c.required_tokens[0]
        assert rule.kind == "pipe"
        assert rule.value == ""
        assert rule.description == ""


# ---------------------------------------------------------------------------
# VFSSpec wiring
# ---------------------------------------------------------------------------


class TestLoadVFSSpec:
    def test_setup_builds_vfs(self) -> None:
        c = load_challenge(_minimal_data())
        vfs = c.setup.build()
        assert vfs.exists("/home/sojourner/notes.txt", "/")
        assert vfs.exists("/home/sojourner/.secret", "/")

    def test_two_builds_are_independent(self) -> None:
        """build() called twice must produce independent VFS instances."""
        c = load_challenge(_minimal_data())
        vfs1 = c.setup.build()
        vfs2 = c.setup.build()
        # Mutating vfs1 must not affect vfs2.
        vfs1.write_file("/home/sojourner/only_in_1.txt", "/", "x")
        assert not vfs2.exists("/home/sojourner/only_in_1.txt", "/")

    def test_empty_setup_default(self) -> None:
        data = _minimal_data()
        data["setup"] = {}
        c = load_challenge(data)
        # An empty spec still produces a usable VFS.
        vfs = c.setup.build()
        assert vfs is not None


# ---------------------------------------------------------------------------
# proc_setup wiring
# ---------------------------------------------------------------------------


class TestLoadProcSetup:
    def test_no_proc_setup_is_empty(self) -> None:
        c = load_challenge(_minimal_data())
        table = c.proc_setup.build()
        assert len(table) == 0

    def test_proc_setup_builds_table(self) -> None:
        data = _minimal_data()
        data["proc_setup"] = [
            {"pid": 4912, "command": "daemon-dragon --spawn", "ignores": ["SIGTERM"]},
            {"pid": 1031, "command": "torch-keeper"},
        ]
        c = load_challenge(data)
        table = c.proc_setup.build()
        assert len(table) == 2
        dragon = table.get(4912)
        assert dragon is not None
        assert dragon.command == "daemon-dragon --spawn"
        assert "SIGTERM" in dragon.ignores

    def test_proc_setup_two_builds_independent(self) -> None:
        data = _minimal_data()
        data["proc_setup"] = [{"pid": 42, "command": "test-proc"}]
        c = load_challenge(data)
        t1 = c.proc_setup.build()
        t2 = c.proc_setup.build()
        # Signalling t1 must not affect t2.
        from rootoftheworld.procs.model import Signal

        t1.signal(42, Signal.SIGKILL)
        assert t2.get(42) is not None


# ---------------------------------------------------------------------------
# Goal predicate wiring
# ---------------------------------------------------------------------------


class TestLoadGoalPredicate:
    def test_goal_is_callable(self) -> None:
        c = load_challenge(_minimal_data())
        assert callable(c.goal)

    def test_goal_all_of_combinator(self) -> None:
        data = _minimal_data()
        data["goal"] = {
            "type": "all_of",
            "goals": [
                {"type": "exit_code_is", "code": 0},
                {"type": "stdout_contains", "substring": ".secret"},
            ],
        }
        c = load_challenge(data)
        assert callable(c.goal)

    def test_goal_negate_combinator(self) -> None:
        data = _minimal_data()
        data["goal"] = {"type": "negate", "goal": {"type": "exit_code_is", "code": 1}}
        c = load_challenge(data)
        assert callable(c.goal)


# ---------------------------------------------------------------------------
# Defaults when optional keys are absent
# ---------------------------------------------------------------------------


class TestLoadDefaults:
    def test_start_cwd_default(self) -> None:
        data = _minimal_data()
        del data["start_cwd"]
        c = load_challenge(data)
        assert c.start_cwd == "/home/sojourner"

    def test_canonical_absent(self) -> None:
        data = _minimal_data()
        del data["canonical"]
        c = load_challenge(data)
        assert c.canonical is None

    def test_hint_absent(self) -> None:
        data = _minimal_data()
        del data["hint"]
        c = load_challenge(data)
        assert c.hint == ""

    def test_difficulty_default(self) -> None:
        data = _minimal_data()
        del data["difficulty"]
        c = load_challenge(data)
        assert c.difficulty == 1


# ---------------------------------------------------------------------------
# Completability: canonical solution passes the challenge's own goal
# ---------------------------------------------------------------------------


class TestCompletability:
    def test_canonical_passes_goal(self, validator: Validator) -> None:
        """The canonical answer must satisfy the challenge's goal predicate."""
        c = load_challenge(_minimal_data())
        assert c.canonical is not None
        verdict: Verdict = validator.evaluate(c.canonical, c)
        assert (
            verdict.goal_met is True
        ), f"Canonical {c.canonical!r} failed challenge {c.id!r}: {verdict}"

    def test_canonical_mkdir_challenge(self, validator: Validator) -> None:
        data = {
            "id": "test_mkdir",
            "prompt_en": "Create a directory named castle.",
            "difficulty": 1,
            "canonical": "mkdir castle",
            "setup": {"/": {"home": {"sojourner": {}}}},
            "goal": {"type": "file_exists", "path": "/home/sojourner/castle"},
        }
        c = load_challenge(data)
        verdict = validator.evaluate(c.canonical, c)
        assert verdict.goal_met is True

    def test_canonical_cwd_challenge(self, validator: Validator) -> None:
        data = {
            "id": "test_cd",
            "prompt_en": "Go to /tmp.",
            "difficulty": 1,
            "canonical": "cd /tmp",
            "setup": {"/": {"tmp": {}}},
            "goal": {"type": "cwd_is", "path": "/tmp"},
        }
        c = load_challenge(data)
        verdict = validator.evaluate(c.canonical, c)
        assert verdict.goal_met is True
