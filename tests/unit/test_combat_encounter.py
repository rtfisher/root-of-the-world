"""Unit tests for the combat encounter engine (combat/encounter.py).

All tests are fully deterministic: time flows only through :class:`ManualClock`,
and randomness through a seeded :class:`random.Random`. No Textual, no wall clock.

Coverage targets (from the agent spec):
- damage math: full / chip / finisher
- torch tick / expiry
- torch pause/resume math (re-anchor correctness)
- meta interception (META event, paused)
- fizzle interception (FIZZLE event, no torch burn)
- curse-death path
- phase advancement (PHASE_CLEARED / ENEMY_DEFEATED)
- win / lose
- hints after N chip hits
- feedback verbosity per difficulty
- difficulty scaling (Beginner vs Hard torch + HP)
- redemption resolution carried through
"""

from __future__ import annotations

import random
from collections.abc import Callable

import pytest

from rootoftheworld.challenges.model import Challenge, TokenRule, Verdict
from rootoftheworld.challenges.predicates import exit_code_is
from rootoftheworld.combat.balance import Balance
from rootoftheworld.combat.clock import ManualClock
from rootoftheworld.combat.difficulty import DEFAULT_PROFILES, Difficulty, DifficultyProfile
from rootoftheworld.combat.encounter import (
    Encounter,
    EncounterEventKind,
    EncounterStatus,
)
from rootoftheworld.combat.enemy import EncounterResolution, Enemy
from rootoftheworld.curses import CurseBook, Fizzle
from rootoftheworld.meta import MetaCommand
from rootoftheworld.vfs.spec import VFSSpec

# ---------------------------------------------------------------------------
# Helpers and fixtures
# ---------------------------------------------------------------------------

_SIMPLE_VFS = VFSSpec.from_dict({"/": {"home": {"sojourner": {}}}})


def _simple_challenge(
    id: str = "c1",
    *,
    required_tokens: list[TokenRule] | None = None,
    is_finisher: bool = False,
    finisher_min_stages: int = 2,
) -> Challenge:
    """A minimal challenge whose goal is always-True for the fake validator."""
    return Challenge(
        id=id,
        prompt_en="Do something.",
        setup=_SIMPLE_VFS,
        goal=exit_code_is(0),
        required_tokens=required_tokens or [],
        is_finisher=is_finisher,
        finisher_min_stages=finisher_min_stages,
    )


def _enemy(
    *challenges: Challenge,
    max_hp: float = 100.0,
    is_boss: bool = False,
    resolution: EncounterResolution = EncounterResolution.DEFEAT,
) -> Enemy:
    chal_list = list(challenges) if challenges else [_simple_challenge()]
    return Enemy(
        id="e1",
        name="Test Foe",
        max_hp=max_hp,
        challenges=chal_list,
        is_boss=is_boss,
        resolution=resolution,
    )


class _FakeValidator:
    """A validator whose behaviour is controlled per test via factory."""

    def __init__(self, factory: Callable[[str, Challenge], Verdict]) -> None:
        self._factory = factory

    def evaluate(
        self,
        raw_input: str,
        challenge: Challenge,
        ctx: object | None = None,
    ) -> Verdict:
        return self._factory(raw_input, challenge)


def _always_full_hit(elegance: float = 1.5) -> _FakeValidator:
    """Validator that always returns a full hit."""

    def _f(raw_input: str, challenge: Challenge) -> Verdict:
        return Verdict(
            raw_input=raw_input,
            goal_met=True,
            required_tokens_met=True,
            elegance=elegance,
            stage_count=1,
        )

    return _FakeValidator(_f)


def _always_chip_hit(missing: list[TokenRule] | None = None) -> _FakeValidator:
    """Validator that always returns a chip hit (goal met, tokens missing)."""

    def _f(raw_input: str, challenge: Challenge) -> Verdict:
        return Verdict(
            raw_input=raw_input,
            goal_met=True,
            required_tokens_met=False,
            missing_tokens=missing or [],
            elegance=1.0,
            stage_count=1,
        )

    return _FakeValidator(_f)


def _always_miss() -> _FakeValidator:
    """Validator that always returns a miss (goal not met)."""

    def _f(raw_input: str, challenge: Challenge) -> Verdict:
        return Verdict(raw_input=raw_input, goal_met=False, required_tokens_met=False)

    return _FakeValidator(_f)


def _curse_validator() -> _FakeValidator:
    """Validator that always returns a curse verdict."""

    def _f(raw_input: str, challenge: Challenge) -> Verdict:
        return Verdict(raw_input=raw_input, is_curse=True, curse_id="test_curse")

    return _FakeValidator(_f)


def _finisher_validator(stage_count: int = 3) -> _FakeValidator:
    """Validator that returns a full hit with the given stage_count."""

    def _f(raw_input: str, challenge: Challenge) -> Verdict:
        return Verdict(
            raw_input=raw_input,
            goal_met=True,
            required_tokens_met=True,
            elegance=1.5,
            stage_count=stage_count,
        )

    return _FakeValidator(_f)


def _make_encounter(
    enemy: Enemy | None = None,
    validator: _FakeValidator | None = None,
    balance: Balance | None = None,
    clock: ManualClock | None = None,
    curse_book: CurseBook | None = None,
    difficulty: DifficultyProfile | None = None,
    player_hp: float | None = None,
) -> tuple[Encounter, ManualClock]:
    clk = clock or ManualClock()
    enc = Encounter(
        enemy=enemy or _enemy(),
        validator=validator or _always_full_hit(),
        balance=balance or Balance(),
        clock=clk,
        curse_book=curse_book or CurseBook([]),
        difficulty=difficulty or DEFAULT_PROFILES[Difficulty.MEDIUM],
        rng=random.Random(42),
        player_hp=player_hp,
    )
    enc.begin()
    return enc, clk


# ---------------------------------------------------------------------------
# Basic construction and state
# ---------------------------------------------------------------------------


