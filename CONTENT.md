# Authoring Content

All game content is data. A world is a YAML file under
`src/rootoftheworld/content/worlds/`; adding a fifth world means adding
`world5.yaml`, not changing engine code. Every content file is validated against a
schema on load (`rootoftheworld.challenges.schema`) — a violation raises a
path-qualified `SchemaError`.

This document is the authoring contract. The challenge-engine and world-loader
agents keep the schema and the predicate registry in sync with it.

## File layout

```
content/
  balance.yaml          # combat tuning constants
  difficulty.yaml       # Beginner / Medium / Hard profiles
  curses.yaml           # forbidden-curse denylist (tiered) + death screens
  manpages.yaml         # in-game `man` help text, keyed by command
  title.yaml            # title screen (pyfiglet word + torch + taglines)
  intro.yaml            # the one-time starting message
  help.yaml             # the help screen
  endings.yaml          # the normal-ending and true-ending screens
  worlds/
    world1.yaml … world4.yaml      # the campaign
    sundered_sanctum.yaml          # the optional post-game level (true ending)
```

## Describing a filesystem — `VFSSpec`

A `setup:` block is a nested mapping. Keys are entry names; the value's *shape*
decides the node type:

```yaml
setup:
  "/":                              # optional explicit root wrapper
    home:
      sojourner:
        notes.txt: "remember the old words"   # string  -> file with that content
        .secret:   {content: "hush", mode: 0o600}   # mapping with `content` -> file
        chest:     {}                          # empty mapping -> empty directory
        tower:                                 # nested mapping -> directory
          spell.txt: "lumos"
        shortcut:  {type: symlink, target: notes.txt}   # explicit symlink
        big.log:   {content: "...", mtime: 5}  # explicit mtime for `ls -t` ordering
```

Rules: a string value is a file; a mapping with a `content` key is a file; a
mapping with `type: symlink` is a symlink; any other mapping is a directory.
Optional file keys: `mode` (octal int), `mtime` (float), `owner`.

### Processes — the Daemon Grove (`/proc`)

World 4 runs in `/proc`. A process is a `/proc/<pid>` directory declared with
`type: process`; `ps`, `pgrep`, and `kill` operate on these nodes:

```yaml
setup:
  "/":
    proc:
      "4912": {type: process, pid: 4912, command: "daemon-dragon --spawn",
               ignores: [SIGTERM, SIGINT]}     # deaf to all but kill -9
      "1031": {type: process, pid: 1031, command: "torch-keeper"}
```

`ignores` lists signals the process survives; `SIGKILL` (`kill -9`) can never be
ignored. A `kill -9` finisher against the Daemon-Dragon's true PID is World 4's
combo. Process directories also expose a readable `cmdline` automatically.

## A challenge

```yaml
- id: w1r1c1
  prompt_en: "List every file here, including the hidden ones."
  difficulty: 1                      # 1..5
  start_cwd: /home/sojourner
  canonical: "ls -a"                 # idiomatic reference, used for elegance scoring
  hint: "Hidden files begin with a dot; -a reveals them."
  required_tokens:                   # "armor" — all must hold for a full (non-chip) hit
    - {kind: flag, value: "-a", description: "use the -a flag"}
  setup:
    "/": { home: { sojourner: { notes.txt: "hi", .secret: "hush" } } }
  goal:
    type: stdout_contains_all
    items: [".secret", "notes.txt"]
```

`required_tokens` kinds: `flag` (a short/long flag the command must contain),
`pipe` (must contain `|`), `min_stages` (`value` = integer minimum stage count),
`command` (`value` names a command that must appear), `substring` (`value` must
appear in the raw input).

Boss finisher phases add `is_finisher: true` and `finisher_min_stages: <n>`.

## Goal predicates

A `goal:` is a declarative `{type: ..., ...}` mapping mapped to a factory in
`rootoftheworld.challenges.predicates.PREDICATE_FACTORIES`:

| `type` | Parameters | Goal is met when… |
|---|---|---|
| `stdout_equals` | `text`, `strip` | stdout equals `text` |
| `stdout_lines_equal` | `lines`, `ordered` | stdout's lines equal `lines` |
| `stdout_contains` | `substring` | stdout contains `substring` |
| `stdout_contains_all` | `items` | stdout contains every item |
| `stdout_matches` | `pattern` | stdout matches the regex |
| `exit_code_is` | `code` | the command exited with `code` |
| `file_exists` / `file_absent` | `path` | `path` does / does not exist |
| `file_content_equals` | `path`, `content` | the file's content matches |
| `dir_contents_equal` | `path`, `names` | the directory holds exactly `names` |
| `node_mode_is` | `path`, `mode` | the node has those permission bits |
| `archive_contains` | `path`, `names` | the archive holds exactly `names` |
| `cwd_is` | `path` | the working directory ended at `path` |
| `all_of` / `any_of` | `goals: [...]` | every / any nested goal holds |
| `negate` | `goal: {...}` | the nested goal does not hold |

**Author by effect.** Pick the goal that captures *what the task accomplishes*, so
that every legitimate command form passes. Never try to pin a specific command.

## A world file

```yaml
id: world1
index: 1
name: The Hamlet of Home
theme: cozy village
intro_text: |
  The first branch to wither was the one nearest the hearth...
rooms:
  - id: w1r1
    name: The Crooked Cottage
    description: A cottage of leaning shelves and dust.
    enemy:
      id: dust_mote
      name: The Dust-Mote
      max_hp: 100
      is_boss: false
      ascii_art: |
        (~)
      intro_text: "A knot of grey corruption stirs."
      defeat_text: "The dust settles. The cottage remembers itself."
      taunts: ["You cannot even see me."]
      challenges:
        - { … as above … }
  # … last room has is_boss_room: true and a boss enemy with multiple challenges …
```

## Optional post-game levels

The Sundered Sanctum is authored with the **same schema** as a campaign world,
plus two world-level keys and one enemy-level key:

```yaml
id: sundered_sanctum
index: 5
optional: true               # not part of the campaign; offers the true ending
unlock_after: world4         # unlocks once this world id is completed
name: The Sundered Sanctum
theme: regex mastery
# … rooms … with a final enemy:
    enemy:
      id: first_wizard
      name: The First Wizard
      is_boss: true
      resolution: redemption   # winning shows the true ending, not a defeat
      challenges:
        # ordinary multi-stage challenges; the final one is the redemption
        # finisher (is_finisher: true) — supplying the corrected sed pattern.
```

`resolution: redemption` is the only new mechanic, and it is purely a skin: the
encounter uses the same boss/finisher machinery; the flag just selects the true
ending screen and suppresses defeat framing. End-game screen text lives in
`endings.yaml` (`{score}` / `{time}` are filled in by the UI).

## Difficulty profiles (`difficulty.yaml`)

Three profiles — `beginner`, `medium`, `hard` — each a mapping of: `torch_multiplier`
(the flame burns slower above 1.0), `enemy_hp_multiplier`, `player_damage_multiplier`,
`hint_after_chips` (chip hits before a flag hint shows), and `verbose_feedback`
(bool). The file mirrors `combat.difficulty.DEFAULT_PROFILES`; any omitted key falls
back to the default. The player picks a difficulty on the title screen.

## System screens (`title.yaml`, `intro.yaml`, `help.yaml`, `endings.yaml`)

These hold the non-world UI text. `title.yaml` provides `title_word` (rendered at
runtime via pyfiglet — never pre-baked ASCII), `subtitle`, `body` (the torch + tagline
lines), and `prompts`. `intro.yaml`'s `starting_message` uses a `{name}` placeholder.
`endings.yaml` has `normal_ending` / `true_ending`, each with `screen` text (`{score}`
/ `{time}` placeholders) and `actions`. Forbidden-curse death-screen *chrome* (header,
"you spoke", reset reassurance, `[R]`/`[T]`) is universal and UI-rendered; only the
per-curse art / lore / teaching lives in `curses.yaml`.

## Completability rule

Every challenge **must** ship a `canonical` solution, and a content test executes
each `canonical` against its own `goal` to prove the challenge is solvable. An
integration test plays every room with canonical solutions and must reach each
world's boss. A world that is not completable fails the suite.
