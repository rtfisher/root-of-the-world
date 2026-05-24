"""Campaign loading — implemented by the world-loader agent.

Reads every world YAML file under ``content/worlds/``, validates each against the
schema, builds the :class:`Challenge`/:class:`Enemy`/:class:`Room` objects, and
assembles an ordered :class:`Campaign`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from rootoftheworld.challenges.loader import load_challenge
from rootoftheworld.challenges.schema import SchemaError, validate_world
from rootoftheworld.combat.enemy import EncounterResolution, Enemy
from rootoftheworld.worlds.model import Campaign, Room, World


def content_dir() -> Path:
    """Return the path to the bundled ``content/`` directory."""
    return Path(__file__).resolve().parent.parent / "content"


def load_campaign(worlds_dir: Path | None = None) -> Campaign:
    """Load and validate the full campaign.

    Args:
        worlds_dir: Directory of world YAML files; defaults to
            ``<package>/content/worlds``.

    Returns:
        The assembled :class:`Campaign`, worlds ordered by their ``index``.

    Raises:
        SchemaError: Any content file fails validation.
    """
    if worlds_dir is None:
        worlds_dir = content_dir() / "worlds"

    yaml_files = sorted(worlds_dir.glob("*.yaml"))

    worlds: list[World] = []
    for yaml_path in yaml_files:
        world = _load_world_file(yaml_path)
        worlds.append(world)

    # Sort by index so campaign order is always deterministic regardless of
    # filesystem ordering (which differs across operating systems).
    worlds.sort(key=lambda w: w.index)

    return Campaign(worlds=worlds)


def _load_world_file(path: Path) -> World:
    """Parse, validate, and build one :class:`World` from a YAML file.

    Args:
        path: Path to a world YAML file.

    Returns:
        The assembled :class:`World`.

    Raises:
        SchemaError: The file fails schema validation.
    """
    raw_text = path.read_text(encoding="utf-8")
    data: Any = yaml.safe_load(raw_text)

    if not isinstance(data, dict):
        raise SchemaError(f"{path.name}: expected a YAML mapping at the top level")

    # Path-qualify any schema error raised during validation so content authors
    # immediately know which file is broken.
    try:
        validate_world(data)
    except SchemaError as exc:
        raise SchemaError(f"{path.name}: {exc}") from exc

    return _build_world(data, path.name)


def _build_world(data: dict[str, Any], filename: str) -> World:
    """Construct a :class:`World` from a validated data mapping.

    Args:
        data: Validated world data as returned by ``yaml.safe_load``.
        filename: The source filename (used only for future diagnostics).

    Returns:
        The assembled :class:`World`.
    """
    world_id: str = str(data["id"])
    index: int = int(data["index"])
    name: str = str(data["name"])
    theme: str = str(data.get("theme", ""))
    intro_text: str = str(data.get("intro_text", ""))
    outro_text: str = str(data.get("outro_text", ""))
    optional: bool = bool(data.get("optional", False))
    unlock_after: str | None = str(data["unlock_after"]) if "unlock_after" in data else None

    rooms: list[Room] = []
    room_data_list: list[dict[str, Any]] = data["rooms"]
    for i, room_data in enumerate(room_data_list):
        room = _build_room(room_data, world_id=world_id, room_index=i)
        rooms.append(room)

    # If no room is explicitly marked as the boss room, designate the final
    # entry by convention (per the spec: "the last room is the boss room if any
    # room has is_boss_room: true, else the final entry by convention").
    has_explicit_boss = any(r.is_boss_room for r in rooms)
    if not has_explicit_boss and rooms:
        rooms[-1] = Room(
            id=rooms[-1].id,
            name=rooms[-1].name,
            enemy=rooms[-1].enemy,
            description=rooms[-1].description,
            interstitial=rooms[-1].interstitial,
            is_boss_room=True,
        )

    return World(
        id=world_id,
        index=index,
        name=name,
        theme=theme,
        intro_text=intro_text,
        outro_text=outro_text,
        rooms=rooms,
        optional=optional,
        unlock_after=unlock_after,
    )


def _build_room(
    data: dict[str, Any],
    *,
    world_id: str,
    room_index: int,
) -> Room:
    """Construct a :class:`Room` from a validated room data mapping.

    Args:
        data: Validated room data.
        world_id: Parent world id (used only for future diagnostics).
        room_index: 0-based position in the world's room list.

    Returns:
        The assembled :class:`Room`.
    """
    room_id: str = str(data["id"])
    room_name: str = str(data["name"])
    description: str = str(data.get("description", ""))
    interstitial: str = str(data.get("interstitial", ""))
    is_boss_room: bool = bool(data.get("is_boss_room", False))

    enemy = _build_enemy(data["enemy"])

    return Room(
        id=room_id,
        name=room_name,
        enemy=enemy,
        description=description,
        interstitial=interstitial,
        is_boss_room=is_boss_room,
    )


def _build_enemy(data: dict[str, Any]) -> Enemy:
    """Construct an :class:`Enemy` from a validated enemy data mapping.

    Args:
        data: Validated enemy data (as found under a room's ``enemy:`` key).

    Returns:
        The assembled :class:`Enemy` with its ordered challenge phases.
    """
    enemy_id: str = str(data["id"])
    enemy_name: str = str(data["name"])
    max_hp: float = float(data["max_hp"])
    ascii_art: str = str(data.get("ascii_art", ""))
    is_boss: bool = bool(data.get("is_boss", False))
    intro_text: str = str(data.get("intro_text", ""))
    defeat_text: str = str(data.get("defeat_text", ""))
    taunts: list[str] = [str(t) for t in data.get("taunts", [])]

    # Parse the optional resolution key; defaults to DEFEAT if absent.
    resolution_raw: str = str(data.get("resolution", "defeat")).lower()
    try:
        resolution = EncounterResolution(resolution_raw)
    except ValueError as exc:
        # validate_world already checked this; this branch is a safety net.
        raise SchemaError(f"enemy {enemy_id!r}: unknown resolution {resolution_raw!r}") from exc

    # Build each challenge phase via the challenge loader.
    challenges = [load_challenge(c_data) for c_data in data["challenges"]]

    return Enemy(
        id=enemy_id,
        name=enemy_name,
        max_hp=max_hp,
        challenges=challenges,
        ascii_art=ascii_art,
        is_boss=is_boss,
        intro_text=intro_text,
        defeat_text=defeat_text,
        taunts=taunts,
        resolution=resolution,
    )
