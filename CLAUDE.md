# CLAUDE.md — guidance for Claude working on this repo

**Root of the World** is a Python Textual TUI game that teaches Unix shell fluency
through real-feeling combat. Multi-agent built across six tiers; ~1413 tests; ruff
/ black / mypy clean. The whole game core below `ui/` is synchronous, deterministic,
and headlessly testable.

## Run / test / lint

Conda env (created by `environment.yml`): **`rootoftheworld`** at
`/Users/rfisher1/miniconda3/envs/rootoftheworld/bin/python`.

```bash
python -m rootoftheworld   # launch the game (Textual TUI)
make test                  # pytest (full suite ≈ 7 s)
make lint                  # ruff
make typecheck             # mypy
make fmt                   # black + ruff --fix (your files first to avoid races)
make check                 # lint + format-check + typecheck + test
```

For Codespaces, `.devcontainer/devcontainer.json` builds the conda env on container
create. No additional setup.

## Five non-negotiable principles

1. **Validate by EFFECT, not by string.** `Validator.evaluate` runs the command
   and inspects the resulting `(ExecResult, vfs_after, procs_after, cwd)`.
   **Never** compare raw input to an expected answer string.
2. **Headless, deterministic core.** Everything below `ui/` is sync + pure +
   testable without Textual. Time flows through an injected `Clock`; randomness
   through an injected `random.Random`.
3. **Interface-first.** The contracts in `ARCHITECTURE.md §4` are **FROZEN**.
   Changes require an entry in the `§10` Contract-changes log.
4. **Data-driven content.** Worlds, balance, curses, manpages, screens — all YAML
   under `src/rootoftheworld/content/`. Engine code is content-agnostic.
5. **Sandbox isolation.** Nothing the player types invokes a real subprocess,
   touches the real filesystem, or opens a network socket. The *only* real disk
   I/O is reading bundled content and reading/writing the player's save dir
   (`~/.rootoftheworld/`).

## Package map

| Package | Responsibility |
|---|---|
| `vfs/` | In-memory POSIX filesystem; foundational, zero deps |
| `procs/` | Virtual process table — the 2nd piece of sandbox state; `/proc` projection |
| `shell/` | Tokenizer, parser (incl. `&&`, `<`, `>`, `>>`, `|`, `&`), pipeline executor |
| `commands/` | One module per family: `core filters archive process regex` |
| `completion/` | Tab-completion: command names, VFS paths, flags |
| `meta.py` | Pre-parser meta-command recognition (`help`/`?`/`man`/`look`/`quit`) |
| `challenges/` | Challenge model, goal-predicate library, Validator, schema, loader |
| `curses.py` | Forbidden-curse denylist (doom / wink / fizzle tiers, tolerant matching) |
| `combat/` | Injectable clock, difficulty profiles, enemy model, encounter engine |
| `worlds/` | World/room/campaign model + content loader |
| `persistence/` | Player profile + local leaderboard (the only disk writer) |
| `game.py` | `GameContext` + `build_game_context()` — public engine API |
| `ui/` | Textual app + screens + widgets — **thin presentation only** |

## Frozen contracts (do not change without an `ARCHITECTURE.md §10` log entry)

- `commands/base.py` — `ExecContext (vfs, cwd, procs, env, stdin)`,
  `ExecResult (stdout, stderr, exit_code, new_cwd)`, `CommandHandler` Protocol,
  `CommandRegistry`.
- `vfs/` — `VFS` (clone, resolve, mutations), `Node` + `NodeType`, `ProcessInfo`,
  `VFSSpec`.
- `procs/` — `ProcessTable` (clone, signal, spawn, sync_into), `Process`,
  `Signal`, `ProcessTableSpec`.
- `shell/` — `Pipeline`, `Stage`, `Redirect`, `CommandList` (for `&&` chains).
- `challenges/` — `Challenge` (incl. `proc_setup`), `GoalInput` (incl.
  `procs_before/after`), `Verdict`, `GoalPredicate`.
- `combat/` — `Encounter (enemy, validator, balance, clock, curse_book, *,
  difficulty, rng, player_hp)`, `EncounterEventKind` (HIT, CHIP, MISS, FINISHER,
  CURSE, META, FIZZLE, TORCH_TICK, TORCH_OUT, PHASE_CLEARED, ENEMY_DEFEATED,
  PLAYER_DEFEATED), `EncounterResolution` (DEFEAT, REDEMPTION).
- `meta.py` — `MetaCommand`, `MetaInvocation`, `match_meta`.

## VFS + process-table self-consistency

Within one encounter phase, VFS + procs **persist across submissions** so the
shell behaves like a real shell (`mkdir foo` is visible to a later `ls`; `cd foo`
moves the working directory for subsequent commands; multi-step solutions like
`mkdir x && mv y x/` work as the player expects).

