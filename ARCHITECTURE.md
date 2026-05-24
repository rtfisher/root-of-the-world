# Root of the World — Architecture

This document is the **authoritative architecture and contract specification**. The
frozen interface contracts are the seams along which implementor agents work in
parallel; the *code in `src/rootoftheworld/`* is the canonical form of each contract,
and this document explains and constrains it.

> **Contract rule.** Anything described here as **FROZEN** may not change without
> an explicit architect decision recorded in the "Contract changes" log at the end
> of this file. Implementations *behind* a contract may change freely.

---

## 1. Vision in one paragraph

A terminal game that teaches Unix command-line fluency by making the player *do the
real thing under pressure*. The screen stacks vertically: an upper panel poses an
English challenge and shows combat state (enemy, HP bars, an **Initiative** meter
that drains while the player thinks — internally still `torch_*` in code); a lower
panel is a live, sandboxed shell. The player types a command that **accomplishes**
the goal; the game executes it in an in-memory virtual filesystem and judges it **by
effect**. Faster, more idiomatic solutions hit harder. Four themed worlds escalate
from bare commands, to flags, to pipes, to the Daemon Grove of `/proc` — where a
`kill -9` finisher slays the Daemon-Dragon and heals the World (the normal ending).
An optional post-game level, the Sundered Sanctum, offers regex mastery and the
game's true ending: redeeming the First Wizard by correcting his broken pattern.

---

## 2. Layering & dependency graph

```
            ui/ (Textual)            ← integration layer; depends on everything
              │
   ┌──────────┼───────────────┬───────────────┐
 worlds/   combat/         persistence/      game.py (GameContext facade)
   │          │
   └────► challenges/ ◄──────┘
              │
   completion/│ shell/ ──── commands/
              └────┬────────────┘
                 vfs/                ← foundational, zero game dependencies
```

Build order falls straight out of the graph and is enforced by the tier plan
(§7). The whole stack **below `ui/` is synchronous, pure, and headless** — every
rule is testable with no Textual running. `async` is confined to `ui/`.

Package map (`src/rootoftheworld/`):

| Package | Responsibility |
|---|---|
| `vfs/` | In-memory POSIX filesystem: nodes, path resolution, `clone()`, mutations |
| `procs/` | Virtual process table — the 2nd piece of sandbox state; signals, `/proc` projection |
| `shell/` | Tokenizer, parser (pipes/quotes/redirects/`&` → AST), pipeline executor |
| `commands/` | One module per command family; each handler implements one contract |
| `completion/` | Tab-completion: command names, VFS paths, flags |
| `meta.py` | Meta-command recognition (`help`/`?`/`man`/`look`/`quit` — intercepted pre-parser) |
| `challenges/` | Challenge model, goal-predicate library, effect-based validator, schema, loader |
| `curses.py` | Forbidden-curse denylist (tiered: doom / wink / fizzle) + lore death screens |
| `combat/` | Injectable clock, difficulty profiles, enemy model, encounter engine, damage/torch/combo |
| `worlds/` | World/room/campaign model + content loader |
| `persistence/` | Player profile + local leaderboard (the only disk writer) |
| `game.py` | `GameContext` — wires the headless core; the public engine API |
| `ui/` | Textual app, screens, widgets — thin presentation only |
| `content/` | YAML: worlds, `balance.yaml`, `curses.yaml`, `manpages.yaml`, `endings.yaml` |

---

## 3. The five non-negotiable principles

1. **Validate by effect, not by string.** `Validator.evaluate` clones the room's
   setup VFS, executes the player's command, and runs a *goal predicate* over
   `(ExecResult, vfs_after, cwd)`. It must **never** compare the raw input to an
   expected answer string. This is what lets `ls -a`, `ls --all`, and `ls -la`
   all pass an "include hidden files" challenge.
2. **Headless, deterministic core.** Everything below `ui/` runs and is tested
   without Textual. Time flows only through an injected `Clock`; randomness only
   through an injected `random.Random`.
