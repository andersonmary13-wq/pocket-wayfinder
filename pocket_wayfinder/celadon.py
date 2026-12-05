"""Plan a legal route from Lavender to Erika through the west–east tunnel."""

from dataclasses import dataclass

from .model import Observation
from .ship import Contact
from .topology import MapExit, WorldTopology

ERIKA_GOAL = ("Earn the Rainbow Badge from Erika.", "Conquistar a Insígnia do Arco-Íris de Erika.")
LAVENDER, CELADON, SAFFRON = 0x04, 0x06, 0x0A
ROUTE_SEVEN, ROUTE_EIGHT = 0x12, 0x13
WEST_ENTRANCE, WEST_ENTRANCE_COPY, EAST_ENTRANCE = 0x4D, 0x4E, 0x50
EAST_WEST_TUNNEL = 0x79
CELADON_CENTER, CELADON_GYM, LAVENDER_CENTER = 0x85, 0x86, 0x8D

TreeApproach = tuple[tuple[int, int], tuple[int, int], str]

_CITY_TREE = (35, 32)
_GYM_TREE = (5, 7)
_CLOSED_GATES = frozenset({SAFFRON, 0x4C, 0x4F})
_ROUTE_WEST = {
    LAVENDER: (MapExit(ROUTE_EIGHT, 0, 8, "left"),),
    ROUTE_EIGHT: (MapExit(EAST_ENTRANCE, 13, 3),),
    EAST_ENTRANCE: (MapExit(EAST_WEST_TUNNEL, 4, 4),),
    EAST_WEST_TUNNEL: (MapExit(WEST_ENTRANCE, 2, 5),),
    ROUTE_SEVEN: (MapExit(CELADON, 0, 2, "left"), MapExit(CELADON, 0, 3, "left")),
}


@dataclass(frozen=True)
class CeladonPlan:
    exits: tuple[MapExit, ...] = ()
    contacts: tuple[Contact, ...] = ()
    interaction: tuple[str, str] | None = None
    tree: TreeApproach | None = None


def _door_exit(destination: int, columns: tuple[int, int], y: int) -> tuple[MapExit, ...]:
    return tuple(MapExit(destination, column, y, "down") for column in columns)


def _city_gym_side(view: Observation) -> bool:
    # The southern lane is separated from the city by buildings and one tree.
    return 2 <= view.x <= 36 and 27 <= view.y <= 34 and (view.x <= 21 or view.y >= 33)


def _city_plan(view: Observation, heal: bool) -> CeladonPlan:
    gym_side = _city_gym_side(view)
    if gym_side == heal and (*_CITY_TREE, True) not in view.terrain_changes:
        approach, facing = ((35, 33), "up") if heal else ((35, 31), "down")
        return CeladonPlan(tree=(approach, _CITY_TREE, facing))
    destination = MapExit(CELADON_CENTER, 41, 9) if heal else MapExit(CELADON_GYM, 12, 27)
    return CeladonPlan(exits=(destination,))


def _gym_plan(view: Observation, heal: bool) -> CeladonPlan:
    beyond_tree = 3 <= view.x <= 6 and 3 <= view.y <= 6
    if beyond_tree == heal and (*_GYM_TREE, True) not in view.terrain_changes:
        approach, facing = ((5, 6), "down") if heal else ((5, 8), "up")
        return CeladonPlan(tree=(approach, _GYM_TREE, facing))
    if heal:
        return CeladonPlan(exits=_door_exit(CELADON, (4, 5), 17))
    return CeladonPlan(contacts=(Contact(4, 4, "up"),), interaction=("Challenge Erika.", "Desafiar Erika."))


def westbound_passage(view: Observation) -> tuple[MapExit, ...] | None:
    """Give westbound exits through Route 8 and the Underground Path."""
    room = view.map_id
    if room in (WEST_ENTRANCE, WEST_ENTRANCE_COPY):
        # From inside the terminal the return door uses LAST_MAP, which can
        # still report Route 8 until the west-side exit script completes.
        return _door_exit(ROUTE_SEVEN, (3, 4), 7)
    return _ROUTE_WEST.get(room)


def celadon_plan(view: Observation, topology: WorldTopology | None, *, heal: bool = False) -> CeladonPlan:
    """Choose a reachable exit, field move approach, or conversation target."""
    room = view.map_id
    if not heal and view.badges & 8:
        return CeladonPlan()
    if room == CELADON:
        return _city_plan(view, heal)
    if room == CELADON_GYM:
        return _gym_plan(view, heal)
    if room in (LAVENDER_CENTER, CELADON_CENTER):
        if heal:
            return CeladonPlan(contacts=(Contact(3, 3, "up"),),
                               interaction=("Ask the nurse to heal the team.", "Pedir à enfermeira para recuperar a equipe."))
        return CeladonPlan(exits=_door_exit(LAVENDER if room == LAVENDER_CENTER else CELADON, (3, 4), 7))
    if room == LAVENDER and heal:
        return CeladonPlan(exits=(MapExit(LAVENDER_CENTER, 3, 5),))
    westward = westbound_passage(view)
    if westward is not None:
        return CeladonPlan(exits=westward)
    if topology is None:
        return CeladonPlan()
    target = LAVENDER if view.last_outdoor == LAVENDER else CELADON
    return CeladonPlan(exits=topology.exits_toward(room, target, last_outdoor=view.last_outdoor, blocked=_CLOSED_GATES))
