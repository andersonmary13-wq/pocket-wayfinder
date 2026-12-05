"""Plan Victory Road pushes and the Pokémon League rooms."""

from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache

from .model import DIRECTIONS, Observation
from .ship import Contact
from .topology import MapExit, WorldTopology

LEAGUE_GOAL = ("Reach and win the Pokémon League.", "Chegar à Liga Pokémon e vencer o desafio.")
LEAGUE_REST_GOAL = ("Recover before the Elite Four.", "Recuperar a equipe antes da Elite dos Quatro.")
BATTLE_MEDICINE = ("Full Restore", "Max Potion", "Hyper Potion", "Super Potion", "Potion")

VIRIDIAN, ROUTE_TWENTY_TWO, ROUTE_TWENTY_THREE = 0x01, 0x21, 0x22
ROUTE_TWENTY_TWO_GATE, INDIGO, INDIGO_LOBBY = 0xC1, 0x09, 0xAE
VICTORY_FIRST, VICTORY_SECOND, VICTORY_THIRD = 0x6C, 0xC2, 0xC6
LORELEI, BRUNO, AGATHA, LANCE, CHAMPION, HALL_OF_FAME = 0xF5, 0xF6, 0xF7, 0x71, 0x78, 0x76

VICTORY_FLOORS = frozenset({VICTORY_FIRST, VICTORY_SECOND, VICTORY_THIRD})
_SECOND_FLOOR_NORTHWEST_LADDER = (1, 1)
_SECOND_FLOOR_MAIN_LADDER = (23, 7)
_THIRD_FLOOR_RETURN_LADDERS = frozenset({(2, 0), (23, 7)})
_LEAGUE_ROOMS = {
    LORELEI: ("Lorelei", "lorelei_defeated", BRUNO, (5, 3), (4, 5)),
    BRUNO: ("Bruno", "bruno_defeated", AGATHA, (5, 3), (4, 5)),
    AGATHA: ("Agatha", "agatha_defeated", LANCE, (5, 3), (4, 5)),
    LANCE: ("Lance", "lance_defeated", CHAMPION, (6, 2), (5, 6)),
    CHAMPION: ("Blue", "champion_defeated", HALL_OF_FAME, (4, 3), (3, 4)),
}
LEAGUE_BATTLE_ROOMS = frozenset(_LEAGUE_ROOMS)


@dataclass(frozen=True)
class LeaguePlan:
    exits: tuple[MapExit, ...] = ()
    contacts: tuple[Contact, ...] = ()
    interaction: tuple[str, str] | None = None
    push_toward: tuple[int, int] | None = None
    shore: tuple[int, int] | None = None


def _boulder_target(view: Observation) -> tuple[int, int] | None:
    flags = view.story_flags
    if view.map_id == VICTORY_FIRST and "victory_road_1_switch" not in flags:
        return 17, 13
    if view.map_id == VICTORY_SECOND:
        if "victory_road_2_switch_a" not in flags:
            return 1, 16
        if "victory_road_boulder_dropped" in flags and "victory_road_2_switch_b" not in flags:
            return 9, 16
    if view.map_id == VICTORY_THIRD:
        if "victory_road_3_switch" not in flags:
            return 3, 5
        if "victory_road_boulder_dropped" not in flags:
            return 23, 15
    return None


@lru_cache(maxsize=96)
def push_action(topology: WorldTopology, map_id: int, player: tuple[int, int],
                boulders: tuple[tuple[int, int], ...], target: tuple[int, int],
                changes: tuple[tuple[int, int, bool], ...], map_blocks: bytes = b"") -> str | None:
    """Find a legal first move toward the target without moving any game state."""
    opened = {(x, y) for x, y, walkable in changes if walkable}
    closed = {(x, y) for x, y, walkable in changes if not walkable}
    terrain = topology.walkable_terrain(map_id).union(opened).difference(closed)
    incidental = {(exit.x, exit.y) for exit in topology.possible_exits(map_id)}
    candidates = deque((player, rock, frozenset(boulders) - {rock}, "") for rock in boulders)
    seen = {(position, rock, others) for position, rock, others, _ in candidates}
    while candidates:
        position, rock, others, first = candidates.popleft()
        if rock == target:
            return first or None
        for button, (dx, dy) in DIRECTIONS.items():
            adjacent = (position[0] + dx, position[1] + dy)
            if adjacent in others or adjacent in incidental or adjacent not in terrain:
                continue
            if map_blocks or (adjacent not in opened and position not in opened):
                if topology.terrain_step(map_id, *position, button, map_blocks=map_blocks) != adjacent:
                    continue
            destination = rock
            if adjacent == rock:
                destination = (rock[0] + dx, rock[1] + dy)
                if destination in others or (destination in incidental and destination != target):
                    continue
                if destination not in terrain:
                    continue
                if (map_blocks or (destination not in opened and position not in opened)) and not (
                    topology.boulder_step_allowed(map_id, position, destination, map_blocks=map_blocks)
                ):
                    continue
            state = (adjacent, destination, others)
            if state not in seen:
                seen.add(state)
                candidates.append((*state, first or button))
    return None