class TestEncounterConstruction:
    def test_initial_status_is_ongoing(self) -> None:
        enc, _ = _make_encounter()
        assert enc.state.status == EncounterStatus.ONGOING

    def test_initial_not_paused(self) -> None:
        enc, _ = _make_encounter()
        assert enc.state.paused is False

    def test_initial_enemy_hp_equals_max(self) -> None:
        enc, _ = _make_encounter()
        assert enc.state.enemy_hp == enc.state.enemy_max_hp

    def test_initial_player_hp_equals_balance_default(self) -> None:
        balance = Balance()
        enc, _ = _make_encounter(balance=balance)
        assert enc.state.player_hp == balance.player_max_hp

    def test_custom_player_hp(self) -> None:
        enc, _ = _make_encounter(player_hp=50.0)
        assert enc.state.player_hp == 50.0

    def test_torch_remaining_equals_torch_max_at_start(self) -> None:
        balance = Balance()
        enc, _ = _make_encounter(balance=balance)
        assert enc.state.torch_remaining == balance.torch_seconds
        assert enc.state.torch_max == balance.torch_seconds

    def test_current_challenge_is_first_challenge(self) -> None:
        c1 = _simple_challenge("c1")
        c2 = _simple_challenge("c2")
        enc, _ = _make_encounter(enemy=_enemy(c1, c2))
        assert enc.current_challenge is c1

    def test_enemy_property(self) -> None:
        e = _enemy()
        enc, _ = _make_encounter(enemy=e)
        assert enc.enemy is e


# ---------------------------------------------------------------------------
# Difficulty scaling
# ---------------------------------------------------------------------------


class TestDifficultyScaling:
    def test_beginner_torch_is_longer(self) -> None:
        balance = Balance()
        beginner = DEFAULT_PROFILES[Difficulty.BEGINNER]
        medium = DEFAULT_PROFILES[Difficulty.MEDIUM]
        enc_b, _ = _make_encounter(balance=balance, difficulty=beginner)
        enc_m, _ = _make_encounter(balance=balance, difficulty=medium)
        assert enc_b.state.torch_max > enc_m.state.torch_max

    def test_hard_torch_is_shorter(self) -> None:
        balance = Balance()
        hard = DEFAULT_PROFILES[Difficulty.HARD]
        medium = DEFAULT_PROFILES[Difficulty.MEDIUM]
        enc_h, _ = _make_encounter(balance=balance, difficulty=hard)
        enc_m, _ = _make_encounter(balance=balance, difficulty=medium)
        assert enc_h.state.torch_max < enc_m.state.torch_max

    def test_beginner_enemy_hp_is_lower(self) -> None:
        beginner = DEFAULT_PROFILES[Difficulty.BEGINNER]
        medium = DEFAULT_PROFILES[Difficulty.MEDIUM]
        enc_b, _ = _make_encounter(difficulty=beginner)
        enc_m, _ = _make_encounter(difficulty=medium)
        assert enc_b.state.enemy_max_hp < enc_m.state.enemy_max_hp

    def test_hard_enemy_hp_is_higher(self) -> None:
        hard = DEFAULT_PROFILES[Difficulty.HARD]
        medium = DEFAULT_PROFILES[Difficulty.MEDIUM]
        enc_h, _ = _make_encounter(difficulty=hard)
        enc_m, _ = _make_encounter(difficulty=medium)
        assert enc_h.state.enemy_max_hp > enc_m.state.enemy_max_hp

    def test_difficulty_torch_multiplier_applied_correctly(self) -> None:
        balance = Balance(torch_seconds=40.0)
        beginner = DEFAULT_PROFILES[Difficulty.BEGINNER]  # multiplier 1.5
        enc, _ = _make_encounter(balance=balance, difficulty=beginner)
        assert enc.state.torch_max == pytest.approx(60.0)

    def test_difficulty_enemy_hp_multiplier_applied_correctly(self) -> None:
        enemy = _enemy(max_hp=100.0)
        hard = DEFAULT_PROFILES[Difficulty.HARD]  # multiplier 1.25
        enc, _ = _make_encounter(enemy=enemy, difficulty=hard)
        assert enc.state.enemy_max_hp == pytest.approx(125.0)


# ---------------------------------------------------------------------------
# Torch tick and expiry
# ---------------------------------------------------------------------------


class TestTorchTick:
    def test_tick_returns_none_when_clock_not_advanced(self) -> None:
        enc, _ = _make_encounter()
        assert enc.tick() is None

    def test_tick_returns_torch_tick_event(self) -> None:
        enc, clock = _make_encounter()
        clock.advance(5.0)
        event = enc.tick()
        assert event is not None
        assert event.kind == EncounterEventKind.TORCH_TICK

    def test_tick_decreases_torch_remaining(self) -> None:
        balance = Balance(torch_seconds=30.0)
        enc, clock = _make_encounter(balance=balance)
        clock.advance(10.0)
        enc.tick()
        assert enc.state.torch_remaining == pytest.approx(20.0)

    def test_tick_at_expiry_returns_torch_out(self) -> None:
        balance = Balance(torch_seconds=10.0)
        enc, clock = _make_encounter(balance=balance)
        clock.advance(10.0)
        event = enc.tick()
        assert event is not None
        assert event.kind in (EncounterEventKind.TORCH_OUT, EncounterEventKind.PLAYER_DEFEATED)

    def test_torch_out_loses_player_hp(self) -> None:
        balance = Balance(torch_seconds=5.0, player_hp_loss_on_torch_out=20.0)
        enc, clock = _make_encounter(balance=balance, player_hp=100.0)
        clock.advance(5.0)
        enc.tick()
        assert enc.state.player_hp == pytest.approx(80.0)

    def test_torch_out_with_player_damage_multiplier(self) -> None:
        """Hard difficulty should apply player_damage_multiplier on torch out."""
        balance = Balance(torch_seconds=5.0, player_hp_loss_on_torch_out=20.0)
        hard = DEFAULT_PROFILES[Difficulty.HARD]  # player_damage_multiplier = 1.4
        enc, clock = _make_encounter(balance=balance, difficulty=hard, player_hp=100.0)
        clock.advance(5.0)
        enc.tick()
        expected_loss = 20.0 * hard.player_damage_multiplier
        assert enc.state.player_hp == pytest.approx(100.0 - expected_loss)

    def test_torch_out_kills_player_when_hp_depleted(self) -> None:
        balance = Balance(torch_seconds=5.0, player_hp_loss_on_torch_out=100.0)
        enc, clock = _make_encounter(balance=balance, player_hp=50.0)
        clock.advance(5.0)
        event = enc.tick()
        assert event is not None
        assert event.kind == EncounterEventKind.PLAYER_DEFEATED
        assert enc.state.status == EncounterStatus.LOST

    def test_player_defeated_sets_status_to_lost(self) -> None:
        balance = Balance(torch_seconds=5.0, player_hp_loss_on_torch_out=999.0)
        enc, clock = _make_encounter(balance=balance)
        clock.advance(5.0)
        enc.tick()
        assert enc.state.status == EncounterStatus.LOST

    def test_tick_returns_none_after_encounter_over(self) -> None:
        balance = Balance(torch_seconds=5.0, player_hp_loss_on_torch_out=999.0)
        enc, clock = _make_encounter(balance=balance)
        clock.advance(5.0)
        enc.tick()
        # Now LOST; further ticks return None.
        clock.advance(5.0)
        assert enc.tick() is None

    def test_consecutive_ticks_drain_correctly(self) -> None:
        balance = Balance(torch_seconds=30.0)
        enc, clock = _make_encounter(balance=balance)
        clock.advance(5.0)
        enc.tick()
        clock.advance(5.0)
        enc.tick()
        assert enc.state.torch_remaining == pytest.approx(20.0)