- The `Encounter` owns ONE `ExecContext` per active phase, built by `begin()` and
  rebuilt by `_advance_phase()`. Submissions all share it.
- `Validator.evaluate(raw, challenge, ctx=None)` accepts an optional live context:
  - `ctx is None` → legacy: builds a fresh per-attempt context. Used by
    per-challenge content-completability tests where independence is desired.
  - `ctx provided` → executes on the live context; snapshots before for the goal
    predicate; applies `new_cwd` to `ctx.cwd` in place.
- The UI shell reads `encounter.exec_context.vfs` / `.cwd` for tab-completion and
  re-syncs cwd after every submission.

## How to add things

- **A new command** — pick the family (`commands/core.py` etc.), subclass
  `BaseCommand`, set `name`, implement `run()`, use `_util.parse_args` for flags.
  Add to that module's `register()`. Write golden tests in
  `tests/unit/test_cmd_<family>.py`.
- **A new goal predicate** — add a factory in `challenges/predicates.py`,
  register it in `PREDICATE_FACTORIES`, document it in `CONTENT.md`. Tests in
  `tests/unit/test_challenge_predicates.py`.
- **A new world** — drop `content/worlds/<name>.yaml` matching the schema in
  `CONTENT.md`. Every challenge's `canonical` must satisfy its `goal` — the
  `tests/content/test_completability.py` test enforces that automatically.
- **A new curse** — add an entry to `content/curses.yaml` per the tiered model
  in `ARCHITECTURE.md §11.5` (doom = full screen, wink = bespoke one-liner
  non-fatal, fizzle = harmless teaching one-liner).
- **A new difficulty knob** — extend `DifficultyProfile` (+ defaults), the
  `difficulty.yaml` schema, and the Encounter's use site. Cite §10 on the change.

## Conventions

- Python 3.13 (≥3.11 supported), `src/` layout, `from __future__ import annotations`.
- Google-style docstrings on public APIs; full type annotations.
- Line length 100; black + ruff (with `I`/`E`/`F`/`UP`/`B`/`W`) + mypy strict clean.
- Tests under `tests/unit/`, `tests/content/`, `tests/tui/`. Use `pytest`'s
  `tmp_path` for any disk-touching test — **never** the real home directory.
- Test filenames within `tests/unit/` must be unique (pytest `importmode=importlib`).
- Deterministic tests: `ManualClock` for combat, seeded `random.Random` for rng,
  fake `CommandHandler`s where convenient.

## Gotchas

- **Torch math** — `balance.torch_seconds` is the BASE; the difficulty profile's
  `torch_multiplier` scales it. Don't bypass.
- **Torch re-lights** after `TORCH_OUT` when player HP > 0 (player loses HP each
  burn-out; encounter only ends at `PLAYER_DEFEATED`). Don't reintroduce the
  zombie-encounter bug.
- **`&&` chains** — use `parse_command_list`, not `parse`. The Executor handles
  short-circuit and mid-chain `cd` cwd propagation; the Validator uses
  `parse_command_list` for parse-error detection and `total_stage_count` for
  `min_stages` token rules.
- **Redirect errors are non-fatal** — the executor traps `VFSError` from
  `<`/`>`/`>>` and returns a clean `ExecResult(exit_code=1)` so a bad redirect
  never crashes the UI.
- **Meta-commands pause the torch** — `help`/`?`/`man`/`look`/`quit` are
  intercepted before the parser via `match_meta`. They never reach the
  Validator and cost the player nothing.
- **Fizzles are non-fatal** — `curse_book.check_fizzle()` returns a `Fizzle` for
  network/eval/empty-substitution probes. The Encounter emits a `FIZZLE` event,
  no cast scored, no torch burn.
- **The First Wizard is the only "he"** — the Sojourner is gender-neutral
  (they/them or second-person). Keep all enemy dialogue / lore consistent.

## Multi-agent build pattern

This codebase was built by ~16 specialized implementor agents across six tiers
(see `ARCHITECTURE.md §7`). When extending the game, prefer dispatching a focused
agent for a bounded scope (one file or one feature), keep contracts frozen, and
require the agent to return a structured report: files changed, test count, four
checks clean (`pytest`, `ruff`, `black`, `mypy`).

## Key paths

- Architecture: [`ARCHITECTURE.md`](ARCHITECTURE.md) (especially §3 principles,
  §4 frozen contracts, §10 contract log, §11 amendments).
- Content authoring: [`CONTENT.md`](CONTENT.md).
- Player-facing README: [`README.md`](README.md).
- Bundled content: `src/rootoftheworld/content/`.
- Conda env spec: `environment.yml`. Devcontainer: `.devcontainer/`.