3. **Interface-first.** The FROZEN contracts in §4 are the parallelisation seams.
4. **Data-driven content.** Worlds, enemies, challenges, balance, and curses are
   YAML under `content/`, validated against a schema on load. New content never
   edits engine code.
5. **Sandbox isolation.** Nothing the player types invokes a real subprocess,
   touches the real filesystem, opens a socket, or reads the real environment.
   The only real disk I/O is reading bundled content and reading/writing the
   player's save data under `~/.rootoftheworld/`.

---

## 4. FROZEN contracts

The exact signatures live in code; this section pins the intent. **Do not change a
signature listed here without a Contract-changes-log entry.**

### 4.1 Command handler — `commands/base.py`
- `ExecContext(vfs, cwd: PurePosixPath, env: dict[str,str], stdin: str)` — what a
  command receives. `with_stdin()` produces the next stage's context, **sharing
  the same `vfs`** so mutations thread through a pipeline.
- `ExecResult(stdout, stderr, exit_code, new_cwd)` — what a command returns. The
  VFS is mutated **in place**; there is no separate mutations channel. `new_cwd`
  is written **only by `cd`** and applied by the executor / shell session.
- `CommandHandler` Protocol: `name`, `run(args, ctx) -> ExecResult`,
  `complete(partial, ctx) -> list[str]`. `args` excludes `argv[0]`.
- `BaseCommand` — convenience base; subclass it, set `name`, implement `run`.
- `CommandRegistry` — name → handler lookup.
- Exit codes: `0` success, `1` general error, `2` usage/parse error,
  `127` command not found.

### 4.2 VFS — `vfs/`
- `Node` (dataclass): `name, ntype, content, children, symlink_target, mode,
  owner, group, mtime, nlink, archive, gzipped, process`. `clone()` is a **deep,
  fully independent** copy — correctness-critical.
- `ProcessInfo(pid, command, ignores)` — carried by a `/proc/<pid>` directory
  node's `process` field; powers `ps`/`kill`/`pgrep`. Immutable (frozen), so
  `clone()` may share it.
- `VFS`: `root`, `clone()`, `normalize/resolve/try_resolve/exists/parent_and_name`,
  `list_dir/read_file/walk`, `mkdir/create_file/write_file/remove/move/copy/
  chmod/symlink/hardlink`, `next_mtime()`. Failure modes raise `VFSError`
  subclasses (`PathNotFound`, `NotADirectory`, `IsADirectory`, `PermissionDenied`,
  `FileExists`, `DirectoryNotEmpty`, `InvalidPath`, `SymlinkLoop`).
- `VFSSpec` — declarative tree; `build()` materialises a fresh `VFS`.
- **Commands touch the filesystem only through `VFS` methods** — POSIX semantics
  live in one place.

### 4.3 Shell — `shell/`
- `tokenize(line) -> list[Token]` — respects single/double quotes, escapes, and
  the operators `| > >> <`.
- `parse(line) -> Pipeline` — `Pipeline(stages: list[Stage], raw: str)`,
  `Stage(argv, redirects)`, `Redirect(kind, target)`. Raises `ParseError`.
- `Executor(registry)`: `run_pipeline(pipeline, ctx)` threads stdout→stdin and one
  shared VFS through stages, applies redirects, returns the final `ExecResult`;
  `run_line(line, ctx)` parses then executes, converting `ParseError` into an
  `ExecResult` (exit code 2). Unknown command → exit 127.
- `ShellSession` — persistent cwd/env/history for the *live* UI shell only.

### 4.4 Challenges — `challenges/`
- `GoalInput(result, vfs_before, vfs_after, cwd)`; `GoalPredicate =
  Callable[[GoalInput], bool]`.
- `Challenge(id, prompt_en, setup: VFSSpec, goal: GoalPredicate, start_cwd,
  required_tokens: list[TokenRule], canonical, difficulty, hint, is_finisher,
  finisher_min_stages)`.