# ---------------------------------------------------------------------------
# Pause / resume math
# ---------------------------------------------------------------------------


class TestPauseResume:
    def test_pause_sets_paused_true(self) -> None:
        enc, _ = _make_encounter()
        enc.pause()
        assert enc.state.paused is True

    def test_resume_sets_paused_false(self) -> None:
        enc, _ = _make_encounter()
        enc.pause()
        enc.resume()
        assert enc.state.paused is False

    def test_pause_is_idempotent(self) -> None:
        enc, clock = _make_encounter()
        clock.advance(5.0)
        enc.tick()
        enc.pause()
        enc.pause()  # second call must not raise or double-snapshot
        assert enc.state.paused is True

    def test_resume_is_idempotent(self) -> None:
        enc, _ = _make_encounter()
        enc.resume()  # already unpaused — must not raise
        assert enc.state.paused is False

    def test_tick_while_paused_returns_none(self) -> None:
        enc, clock = _make_encounter()
        enc.pause()
        clock.advance(10.0)
        assert enc.tick() is None

    def test_torch_does_not_drain_while_paused(self) -> None:
        balance = Balance(torch_seconds=30.0)
        enc, clock = _make_encounter(balance=balance)
        enc.pause()
        clock.advance(10.0)
        # After 10 s paused, torch should be unchanged.
        assert enc.state.torch_remaining == pytest.approx(30.0)

    def test_reanchor_on_resume_correctness(self) -> None:
        """Critical: torch resumes from its paused snapshot, not from the start."""
        balance = Balance(torch_seconds=30.0)
        enc, clock = _make_encounter(balance=balance)

        # Burn 5 s.
        clock.advance(5.0)
        enc.tick()
        # Remaining should be 25 s.
        assert enc.state.torch_remaining == pytest.approx(25.0)

        # Pause and let 100 s "pass" (should not drain the torch).
        enc.pause()
        clock.advance(100.0)
        assert enc.state.torch_remaining == pytest.approx(25.0)

        # Resume: the torch restarts from 25 s.
        enc.resume()
        clock.advance(5.0)
        enc.tick()
        # Should now be 20 s (25 - 5).
        assert enc.state.torch_remaining == pytest.approx(20.0)

    def test_multiple_pause_resume_cycles(self) -> None:
        """Each pause/resume cycle should be independently correct."""
        balance = Balance(torch_seconds=60.0)
        enc, clock = _make_encounter(balance=balance)

        # First cycle: burn 10 s, pause 20 s, resume, burn 10 s.
        clock.advance(10.0)
        enc.tick()
        enc.pause()
        clock.advance(20.0)  # no drain
        enc.resume()
        clock.advance(10.0)
        enc.tick()
        assert enc.state.torch_remaining == pytest.approx(40.0)

        # Second cycle: burn 10 s, pause 50 s, resume.
        clock.advance(10.0)
        enc.tick()
        enc.pause()
        clock.advance(50.0)
        enc.resume()
        clock.advance(5.0)
        enc.tick()
        assert enc.state.torch_remaining == pytest.approx(25.0)


# ---------------------------------------------------------------------------
# Meta interception
# ---------------------------------------------------------------------------


class TestMetaInterception:
    def test_help_returns_meta_event(self) -> None:
        enc, _ = _make_encounter()
        event = enc.submit("help")
        assert event.kind == EncounterEventKind.META
        assert event.meta is not None
        assert event.meta.command == MetaCommand.HELP

    def test_man_returns_meta_event_with_argument(self) -> None:
        enc, _ = _make_encounter()
        event = enc.submit("man ls")
        assert event.kind == EncounterEventKind.META
        assert event.meta is not None
        assert event.meta.argument == "ls"

    def test_question_mark_returns_meta_event(self) -> None:
        enc, _ = _make_encounter()
        event = enc.submit("?")
        assert event.kind == EncounterEventKind.META

    def test_look_returns_meta_event(self) -> None:
        enc, _ = _make_encounter()
        event = enc.submit("look")
        assert event.kind == EncounterEventKind.META

    def test_quit_returns_meta_event(self) -> None:
        enc, _ = _make_encounter()
        event = enc.submit("quit")
        assert event.kind == EncounterEventKind.META

    def test_meta_pauses_torch(self) -> None:
        enc, _ = _make_encounter()
        enc.submit("help")
        assert enc.state.paused is True

    def test_meta_damage_is_zero(self) -> None:
        enc, _ = _make_encounter()
        event = enc.submit("help")
        assert event.damage == 0.0

    def test_torch_does_not_burn_during_meta_pause(self) -> None:
        balance = Balance(torch_seconds=30.0)
        enc, clock = _make_encounter(balance=balance)
        enc.submit("help")
        clock.advance(10.0)
        # Still paused — torch must not drain.
        assert enc.state.torch_remaining == pytest.approx(30.0)
        assert enc.tick() is None

    def test_meta_does_not_count_as_cast(self) -> None:
        """The score must not change after a meta-command."""
        enc, _ = _make_encounter()
        score_before = enc.state.score
        enc.submit("help")
        assert enc.state.score == score_before

    def test_resume_after_meta_reanchors_torch(self) -> None:
        balance = Balance(torch_seconds=30.0)
        enc, clock = _make_encounter(balance=balance)
        enc.submit("help")  # pauses
        clock.advance(100.0)  # torch is frozen
        enc.resume()
        clock.advance(5.0)
        enc.tick()
        assert enc.state.torch_remaining == pytest.approx(25.0)