def _ladder_step(view: Observation, topology: WorldTopology,
                 destinations: frozenset[tuple[int, int]], *,
                 obstacles: Mapping[tuple[int, int, int, str], int] | None = None) -> str | None:
    start = (view.x, view.y)
    boulders = frozenset(view.boulders)
    warps = {(exit.x, exit.y) for exit in topology.possible_exits(view.map_id)}
    blocked = boulders | (warps - destinations)
    pending = deque([(start, "")])
    seen = {start}
    while pending:
        tile, first = pending.popleft()
        for direction in DIRECTIONS:
            if obstacles and obstacles.get((view.map_id, *tile, direction), 0) >= 2:
                continue
            step = topology.terrain_step(view.map_id, *tile, direction, map_blocks=view.map_blocks)
            if step is None or step in blocked:
                continue
            if step in destinations:
                return first or direction
            if step not in seen:
                seen.add(step)
                pending.append((step, first or direction))
    return None


def victory_recovery_step(view: Observation, topology: WorldTopology, *, unsolved: bool = False,
                          obstacles: Mapping[tuple[int, int, int, str], int] | None = None) -> str | None:
    if view.map_id == VICTORY_THIRD and unsolved:
        # Re-entering the floor restores the movable boulders to their native positions.
        return _ladder_step(view, topology, _THIRD_FLOOR_RETURN_LADDERS, obstacles=obstacles)
    if view.map_id != VICTORY_SECOND or "victory_road_2_switch_a" not in view.story_flags:
        return None
    northwest = _ladder_step(view, topology, frozenset({_SECOND_FLOOR_NORTHWEST_LADDER}), obstacles=obstacles)
    if northwest and _ladder_step(view, topology, frozenset({_SECOND_FLOOR_MAIN_LADDER})) is None:
        return northwest
    return None


def league_plan(view: Observation, topology: WorldTopology | None, *, heal: bool = False) -> LeaguePlan:
    room = view.map_id
    if room in _LEAGUE_ROOMS:
        name, flag, next_room, approach, doors = _LEAGUE_ROOMS[room]
        if flag in view.story_flags:
            return LeaguePlan(exits=tuple(MapExit(next_room, x, 0, "up") for x in doors))
        return LeaguePlan(contacts=(Contact(*approach, "up"),),
                          interaction=(f"Challenge {name}.", f"Desafiar {name}."))
    if room == INDIGO_LOBBY:
        if heal:
            return LeaguePlan(contacts=(Contact(7, 7, "up"),),
                              interaction=("Ask the nurse to heal the team.", "Pedir à enfermeira para recuperar a equipe."))
        return LeaguePlan(exits=(MapExit(LORELEI, 8, 0, "up"),))
    if room == ROUTE_TWENTY_TWO_GATE:
        return LeaguePlan(exits=(MapExit(ROUTE_TWENTY_THREE, 4, 0, "up"),
                                 MapExit(ROUTE_TWENTY_THREE, 5, 0, "up")))
    if room == ROUTE_TWENTY_THREE:
        if view.y <= 31 and view.x >= 10:
            return LeaguePlan(exits=(MapExit(INDIGO, 9, 0, "up"), MapExit(INDIGO, 10, 0, "up")))
        if not view.surfing:
            if view.y >= 104:
                return LeaguePlan(shore=(10, 104))
            if view.y in (90, 91):
                return LeaguePlan(shore=(9, 90))
        return LeaguePlan(exits=(MapExit(VICTORY_FIRST, 4, 31),))
    if room in VICTORY_FLOORS:
        target = _boulder_target(view)
        if target is not None:
            return LeaguePlan(push_toward=target)
        if room == VICTORY_FIRST:
            return LeaguePlan(exits=(MapExit(VICTORY_SECOND, 1, 1),))
        if room == VICTORY_THIRD:
            ladder = (26, 8) if "victory_road_2_switch_b" in view.story_flags else (23, 15)
            return LeaguePlan(exits=(MapExit(VICTORY_SECOND, *ladder),))
        if "victory_road_2_switch_b" in view.story_flags:
            if view.x >= 25 and 7 <= view.y <= 9:
                return LeaguePlan(exits=(MapExit(ROUTE_TWENTY_THREE, 29, 7, "right"),
                                         MapExit(ROUTE_TWENTY_THREE, 29, 8, "right")))
            return LeaguePlan(exits=(MapExit(VICTORY_THIRD, 25, 14),))
        return LeaguePlan(exits=(MapExit(VICTORY_THIRD, *_SECOND_FLOOR_MAIN_LADDER),))
    if topology is None:
        return LeaguePlan()
    route = {VIRIDIAN: ROUTE_TWENTY_TWO, ROUTE_TWENTY_TWO: ROUTE_TWENTY_TWO_GATE, INDIGO: INDIGO_LOBBY}
    destination = route.get(room, VIRIDIAN)
    return LeaguePlan(exits=topology.exits_toward(room, destination, last_outdoor=view.last_outdoor))
