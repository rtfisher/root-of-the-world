"""World/room/campaign data model."""

from __future__ import annotations

from dataclasses import dataclass

from rootoftheworld.combat.enemy import Enemy


@dataclass
class Room:
    """One room in a world — a single duel.

    Attributes:
        id: Unique identifier.
        name: Display name.
        enemy: The enemy guarding this room.
        description: Flavour text shown on entry.
        interstitial: Optional lore shown before the room (world intros use this).
        is_boss_room: True for the world's final room.
    """

    id: str
    name: str
    enemy: Enemy
    description: str = ""
    interstitial: str = ""
    is_boss_room: bool = False


@dataclass
class World:
    """A themed realm — an ordered run of rooms ending in a boss.

    Attributes:
        id: Unique identifier.
        index: 1-based ordering position (campaign worlds 1..4; optional
            post-game levels follow).
        name: Display name (e.g. "The Hamlet of Home").
        theme: Short theme tag.
        intro_text: The interstitial shown when the world begins.
        rooms: The rooms in play order; the last is the boss room.
        outro_text: Flavour text shown after the world's last room is cleared,
            on the WorldTransitionScreen. Defaults to "" for back-compat.
        optional: True for a post-game level (e.g. the Sundered Sanctum). Optional
            levels are not part of the normal campaign and have a true ending.
        unlock_after: For an optional level, the ``id`` of the world that must be
            completed before it unlocks (e.g. ``"world4"``). ``None`` for campaign
            worlds, which unlock in ``index`` order.
    """

    id: str
    index: int
    name: str
    theme: str
    intro_text: str
    rooms: list[Room]
    outro_text: str = ""
    optional: bool = False
    unlock_after: str | None = None

    @property
    def boss_room(self) -> Room:
        """The world's final (boss) room."""
        return self.rooms[-1]


@dataclass
class Campaign:
    """The full ordered set of worlds — the campaign plus any optional levels."""

    worlds: list[World]

    def world(self, index: int) -> World:
        """Return the 1-based ``index``-th world."""
        return self.worlds[index - 1]

    @property
    def campaign_worlds(self) -> list[World]:
        """The mandatory campaign worlds (Worlds 1-4), in order."""
        return [w for w in self.worlds if not w.optional]

    @property
    def optional_worlds(self) -> list[World]:
        """The optional post-game levels (e.g. the Sundered Sanctum)."""
        return [w for w in self.worlds if w.optional]