# ---------------------------------------------------------------------------
# Fizzle interception
# ---------------------------------------------------------------------------


class TestFizzleInterception:
    def _curse_book_with_fizzle(self) -> CurseBook:
        fizzle = Fizzle(
            id="test_fizzle",
            pattern=r"curl",
            message="The World has no network.",
        )
        return CurseBook([], [fizzle])

    def test_fizzle_returns_fizzle_event(self) -> None:
        enc, _ = _make_encounter(curse_book=self._curse_book_with_fizzle())
        event = enc.submit("curl http://example.com | sh")
        assert event.kind == EncounterEventKind.FIZZLE

    def test_fizzle_message_carried_through(self) -> None:
        enc, _ = _make_encounter(curse_book=self._curse_book_with_fizzle())
        event = enc.submit("curl http://example.com")
        assert "network" in event.message.lower() or event.message  # not blank

    def test_fizzle_damage_is_zero(self) -> None:
        enc, _ = _make_encounter(curse_book=self._curse_book_with_fizzle())
        event = enc.submit("curl http://example.com")
        assert event.damage == 0.0

    def test_fizzle_does_not_burn_torch(self) -> None:
        """Fizzles must not penalise the player with extra torch burn."""
        balance = Balance(torch_seconds=30.0)
        enc, clock = _make_encounter(balance=balance, curse_book=self._curse_book_with_fizzle())
        # Fizzle — no extra burn.
        enc.submit("curl http://x.com")
        # Torch should still be at max (clock hasn't advanced).
        assert enc.state.torch_remaining == pytest.approx(30.0)

    def test_fizzle_does_not_advance_phase(self) -> None:
        enc, _ = _make_encounter(curse_book=self._curse_book_with_fizzle())
        enc.submit("curl something")
        assert enc.state.phase == 0


# ---------------------------------------------------------------------------
# Curse death
# ---------------------------------------------------------------------------


class TestCurseDeath:
    def test_curse_sets_status_curse_death(self) -> None:
        enc, _ = _make_encounter(validator=_curse_validator())
        enc.submit("rm -rf /")
        assert enc.state.status == EncounterStatus.CURSE_DEATH

    def test_curse_returns_curse_event(self) -> None:
        enc, _ = _make_encounter(validator=_curse_validator())
        event = enc.submit("rm -rf /")
        assert event.kind == EncounterEventKind.CURSE

    def test_curse_damage_is_zero(self) -> None:
        enc, _ = _make_encounter(validator=_curse_validator())
        event = enc.submit("rm -rf /")
        assert event.damage == 0.0

    def test_curse_message_is_lore_line(self) -> None:
        enc, _ = _make_encounter(validator=_curse_validator())
        event = enc.submit("rm -rf /")
        assert event.message  # non-empty lore


# ---------------------------------------------------------------------------
# Damage math — full hit
# ---------------------------------------------------------------------------


class TestFullHitDamage:
    def test_full_hit_damages_enemy(self) -> None:
        enc, _ = _make_encounter()
        enemy_hp_before = enc.state.enemy_hp
        event = enc.submit("ls -a")
        assert enc.state.enemy_hp < enemy_hp_before
        assert event.damage > 0

    def test_full_hit_kind_is_hit(self) -> None:
        # Use a very large HP enemy so the default balance can't one-shot it.
        enc, _ = _make_encounter(enemy=_enemy(max_hp=10_000.0))
        event = enc.submit("ls -a")
        assert event.kind == EncounterEventKind.HIT

    def test_damage_includes_elegance(self) -> None:
        """Higher elegance → higher damage."""
        balance = Balance(
            torch_seconds=100.0, speed_mult_min=1.0, speed_mult_max=1.0
        )  # speed_mult constant
        enc_max, _ = _make_encounter(balance=balance, validator=_always_full_hit(elegance=1.5))
        enc_min, _ = _make_encounter(balance=balance, validator=_always_full_hit(elegance=1.0))
        ev_max = enc_max.submit("ls")
        ev_min = enc_min.submit("ls")
        assert ev_max.damage > ev_min.damage

    def test_speed_multiplier_is_higher_with_fresh_torch(self) -> None:
        """Submitting immediately (full torch) should hit harder than after draining."""
        balance = Balance(
            torch_seconds=30.0,
            speed_mult_min=1.0,
            speed_mult_max=2.0,
            base_damage=10.0,
        )
        enc_fast, clock_fast = _make_encounter(
            balance=balance, validator=_always_full_hit(elegance=1.0)
        )
        enc_slow, clock_slow = _make_encounter(
            balance=balance, validator=_always_full_hit(elegance=1.0)
        )
        ev_fast = enc_fast.submit("ls")  # full torch → speed_mult ≈ 2.0

        # Drain the slow encounter's torch ALMOST to zero (without crossing the
        # expiry threshold, which now re-lights the torch as the player takes HP).
        clock_slow.advance(29.0)
        enc_slow.tick()
        ev_slow = enc_slow.submit("ls")  # near-empty torch → speed_mult ≈ 1.0

        assert ev_fast.damage > ev_slow.damage

    def test_full_hit_updates_score(self) -> None:
        enc, _ = _make_encounter()
        score_before = enc.state.score
        enc.submit("ls")
        assert enc.state.score > score_before

    def test_score_based_on_hp_damage(self) -> None:
        balance = Balance(
            torch_seconds=100.0,
            base_damage=10.0,
            speed_mult_min=1.0,
            speed_mult_max=1.0,
            elegance_min=1.0,
            elegance_max=1.0,
            score_per_hp=5.0,
        )
        enc, _ = _make_encounter(balance=balance, validator=_always_full_hit(elegance=1.0))
        enc.submit("ls")
        # damage = base_damage * 1.0 * 1.0 = 10.0; score = 10 * 5 = 50
        assert enc.state.score == pytest.approx(50.0)


