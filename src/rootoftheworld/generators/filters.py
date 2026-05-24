"""Procedural templates for Streams & Pipes (skill: "filters").

Templates:

* :class:`CountLines` — ``wc -l <file>`` where goal is stdout contains N.
* :class:`GrepPattern` — ``grep <pat> <file>`` where goal is matching lines.
* :class:`SortUnique` — ``sort -u <file>`` where goal is sorted unique lines.
* :class:`HeadN` — ``head -n <N> <file>`` where goal is first N lines.
* :class:`CutField` — ``cut -d : -f <N> <file>`` where goal is extracted column.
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
    "list.txt",
    "entries.txt",
    "lines.txt",
    "words.txt",
    "output.txt",
    "items.txt",
    "values.txt",
]

# Words used to build grep-searchable lines — each in exactly one "matching" set.
_WORDS_A = ["apple", "avocado", "artichoke", "almond", "apricot"]
_WORDS_B = ["banana", "blueberry", "blackberry", "broccoli", "beet"]
_WORDS_C = ["cherry", "coconut", "carrot", "clementine", "chive"]
_WORDS_D = ["date", "durian", "dragon-fruit", "dill", "daikon"]
_WORD_GROUPS = [_WORDS_A, _WORDS_B, _WORDS_C, _WORDS_D]

_DELIMITERS = [":", "|", ","]
_FIELD_KEYS = [
    ["name", "age", "city"],
    ["user", "uid", "gid"],
    ["host", "ip", "port"],
    ["tag", "value", "unit"],
    ["src", "dst", "proto"],
]


# ---------------------------------------------------------------------------
# Template implementations
# ---------------------------------------------------------------------------


class CountLines:
    """Generate a ``wc -l <file>`` challenge — count lines in a file.

    Goal: stdout contains the exact count as a plain integer string.
    """

    id = "filters.count_lines"
    skill = "filters"
    description = "wc -l <file> to count the number of lines"

    def generate(self, rng: Random) -> Challenge:
        """Produce a fresh count-lines challenge.

        Args:
            rng: Seeded random source for all choices.

        Returns:
            A :class:`~rootoftheworld.challenges.model.Challenge` whose
            canonical is ``wc -l <file>``.
        """
        filename = rng.choice(_FILENAMES)
        n_lines = rng.randint(3, 10)
        # Build N distinct lines from word groups.
        all_words = [w for group in _WORD_GROUPS for w in group]
        rng.shuffle(all_words)
        lines = all_words[:n_lines]
        content = "\n".join(lines) + "\n"
        seed_id = rng.randrange(10**6)

        return Challenge(
            id=f"{self.id}.{seed_id:06d}",
            prompt_en=(f"Count the number of lines in `{filename}` using `wc`."),
            setup=VFSSpec.from_dict({"/": {"home": {"sojourner": {filename: content}}}}),
            # wc -l outputs right-padded with spaces; stdout_contains checks for
            # the integer substring which will always be present.
            goal=stdout_contains(str(n_lines)),
            start_cwd=_CWD,
            required_tokens=[
                TokenRule(kind="flag", value="-l", description="use -l to count lines")
            ],
            canonical=f"wc -l {filename}",
            difficulty=1,
            hint="wc -l counts lines; it prints the count followed by the filename.",
        )


class GrepPattern:
    """Generate a ``grep <pat> <file>`` challenge — extract matching lines.

    Goal: stdout lines equal exactly the matching lines.
    """

    id = "filters.grep_pattern"
    skill = "filters"
    description = "grep <pat> <file> to extract matching lines"

    def generate(self, rng: Random) -> Challenge:
        """Produce a fresh grep-pattern challenge.

        Args:
            rng: Seeded random source for all choices.

        Returns:
            A :class:`~rootoftheworld.challenges.model.Challenge` whose
            canonical is ``grep <pat> <file>``.
        """
        filename = rng.choice(_FILENAMES)
        # Choose one word group as matches, another as non-matches.
        group_idx = rng.randrange(len(_WORD_GROUPS))
        match_group = _WORD_GROUPS[group_idx]
        non_match_group = _WORD_GROUPS[(group_idx + 1) % len(_WORD_GROUPS)]

        n_match = rng.randint(2, 3)
        n_non_match = rng.randint(2, 3)
        # Copy before shuffling to avoid mutating the module-level pool lists.
        match_copy = list(match_group)
        non_match_copy = list(non_match_group)
        rng.shuffle(match_copy)
        rng.shuffle(non_match_copy)
        matching_words = match_copy[:n_match]
        non_matching_words = non_match_copy[:n_non_match]

        # Use an anchored pattern "^<letter>" so the grep output is unambiguous:
        # the matching group all start with the same letter; the non-matching group
        # starts with a different letter. The anchor prevents partial-word matches
        # (e.g. "avocado" would otherwise match a bare "a" search when "a" words
        # and non-"a" words with "a" inside them are mixed together).
        letter = matching_words[0][0]  # shared first letter of the match group
        pattern = f"^{letter}"  # anchored pattern used in the grep command

        # Build file lines: interleave matching and non-matching.
        file_lines = list(matching_words) + list(non_matching_words)
        rng.shuffle(file_lines)
        content = "\n".join(file_lines) + "\n"

        # Expected: lines whose first character equals the chosen letter.
        matched_lines = [line for line in file_lines if line.startswith(letter)]
        seed_id = rng.randrange(10**6)

        return Challenge(
            id=f"{self.id}.{seed_id:06d}",
            prompt_en=(
                f"Use `grep` to print only the lines in `{filename}` "
                f"that start with the letter `{letter}`."
            ),
            setup=VFSSpec.from_dict({"/": {"home": {"sojourner": {filename: content}}}}),
            goal=stdout_lines_equal(matched_lines, ordered=False),
            start_cwd=_CWD,
            canonical=f"grep '{pattern}' {filename}",
            difficulty=2,
            hint=f"grep '^{letter}' prints lines that start with '{letter}'.",
        )


class SortUnique:
    """Generate a ``sort -u <file>`` challenge — sort and deduplicate.

    Goal: stdout lines equal the sorted unique lines.
    """

    id = "filters.sort_unique"
    skill = "filters"
    description = "sort -u <file> to sort lines and remove duplicates"

    def generate(self, rng: Random) -> Challenge:
        """Produce a fresh sort-unique challenge.

        Args:
            rng: Seeded random source for all choices.

        Returns:
            A :class:`~rootoftheworld.challenges.model.Challenge` whose
            canonical is ``sort -u <file>``.
        """
        filename = rng.choice(_FILENAMES)
        # Pick words from one group, duplicate some.
        group = rng.choice(_WORD_GROUPS)
        words = list(group)[:4]
        # Duplicate 1-2 words to make the dedup meaningful.
        dup_words = rng.sample(words, rng.randint(1, 2))
        all_lines = words + dup_words
        rng.shuffle(all_lines)
        content = "\n".join(all_lines) + "\n"

        # Expected output: sorted unique.
        expected = sorted(set(words))
        seed_id = rng.randrange(10**6)

        return Challenge(
            id=f"{self.id}.{seed_id:06d}",
            prompt_en=(
                f"Sort `{filename}` and remove duplicate lines, "
                f"printing only unique entries in sorted order."
            ),
            setup=VFSSpec.from_dict({"/": {"home": {"sojourner": {filename: content}}}}),
            goal=stdout_lines_equal(expected, ordered=True),
            start_cwd=_CWD,
            required_tokens=[
                TokenRule(kind="flag", value="-u", description="use -u to remove duplicate lines")
            ],
            canonical=f"sort -u {filename}",
            difficulty=2,
            hint="sort -u sorts and removes duplicate lines.",
        )


class HeadN:
    """Generate a ``head -n <N> <file>`` challenge — print first N lines.

    Goal: stdout lines equal exactly the first N lines of the file.
    """

    id = "filters.head_n"
    skill = "filters"
    description = "head -n <N> <file> to print only the first N lines"

    def generate(self, rng: Random) -> Challenge:
        """Produce a fresh head-n challenge.

        Args:
            rng: Seeded random source for all choices.

        Returns:
            A :class:`~rootoftheworld.challenges.model.Challenge` whose
            canonical is ``head -n <N> <file>``.
        """
        filename = rng.choice(_FILENAMES)
        # File has M lines, we show the first N (N < M).
        m_lines = rng.randint(5, 8)
        n_head = rng.randint(2, m_lines - 1)

        all_words = [w for group in _WORD_GROUPS for w in group]
        rng.shuffle(all_words)
        file_lines = all_words[:m_lines]
        content = "\n".join(file_lines) + "\n"
        first_n = file_lines[:n_head]
        seed_id = rng.randrange(10**6)

        return Challenge(
            id=f"{self.id}.{seed_id:06d}",
            prompt_en=(f"Print only the first {n_head} lines of `{filename}`."),
            setup=VFSSpec.from_dict({"/": {"home": {"sojourner": {filename: content}}}}),
            goal=stdout_lines_equal(first_n, ordered=True),
            start_cwd=_CWD,
            required_tokens=[
                TokenRule(kind="flag", value="-n", description="use -n to specify line count")
            ],
            canonical=f"head -n {n_head} {filename}",
            difficulty=2,
            hint=f"head -n {n_head} prints the first {n_head} lines.",
        )


class CutField:
    """Generate a ``cut -d : -f <N> <file>`` challenge — extract a delimited column.

    Goal: stdout lines equal the extracted column values.
    """

    id = "filters.cut_field"
    skill = "filters"
    description = "cut -d <delim> -f <N> <file> to extract a column"

    def generate(self, rng: Random) -> Challenge:
        """Produce a fresh cut-field challenge.

        Args:
            rng: Seeded random source for all choices.

        Returns:
            A :class:`~rootoftheworld.challenges.model.Challenge` whose
            canonical is ``cut -d <delim> -f <N> <file>``.
        """
        filename = rng.choice(_FILENAMES)
        delimiter = rng.choice(_DELIMITERS)
        field_keys = rng.choice(_FIELD_KEYS)
        # Pick which field to extract (1-based index).
        field_idx = rng.randint(1, len(field_keys))  # 1-based
        n_rows = rng.randint(3, 5)

        # Generate N rows of data.
        rows: list[list[str]] = []
        for _ in range(n_rows):
            row = [f"{k}{rng.randint(1, 99)}" for k in field_keys]
            rows.append(row)

        content = "\n".join(delimiter.join(row) for row in rows) + "\n"
        # Expected: the selected field from each row.
        expected = [row[field_idx - 1] for row in rows]
        seed_id = rng.randrange(10**6)

        # Escape delimiter for the prompt (| needs quoting in a shell command).
        safe_delim = f"'{delimiter}'" if delimiter == "|" else delimiter

        return Challenge(
            id=f"{self.id}.{seed_id:06d}",
            prompt_en=(
                f"Extract field {field_idx} (delimited by `{delimiter}`) "
                f"from every line of `{filename}`."
            ),
            setup=VFSSpec.from_dict({"/": {"home": {"sojourner": {filename: content}}}}),
            goal=stdout_lines_equal(expected, ordered=True),
            start_cwd=_CWD,
            required_tokens=[
                TokenRule(kind="flag", value="-f", description="use -f to select a field"),
            ],
            canonical=f"cut -d {safe_delim} -f {field_idx} {filename}",
            difficulty=3,
            hint=f"cut -d '{delimiter}' -f {field_idx} splits each line on '{delimiter}' and picks field {field_idx}.",
        )


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

_TEMPLATES: list[ChallengeTemplate] = [
    CountLines(),
    GrepPattern(),
    SortUnique(),
    HeadN(),
    CutField(),
]


def register(registry: TemplateRegistry) -> None:
    """Register all filter templates into ``registry``.

    Args:
        registry: The :class:`~rootoftheworld.generators.template.TemplateRegistry`
            to populate.
    """
    for template in _TEMPLATES:
        registry.register(template)