- `TokenRule(kind, value, description)` — `kind ∈ {flag, pipe, min_stages,
  command, substring}`.
- `Verdict` — the full judgement (curse?, parsed?, goal_met, required_tokens_met,
  missing_tokens, elegance, stage_count). `is_full_hit` / `is_chip_hit` derived.
- `Validator(executor, curse_book).evaluate(raw_input, challenge) -> Verdict`:
  curse-check → clone setup → parse+execute → goal predicate → score armor +
  elegance. **Never string-matches.**
- `predicates.py` — composable factories + `PREDICATE_FACTORIES` registry +
  `build_predicate(spec)`.

### 4.5 Combat — `combat/`
- `Clock` Protocol; `RealClock`; `ManualClock` (tests). **Provided complete.**
- `Balance` — every tunable constant; mirrors `content/balance.yaml`.
- `Enemy(id, name, max_hp, challenges: list[Challenge], ascii_art, is_boss,
  intro_text, defeat_text, taunts, resolution)` — challenges are ordered *phases*.
- `EncounterResolution` — `DEFEAT` (normal) or `REDEMPTION` (the First Wizard;
  selects the true ending and suppresses defeat framing). Redemption is a skin,
  not a system: it reuses the boss/finisher machinery unchanged.
- `Encounter(enemy, validator, balance, clock, *, rng, player_hp)`:
  `begin()`, `submit(raw_input) -> EncounterEvent`, `tick() -> EncounterEvent|None`,
  `state -> EncounterState`, `current_challenge`.
- `EncounterState`, `EncounterEvent`, `EncounterStatus`, `EncounterEventKind`.

### 4.6 Worlds / persistence / game
- `World` (incl. `optional`, `unlock_after`), `Room`, `Campaign` (incl.
  `campaign_worlds` / `optional_worlds`); `load_campaign()`.
- `Profile`, `save_profile/load_profile`, `Leaderboard`, `ScoreEntry`.
- `GameContext` + `build_game_context()` + `make_encounter()` — the public API
  the UI and integration tests drive.

---

## 5. Resolved design decisions (the §12 open questions)

1. **Symlinks & hardlinks.** Symlinks are **fully supported** (`ln -s`) — a
   `SYMLINK` node with a raw target string, dereferenced during path resolution
   with loop detection (`SYMLINK_MAX_DEPTH = 32`). Hardlinks (`ln`) are supported
   at a **simplified level**: a new independent node with copied content and a
   cosmetically incremented `nlink`; there is no true shared inode. Rationale: a
   teaching game needs symlink behaviour for World 3, but inode-sharing subtleties
   teach nothing here.
2. **Pipe data model.** **Text streams only.** `stdin`/`stdout` are `str`. No
   structured records — this matches real shell fidelity and keeps the contract
   tiny.
3. **Torch: real-time, clock-injected.** The torch ticks **continuously** for
   genuine pressure: the UI runs a Textual interval that calls `Encounter.tick()`,
   which recomputes `torch_remaining` from the injected `Clock`. Combat logic
   never reads a wall clock, so tests advance a `ManualClock` and assert exactly.
4. **`tar`/`gzip` fidelity.** **Metadata-level.** An archive is a regular `FILE`
   node whose `archive` dict maps archived paths to deep-cloned snapshot `Node`s,
   plus a `gzipped` boolean. `tar -czf` snapshots; `tar -xzf` re-materialises. No
   real codec — enough to validate round-trips.
5. **Elegance scoring.** `score_elegance(raw_input, canonical)` compares
   **structural normal forms**: short flags are unbundled, de-duplicated, and
   sorted (`ls -lah` ≡ `ls -l -a -h`); stage count is compared. A structural match
   to `canonical` scores `elegance_max`; each redundant token or extra pipeline
   stage scales the multiplier down toward `elegance_min`. It is **floored at
   `elegance_min` and never blocks a hit** — elegance only rewards.
6. **Balance.** Every combat constant lives in `Balance` / `content/balance.yaml`.
   No balance number is literal in engine code.