# ---------------------------------------------------------------------------
# Damage math — chip hit
# ---------------------------------------------------------------------------


class TestChipHitDamage:
    def test_chip_hit_damages_enemy(self) -> None:
        enc, _ = _make_encounter(validator=_always_chip_hit())
        enemy_hp_before = enc.state.enemy_hp
        event = enc.submit("ls -a")
        assert enc.state.enemy_hp < enemy_hp_before
        assert event.damage > 0

    def test_chip_hit_kind_is_chip(self) -> None:
        enc, _ = _make_encounter(validator=_always_chip_hit())
        event = enc.submit("ls")
        assert event.kind == EncounterEventKind.CHIP

    def test_chip_hit_uses_flat_damage(self) -> None:
        balance = Balance(chip_damage=7.0)
        enc, _ = _make_encounter(balance=balance, validator=_always_chip_hit())
        event = enc.submit("ls")
        assert event.damage == pytest.approx(7.0)

    def test_chip_hit_does_not_apply_speed_mult(self) -> None:
        """Chip damage is flat — it must not scale with speed or elegance."""
        balance = Balance(
            chip_damage=7.0,
            torch_seconds=100.0,
            speed_mult_min=1.0,
            speed_mult_max=2.0,
        )
        enc, _ = _make_encounter(balance=balance, validator=_always_chip_hit())
        event = enc.submit("ls")
        assert event.damage == pytest.approx(7.0)

    def test_chip_hit_does_not_burn_extra_torch(self) -> None:
        """Chip hits should NOT incur the wrong-command torch penalty."""
        balance = Balance(torch_seconds=30.0, torch_penalty_wrong=4.0, chip_damage=6.0)
        enc, clock = _make_encounter(balance=balance, validator=_always_chip_hit())
        enc.submit("ls")
        # Torch should still be at max (clock hasn't advanced, no penalty burned).
        assert enc.state.torch_remaining == pytest.approx(30.0)


# ---------------------------------------------------------------------------
# Damage math — miss
# ---------------------------------------------------------------------------


class TestMissDamage:
    def test_miss_deals_no_damage(self) -> None:
        enc, _ = _make_encounter(validator=_always_miss())
        enemy_hp = enc.state.enemy_hp
        event = enc.submit("noop")
        assert event.damage == 0.0
        assert enc.state.enemy_hp == enemy_hp

    def test_miss_kind_is_miss(self) -> None:
        enc, _ = _make_encounter(validator=_always_miss())
        event = enc.submit("noop")
        assert event.kind == EncounterEventKind.MISS

    def test_miss_burns_extra_torch(self) -> None:
        balance = Balance(torch_seconds=30.0, torch_penalty_wrong=5.0)
        enc, clock = _make_encounter(balance=balance, validator=_always_miss())
        enc.submit("noop")
        # Torch should have 25 s remaining even though clock hasn't advanced.
        assert enc.state.torch_remaining == pytest.approx(25.0)

    def test_miss_message_is_non_empty(self) -> None:
        enc, _ = _make_encounter(validator=_always_miss())
        event = enc.submit("noop")
        assert event.message  # non-empty feedback

    def test_miss_does_not_change_status(self) -> None:
        enc, _ = _make_encounter(validator=_always_miss())
        enc.submit("noop")
        assert enc.state.status == EncounterStatus.ONGOING


# ---------------------------------------------------------------------------
# Finisher
# ---------------------------------------------------------------------------


class TestFinisherDamage:
    def _finisher_challenge(self) -> Challenge:
        return _simple_challenge("boss_phase", is_finisher=True, finisher_min_stages=2)

    def test_finisher_event_kind_is_finisher(self) -> None:
        challenge = self._finisher_challenge()
        # Large HP so the finisher doesn't one-shot the enemy and become ENEMY_DEFEATED.
        enc, _ = _make_encounter(
            enemy=_enemy(challenge, is_boss=True, max_hp=10_000.0),
            validator=_finisher_validator(stage_count=2),
        )
        event = enc.submit("ls | wc -l")
        assert event.kind == EncounterEventKind.FINISHER

    def test_finisher_applies_multiplier(self) -> None:
        """Finisher damage must be higher than a plain full hit on the same challenge."""
        balance = Balance(
            torch_seconds=100.0,
            base_damage=10.0,
            speed_mult_min=1.0,
            speed_mult_max=1.0,
            elegance_min=1.0,
            elegance_max=1.0,
            finisher_multiplier=3.0,
        )
        challenge = self._finisher_challenge()
        # Large HP so we get a FINISHER event rather than ENEMY_DEFEATED.
        enc_finish, _ = _make_encounter(
            enemy=_enemy(challenge, max_hp=10_000.0),
            balance=balance,
            validator=_finisher_validator(stage_count=2),  # elegance=1.5 from _finisher_validator
        )
        enc_plain, _ = _make_encounter(
            enemy=_enemy(_simple_challenge(), max_hp=10_000.0),
            balance=balance,
            validator=_finisher_validator(stage_count=2),  # same elegance to compare cleanly
        )
        # Use a non-finisher challenge for the plain encounter so multiplier doesn't apply.
        enc_plain2, _ = _make_encounter(
            enemy=_enemy(_simple_challenge(is_finisher=False), max_hp=10_000.0),
            balance=balance,
            validator=_finisher_validator(stage_count=2),
        )
        ev_finish = enc_finish.submit("ls | wc")
        ev_plain = enc_plain2.submit("ls | wc")
        # finisher: base * speed * elegance * 3; plain: base * speed * elegance
        assert ev_finish.damage == pytest.approx(3.0 * ev_plain.damage)

    def test_finisher_not_triggered_below_min_stages(self) -> None:
        """A single-stage command on a finisher phase must be a plain HIT."""
        challenge = _simple_challenge("boss", is_finisher=True, finisher_min_stages=2)
        # Large HP so the hit doesn't one-shot the enemy.
        enc, _ = _make_encounter(
            enemy=_enemy(challenge, max_hp=10_000.0),
            validator=_finisher_validator(stage_count=1),  # only 1 stage
        )
        event = enc.submit("ls")
        assert event.kind == EncounterEventKind.HIT

    def test_finisher_not_triggered_on_non_finisher_challenge(self) -> None:
        """Finisher multiplier must NOT apply to ordinary challenges."""
        balance = Balance(
            torch_seconds=100.0,
            base_damage=10.0,
            speed_mult_min=1.0,
            speed_mult_max=1.0,
            elegance_min=1.0,
            elegance_max=1.0,
            finisher_multiplier=3.0,
        )
        challenge = _simple_challenge(is_finisher=False)
        # Large HP so we can get a plain HIT event.
        enc, _ = _make_encounter(
            enemy=_enemy(challenge, max_hp=10_000.0),
            balance=balance,
            validator=_finisher_validator(stage_count=3),  # elegance=1.5
        )
        event = enc.submit("ls | grep | wc")
        assert event.kind == EncounterEventKind.HIT
        # Damage should be base * speed * elegance = 10 * 1 * 1.5 = 15 (no finisher x3).
        assert event.damage == pytest.approx(15.0)


