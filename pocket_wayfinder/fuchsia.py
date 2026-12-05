"""Route from Lavender to Fuchsia and approach its Gym."""

from .celadon import LAVENDER, ROUTE_EIGHT, SAFFRON
from .model import Observation
from .saffron import EAST_GATE
from .ship import Contact
from .topology import MapExit, WorldTopology

FUCHSIA_GOAL = ("Reach Fuchsia City past Snorlax.", "Chegar a Fuchsia passando por Snorlax.")
KOGA_GOAL = ("Earn the Soul Badge from Koga.", "Conquistar a Insígnia da Alma de Koga.")
FUCHSIA, FUCHSIA_CENTER, WARDENS_HOUSE, SAFARI_GATE, FUCHSIA_GYM = 0x07, 0x9A, 0x9B, 0x9C, 0x9D
ROUTE_TWELVE, ROUTE_THIRTEEN, ROUTE_FOURTEEN, ROUTE_FIFTEEN = 0x17, 0x18, 0x19, 0x1A
_ROUTE_TWELVE_GATE, _ROUTE_FIFTEEN_GATE = 0x57, 0xB8

SNORLAX_NORTH = (10, 61)
_SOUTH_ROADS = {ROUTE_TWELVE: ROUTE_THIRTEEN, ROUTE_THIRTEEN: ROUTE_FOURTEEN, ROUTE_FOURTEEN: ROUTE_FIFTEEN}
_DEPARTURES = {
    SAFFRON: (MapExit(ROUTE_EIGHT, 39, 17, "right"), MapExit(ROUTE_EIGHT, 39, 18, "right")),
    EAST_GATE: (MapExit(ROUTE_EIGHT, 5, 3, "right"), MapExit(ROUTE_EIGHT, 5, 4, "right")),
    LAVENDER: (MapExit(ROUTE_TWELVE, 8, 17, "down"), MapExit(ROUTE_TWELVE, 9, 17, "down")),
    _ROUTE_TWELVE_GATE: (MapExit(ROUTE_TWELVE, 4, 7, "down"), MapExit(ROUTE_TWELVE, 5, 7, "down")),
    _ROUTE_FIFTEEN_GATE: (MapExit(ROUTE_FIFTEEN, 0, 4, "left"), MapExit(ROUTE_FIFTEEN, 0, 5, "left")),
}


def blocked_by_snorlax(view: Observation) -> bool:
    return view.map_id == ROUTE_TWELVE and 21 <= view.y <= 62 and "route12_snorlax_cleared" not in view.story_flags


def fuchsia_exits(view: Observation, topology: WorldTopology | None) -> tuple[MapExit, ...]:
    room = view.map_id
    if room in _DEPARTURES:
        return _DEPARTURES[room]
    if room == ROUTE_EIGHT:
        if view.x <= 1:
            return (MapExit(EAST_GATE, 1, 9, "right"), MapExit(EAST_GATE, 1, 10, "right"))
        return (MapExit(LAVENDER, 59, 8, "right"),)
    if room == ROUTE_TWELVE and view.y < 21:
        return (MapExit(_ROUTE_TWELVE_GATE, 10, 15, "down"), MapExit(_ROUTE_TWELVE_GATE, 11, 15, "down"))
    if room == ROUTE_FIFTEEN:
        if view.x >= 8:
            return (MapExit(_ROUTE_FIFTEEN_GATE, 14, 8, "left"), MapExit(_ROUTE_FIFTEEN_GATE, 14, 9, "left"))
        return (MapExit(FUCHSIA, 0, 8, "left"), MapExit(FUCHSIA, 0, 9, "left"))
    if topology is None:
        return ()
    target = _SOUTH_ROADS.get(room, LAVENDER)
    return topology.exits_toward(room, target, last_outdoor=view.last_outdoor)


def koga_contacts() -> tuple[Contact, ...]:
    return Contact(4, 11, "up"), Contact(5, 10, "left"), Contact(4, 9, "down")