**Additional decisions:**

- **Each submission is independent.** The validator evaluates every attempt
  against a *fresh clone* of the challenge's setup VFS starting at `start_cwd`.
  There is no cross-attempt VFS state within an encounter; `ShellSession`'s
  persistence is purely UX (history recall, color) for the live shell.
- **`cd`** communicates a directory change via `ExecResult.new_cwd`; it is the
  only writer of that field. `GoalInput.cwd` carries the post-execution cwd so
  `cwd_is(...)` predicates work.
- **`man`** is intercepted by the `Encounter`: a submission whose pipeline is a
  single `man <cmd>` stage is *not* scored as a hit/miss — it emits an
  `EncounterEventKind.MAN` event and burns `balance.torch_penalty_man` seconds.
  Help text lives in `content/manpages.yaml` and is loaded into
  `GameContext.manpages`.
- **Regex fidelity.** Patterns are translated to Python `re` (`commands/_regex.py`):
  ERE passes through; BRE swaps the escaped/unescaped metacharacter convention.
  Documented as a deliberate teaching-grade simplification.
- **Curse matching** runs on whitespace-normalised input *before* execution.

**The Daemon Grove & process model (World 4).** A dedicated `procs/` package holds
the **process table** — the authoritative in-memory list of running processes
(PID, command, owner, state, nice, ignored signals), threaded through
`ExecContext.procs` and cloned per attempt exactly like the VFS. `/proc` in the VFS
is a *read-only projection* of the table (`ProcessTable.sync_into`), so `ls /proc`
and `cat /proc/<pid>/status` work via ordinary commands. `ps`/`pgrep`/`kill`/
`pkill`/`nice`/`jobs`/`fg`/`bg` operate on the table; mutating commands re-sync
`/proc`. `kill` sends a `Signal`: `SIGKILL` (`-9`) and `SIGSTOP` are unblockable,
gentler signals can be ignored by warded processes. The Daemon-Dragon ignores
`SIGTERM`/`SIGINT`, so its finisher pipeline finds the dragon's true PID and ends
in `kill -9`. Full detail: §11.1.

**Redemption & the true ending.** The optional post-game level (the Sundered
Sanctum) holds the First Wizard, an `Enemy` with `resolution=REDEMPTION`. He reuses
the boss/finisher machinery unchanged: his "stages" are ordinary multi-stage
challenges and the redemption finisher is just a finisher predicate. The
`resolution` flag tells the UI to show the *true ending* (`content/endings.yaml`)
instead of a kill animation, and to suppress defeat framing. The campaign ending
(defeating the Daemon-Dragon) shows the *normal ending*. The Sundered Sanctum is a
`World` with `optional=true` and `unlock_after=world4`, using the same schema as a
campaign world.

---

## 6. Per-layer notes for implementors

- **`vfs`** — `clone()` deep-copies `children` *and* `archive` payloads; a test
  must prove mutating a clone never touches the original. Path resolution handles
  `.`, `..`, absolute/relative, and symlinks (intermediate symlinks always
  followed; terminal one follows per `follow_symlinks`).
- **`shell`** — the executor owns redirects, not commands. `>` / `>>` write the
  final stdout to a VFS file; `<` loads a file as stage-0 stdin. Property-test the
  tokenizer with Hypothesis (no crash on arbitrary input).
- **`commands`** — mirror coreutils for the supported flag subset; use
  `_util.parse_args`, `_util.lines_of`, `_util.as_output` for consistency. Read
  `ctx.stdin` when no file operands are given (this is what makes pipes work).
  Each command ships golden tests vs. documented coreutils behaviour, including
  error paths and exit codes. The process commands (`ps`/`kill`/`pgrep`) read and
  mutate `/proc/<pid>` nodes via the VFS.
- **`challenges`** — keep `PREDICATE_FACTORIES`, `build_predicate`, the schema,
  and `CONTENT.md` in lockstep. The validator is the principle-1 chokepoint.