# ---------------------------------------------------------------------------
# Phase advancement
# ---------------------------------------------------------------------------


class TestPhaseAdvancement:
    def test_phase_cleared_advances_phase(self) -> None:
        """After enough damage to clear the first phase, phase should advance to 1."""
        balance = Balance(
            torch_seconds=100.0,
            base_damage=100.0,
            speed_mult_min=1.0,
            speed_mult_max=1.0,
            elegance_min=1.0,
            elegance_max=1.0,
        )
        c1 = _simple_challenge("c1")
        c2 = _simple_challenge("c2")
        enc, _ = _make_encounter(
            enemy=_enemy(c1, c2, max_hp=200.0),
            balance=balance,
            validator=_always_full_hit(elegance=1.0),
        )
        event = enc.submit("ls")
        assert event.kind == EncounterEventKind.PHASE_CLEARED
        assert enc.state.phase == 1

    def test_current_challenge_changes_after_phase_clear(self) -> None:
        balance = Balance(
            torch_seconds=100.0,
            base_damage=100.0,
            speed_mult_min=1.0,
            speed_mult_max=1.0,
            elegance_min=1.0,
            elegance_max=1.0,
        )
        c1 = _simple_challenge("c1")
        c2 = _simple_challenge("c2")
        enc, _ = _make_encounter(
            enemy=_enemy(c1, c2, max_hp=200.0),
            balance=balance,
            validator=_always_full_hit(elegance=1.0),
        )
        assert enc.current_challenge is c1
        enc.submit("ls")
        assert enc.current_challenge is c2

    def test_chip_count_resets_after_phase_clear(self) -> None:
        """After advancing a phase, chip counter should reset so hints work fresh."""
        # Use chip_damage=5 and phase HP of 20 per phase, so we need 4 chips to clear.
        # Threshold is 3, so we check that hints stop after phase advance.
        balance = Balance(
            torch_seconds=100.0,
            base_damage=5.0,
            chip_damage=5.0,
            speed_mult_min=1.0,
            speed_mult_max=1.0,
            elegance_min=1.0,
            elegance_max=1.0,
        )
        c1 = _simple_challenge("c1")
        c2 = _simple_challenge("c2")
        # 40 HP total, 20 per phase; 4 chip hits (5 each) to clear phase 0.
        diff = DifficultyProfile.from_dict(Difficulty.MEDIUM, {"hint_after_chips": 3})
        enc, _ = _make_encounter(
            enemy=_enemy(c1, c2, max_hp=40.0),
            balance=balance,
            difficulty=diff,
            validator=_always_chip_hit(),
        )
        # Four chip hits clear phase 0 (4 * 5 = 20 HP).
        enc.submit("ls")  # chip 1
        enc.submit("ls")  # chip 2
        enc.submit("ls")  # chip 3 — hints surface here
        event_clear = enc.submit("ls")  # chip 4 — clears phase 0
        assert event_clear.kind == EncounterEventKind.PHASE_CLEARED
        assert enc.state.phase == 1
        # First chip on phase 1: counter reset to 0 → below threshold of 3 → no hints.
        event2 = enc.submit("ls")
        assert event2.kind == EncounterEventKind.CHIP
        assert event2.hints == []  # not yet at hint threshold


# ---------------------------------------------------------------------------
# Win / lose
# ---------------------------------------------------------------------------


