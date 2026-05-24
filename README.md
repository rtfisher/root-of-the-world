# Root of the World

[![ci](https://github.com/rtfisher/root-of-the-world/actions/workflows/ci.yml/badge.svg)](https://github.com/rtfisher/root-of-the-world/actions/workflows/ci.yml)
[![nightly](https://github.com/rtfisher/root-of-the-world/actions/workflows/nightly.yml/badge.svg)](https://github.com/rtfisher/root-of-the-world/actions/workflows/nightly.yml)

> *In the beginning the Architect spoke the Root, and from that single point the
> whole World branched outward.*

<!-- Screenshot goes here — add a PNG to docs/screenshot.png and uncomment:
![Root of the World — title screen](docs/screenshot.png)
-->

A terminal game that teaches Unix command-line fluency through real-feeling combat.
The arena stacks vertically: the **upper panel** poses a challenge in plain
English and shows the duel (enemy ASCII art, HP bars, an **Initiative** meter
that drains while you think); the **lower panel** is a real, sandboxed shell —
color, history, tab autocomplete, pipes, `&&` chains. Type a command that
**accomplishes** the goal before your Initiative runs out. The faster and more
idiomatic your command, the harder you hit. Armored enemies demand flags;
bosses demand pipes and finisher combos.

You learn by *doing the real thing under pressure* — not by memorising answers.

---

## Quickstart

### Local (conda)

The simplest path is the wrapper script, which creates the conda env (only the
first time) and launches the game:

```bash
./run.sh
```

Or do the steps by hand:

```bash
conda env create -f environment.yml      # one-time: creates the 'rootoftheworld' env
conda activate rootoftheworld
pip install -e .
python -m rootoftheworld
```

### GitHub Codespaces

Open the repository in a Codespace — `.devcontainer/devcontainer.json` builds
the `rootoftheworld` conda environment and installs the game automatically.
When the container is ready:

```bash
python -m rootoftheworld
```

### First minute

1. The **title screen** asks for your name and your difficulty
   (Beginner / Medium / Hard).
2. A **starting message** lays out the loop: speak the Commands true, speak
   them swiftly, before your Initiative runs out.
3. You land in the **arena** — your first room in the Hamlet of Home.
4. The upper panel names your task in plain words (e.g. *"List every file
   here, including the hidden ones."*). Type the command in the shell below
   (`ls -a`), press **Enter**, and *speak it well*.
5. **Tab** autocompletes. **↑ / ↓** walk your command history.
   **help** (or **?**) opens this game's reference at no cost. **man `<cmd>`**
   shows the word's true shape. **quit** leaves; your progress is kept.

---

## The Story

In the beginning the Architect spoke the **Root** (`/`), and from that single
point the whole World branched outward — every realm, every dwelling, every
living thing a **file** hung upon the great Directory Tree. To keep the World
in order the Architect bound deep magic into the **Commands**: small, exact
words of power that could name a thing, move it, copy it, bind its permissions,
or unmake it entirely. Those who mastered the Commands were called **Shell-
wizards**, and they kept the Tree pruned and whole for an age.

But the Commands are double-edged. A word spoken cleanly heals; the same word
spoken carelessly destroys. There exist **Forbidden Curses** — incantations so
total they can sever the Root itself and collapse the World back into the void
it came from. The greatest of the old order, the **First Wizard**, knew this
better than any — and spoke one anyway. Not from malice: from mastery without
measure, fluency that had forgotten restraint. He reached to rewrite the Root
with a single perfect pattern, and the pattern was wrong.

The Tree shattered. Its branches tangled, its permissions corrupted, its
archives sealed by malware-spirits — and the broken word, being an incantation
of spawning, never finished speaking. Its echo festered in the World's living
depths, in the seething Grove of `/proc`, and there grew into the **Daemon-
Dragon, the Undying**: a runaway spirit that births more of itself without
end. But the Dragon is only the wound's fever. Its cause still lingers, far
below where the First Wizard fell and was never found — doomed to re-speak
forever the word that broke the World.

You are **the Sojourner** — the last apprentice of the broken order, a young
Shell-wizard of no fixed name and no fixed form, who carries only a thin
measure of Initiative and an empty spellbook. Your charge is to descend through
the four ruined realms, restore each branch of the Tree by speaking the
Commands true, and break the fever in the Daemon Grove to make the World whole.
Every monster you meet is a knot of corruption that can only be undone by the
*correct* word of power, spoken *swiftly*, before your Initiative falls to zero.

Learn the Commands well, Sojourner. Speak them cleanly. The World is counting
on your syntax.

---

## How to play

### The duel loop

```
Enter room  →  Enemy appears with an English challenge + an Initiative meter
            →  Player types into the live virtual shell
            →  On Enter, the command is parsed and EXECUTED in the
               sandboxed virtual filesystem
            →  Challenge validator inspects the RESULT
                 ├─ Goal predicate satisfied?  → hit lands; damage
                 │     scales with speed + elegance
                 │     └─ required-tokens (flags) satisfied?
                 │           → pierces "armor"; else only chip damage
                 └─ Not satisfied / error?     → no hit; Initiative drops
            →  Enemy HP ≤ 0 → room cleared, advance.
               Initiative spent / player HP ≤ 0 → defeat.
               Forbidden curse typed → unique lore death screen.
```

### What strikes harder

- **Speed.** Solving with Initiative to spare adds a multiplier.
- **Elegance.** The idiomatic form (`ls -lah` over `ls -l -a -h`; one pipeline
  over two commands) adds another.
- **Combos & finishers.** Chaining stages with `|` builds a combo meter.
  A full multi-stage pipeline against a boss's finisher phase triggers a
  **FINISHER** — bosses are effectively unkillable without one.

### Initiative

**Initiative** is your **timer AND your life**. It drains while you think;
wrong casts and shell errors spend it faster. When Initiative falls to zero
you take HP damage and the meter resets — but if your HP reaches zero before
you find the right word, you fall.

### Words that aren't spells (meta-commands)

These are intercepted *before* the shell parser. They never touch the
filesystem, never count as a cast, and crucially they **pause Initiative** —
asking for help is always free.

| Word | What it does |
|---|---|
| `help` or `?` | Open the help screen (reachable everywhere) |
| `man <cmd>` | A stylised man page for the command |
| `look` | Re-describe the current room and its foe |
| `quit` | Leave the World (your progress is kept) |

### Keys

| Key | Action |
|---|---|
| **Enter** | Cast the command |
| **Tab** | Autocomplete commands, paths, and flags |
| **↑ / ↓** | Walk your command history |
| **Ctrl-C** | Clear the current line |

### Difficulty

Choose on the title screen, before the campaign begins:

| Profile | Torch | Enemy HP | Mistake cost | Hints / feedback |
|---|---|---|---|---|
| **Beginner** | 1.5× duration (slower burn) | 0.75× | 0.6× | Hint after 1 chip; detailed feedback |
| **Medium** | 1.0× | 1.0× | 1.0× | Hint after 2 chips; detailed feedback |
| **Hard** | 0.7× (fast burn) | 1.25× | 1.4× | Hint after 4 chips; terse feedback |

Every wrong command tells you, briefly, *what* went wrong — a parse error, an
unknown command, a missing flag, a goal not yet met. On Beginner the explanation
is generous; on Hard it is terse.

---

## The four realms

### World 1 — The Hamlet of Home (`~`)

> *The first branch to wither was the one nearest the hearth. Re-learn the old
> words here, where the stakes are small and the cottages still stand.*

A cozy village of leaning cottages and dust-grey shelves. You learn the old
words by speaking them on small things: `pwd`, `ls`, `cd`, `mkdir`, `touch`,
`cat`, `cp`, `mv`, `rm`. Armored enemies need the right flag (a hidden thing
wants `ls -a`; a deep copy wants `cp -r`; a forest of folders wants
`mkdir -p`). The boss requires a 2-step sequence.

### World 2 — The Tangled Forest

> *Here the branches grew into one another. No single word will pass — you
> must chain them, piping the work of one spell into the mouth of the next.*

The forest tangles. You learn to **filter and stream**: `grep`, `wc`, `sort`,
`uniq`, `head`, `tail`, `cut`, `echo`. Enemies in the Forest demand pipes;
the mini-boss requires a 3-stage pipeline. You begin to feel the rhythm of
*reshape the stream, then judge the stream*.

### World 3 — The Iron Mountain

> *The dwarves sealed their vaults in archives and bound them with permissions
> before they fled. Nothing opens here without the exact wards.*

Vaults and wards: `tar`, `gzip`, `gunzip`, `find`, `chmod`, `du`, `ln`. The
foes are precise — `tar -czf` (not `tar -cf`); `find . -name '*.sh' -exec
chmod +x {} \;`. The Iron Mountain teaches you that ceremony matters: the
right flag combination, in the right order, is the key that turns the lock.

### World 4 — The Daemon Grove (`/proc`)

> *Here dwell the World's living spirits — the daemons — but the broken word's
> echo has set them raging, devouring the World's very breath. At the Grove's
> heart coils the Daemon-Dragon, the Undying: the fever of the old wound, deaf
> to SIGTERM and SIGINT alike. Find its true name among the running spirits
> and speak the one unanswerable signal — `kill -9` — to break the fever and
> make the Tree whole. This is where the World is healed.*

The Grove is a second, parallel sandbox — a virtual **process table** projected
read-only as `/proc/<pid>/` directories in the filesystem. You speak to spirits
with `ps`, `pgrep`, `pkill`, `nice`, `jobs`, `fg`, `bg`, and most of all `kill`.
The Daemon-Dragon at the Grove's heart **ignores** the gentle signals
(`SIGTERM`, `SIGINT`); only `SIGKILL` — `kill -9` — can end it. Finding the
Dragon's true PID among the running spirits and piping it into the
unanswerable signal is the campaign's finisher:

```bash
pgrep daemon-dragon | xargs kill -9
```

Slaying the Daemon-Dragon heals the Tree. This is the campaign's **normal
ending**.

### ★ The Sundered Sanctum (optional post-game)

> *The World is healed, but the wound remembers. Below the deepest branch,
> where no path should reach, the air still rings with the word that broke
> the Root — and the First Wizard has never stopped speaking it. Seek him
> only if you would face the cause, not the fever.*

Unlocked after the campaign ends. The Sanctum holds the **First Wizard**.
He answers nothing in plain speech and everything in pattern; he matches what
you cannot. The toolkit is regex mastery — `sed`, `awk`, `grep -E`,
backreferences, `find … -exec`, `xargs`. You will not destroy him: no one can
unmake the First Wizard. You must do the harder thing: **hear the word he got
wrong, and speak it right**. This is the game's **true ending**.

---

## Forbidden Curses — sandbox-safe, lore-fatal

The in-game shell recognises a curated denylist of genuinely destructive shell
incantations and answers them with a unique lore death screen. The whole shell
is a sandbox over an in-memory virtual filesystem — typing one of these
**never** touches a real machine — but speaking it inside the World will end
the dream. Three tiers:

### ☠ DOOM — full death screen

- **The Spawning Word** — the fork bomb `:(){ :|:& };:`. The curse that broke
  the World; the Dragon's parent.
- **The Unwriting** — `rm -rf /` and every variant (`rm -fr /`, `rm -rf /*`,
  `sudo rm -rf /`, etc.). Forcible erasure from the Root down.
  - sub-flavor **The Hearth-Ender** for `rm -rf ~` / `$HOME` / `mv ~ /dev/null`.
  - "doom + tell" variant for `rm -rf / --no-preserve-root` — the Wizard
    acknowledges you knew to disarm the failsafe.
- **The Severing** — overwriting the raw device beneath the filesystem:
  `dd if=/dev/zero of=/dev/sda`, `cat /dev/zero > /dev/sd*`, `shred /dev/*`,
  `wipefs -a /dev/*`, `mkfs.*`.
- **The Sealing** — destruction without `rm`: `chmod -R 000 /`, `chmod -R 777 /`,
  `chown -R … /`, `> /etc/passwd`. The World still stands; you have locked
  yourself out of it (or torn away every ward).
- **The Drowning / Dragon-kin** — runaway consumption: `cat /dev/zero > file`,
  `dd if=/dev/zero of=file` (no count), `yes > file`, `while true; do …; done`.
  A "you have glimpsed the Dragon's nature" callback to World 4.

### ✎ WINK — non-fatal, a bespoke one-liner

- **The Paradox** — `chmod -x chmod` / `chmod -x /bin/chmod`. A perfect, useless
  trap. The World notes your cleverness, declines to honor it, and leaves
  `chmod` as it was.
- **The First Breath** — `kill -9 1` (PID 1 only — any other PID is the
  legitimate World-4 finisher). The World will not let you stop its own heart.

### · FIZZLE — non-fatal, a calm teaching one-liner

Network probes (`curl … | sh`, `wget … | bash`), `eval "…"`, `apt`/`pip
install`/`brew`/`ssh`/`ping`/`nc`, empty `$(…)` / backticks. The World has no
network and no real eval; the sandbox is principled, not punishing.

The matcher is **tolerant**: it normalises whitespace, strips a leading
`sudo`, expands `~` / `$HOME`, canonicalises bundled short flags (so `-fr` ≡
`-rf`), and inspects the contents of `$(…)` substitutions — so a curse hidden
inside `$(rm -rf /)` still triggers.

---

## Endings (spoilers ahead)

<details>
<summary>Click to reveal both endings</summary>

### Normal ending — *The Fever Breaks*

After the Daemon-Dragon falls in the Grove of `/proc`:

> The unanswerable signal lands. The Daemon-Dragon shudders, its endless spawn
> winking out one by one, and for the first time in an age the Grove of `/proc`
> falls quiet. The World draws a slow, whole breath.
>
> The branches settle. Permissions seal true. The Tree stands — pruned, healed,
> yours. You have done what the old order could not.
>
> ── THE WORLD IS HEALED ──
>
> But far below the deepest branch, where no path should reach, something is
> still speaking. The same word. Over and over. It has never stopped.
>
> A door you have never seen stands open in the dark.

### True ending — *The First Word, Spoken Right*

After the First Wizard is *redeemed* in the Sundered Sanctum:

> You do not strike him. You listen.
>
> Through the ruined incantation, stage by stage, you hear it — the pattern he
> reached for and missed, the one substitution that should have healed the
> Root and instead unmade it. He could never see his own error. You can.
>
> You speak it right.
>
> The broken word closes like a wound knitting clean. The First Wizard — who
> has re-spoken his mistake alone in the dark for an age — goes silent at
> last. Not destroyed. Released.
>
> *"…so,"* he says, fading, *"restraint was the missing flag all along."*
> And then, almost kindly: *"Speak cleanly, Sojourner. Cleaner than I did."*
>
> The Root holds. Not patched — whole, as it was the first morning the
> Architect spoke it.
>
> ── THE TRUE ENDING ──
> *✦ 100% — Archmage of the Shell ✦*

</details>

---

## Safety guarantee

The in-game shell is an **interpreter over an in-memory virtual filesystem
only**. No command you type ever invokes a real subprocess, touches the real
filesystem, opens a network socket, or reads the real environment. The
destructive incantations above mutate (or are caught before mutating) a
disposable in-memory tree and trigger the lore death screen; **your host
machine is never at risk**.

The *only* real disk access in the whole program is reading bundled content
files and reading/writing your save data inside the app's own save directory
(`~/.rootoftheworld/`).

---

## For developers

| Document | What's in it |
|---|---|
| [`ARCHITECTURE.md`](ARCHITECTURE.md) | The full design: principles, frozen contracts, design decisions, agent decomposition, contract-changes log, post-brief amendments (§11). |
| [`CONTENT.md`](CONTENT.md) | How to author worlds, challenges, goal predicates, processes, difficulty profiles, and system screens. |
| [`CLAUDE.md`](CLAUDE.md) | Orientation for any AI / Claude agent working on this codebase. |

### Development commands

```bash
make test        # full pytest suite (≈ 7 s, ~1413 tests)
make lint        # ruff
make typecheck   # mypy
make fmt         # black + ruff --fix
make check       # lint + format-check + typecheck + test
make run         # python -m rootoftheworld
```

The entire game core (filesystem, process table, shell, commands, completion,
challenges, curses, combat) is **headless and deterministic** — fully testable
without Textual. Time flows through an injected `Clock`; randomness through an
injected `random.Random`. Anything you write below `ui/` should follow that.

### Adding to the game

- **A new command** — pick the family in `commands/`, subclass `BaseCommand`,
  write golden tests in `tests/unit/test_cmd_<family>.py`.
- **A new world** — drop a YAML file under `src/rootoftheworld/content/worlds/`
  per the schema in `CONTENT.md`. The completability test runs your canonical
  solution against your goal predicate automatically.
- **A new curse** — add an entry to `content/curses.yaml` per the tiered model
  in `ARCHITECTURE.md §11.5`.
- **A new goal predicate** — add a factory in `challenges/predicates.py` and
  register it in `PREDICATE_FACTORIES`.

---

## License

MIT. See `LICENSE` for details.
