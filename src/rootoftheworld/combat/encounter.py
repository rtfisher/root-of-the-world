"""The headless encounter engine — implemented by the combat-engine agent.

An :class:`Encounter` runs one duel. It is fully deterministic: every flow of time
goes through an injected :class:`Clock`, and any randomness through an injected
:class:`random.Random`. The TUI subscribes to the events it returns; tests drive
``submit``/``tick`` directly and assert on :class:`EncounterState`.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from enum import Enum
from pathlib import PurePosixPath
from typing import Protocol, runtime_checkable

from rootoftheworld.challenges.model import Challenge, Verdict
from rootoftheworld.combat.balance import Balance
from rootoftheworld.combat.clock import Clock
from rootoftheworld.combat.difficulty import DEFAULT_PROFILES, Difficulty, DifficultyProfile
from rootoftheworld.combat.enemy import Enemy
from rootoftheworld.commands.base import ExecContext
from rootoftheworld.curses import CurseBook
from rootoftheworld.meta import MetaInvocation, match_meta


class EncounterStatus(Enum):
    """The lifecycle state of an encounter."""

    ONGOING = "ongoing"
    WON = "won"
    LOST = "lost"
    CURSE_DEATH = "curse_death"


class EncounterEventKind(Enum):
    """What just happened in the encounter — drives presentation."""

    HIT = "hit"
    CHIP = "chip"
    MISS = "miss"
    FINISHER = "finisher"
    CURSE = "curse"
    META = "meta"  # a meta-command (help/?/man/look/quit): no cast, torch paused
    FIZZLE = "fizzle"  # a harmless probe (curl|sh, eval, etc.): no cast, calm one-liner
    TORCH_TICK = "torch_tick"
    TORCH_OUT = "torch_out"
    PHASE_CLEARED = "phase_cleared"
    ENEMY_DEFEATED = "enemy_defeated"
    PLAYER_DEFEATED = "player_defeated"


@dataclass
class EncounterState:
    """An immutable-ish snapshot of the encounter, safe to hand to the UI.

    Attributes:
        enemy_hp: Current enemy hit points.
        enemy_max_hp: Enemy hit points at full health.
        player_hp: Current player hit points.
        player_max_hp: Player hit points at full health.
        torch_remaining: Seconds left on the current encounter's torch.
        torch_max: The torch's full duration in seconds.
        combo_meter: Accumulated combo points (pipeline chaining).
        phase: Index of the active challenge in :attr:`Enemy.challenges`.
        status: The encounter lifecycle state.
        paused: True while a meta-screen is open — the torch does not burn.
        score: Running score for this encounter.
    """

    enemy_hp: float
    enemy_max_hp: float
    player_hp: float
    player_max_hp: float
    torch_remaining: float
    torch_max: float
    combo_meter: int
    phase: int
    status: EncounterStatus
    paused: bool = False
    score: float = 0.0


@dataclass
class EncounterEvent:
    """The result of a :meth:`Encounter.submit` or :meth:`Encounter.tick` call.

    Attributes:
        kind: What happened.
        damage: Damage dealt to the enemy (0 for misses / non-attack events).
        message: Human-readable text for the UI log. For a ``MISS`` or ``CHIP``
            this is the **brief diagnostic feedback** — what the player did wrong
            (a parse error, an unknown command, a missing flag, a goal not yet
            met). Its detail follows the difficulty's ``verbose_feedback``.
        state: A snapshot of the encounter after the event.
        verdict: The validator verdict (present for submit-driven combat events).
        meta: The recognised meta-command (present only for ``META`` events).
        hints: Optional hint lines surfaced after repeated chip damage.
    """

    kind: EncounterEventKind
    damage: float
    message: str
    state: EncounterState
    verdict: Verdict | None = None
    meta: MetaInvocation | None = None
    hints: list[str] = field(default_factory=list)


class Encounter:
    """One duel between the Sojourner and an enemy.

    Construction does not start the torch; call :meth:`begin` (which reads the
    clock) when the encounter actually starts on screen.
    """

    def __init__(
        self,
        enemy: Enemy,
        validator: ValidatorLike,
        balance: Balance,
        clock: Clock,
        curse_book: CurseBook,
        *,
        difficulty: DifficultyProfile | None = None,
        rng: random.Random | None = None,
        player_hp: float | None = None,
    ) -> None:
        """Create an encounter.

        ``curse_book`` is used for *non-fatal* curse handling — fizzles and
        (after curse-v2-fix) winks; fatal DOOM curses are caught by the
        :class:`Validator`. ``difficulty`` scales the torch, the stakes, and how
        much help the game volunteers; it defaults to the Medium profile.
        ``player_hp`` defaults to ``balance.player_max_hp``.
        """
        self._enemy = enemy
        self._validator = validator
        self._balance = balance
        self._clock = clock
        self._curse_book = curse_book
        self._difficulty = (
            difficulty if difficulty is not None else DEFAULT_PROFILES[Difficulty.MEDIUM]
        )
        self._rng = rng if rng is not None else random.Random()

        # Player state.
        self._player_max_hp = balance.player_max_hp
        self._player_hp = player_hp if player_hp is not None else balance.player_max_hp

        # Enemy state — scale max HP by difficulty, then distribute across phases.
        self._enemy_max_hp = enemy.max_hp * self._difficulty.enemy_hp_multiplier
        self._enemy_hp = self._enemy_max_hp

        # Phase HP shares: each phase owns a proportional slice of the enemy's
        # effective HP. They are tracked as cumulative thresholds.
        phase_count = enemy.phase_count
        self._phase_hp_shares: list[float] = [
            self._enemy_max_hp / phase_count for _ in range(phase_count)
        ]
        # Remaining HP budget in the current phase.
        self._phase_hp_remaining: float = self._phase_hp_shares[0] if phase_count > 0 else 0.0

        # Torch — total duration is scaled by difficulty's torch_multiplier.
        self._torch_max = balance.torch_seconds * self._difficulty.torch_multiplier
        self._torch_remaining: float = self._torch_max

        # Clock anchor: the wall-clock time when the torch was last anchored.
        # Set on begin() (or resume()).
        self._torch_anchor_wall: float | None = None

        # Paused state: when paused, the torch does not consume time.
        self._paused: bool = False

        # Combat state.
        self._phase: int = 0
        self._status: EncounterStatus = EncounterStatus.ONGOING
        self._combo_meter: int = 0
        self._score: float = 0.0

        # Per-phase chip-hit counter (for hint thresholding).
        self._phase_chip_count: int = 0

        # Persistent execution context for the active phase, built by begin()
        # and refreshed by _advance_phase(). Encounters thread the same VFS +
        # process table through every submission in a phase so the shell behaves
        # like a real shell.
        self._ctx: ExecContext | None = None

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------

    @property
    def enemy(self) -> Enemy:
        """The enemy being fought."""
        return self._enemy

    @property
    def state(self) -> EncounterState:
        """The current encounter snapshot."""
        return EncounterState(
            enemy_hp=self._enemy_hp,
            enemy_max_hp=self._enemy_max_hp,
            player_hp=self._player_hp,
            player_max_hp=self._player_max_hp,
            torch_remaining=self._torch_remaining,
            torch_max=self._torch_max,
            combo_meter=self._combo_meter,
            phase=self._phase,
            status=self._status,
            paused=self._paused,
            score=self._score,
        )

    @property
    def current_challenge(self) -> Challenge:
        """The challenge for the active phase."""
        return self._enemy.challenges[self._phase]

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def begin(self) -> None:
        """Start the encounter: light the torch by anchoring it to the clock.

        Also builds the persistent :class:`ExecContext` for the opening phase, so
        VFS + procs persist across submissions within the encounter (a real-shell
        experience and multi-step solutions both work).
        """
        self._torch_anchor_wall = self._clock.now()
        self._torch_remaining = self._torch_max
        self._paused = False
        self._build_phase_context()

    def _build_phase_context(self) -> None:
        """Construct a fresh :class:`ExecContext` from the active phase's setup.

        Called by :meth:`begin` and whenever :meth:`_advance_phase` enters a new
        phase. The same context is reused across submissions inside one phase,
        so mutations from one command are visible to the next.
        """
        challenge = self.current_challenge
        vfs = challenge.setup.build()
        procs = challenge.proc_setup.build()
        procs.sync_into(vfs)
        self._ctx = ExecContext(
            vfs=vfs,
            cwd=PurePosixPath(challenge.start_cwd),
            procs=procs,
        )

    @property
    def exec_context(self) -> ExecContext | None:
        """The live :class:`ExecContext` for the active phase (None before :meth:`begin`).

        Exposed for the UI's tab-completion (it reads ``ctx.vfs`` / ``ctx.cwd``).
        """
        return self._ctx

    def pause(self) -> None:
        """Pause the torch (a meta-screen has opened). Idempotent."""
        if self._paused:
            return
        # Snapshot remaining torch before stopping.
        self._torch_remaining = self._current_torch_remaining()
        self._paused = True

    def resume(self) -> None:
        """Resume the torch after a pause, re-anchoring it to the clock. Idempotent."""
        if not self._paused:
            return
        # Re-anchor so the next tick computes time from right now.
        self._torch_anchor_wall = self._clock.now()
        self._paused = False

    # ------------------------------------------------------------------
    # Core engine methods
    # ------------------------------------------------------------------

    def submit(self, raw_input: str) -> EncounterEvent:
        """Submit a line of input. Returns the resulting :class:`EncounterEvent`.

        A **meta-command** (``help``/``?``/``man``/``look``/``quit`` — see
        :func:`rootoftheworld.meta.match_meta`) is intercepted *before* the shell
        parser: it never touches the VFS, never counts as a cast, and **pauses the
        torch** (the encounter enters ``paused``); the event is ``META`` and
        carries the :class:`MetaInvocation`. Call :meth:`resume` when the
        meta-screen closes.

        Otherwise the command is validated by effect, and damage is applied:
        ``base_damage * speed_mult * elegance_mult`` for a full hit, ``chip_damage``
        for a correct-but-unarmored hit, ``0`` for a miss. A finisher pipeline
        against a finisher phase applies ``finisher_multiplier``. A forbidden curse
        sets status to :attr:`EncounterStatus.CURSE_DEATH`. A ``MISS``/``CHIP``
        event's ``message`` carries brief feedback on what went wrong.
        """
        b = self._balance
        diff = self._difficulty

        # ── Step 1: Meta interception ───────────────────────────────────────
        meta = match_meta(raw_input)
        if meta is not None:
            self.pause()
            return EncounterEvent(
                kind=EncounterEventKind.META,
                damage=0.0,
                message="",
                state=self.state,
                meta=meta,
            )

        # ── Step 2: Fizzle interception ─────────────────────────────────────
        fizzle = self._curse_book.check_fizzle(raw_input)
        if fizzle is not None:
            # No cast scored, no torch burn.
            return EncounterEvent(
                kind=EncounterEventKind.FIZZLE,
                damage=0.0,
                message=fizzle.message,
                state=self.state,
            )

        # ── Step 3: Validate ────────────────────────────────────────────────
        challenge = self.current_challenge
        verdict = self._validator.evaluate(raw_input, challenge, ctx=self._ctx)

        # ── Step 4: Curse death ─────────────────────────────────────────────
        if verdict.is_curse:
            self._status = EncounterStatus.CURSE_DEATH
            return EncounterEvent(
                kind=EncounterEventKind.CURSE,
                damage=0.0,
                message="The World recoils. The curse unmakes you.",
                state=self.state,
                verdict=verdict,
            )

        # ── Step 5: Damage calculation ──────────────────────────────────────
        damage = 0.0
        kind = EncounterEventKind.MISS
        message = ""
        hints: list[str] = []

        if verdict.is_full_hit or verdict.is_chip_hit:
            if verdict.is_chip_hit:
                # Chip hit: flat damage, no speed/elegance multiplier.
                damage = b.chip_damage
                kind = EncounterEventKind.CHIP

                # Track chip count for hint threshold.
                self._phase_chip_count += 1
                if self._phase_chip_count >= diff.hint_after_chips:
                    hints = [
                        rule.description for rule in verdict.missing_tokens if rule.description
                    ]

                message = self._feedback_for_chip(verdict, diff.verbose_feedback)

            else:
                # Full hit: base_damage * speed_mult * elegance.
                speed_mult = self._speed_multiplier()
                damage = b.base_damage * speed_mult * verdict.elegance

                # Finisher check.
                is_finisher = (
                    challenge.is_finisher and verdict.stage_count >= challenge.finisher_min_stages
                )
                if is_finisher:
                    damage *= b.finisher_multiplier
                    kind = EncounterEventKind.FINISHER
                else:
                    kind = EncounterEventKind.HIT

                # Update combo meter.
                self._combo_meter += verdict.stage_count * b.combo_points_per_stage

                # Reset per-phase chip counter on a full hit.
                self._phase_chip_count = 0

            # Score: per HP point of damage dealt (capped at remaining HP).
            actual_damage = min(damage, self._enemy_hp)
            self._score += actual_damage * b.score_per_hp

            # Apply damage to the enemy.
            self._enemy_hp = max(0.0, self._enemy_hp - damage)
            self._phase_hp_remaining = max(0.0, self._phase_hp_remaining - damage)

            # ── Phase advancement / win condition ───────────────────────────
            if self._phase_hp_remaining <= 0:
                phase_cleared = self._advance_phase()
                if phase_cleared:
                    # Enemy fully defeated.
                    speed_bonus = (self._torch_remaining / self._torch_max) * b.score_speed_bonus
                    self._score += speed_bonus
                    self._status = EncounterStatus.WON
                    kind = EncounterEventKind.ENEMY_DEFEATED
                else:
                    kind = EncounterEventKind.PHASE_CLEARED

        else:
            # Miss: burn extra torch time.
            kind = EncounterEventKind.MISS
            self._burn_torch(b.torch_penalty_wrong)
            message = self._feedback_for_miss(verdict, diff.verbose_feedback)

        return EncounterEvent(
            kind=kind,
            damage=damage,
            message=message,
            state=self.state,
            verdict=verdict,
            hints=hints,
        )

    def tick(self) -> EncounterEvent | None:
        """Advance the torch to match the clock.

        Returns a :attr:`EncounterEventKind.TORCH_TICK` event, or ``TORCH_OUT`` /
        ``PLAYER_DEFEATED`` when the torch expires, or ``None`` if nothing changed.
        While the encounter is :meth:`paused`, the torch does not burn.
        """
        if self._status != EncounterStatus.ONGOING:
            return None

        if self._paused:
            # Torch doesn't burn while paused.
            return None

        new_remaining = self._current_torch_remaining()

        if new_remaining == self._torch_remaining:
            # Nothing changed (clock hasn't advanced, or already at 0).
            return None

        # Update the snapshot and re-anchor to now so the next tick measures from here.
        self._torch_remaining = new_remaining
        self._torch_anchor_wall = self._clock.now()

        if self._torch_remaining > 0:
            return EncounterEvent(
                kind=EncounterEventKind.TORCH_TICK,
                damage=0.0,
                message="",
                state=self.state,
            )

        # Torch burned out.
        b = self._balance
        diff = self._difficulty
        hp_loss = b.player_hp_loss_on_torch_out * diff.player_damage_multiplier
        self._player_hp = max(0.0, self._player_hp - hp_loss)

        if self._player_hp <= 0:
            self._status = EncounterStatus.LOST
            return EncounterEvent(
                kind=EncounterEventKind.PLAYER_DEFEATED,
                damage=0.0,
                message="The torch dies. So do you.",
                state=self.state,
            )

        # Re-light the torch for another round so the encounter keeps ticking.
        # Without this the encounter sits in a ONGOING / torch=0 zombie state and
        # the player never reaches PLAYER_DEFEATED — the game appears to hang.
        self._torch_remaining = self._torch_max
        self._torch_anchor_wall = self._clock.now()

        return EncounterEvent(
            kind=EncounterEventKind.TORCH_OUT,
            damage=0.0,
            message="The torch has burned out.",
            state=self.state,
        )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _current_torch_remaining(self) -> float:
        """Compute how many seconds of torch remain, reading the clock.

        While paused, returns the snapshot value unchanged. The result is
        clamped to ``[0, torch_max]``.
        """
        if self._paused or self._torch_anchor_wall is None:
            return self._torch_remaining
        elapsed = self._clock.now() - self._torch_anchor_wall
        remaining = self._torch_remaining - elapsed
        # Re-anchor: subtract only what has elapsed since the last anchor.
        return max(0.0, remaining)

    def _burn_torch(self, seconds: float) -> None:
        """Burn an extra ``seconds`` off the torch (for wrong commands).

        This adjusts the snapshot directly; the next call to ``tick()`` will
        read the updated value.
        """
        # First update remaining to reflect real elapsed time.
        self._torch_remaining = self._current_torch_remaining()
        # Then apply the penalty.
        self._torch_remaining = max(0.0, self._torch_remaining - seconds)
        # Re-anchor: from this point forward, elapsed is measured from now.
        self._torch_anchor_wall = self._clock.now()

    def _speed_multiplier(self) -> float:
        """Return the speed multiplier based on the fraction of torch remaining.

        Linearly interpolates from ``speed_mult_min`` (no torch left) to
        ``speed_mult_max`` (torch completely fresh), clamped to the configured
        range.
        """
        b = self._balance
        if self._torch_max <= 0:
            return b.speed_mult_min
        fraction = max(0.0, min(1.0, self._torch_remaining / self._torch_max))
        return b.speed_mult_min + fraction * (b.speed_mult_max - b.speed_mult_min)

    def _advance_phase(self) -> bool:
        """Move to the next phase. Returns True if the enemy is fully defeated."""
        self._phase += 1
        if self._phase >= self._enemy.phase_count:
            # All phases cleared → enemy defeated.
            self._phase = self._enemy.phase_count - 1  # keep index valid
            return True
        # Set up the new phase — fresh HP budget, hint counter, AND a fresh
        # execution context (the new challenge gets its own setup VFS + procs).
        self._phase_hp_remaining = self._phase_hp_shares[self._phase]
        self._phase_chip_count = 0
        self._build_phase_context()
        return False

    def _feedback_for_miss(self, verdict: Verdict, verbose: bool) -> str:
        """Build a brief feedback message for a miss."""
        if not verdict.parsed:
            error = verdict.parse_error or "parse error"
            if verbose:
                return f"Parse error: {error}"
            return "Syntax error."

        result = verdict.result
        if result is not None and result.exit_code == 127:
            # Command not found.
            if verbose and result.stderr:
                return result.stderr.strip()
            return "Unknown command."

        if result is not None and result.exit_code != 0:
            if verbose and result.stderr:
                return f"The command ran but failed: {result.stderr.strip()}"
            return "The command failed."

        # Ran without error but goal not met.
        return "The command ran but didn't accomplish the task yet."

    def _feedback_for_chip(self, verdict: Verdict, verbose: bool) -> str:
        """Build feedback for a chip hit (goal met, armor rules not satisfied)."""
        if not verdict.missing_tokens:
            return "Correct effect, but the form could be more precise."
        if verbose:
            descs = [rule.description for rule in verdict.missing_tokens if rule.description]
            if descs:
                return "Missing: " + "; ".join(descs) + "."
            return "Missing required tokens."
        return "Close, but not quite."


#: Structural type for the validator dependency — any object exposing
#: ``evaluate(raw_input, challenge) -> Verdict``. The concrete type is
#: :class:`rootoftheworld.challenges.Validator`.
@runtime_checkable
class ValidatorLike(Protocol):
    """Anything exposing ``evaluate(raw_input, challenge, ctx=None) -> Verdict``."""

    def evaluate(
        self,
        raw_input: str,
        challenge: Challenge,
        ctx: ExecContext | None = None,
    ) -> Verdict:
        """Evaluate a submission against a challenge.

        ``ctx`` is the live execution context for cross-submission self-consistency
        (the Encounter passes its persistent context). When ``None`` the validator
        is expected to build a fresh per-attempt context — the legacy path used by
        the per-challenge content-completability tests.
        """
        ...
