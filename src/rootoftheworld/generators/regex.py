"""Procedural templates for Regex (skill: "regex").

Templates:

* :class:`SedSubstitute` — ``cat <file> | sed 's/<pat>/<repl>/'`` — stdout has substituted text.
* :class:`AwkField` — ``cat <file> | awk '{print $<N>}'`` — stdout has extracted field column.
* :class:`GrepExtended` — ``grep -E '<ere>' <file>`` — stdout lines equal the matching ones.
"""

from __future__ import annotations

from random import Random

from rootoftheworld.challenges.model import Challenge, TokenRule
from rootoftheworld.challenges.predicates import stdout_contains, stdout_lines_equal
from rootoftheworld.generators.template import ChallengeTemplate, TemplateRegistry
from rootoftheworld.vfs.spec import VFSSpec

# ---------------------------------------------------------------------------
# Vocabulary pools
# ---------------------------------------------------------------------------

_CWD = "/home/sojourner"

_FILENAMES = [
    "data.txt",
    "log.txt",
    "records.txt",
    "entries.txt",
    "output.txt",
    "words.txt",
    "lines.txt",
    "values.txt",
    "list.txt",
    "notes.txt",
]

# Pairs (old_word, new_word) for sed substitution.
_SUB_PAIRS = [
    ("hello", "goodbye"),
    ("error", "warning"),
    ("start", "stop"),
    ("open", "close"),
    ("read", "write"),
    ("left", "right"),
    ("old", "new"),
    ("raw", "clean"),
    ("fast", "slow"),
    ("up", "down"),
]

# Whitespace-separated words for awk field extraction.
_FIELD_ROWS: list[list[str]] = [
    ["alice", "30", "engineer"],
    ["bob", "25", "designer"],
    ["carol", "35", "manager"],
    ["dave", "28", "developer"],
    ["eve", "32", "analyst"],
    ["frank", "27", "tester"],
    ["grace", "29", "researcher"],
    ["hank", "31", "writer"],
]

# Simple ERE patterns and matching/non-matching word sets.
_ERE_GROUPS = [
    # (pattern, matching_words, non_matching_words)
    ("^a", ["apple", "avocado", "almond"], ["banana", "cherry", "date"]),
    ("^b", ["banana", "blueberry", "beet"], ["apple", "cherry", "fig"]),
    ("^c", ["cherry", "coconut", "carrot"], ["apple", "banana", "date"]),
    ("rr", ["cherry", "carrot", "barrel"], ["apple", "mango", "lemon"]),
    ("an", ["banana", "mango", "tangerine"], ["apple", "cherry", "plum"]),
]


# ---------------------------------------------------------------------------
# Template implementations
# ---------------------------------------------------------------------------


class SedSubstitute:
    """Generate a ``cat <file> | sed 's/<pat>/<repl>/'`` challenge.

    Per the spec, the cat-pipe form is used because the game's sed does not
    support reading files as arguments. Goal: stdout contains the substituted text.
    """

    id = "regex.sed_substitute"
    skill = "regex"
    description = "cat <file> | sed 's/<old>/<new>/' to substitute a word"

    def generate(self, rng: Random) -> Challenge:
        """Produce a fresh sed-substitute challenge.

        Args:
            rng: Seeded random source for all choices.

        Returns:
            A :class:`~rootoftheworld.challenges.model.Challenge` whose
            canonical is ``cat <file> | sed 's/<old>/<new>/'``.
        """
        filename = rng.choice(_FILENAMES)
        old_word, new_word = rng.choice(_SUB_PAIRS)
        # Build file content: some lines with old_word, some without.
        n_match = rng.randint(2, 3)
        n_plain = rng.randint(2, 3)
        match_lines = [f"{old_word} line {i}" for i in range(1, n_match + 1)]
        plain_lines = [f"plain text {i}" for i in range(1, n_plain + 1)]
        all_lines = match_lines + plain_lines
        rng.shuffle(all_lines)
        content = "\n".join(all_lines) + "\n"

        seed_id = rng.randrange(10**6)

        return Challenge(
            id=f"{self.id}.{seed_id:06d}",
            prompt_en=(
                f"Replace every occurrence of `{old_word}` with `{new_word}` "
                f"in `{filename}` and print the result."
            ),
            setup=VFSSpec.from_dict({"/": {"home": {"sojourner": {filename: content}}}}),
            # Check that the substituted text appears in stdout — at least one
            # replaced line must be present. stdout_contains is flexible enough.
            goal=stdout_contains(f"{new_word} line"),
            start_cwd=_CWD,
            required_tokens=[
                TokenRule(kind="pipe", value="", description="use a pipe to pass input to sed"),
                TokenRule(kind="command", value="sed", description="use sed to substitute"),
            ],
            canonical=f"cat {filename} | sed 's/{old_word}/{new_word}/'",
            difficulty=3,
            hint=f"cat {filename} | sed 's/{old_word}/{new_word}/' substitutes all occurrences.",
        )


