"""The challenge validator — implemented by the challenge-engine agent.

The validator is the heart of ARCHITECTURE principle 1: it judges a command by
**effect, not string**. For each submission it:

1. checks the forbidden-curse denylist (before anything is executed);
2. clones the challenge's setup VFS;
3. parses and executes the command via the :class:`Executor`;
4. runs the challenge's goal predicate over the resulting effect;
5. scores the armor (:attr:`Challenge.required_tokens`) and elegance;

and returns a :class:`Verdict`. It must *never* compare ``raw_input`` to an
expected answer string.
"""

from __future__ import annotations

from pathlib import PurePosixPath

from rootoftheworld.challenges.model import Challenge, GoalInput, TokenRule, Verdict
from rootoftheworld.commands.base import ExecContext
from rootoftheworld.curses import CurseBook
from rootoftheworld.shell.executor import Executor
from rootoftheworld.shell.parser import parse, parse_command_list


def _normalise_flags(token: str) -> list[str]:
    """Expand a short-flag bundle into individual single-character flags.

    ``-lah`` becomes ``["-l", "-a", "-h"]``. Long flags (``--all``) are
    returned unchanged. Tokens that are not flags are returned unchanged as a
    single-element list.
    """
    if token.startswith("--"):
        return [token]
    if token.startswith("-") and len(token) > 1:
        # Short flag bundle: e.g. "-lah" → ["-l", "-a", "-h"]
        return ["-" + ch for ch in token[1:]]
    return [token]


def _structural_normal_form(line: str) -> list[list[str]]:
    """Return a structural normal form of ``line`` for elegance comparison.

    Each pipeline stage is represented as a sorted list of tokens where:
    - short-flag bundles are unbundled (``-lah`` → ``-a -h -l``);
    - flags within a stage are sorted;
    - positional arguments and the command name keep their relative order.

    Returns a list-of-lists (one inner list per pipeline stage).
    """
    try:
        pipeline = parse(line)
    except Exception:
        # If parsing fails, return the raw tokens as a single stage.
        return [line.split()]

    result: list[list[str]] = []
    for stage in pipeline.stages:
        expanded: list[str] = []
        for tok in stage.argv:
            expanded.extend(_normalise_flags(tok))

        # Separate the command name from flags and positionals for canonical ordering.
        if not expanded:
            result.append([])
            continue

        command = expanded[0]
        rest = expanded[1:]

        flags = sorted(t for t in rest if t.startswith("-"))
        positionals = [t for t in rest if not t.startswith("-")]

        result.append([command] + flags + positionals)

    return result


def score_elegance(
    raw_input: str,
    canonical: str | None,
    *,
    elegance_min: float = 1.0,
    elegance_max: float = 1.5,
) -> float:
    """Score how idiomatic ``raw_input`` is against the ``canonical`` solution.

    Comparison is structural, not literal: short flags are unbundled and sorted so
    ``ls -lah`` and ``ls -l -a -h`` score equally; redundant tokens and extra
    pipeline stages reduce the score. Returns ``elegance_max`` for a structural match,
    scaling down to ``elegance_min``. Never returns below ``elegance_min``
    (elegance only rewards; it never blocks a hit).
    """
    if canonical is None:
        # No canonical: every correct solution is equally elegant.
        return elegance_max

    player_form = _structural_normal_form(raw_input)
    canon_form = _structural_normal_form(canonical)

    # Perfect structural match → full elegance.
    if player_form == canon_form:
        return elegance_max

    # Compute a penalty based on differences:
    # 1. Stage count difference.
    stage_diff = abs(len(player_form) - len(canon_form))

    # 2. Token differences per matched stage.
    token_penalty = 0
    for i in range(min(len(player_form), len(canon_form))):
        player_stage_set = set(player_form[i])
        canon_stage_set = set(canon_form[i])
        # Count tokens that appear in player but not in canonical (redundant tokens)
        # and tokens in canonical but absent in player (missing tokens).
        extra = len(player_stage_set - canon_stage_set)
        missing = len(canon_stage_set - player_stage_set)
        token_penalty += extra + missing

    total_penalty = stage_diff + token_penalty

    # Each penalty point reduces the score by one step of the range, but we
    # never drop below elegance_min.
    score_range = elegance_max - elegance_min
    # One penalty point drops the score by 10% of the range; capped at range.
    penalty_fraction = min(1.0, total_penalty * 0.1)
    score = elegance_max - score_range * penalty_fraction

    return max(elegance_min, score)


def _check_token_rule(rule: TokenRule, raw_input: str) -> bool:
    """Return True if ``raw_input`` satisfies ``rule``.

    Evaluates the five armor-rule kinds defined in :class:`TokenRule`:
    ``flag``, ``pipe``, ``min_stages``, ``command``, ``substring``.
    """
    kind = rule.kind

    if kind == "substring":
        return rule.value in raw_input

    if kind == "pipe":
        return "|" in raw_input

    # For the remaining kinds, parse the pipeline (safe — run_line already parsed it,
    # but we need the AST here; ParseError means the rule can't hold).
    try:
        pipeline = parse(raw_input)
    except Exception:
        return False

    if kind == "min_stages":
        try:
            min_n = int(rule.value)
        except (ValueError, TypeError):
            return False
        return pipeline.stage_count >= min_n

    if kind == "command":
        # The named command must appear as the command of at least one stage.
        return any(stage.command == rule.value for stage in pipeline.stages)

    if kind == "flag":
        # The flag must appear in *any* stage's argument list (after unbundling).
        target = rule.value
        for stage in pipeline.stages:
            for tok in stage.argv[1:]:  # skip argv[0] (command name)
                expanded = _normalise_flags(tok)
                if target in expanded:
                    return True
        return False

    # Unknown kind — fail safe (rule not satisfied).
    return False