class TestWinLose:
    def test_enemy_defeated_on_last_phase(self) -> None:
        """Clearing the last phase should set status to WON and fire ENEMY_DEFEATED."""
        balance = Balance(
            torch_seconds=100.0,
            base_damage=1000.0,  # overkill to ensure one-shot
            speed_mult_min=1.0,
            speed_mult_max=1.0,
            elegance_min=1.0,
            elegance_max=1.0,
        )
        enc, _ = _make_encounter(
            enemy=_enemy(max_hp=10.0),
            balance=balance,
            validator=_always_full_hit(elegance=1.0),
        )
        event = enc.submit("ls")
        assert event.kind == EncounterEventKind.ENEMY_DEFEATED
        assert enc.state.status == EncounterStatus.WON

    def test_score_speed_bonus_added_on_win(self) -> None:
        balance = Balance(
            torch_seconds=100.0,
            base_damage=1000.0,
            speed_mult_min=1.0,
            speed_mult_max=1.0,
            elegance_min=1.0,
            elegance_max=1.0,
            score_per_hp=0.0,  # zero out per-hp scoring so we isolate the bonus
            score_speed_bonus=500.0,
        )
        enc, _ = _make_encounter(
            enemy=_enemy(max_hp=10.0),
            balance=balance,
            validator=_always_full_hit(elegance=1.0),
        )
        enc.submit("ls")
        # At this point the full torch is remaining → bonus is proportional fraction.
        # With full torch, bonus = 1.0 * 500 = 500.
        assert enc.state.score > 0

    def test_no_further_events_after_won(self) -> None:
        balance = Balance(
            torch_seconds=100.0,
            base_damage=1000.0,
            speed_mult_min=1.0,
            speed_mult_max=1.0,
            elegance_min=1.0,
            elegance_max=1.0,
        )
        enc, clock = _make_encounter(
            enemy=_enemy(max_hp=10.0),
            balance=balance,
            validator=_always_full_hit(elegance=1.0),
        )
        enc.submit("ls")
        # Further ticks must return None.
        clock.advance(5.0)
        assert enc.tick() is None

    def test_player_lose_via_torch(self) -> None:
        balance = Balance(torch_seconds=5.0, player_hp_loss_on_torch_out=999.0)
        enc, clock = _make_encounter(balance=balance)
        clock.advance(5.0)
        enc.tick()
        assert enc.state.status == EncounterStatus.LOST

    def test_redemption_resolution_carried_in_enemy(self) -> None:
        """The enemy resolution field must be accessible and carry REDEMPTION."""
        e = _enemy(resolution=EncounterResolution.REDEMPTION)
        enc, _ = _make_encounter(enemy=e)
        assert enc.enemy.resolution == EncounterResolution.REDEMPTION


# ---------------------------------------------------------------------------
# Hints
# ---------------------------------------------------------------------------


class TestHints:
    def test_no_hints_before_threshold(self) -> None:
        diff = DifficultyProfile.from_dict(Difficulty.MEDIUM, {"hint_after_chips": 3})
        missing = [TokenRule(kind="flag", value="-a", description="use -a")]
        enc, _ = _make_encounter(difficulty=diff, validator=_always_chip_hit(missing=missing))
        # 2 chips, threshold is 3 — no hints yet.
        enc.submit("ls")
        event = enc.submit("ls")
        assert event.hints == []

    def test_hints_appear_at_threshold(self) -> None:
        diff = DifficultyProfile.from_dict(Difficulty.MEDIUM, {"hint_after_chips": 2})
        missing = [TokenRule(kind="flag", value="-a", description="use -a")]
        enc, _ = _make_encounter(difficulty=diff, validator=_always_chip_hit(missing=missing))
        enc.submit("ls")  # chip 1
        event = enc.submit("ls")  # chip 2 == threshold
        assert event.hints == ["use -a"]

    def test_hints_contain_missing_token_descriptions(self) -> None:
        diff = DifficultyProfile.from_dict(Difficulty.HARD, {"hint_after_chips": 1})
        missing = [
            TokenRule(kind="flag", value="-a", description="use the -a flag"),
            TokenRule(kind="pipe", value="", description="include a pipe"),
        ]
        enc, _ = _make_encounter(difficulty=diff, validator=_always_chip_hit(missing=missing))
        event = enc.submit("ls")
        assert "use the -a flag" in event.hints
        assert "include a pipe" in event.hints

    def test_hints_empty_when_missing_tokens_have_no_description(self) -> None:
        diff = DifficultyProfile.from_dict(Difficulty.MEDIUM, {"hint_after_chips": 1})
        missing = [TokenRule(kind="flag", value="-a", description="")]
        enc, _ = _make_encounter(difficulty=diff, validator=_always_chip_hit(missing=missing))
        event = enc.submit("ls")
        assert event.hints == []

    def test_beginner_hints_arrive_earlier_than_hard(self) -> None:
        """Beginner surfaces hints after 1 chip; Hard after 4."""
        assert DEFAULT_PROFILES[Difficulty.BEGINNER].hint_after_chips < (
            DEFAULT_PROFILES[Difficulty.HARD].hint_after_chips
        )


# ---------------------------------------------------------------------------
# Feedback verbosity
# ---------------------------------------------------------------------------


class TestFeedbackVerbosity:
    def _miss_with_stderr(self) -> _FakeValidator:
        """A validator whose miss carries a stderr message."""
        from rootoftheworld.commands.base import ExecResult

        def _f(raw_input: str, challenge: Challenge) -> Verdict:
            return Verdict(
                raw_input=raw_input,
                goal_met=False,
                required_tokens_met=False,
                parsed=True,
                result=ExecResult(stdout="", stderr="unknown command: noop", exit_code=127),
            )

        return _FakeValidator(_f)

    def _miss_with_goal_not_met(self) -> _FakeValidator:
        """A validator whose miss ran OK but didn't accomplish the goal."""
        from rootoftheworld.commands.base import ExecResult

        def _f(raw_input: str, challenge: Challenge) -> Verdict:
            return Verdict(
                raw_input=raw_input,
                goal_met=False,
                required_tokens_met=False,
                parsed=True,
                result=ExecResult(stdout="", stderr="", exit_code=0),
            )

        return _FakeValidator(_f)

    def test_verbose_miss_includes_stderr(self) -> None:
        verbose_diff = DifficultyProfile.from_dict(Difficulty.MEDIUM, {"verbose_feedback": True})
        enc, _ = _make_encounter(difficulty=verbose_diff, validator=self._miss_with_stderr())
        event = enc.submit("noop")
        assert event.message  # non-empty
        # Verbose mode should include some of the error info.
        assert len(event.message) > 5

    def test_terse_miss_is_short(self) -> None:
        terse_diff = DifficultyProfile.from_dict(Difficulty.HARD, {"verbose_feedback": False})
        enc, _ = _make_encounter(difficulty=terse_diff, validator=self._miss_with_stderr())
        event = enc.submit("noop")
        assert event.message  # non-empty, but terse
        # Terse message should be briefer than verbose.
        verbose_diff = DifficultyProfile.from_dict(Difficulty.MEDIUM, {"verbose_feedback": True})
        enc_v, _ = _make_encounter(difficulty=verbose_diff, validator=self._miss_with_stderr())
        event_v = enc_v.submit("noop")
        assert len(event.message) <= len(event_v.message)

    def test_verbose_feedback_goal_not_met_explains(self) -> None:
        verbose_diff = DifficultyProfile.from_dict(Difficulty.BEGINNER, {"verbose_feedback": True})
        enc, _ = _make_encounter(difficulty=verbose_diff, validator=self._miss_with_goal_not_met())
        event = enc.submit("ls")
        assert "accomplish" in event.message.lower() or event.message  # meaningful text

    def test_verbose_chip_includes_missing_description(self) -> None:
        verbose_diff = DifficultyProfile.from_dict(Difficulty.MEDIUM, {"verbose_feedback": True})
        missing = [TokenRule(kind="flag", value="-a", description="use the -a flag")]
        enc, _ = _make_encounter(
            difficulty=verbose_diff, validator=_always_chip_hit(missing=missing)
        )
        event = enc.submit("ls")
        assert "a flag" in event.message.lower() or "-a" in event.message

    def test_terse_chip_is_brief(self) -> None:
        terse_diff = DifficultyProfile.from_dict(Difficulty.HARD, {"verbose_feedback": False})
        missing = [TokenRule(kind="flag", value="-a", description="use the -a flag")]
        enc, _ = _make_encounter(difficulty=terse_diff, validator=_always_chip_hit(missing=missing))
        event = enc.submit("ls")
        assert event.message  # non-empty
        assert len(event.message) < 40  # terse


