"""Unit tests for the Spellbook module.

Tests :func:`~rootoftheworld.spellbook._extract_command_names` in isolation
(the module-level helper), then exercises the :class:`~rootoftheworld.spellbook.Spellbook`
class methods and the collection protocol.
"""

from __future__ import annotations

from rootoftheworld.spellbook import Spellbook, SpellbookEntry, _extract_command_names

# ---------------------------------------------------------------------------
# _extract_command_names
# ---------------------------------------------------------------------------


class TestExtractCommandNames:
    """Tests for the module-level helper that extracts command names."""

    def test_single_command(self) -> None:
        assert _extract_command_names("ls") == ["ls"]

    def test_command_with_flags(self) -> None:
        assert _extract_command_names("ls -a") == ["ls"]

    def test_pipeline(self) -> None:
        result = _extract_command_names("ls | grep foo")
        assert result == ["ls", "grep"]

    def test_and_chain(self) -> None:
        result = _extract_command_names("ls && pwd")
        assert result == ["ls", "pwd"]

    def test_redirect_out(self) -> None:
        # Redirect target is not a command; only "echo" should appear.
        result = _extract_command_names("echo hi > out.txt")
        assert result == ["echo"]

    def test_redirect_in(self) -> None:
        result = _extract_command_names("cat < f")
        assert result == ["cat"]

    def test_empty_string(self) -> None:
        assert _extract_command_names("") == []

    def test_whitespace_only(self) -> None:
        assert _extract_command_names("   ") == []

    def test_complex_pipeline(self) -> None:
        result = _extract_command_names("cat file | sort | uniq -c | sort -rn")
        assert result == ["cat", "sort", "uniq"]

    def test_deduplication_within_pipeline(self) -> None:
        # The same command appearing twice in a pipeline should only appear once.
        result = _extract_command_names("sort file | sort -r")
        assert result == ["sort"]

    def test_meta_verb_skipped_help(self) -> None:
        # "help" is a meta verb — it should be excluded.
        assert _extract_command_names("help") == []

    def test_meta_verb_skipped_question(self) -> None:
        assert _extract_command_names("?") == []

    def test_meta_verb_skipped_man(self) -> None:
        assert _extract_command_names("man ls") == []

    def test_meta_verb_skipped_quit(self) -> None:
        assert _extract_command_names("quit") == []

    def test_meta_verb_skipped_exit(self) -> None:
        assert _extract_command_names("exit") == []

    def test_meta_verb_skipped_spellbook(self) -> None:
        assert _extract_command_names("spellbook") == []

    def test_meta_verb_skipped_book(self) -> None:
        assert _extract_command_names("book") == []

    def test_fallback_on_parse_failure(self) -> None:
        # A line that the parser outright refuses should still yield something
        # useful via the fallback splitter.  "|" alone is rejected by the parser
        # (empty stage); the fallback returns nothing for empty segments.
        # We mostly verify no exception is raised.
        result = _extract_command_names("|")
        assert isinstance(result, list)

    def test_and_and_pipeline_combined(self) -> None:
        result = _extract_command_names("find . -name '*.txt' | xargs grep foo")
        assert "find" in result
        assert "xargs" in result


# ---------------------------------------------------------------------------
# Spellbook.record
# ---------------------------------------------------------------------------


