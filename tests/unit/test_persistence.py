"""Unit tests for the persistence package.

All tests use pytest's ``tmp_path`` fixture and pass explicit paths; they never
read from or write to the real home directory or ``~/.rootoftheworld``.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from rootoftheworld.persistence.leaderboard import Leaderboard, ScoreEntry
from rootoftheworld.persistence.profile import Profile, load_profile, save_profile

# ---------------------------------------------------------------------------
# Profile tests
# ---------------------------------------------------------------------------


class TestProfileRoundTrip:
    """save_profile → load_profile preserves all fields."""

    def test_basic_fields_survive_round_trip(self, tmp_path: Path) -> None:
        path = tmp_path / "profile.json"
        profile = Profile(
            player_name="Aldric",
            worlds_unlocked=3,
            total_score=42.5,
            best_scores={"world1": 10.0, "world2": 32.5},
            runs_completed=2,
        )
        save_profile(profile, path)
        loaded = load_profile(path)

        assert loaded is not None
        assert loaded.player_name == "Aldric"
        assert loaded.worlds_unlocked == 3
        assert loaded.total_score == 42.5
        assert loaded.best_scores == {"world1": 10.0, "world2": 32.5}
        assert loaded.runs_completed == 2

    def test_default_profile_round_trip(self, tmp_path: Path) -> None:
        path = tmp_path / "default_profile.json"
        profile = Profile()
        save_profile(profile, path)
        loaded = load_profile(path)

        assert loaded is not None
        assert loaded.player_name == "Sojourner"
        assert loaded.worlds_unlocked == 1
        assert loaded.total_score == 0.0
        assert loaded.best_scores == {}
        assert loaded.runs_completed == 0

    def test_new_profile_round_trip(self, tmp_path: Path) -> None:
        path = tmp_path / "new_profile.json"
        profile = Profile.new("Zephyrine")
        save_profile(profile, path)
        loaded = load_profile(path)

        assert loaded is not None
        assert loaded.player_name == "Zephyrine"

    def test_save_produces_human_readable_json(self, tmp_path: Path) -> None:
        """The file must contain formatted JSON (indent=2), not a single line."""
        path = tmp_path / "profile.json"
        save_profile(Profile.new("Test"), path)
        text = path.read_text(encoding="utf-8")
        # indent=2 means the file has newlines and spaces
        assert "\n" in text
        # Must be valid JSON
        data = json.loads(text)
        assert data["player_name"] == "Test"


class TestProfileLoadMissing:
    """load_profile returns None when no file is present."""

    def test_missing_file_returns_none(self, tmp_path: Path) -> None:
        path = tmp_path / "nonexistent.json"
        assert load_profile(path) is None

    def test_missing_directory_component_returns_none(self, tmp_path: Path) -> None:
        path = tmp_path / "sub" / "profile.json"
        assert load_profile(path) is None


class TestProfileLoadCorrupt:
    """load_profile returns None on corrupt/unrecognisable files without raising."""

    def test_empty_file_returns_none(self, tmp_path: Path) -> None:
        path = tmp_path / "profile.json"
        path.write_text("", encoding="utf-8")
        assert load_profile(path) is None

    def test_invalid_json_returns_none(self, tmp_path: Path) -> None:
        path = tmp_path / "profile.json"
        path.write_text("{not valid json}", encoding="utf-8")
        assert load_profile(path) is None

    def test_wrong_types_in_json_handled(self, tmp_path: Path) -> None:
        """A file with unexpected structure should not crash."""
        path = tmp_path / "profile.json"
        # worlds_unlocked as a string that isn't an int — int() should still
        # handle numeric strings, but a non-numeric value triggers except.
        path.write_text(
            json.dumps({"player_name": "X", "worlds_unlocked": "bad", "total_score": []}),
            encoding="utf-8",
        )
        # float([]) raises TypeError → should be caught and return None
        assert load_profile(path) is None


# ---------------------------------------------------------------------------
# Leaderboard tests
# ---------------------------------------------------------------------------


def _entry(name: str, score: float, world: int = 1, ts: float = 0.0) -> ScoreEntry:
    return ScoreEntry(name=name, score=score, world_reached=world, timestamp=ts)


class TestLeaderboardOrdering:
    """add() keeps entries sorted by descending score."""

    def test_add_single_entry(self) -> None:
        lb = Leaderboard()
        lb.add(_entry("Alice", 100.0))
        assert lb.entries[0].name == "Alice"

    def test_add_two_entries_high_first(self) -> None:
        lb = Leaderboard()
        lb.add(_entry("Alice", 50.0))
        lb.add(_entry("Bob", 100.0))
        assert lb.entries[0].name == "Bob"
        assert lb.entries[1].name == "Alice"

    def test_add_multiple_preserves_descending_order(self) -> None:
        lb = Leaderboard()
        for score, name in [(30.0, "C"), (10.0, "D"), (50.0, "A"), (20.0, "B")]:
            lb.add(_entry(name, score))
        scores = [e.score for e in lb.entries]
        assert scores == sorted(scores, reverse=True)

    def test_add_duplicate_scores_both_retained(self) -> None:
        lb = Leaderboard()
        lb.add(_entry("Alice", 75.0))
        lb.add(_entry("Bob", 75.0))
        assert len(lb.entries) == 2
        scores = [e.score for e in lb.entries]
        assert scores == [75.0, 75.0]

    def test_pre_populated_constructor_sorts(self) -> None:
        entries = [_entry("X", 5.0), _entry("Y", 15.0), _entry("Z", 10.0)]
        lb = Leaderboard(entries)
        assert [e.score for e in lb.entries] == [15.0, 10.0, 5.0]


class TestLeaderboardTop:
    """top(n) returns the n highest entries."""

    def test_top_returns_n_entries(self) -> None:
        lb = Leaderboard([_entry(str(i), float(i)) for i in range(20)])
        result = lb.top(5)
        assert len(result) == 5
        assert result[0].score == 19.0
        assert result[4].score == 15.0

    def test_top_default_is_10(self) -> None:
        lb = Leaderboard([_entry(str(i), float(i)) for i in range(15)])
        assert len(lb.top()) == 10

    def test_top_when_fewer_than_n(self) -> None:
        lb = Leaderboard([_entry("A", 1.0), _entry("B", 2.0)])
        assert len(lb.top(10)) == 2

    def test_top_empty_leaderboard(self) -> None:
        lb = Leaderboard()
        assert lb.top(5) == []

    def test_top_does_not_mutate_internal_list(self) -> None:
        lb = Leaderboard([_entry("A", 10.0), _entry("B", 20.0)])
        result = lb.top(5)
        result.clear()
        assert len(lb.entries) == 2


class TestLeaderboardRoundTrip:
    """save() → load() preserves all entries in correct order."""

    def test_basic_round_trip(self, tmp_path: Path) -> None:
        path = tmp_path / "leaderboard.json"
        lb = Leaderboard()
        lb.add(_entry("Alice", 300.0, world=3, ts=1000.0))
        lb.add(_entry("Bob", 100.0, world=1, ts=2000.0))
        lb.add(_entry("Carol", 200.0, world=2, ts=1500.0))
        lb.save(path)

        loaded = Leaderboard.load(path)
        assert [e.name for e in loaded.entries] == ["Alice", "Carol", "Bob"]
        assert [e.score for e in loaded.entries] == [300.0, 200.0, 100.0]

    def test_all_fields_survive_round_trip(self, tmp_path: Path) -> None:
        path = tmp_path / "leaderboard.json"
        entry = _entry("Zephyr", 999.9, world=4, ts=12345.6)
        lb = Leaderboard([entry])
        lb.save(path)

        loaded = Leaderboard.load(path)
        assert len(loaded.entries) == 1
        e = loaded.entries[0]
        assert e.name == "Zephyr"
        assert e.score == pytest.approx(999.9)
        assert e.world_reached == 4
        assert e.timestamp == pytest.approx(12345.6)

    def test_save_produces_human_readable_json(self, tmp_path: Path) -> None:
        path = tmp_path / "leaderboard.json"
        Leaderboard([_entry("X", 1.0)]).save(path)
        text = path.read_text(encoding="utf-8")
        assert "\n" in text
        data = json.loads(text)
        assert isinstance(data, list)
        assert data[0]["name"] == "X"

    def test_empty_leaderboard_round_trip(self, tmp_path: Path) -> None:
        path = tmp_path / "leaderboard.json"
        Leaderboard().save(path)
        loaded = Leaderboard.load(path)
        assert loaded.entries == []


class TestLeaderboardLoadMissing:
    """load() returns an empty Leaderboard when no file is present."""

    def test_missing_file_returns_empty(self, tmp_path: Path) -> None:
        path = tmp_path / "nonexistent.json"
        lb = Leaderboard.load(path)
        assert lb.entries == []

    def test_missing_file_is_usable(self, tmp_path: Path) -> None:
        path = tmp_path / "nonexistent.json"
        lb = Leaderboard.load(path)
        lb.add(_entry("Late", 42.0))
        assert len(lb.entries) == 1


class TestLeaderboardLoadCorrupt:
    """load() returns an empty Leaderboard on corrupt files without raising."""

    def test_empty_file_returns_empty(self, tmp_path: Path) -> None:
        path = tmp_path / "leaderboard.json"
        path.write_text("", encoding="utf-8")
        lb = Leaderboard.load(path)
        assert lb.entries == []

    def test_invalid_json_returns_empty(self, tmp_path: Path) -> None:
        path = tmp_path / "leaderboard.json"
        path.write_text("not json at all!!", encoding="utf-8")
        lb = Leaderboard.load(path)
        assert lb.entries == []

    def test_missing_keys_returns_empty(self, tmp_path: Path) -> None:
        path = tmp_path / "leaderboard.json"
        # Valid JSON list but entries lack required keys
        path.write_text(json.dumps([{"name": "X"}]), encoding="utf-8")
        lb = Leaderboard.load(path)
        assert lb.entries == []