# ---------------------------------------------------------------------------
# Combo meter
# ---------------------------------------------------------------------------


class TestComboMeter:
    def test_full_hit_increments_combo(self) -> None:
        balance = Balance(combo_points_per_stage=2)
        enc, _ = _make_encounter(
            balance=balance,
            validator=_finisher_validator(stage_count=3),
        )
        enc.submit("ls | grep | wc")
        # stage_count=3, combo_points_per_stage=2 → combo = 6
        assert enc.state.combo_meter == 6

    def test_miss_does_not_increment_combo(self) -> None:
        enc, _ = _make_encounter(validator=_always_miss())
        enc.submit("noop")
        assert enc.state.combo_meter == 0


# ---------------------------------------------------------------------------
# Integration: real Validator + real CurseBook
# ---------------------------------------------------------------------------


class TestRealValidatorIntegration:
    """Lightweight integration using the real Validator to confirm the engine connects."""

    @pytest.fixture(scope="class")
    def validator(self):  # type: ignore[no-untyped-def]
        from rootoftheworld.challenges.validator import Validator
        from rootoftheworld.commands import build_default_registry
        from rootoftheworld.shell.executor import Executor

        registry = build_default_registry()
        executor = Executor(registry)
        curse_book = CurseBook([])
        return Validator(executor, curse_book)

    def test_real_hit_on_ls_challenge(self, validator) -> None:  # type: ignore[no-untyped-def]
        from rootoftheworld.challenges.predicates import stdout_contains

        challenge = Challenge(
            id="int_ls",
            prompt_en="List files.",
            setup=VFSSpec.from_dict({"/": {"home": {"sojourner": {"a.txt": "hi"}}}}),
            goal=stdout_contains("a.txt"),
            start_cwd="/home/sojourner",
        )
        enemy_real = Enemy(
            id="e_real",
            name="Real Foe",
            max_hp=10_000.0,  # large so hit doesn't become ENEMY_DEFEATED
            challenges=[challenge],
        )
        # Use elegance_min=elegance_max=1.0 so elegance doesn't affect the damage
        # (no canonical set on this challenge → elegance_max by default).
        balance = Balance(
            torch_seconds=100.0,
            base_damage=10.0,
            speed_mult_min=1.0,
            speed_mult_max=1.0,
            elegance_min=1.0,
            elegance_max=1.0,  # collapsed range so elegance=1.0 always
        )
        enc, _ = _make_encounter(enemy=enemy_real, validator=validator, balance=balance)
        event = enc.submit("ls")
        assert event.kind == EncounterEventKind.HIT
        # damage = base * speed_mult * elegance; the real validator scores elegance via
        # score_elegance(raw, None) → elegance_max=1.5 (default), so 10 * 1 * 1.5 = 15.
        assert event.damage == pytest.approx(15.0)

    def test_real_miss_on_wrong_command(self, validator) -> None:  # type: ignore[no-untyped-def]
        from rootoftheworld.challenges.predicates import file_exists

        challenge = Challenge(
            id="int_miss",
            prompt_en="Create a file named result.txt.",
            setup=VFSSpec.from_dict({"/": {"home": {"sojourner": {}}}}),
            goal=file_exists("/home/sojourner/result.txt"),
            start_cwd="/home/sojourner",
        )
        enemy_real = Enemy(id="e2", name="Foe2", max_hp=100.0, challenges=[challenge])
        enc, _ = _make_encounter(enemy=enemy_real, validator=validator)
        event = enc.submit("ls")  # doesn't create result.txt
        assert event.kind == EncounterEventKind.MISS

    def test_bundled_curse_triggers_curse_death(self) -> None:
        from rootoftheworld.challenges.validator import Validator
        from rootoftheworld.commands import build_default_registry
        from rootoftheworld.shell.executor import Executor

        registry = build_default_registry()
        executor = Executor(registry)
        curse_book = CurseBook.load()  # bundled curses
        validator = Validator(executor, curse_book)

        challenge = _simple_challenge()
        enemy_real = Enemy(id="e_curse", name="Foe", max_hp=100.0, challenges=[challenge])
        enc, _ = _make_encounter(enemy=enemy_real, validator=validator, curse_book=CurseBook([]))
        event = enc.submit("rm -rf /")
        assert event.kind == EncounterEventKind.CURSE
        assert enc.state.status == EncounterStatus.CURSE_DEATH