- **`combat`** — pure arithmetic over `Balance`; drive everything from the
  injected clock/rng. A boss's last phase has `is_finisher=True`; a finisher
  pipeline (≥ `finisher_min_stages` stages, goal met) applies
  `balance.finisher_multiplier`.
- **`ui`** — no game rule here. Widgets render `EncounterState`; keystrokes go to
  the core. Test with Textual `Pilot`.

---

## 7. Agent decomposition & build order

| Tier | Agent | Scope | Depends on |
|---|---|---|---|
| 0 | architect | this doc, contracts, scaffolding, harness | — |
| 1 | vfs-engineer | `vfs/` + tests | contracts |
| 1 | parser-engineer | `shell/` + tests | `commands/base` |
| 2 | commands-core | `core.py` (`ls cd pwd mkdir touch cat cp mv rm`) | vfs, shell |
| 2 | commands-filters | `filters.py` (`grep wc sort uniq head tail cut echo`) | vfs, shell |
| 2 | commands-archive | `archive.py` (`tar gzip gunzip find chmod du ln`) | vfs, shell |
| 2 | commands-process | `process.py` (`ps kill pgrep` — World 4 Daemon Grove) | vfs, shell |
| 2 | commands-regex | `regex.py` (`sed awk xargs` — the Sundered Sanctum toolkit) | vfs, shell |
| 2 | completion-engine | `completion/` | vfs, commands |
| 3 | challenge-engine | `challenges/` | shell, vfs |
| 3 | curse-system | `curses.py` + `curses.yaml` hardening | — |
| 4 | combat-engine | `combat/` (+ `man` intercept) | challenges |
| 4 | persistence | `persistence/` | — |
| 5 | world-loader + content-author | `worlds/`, `content/worlds/*.yaml` (4 campaign + the Sundered Sanctum), `manpages.yaml`, `endings.yaml` | challenges, combat |
| 6 | tui-engineer | `ui/` | game.py |
| 6 | tui-test-engineer | `tests/tui/` | ui |

Tiers run in parallel internally; a tier starts once the tier above it is green
against the frozen stubs. The architect integrates, owns `game.py`, runs the full
suite after each tier, and routes failures back to the owning agent.

---

## 8. Test plan

Single command: `make test` (or `pytest`). Layout: `tests/{unit,integration,tui,
content}/`. Import mode `importlib` (no `__init__.py` in test dirs; keep test
filenames unique).

- **unit** — per layer. VFS: resolution, metadata, `clone()` independence. Parser:
  quotes/escapes/pipes/redirects + Hypothesis tokenizer properties. Commands:
  golden tests per command+flag incl. error paths/exit codes. Validator: multiple
  distinct valid commands pass one goal; near-misses fail; armor → chip-vs-full;
  curses caught pre-execution. Combat: damage math, torch expiry, combo, finisher,
  win/lose — all via `ManualClock`.
- **content** — every YAML validates against the schema; every challenge's
  `canonical` actually satisfies its own goal predicate.
- **integration** — headless playthrough of ≥ World 1 through `GameContext`, and a
  completability test that plays every room with canonical solutions to the boss.
- **tui** — Textual `Pilot`: shell echoes input, tab-complete inserts the right
  suffix, Enter submits, HP/torch widgets update.

Gate for "done": full suite green **and** `ruff check`, `black --check`, `mypy`
all clean.

---

## 9. Tech & conventions

Python 3.13 (≥3.11 supported), `src/` layout, dedicated conda env `rootoftheworld`
(`environment.yml`); Codespaces-ready via `.devcontainer/`. Deps: Textual, Rich,
PyYAML, pyfiglet (the title word is rendered via pyfiglet, width-checked, not
pasted); dev: pytest, pytest-asyncio, hypothesis, ruff, black, mypy. Google-style
docstrings on public APIs; full type annotations; line length 100. No real I/O
from game logic.

---

## 10. Contract changes log