class AwkField:
    """Generate a ``cat <file> | awk '{{print $<N>}}'`` challenge.

    Goal: stdout lines equal the Nth whitespace-delimited field of each line.
    """

    id = "regex.awk_field"
    skill = "regex"
    description = "cat <file> | awk '{print $N}' to extract a whitespace-delimited field"

    def generate(self, rng: Random) -> Challenge:
        """Produce a fresh awk-field challenge.

        Args:
            rng: Seeded random source for all choices.

        Returns:
            A :class:`~rootoftheworld.challenges.model.Challenge` whose
            canonical is ``cat <file> | awk '{{print $<N>}}'``.
        """
        filename = rng.choice(_FILENAMES)
        n_rows = rng.randint(3, 5)
        rows = rng.sample(_FIELD_ROWS, min(n_rows, len(_FIELD_ROWS)))
        # All rows have 3 fields; pick which field to extract (1-3).
        field_n = rng.randint(1, 3)
        content = "\n".join(" ".join(row) for row in rows) + "\n"
        expected = [row[field_n - 1] for row in rows]
        seed_id = rng.randrange(10**6)

        field_labels = ["first", "second", "third"]
        field_label = field_labels[field_n - 1]

        return Challenge(
            id=f"{self.id}.{seed_id:06d}",
            prompt_en=(
                f"Extract the {field_label} whitespace-delimited field "
                f"from every line of `{filename}` using `awk`."
            ),
            setup=VFSSpec.from_dict({"/": {"home": {"sojourner": {filename: content}}}}),
            goal=stdout_lines_equal(expected, ordered=True),
            start_cwd=_CWD,
            required_tokens=[
                TokenRule(kind="pipe", value="", description="use a pipe to pass input to awk"),
                TokenRule(kind="command", value="awk", description="use awk to extract the field"),
            ],
            canonical=f"cat {filename} | awk '{{print ${field_n}}}'",
            difficulty=3,
            hint=f"awk '{{print ${field_n}}}' prints the {field_label} field of each line.",
        )


class GrepExtended:
    """Generate a ``grep -E '<ere>' <file>`` challenge.

    Goal: stdout lines equal the lines matching the ERE pattern.
    """

    id = "regex.grep_extended"
    skill = "regex"
    description = "grep -E '<ere>' <file> to match lines with an extended regex"

    def generate(self, rng: Random) -> Challenge:
        """Produce a fresh grep-extended challenge.

        Args:
            rng: Seeded random source for all choices.

        Returns:
            A :class:`~rootoftheworld.challenges.model.Challenge` whose
            canonical is ``grep -E '<ere>' <file>``.
        """
        filename = rng.choice(_FILENAMES)
        pattern, match_pool, non_match_pool = rng.choice(_ERE_GROUPS)

        n_match = rng.randint(2, min(3, len(match_pool)))
        n_non = rng.randint(2, min(3, len(non_match_pool)))

        matching = list(match_pool[:n_match])
        non_matching = list(non_match_pool[:n_non])

        all_lines = matching + non_matching
        rng.shuffle(all_lines)
        content = "\n".join(all_lines) + "\n"

        # The matching lines in the shuffled order they appear in the file.
        matched_in_order = [line for line in all_lines if line in matching]
        seed_id = rng.randrange(10**6)

        return Challenge(
            id=f"{self.id}.{seed_id:06d}",
            prompt_en=(
                f"Use `grep -E` to print only the lines in `{filename}` "
                f"that match the pattern `{pattern}`."
            ),
            setup=VFSSpec.from_dict({"/": {"home": {"sojourner": {filename: content}}}}),
            goal=stdout_lines_equal(matched_in_order, ordered=True),
            start_cwd=_CWD,
            required_tokens=[
                TokenRule(
                    kind="flag", value="-E", description="use -E for extended regular expressions"
                ),
            ],
            canonical=f"grep -E '{pattern}' {filename}",
            difficulty=3,
            hint=f"grep -E '{pattern}' uses an extended regex to match lines.",
        )


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

_TEMPLATES: list[ChallengeTemplate] = [
    SedSubstitute(),
    AwkField(),
    GrepExtended(),
]


def register(registry: TemplateRegistry) -> None:
    """Register all regex templates into ``registry``.

    Args:
        registry: The :class:`~rootoftheworld.generators.template.TemplateRegistry`
            to populate.
    """
    for template in _TEMPLATES:
        registry.register(template)