class TestSpellbookRecord:
    """Tests for Spellbook.record()."""

    def test_first_record_returns_newly_added(self) -> None:
        sb = Spellbook()
        new = sb.record("ls -a", world_id="world1", phase=0)
        assert new == ["ls"]

    def test_second_record_same_command_not_new(self) -> None:
        sb = Spellbook()
        sb.record("ls", world_id="world1", phase=0)
        new = sb.record("ls -l", world_id="world1", phase=0)
        assert new == []

    def test_times_used_increments(self) -> None:
        sb = Spellbook()
        sb.record("ls", world_id="world1", phase=0)
        sb.record("ls -a", world_id="world1", phase=1)
        assert sb._entries["ls"].times_used == 2

    def test_first_world_stays_at_first_occurrence(self) -> None:
        sb = Spellbook()
        sb.record("ls", world_id="world1", phase=0)
        sb.record("ls -a", world_id="world2", phase=1)
        assert sb._entries["ls"].first_world == "world1"

    def test_first_phase_stays_at_first_occurrence(self) -> None:
        sb = Spellbook()
        sb.record("ls", world_id="world1", phase=3)
        sb.record("ls -a", world_id="world1", phase=5)
        assert sb._entries["ls"].first_phase == 3

    def test_multiple_commands_in_pipeline(self) -> None:
        sb = Spellbook()
        new = sb.record("ls | grep txt", world_id="world1", phase=0)
        assert set(new) == {"ls", "grep"}
        assert "ls" in sb
        assert "grep" in sb

    def test_empty_input_records_nothing(self) -> None:
        sb = Spellbook()
        new = sb.record("", world_id="world1", phase=0)
        assert new == []
        assert len(sb) == 0

    def test_meta_verb_not_recorded(self) -> None:
        sb = Spellbook()
        new = sb.record("man ls", world_id="world1", phase=0)
        assert new == []  # "man" is a meta verb


# ---------------------------------------------------------------------------
# Spellbook.reset
# ---------------------------------------------------------------------------


class TestSpellbookReset:
    """Tests for Spellbook.reset()."""

    def test_reset_clears_all_entries(self) -> None:
        sb = Spellbook()
        sb.record("ls", world_id="world1", phase=0)
        sb.record("grep foo bar", world_id="world1", phase=0)
        assert len(sb) > 0
        sb.reset()
        assert len(sb) == 0

    def test_reset_allows_fresh_recording(self) -> None:
        sb = Spellbook()
        sb.record("ls", world_id="world1", phase=0)
        sb.reset()
        new = sb.record("ls", world_id="world2", phase=1)
        # After reset, "ls" is new again.
        assert new == ["ls"]
        assert sb._entries["ls"].first_world == "world2"
        assert sb._entries["ls"].first_phase == 1


# ---------------------------------------------------------------------------
# Spellbook.entries (sorting)
# ---------------------------------------------------------------------------


class TestSpellbookEntries:
    """Tests for Spellbook.entries() alphabetical ordering."""

    def test_entries_sorted_alphabetically(self) -> None:
        sb = Spellbook()
        sb.record("sort file | grep foo | awk '{print}'", world_id="world1", phase=0)
        names = [e.command for e in sb.entries()]
        assert names == sorted(names)

    def test_entries_returns_spellbook_entry_instances(self) -> None:
        sb = Spellbook()
        sb.record("cat file", world_id="world1", phase=0)
        entries = sb.entries()
        assert len(entries) == 1
        assert isinstance(entries[0], SpellbookEntry)
        assert entries[0].command == "cat"
        assert entries[0].times_used == 1


# ---------------------------------------------------------------------------
# Collection protocol
# ---------------------------------------------------------------------------


class TestSpellbookProtocol:
    """Tests for __len__, __contains__, and __iter__."""

    def test_len_empty(self) -> None:
        sb = Spellbook()
        assert len(sb) == 0

    def test_len_after_records(self) -> None:
        sb = Spellbook()
        sb.record("ls | grep x", world_id="world1", phase=0)
        # "ls" and "grep" are two distinct commands.
        assert len(sb) == 2

    def test_contains_known_command(self) -> None:
        sb = Spellbook()
        sb.record("ls", world_id="world1", phase=0)
        assert "ls" in sb

    def test_contains_unknown_command(self) -> None:
        sb = Spellbook()
        assert "ls" not in sb

    def test_iter_yields_entries_in_order(self) -> None:
        sb = Spellbook()
        sb.record("grep foo | cat bar", world_id="world1", phase=0)
        iterated = list(sb)
        assert iterated == sb.entries()
        names = [e.command for e in iterated]
        assert names == sorted(names)