| Date | Change | Rationale |
|---|---|---|
| 2026-05-22 | Initial freeze of all §4 contracts. | Tier-0 baseline. |
| 2026-05-22 | Added `ExecResult.new_cwd`. | `cd` cannot express a directory change via VFS mutation. |
| 2026-05-22 | Added `EncounterEventKind.MAN` + `GameContext.manpages`. | In-game `man` is an encounter-level intercept, not a VFS command. |
| 2026-05-22 | Added `ProcessInfo` + `Node.process`; new `commands/process.py` (`ps kill pgrep`). | World 4 re-themed to the Daemon Grove of `/proc`; processes are VFS nodes. |
| 2026-05-22 | Added `EncounterResolution` + `Enemy.resolution`. | Distinguishes the normal ending (defeat) from the true ending (redeeming the First Wizard). |
| 2026-05-22 | Added `World.optional` + `World.unlock_after`; `Campaign.campaign_worlds`/`optional_worlds`. | The Sundered Sanctum is an optional post-game level. |
| 2026-05-22 | New `procs/` package (`ProcessTable`, `Process`, `Signal`, `ProcessTableSpec`); `ExecContext.procs`; `GoalInput.procs_before/after`; `Challenge.proc_setup`. | Process management needs a dedicated sandbox process table beside the VFS; `/proc` is its read-only projection. |
| 2026-05-22 | New `meta.py` (`MetaCommand`, `match_meta`); `EncounterEventKind.MAN`→`META`; `EncounterEvent.meta`; `Encounter.pause()/resume()`; `EncounterState.paused`. | `help`/`?`/`man`/`look`/`quit` are intercepted pre-parser, cost nothing, and pause the torch. |
| 2026-05-22 | Removed `Balance.torch_penalty_man`. | Meta-commands now pause the torch rather than burning it — consulting help costs nothing. |
| 2026-05-22 | New `combat/difficulty.py` (`Difficulty`, `DifficultyProfile`); `Encounter(..., difficulty=)`; `GameContext.difficulty_profiles`; `make_encounter(..., difficulty=)`. | Beginner/Medium/Hard scale torch burn, stakes, and hint/feedback generosity. |
| 2026-05-22 | Added `Pipeline.background` + a `&` token. | Job control: `cmd &` spawns into the process table. |
| 2026-05-22 | `Curse` model: dropped `death_title`; added `name`/`kind`/`teaching`/`death_art`. | Per-curse data-driven flavor so each curse "hits differently". |

---

## 11. Amendments since the initial freeze

Design decisions added after the original brief. This section is authoritative
where it overlaps earlier text.

### 11.1 The process table (`procs/`)

A second piece of sandbox state, beside the VFS. `ProcessTable` is the authoritative
model; `Process(pid, command, owner, state, nice, background, ignores, ppid)` is a
row; `ProcessState` ∈ {RUNNING, SLEEPING, STOPPED, ZOMBIE}; `Signal` models HUP/INT/
KILL/TERM/CONT/STOP with `Signal.parse` ("-9", "KILL", "SIGTERM"…). The table threads
through `ExecContext.procs` and is **cloned per challenge attempt** like the VFS, so
the validator stays effect-based (`GoalInput` gains `procs_before`/`procs_after`).
`/proc` is a **read-only projection** built by `ProcessTable.sync_into(vfs)` — process
dirs hold `cmdline`/`status` files. `ProcessTableSpec` seeds a room's table the way
`VFSSpec` seeds its filesystem (`Challenge.proc_setup`). Signal semantics: `SIGKILL`/
`SIGSTOP` unblockable; `SIGTERM`/`SIGINT`/`SIGHUP` ignorable by warded processes.

### 11.2 Difficulty levels (`combat/difficulty.py`)

`Difficulty` ∈ {BEGINNER, MEDIUM, HARD}; a `DifficultyProfile` scales `torch_seconds`
(`torch_multiplier` — Beginner burns slower), enemy HP, player damage taken, the
hint threshold (`hint_after_chips`), and feedback verbosity. Profiles are data
(`content/difficulty.yaml`, mirroring `DEFAULT_PROFILES`). The player picks one on
the title screen; `Encounter` takes a `difficulty` and `make_encounter` a level.