class Validator:
    """Evaluates submitted commands against challenges, by effect."""

    def __init__(self, executor: Executor, curse_book: CurseBook) -> None:
        """Create a validator backed by ``executor`` and the curse denylist."""
        self._executor = executor
        self._curse_book = curse_book

    def evaluate(
        self,
        raw_input: str,
        challenge: Challenge,
        ctx: ExecContext | None = None,
    ) -> Verdict:
        """Judge ``raw_input`` against ``challenge`` and return a :class:`Verdict`.

        See the module docstring for the five-step pipeline.

        Two execution modes:

        * **ctx is None (legacy / completability testing).** Build a fresh VFS
          and process table from ``challenge.setup`` / ``proc_setup`` for this
          single attempt — each call is fully independent. This is what the
          per-challenge completability tests rely on.

        * **ctx provided (live encounter).** Execute on the caller's live
          :class:`ExecContext` so VFS + procs persist across submissions within
          the encounter — the player's shell behaves like a real shell (a
          ``mkdir foo`` is visible to a later ``ls``), and multi-step solutions
          (``mkdir x`` then ``mv y x/``) work as the player expects.
          ``vfs_before`` / ``procs_before`` are clones of the state taken just
          before this submission. ``ctx.cwd`` is updated in place when ``cd``
          reports a ``new_cwd``.
        """
        # ── Step 1: Curse check ─────────────────────────────────────────────
        curse = self._curse_book.check(raw_input)
        if curse is not None:
            return Verdict(
                raw_input=raw_input,
                is_curse=True,
                curse_id=curse.id,
                parsed=False,
                goal_met=False,
                required_tokens_met=False,
            )

        # ── Step 2: Get the execution context ───────────────────────────────
        if ctx is None:
            # Legacy path: build a fresh per-attempt context.
            vfs = challenge.setup.build()
            procs = challenge.proc_setup.build()
            procs.sync_into(vfs)
            ctx = ExecContext(
                vfs=vfs,
                cwd=PurePosixPath(challenge.start_cwd),
                procs=procs,
            )

        # Snapshot the state RIGHT NOW for the goal predicate's ``_before`` view.
        vfs_before = ctx.vfs.clone()
        procs_before = ctx.procs.clone()

        # ── Step 3: Parse + execute on the (possibly-persistent) ctx ────────
        result = self._executor.run_line(raw_input, ctx)

        # Determine whether parsing succeeded by checking exit code 2 (ParseError
        # is converted to exit 2 by run_line). An empty input also gives exit 2.
        parsed = result.exit_code != 2 or result.stderr == ""
        parse_error: str | None = None

        # Detect parse failures: run_line converts ParseError → exit code 2.
        # We distinguish it from a "command ran but failed with code 2" by
        # checking whether the raw input would parse. ``parse_command_list``
        # handles ``&&`` chains so a valid chain is not mis-classified.
        if result.exit_code == 2:
            try:
                parse_command_list(raw_input)
                # Parse succeeded → it's a genuine exit-2 from a command.
                parsed = True
            except Exception as exc:
                parsed = False
                parse_error = str(exc)

        # ── Working-directory tracking ───────────────────────────────────────
        # The post-execution cwd is result.new_cwd if cd ran, else the ctx's
        # current cwd. In the persistent path we ALSO update ctx.cwd in place so
        # the next submission sees the new working directory.
        if result.new_cwd is not None:
            cwd_after = result.new_cwd
            ctx.cwd = result.new_cwd
        else:
            cwd_after = ctx.cwd

        # After process-mutating commands (kill/pkill/nice/&), re-sync /proc.
        ctx.procs.sync_into(ctx.vfs)

        # ── Step 4: Build GoalInput and evaluate the predicate ───────────────
        goal_input = GoalInput(
            result=result,
            vfs_before=vfs_before,
            vfs_after=ctx.vfs,
            cwd=cwd_after,
            procs_before=procs_before,
            procs_after=ctx.procs,
        )

        goal_met = False
        if parsed:
            try:
                goal_met = challenge.goal(goal_input)
            except Exception:
                goal_met = False

        # ── Step 5: Score required_tokens and elegance ───────────────────────
        missing_tokens: list[TokenRule] = []
        if challenge.required_tokens:
            for rule in challenge.required_tokens:
                if not _check_token_rule(rule, raw_input):
                    missing_tokens.append(rule)

        required_tokens_met = len(missing_tokens) == 0

        # Stage count: total across every pipeline in the chain (so an `&&` chain
        # earns credit for stages in every leg, e.g. for a min_stages token rule).
        stage_count = 1
        if parsed:
            try:
                cmd_list = parse_command_list(raw_input)
                stage_count = cmd_list.total_stage_count
            except Exception:
                stage_count = 1

        elegance = score_elegance(raw_input, challenge.canonical)

        return Verdict(
            raw_input=raw_input,
            is_curse=False,
            curse_id=None,
            parsed=parsed,
            parse_error=parse_error,
            result=result,
            goal_met=goal_met,
            required_tokens_met=required_tokens_met,
            missing_tokens=missing_tokens,
            elegance=elegance,
            stage_count=stage_count,
        )