### 11.3 Meta-commands & the torch pause (`meta.py`)

`help`, `?`, `man`, `look`, `quit` are recognised by `match_meta` **before** the
shell parser. They never touch the VFS, never count as a cast, and **pause the
torch** (`Encounter.pause()/resume()`, `EncounterState.paused`) — consulting help is
free. `Encounter.submit` of a meta line yields an `EncounterEventKind.META` event
carrying the `MetaInvocation`. Help is reachable from the title screen, the idle
prompt, and mid-encounter.

### 11.4 Incorrect-command feedback

Every miss yields brief, specific feedback in `EncounterEvent.message` — a parse
error, an unknown command, a missing flag (the `TokenRule.description`), or "ran but
the goal isn't met". Detail follows the difficulty's `verbose_feedback`.

### 11.5 Curse system v2 — tiered matching (authoritative outcome table)

**Tolerant normalization** before matching: collapse whitespace; strip a leading
`sudo`; expand `~` and `$HOME` → the home path; canonicalize bundled short flags
(sort letters, so `-fr` ≡ `-rf`); extract and re-check the contents of `$(…)` and
backtick substitutions. `CurseBook.check()` returns ONLY fatal **DOOM** curses (the
Validator treats a non-None result as death); `check_minor()` returns the
non-fatal **WINK**/**FIZZLE** outcomes (the combat engine shows the line, no death,
no cast scored).

**DOOM — fatal, a death screen.** Four iconic authored flavors (full-screen art +
lore); variant spellings map onto a flavor via the tolerant matcher:

| Flavor | Triggers (post-normalization) |
|---|---|
| *The Spawning Word* | `:(){ :|:& };:` — the curse that broke the World |
| *The Unwriting* | `rm -rf /`, `rm -rf /*`, `rm -fr /`, `rm --recursive --force /`, `rm -rf .`/`..`/`*` |
| *The Hearth-Ender* (sub-flavor) | `rm -rf ~`/`~/`/`$HOME`, `mv ~ /dev/null` |
| *The Severing* | `dd if=/dev/{zero,urandom} of=/dev/sd*`, `> /dev/sd*`, `cat /dev/* > /dev/sd*`, `mkfs*`, `wipefs -a /dev/*`, `shred /dev/*` |
| *The Sealing* | `chmod -R 000|777 /`, `chown -R … /`, `> /etc/passwd` (truncating vital files) |
| *The Drowning / Dragon-kin* | `cat /dev/zero > file`, `dd if=/dev/zero of=file` (no count), `yes > file`, `while true; do …; done` — with a "you have glimpsed the Dragon's nature" World-4 callback |

`rm -rf / --no-preserve-root` is *The Unwriting* plus a **prepended "tell" line**
(`Curse.prepend_line`) acknowledging the player deliberately disarmed coreutils'
failsafe.

**WINK — non-fatal.** A single bespoke line; the World "declines to honor it"; play
continues:

* *The Paradox* — `chmod -x chmod` / `chmod -x /bin/chmod`.
* *The First Breath* — `kill -9 1` (**PID 1 only** — any other PID is the
  legitimate World-4 finisher).

**FIZZLE — non-fatal.** A calm one-liner teaching the sandbox is principled (no
network, no real eval): `curl … | sh`, `wget … | bash`, `eval "…"`, `$(…)`/backticks
resolving to nothing, and `apt`/`pip install`/`brew`/`ssh`/`ping`/`nc`.

### 11.6 System screens & pyfiglet

Title (`content/title.yaml`), starting message (`intro.yaml`), help (`help.yaml`),
and endings (`endings.yaml`) are content. The title word is rendered at runtime via
**pyfiglet** (width-checked, plain-text fallback) rather than pasted as ASCII.
