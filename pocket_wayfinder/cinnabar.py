"""Reach Cinnabar using the Pallet Town sea route."""

from .celadon import TreeApproach
from .fuchsia import FUCHSIA, ROUTE_FIFTEEN, ROUTE_FOURTEEN, ROUTE_THIRTEEN, ROUTE_TWELVE
from .model import Observation
from .topology import MapExit, WorldTopology

CINNABAR_GOAL = ("Reach Cinnabar Island by sea.", "Chegar à Ilha de Cinnabar pelo mar.")
CINNABAR, PALLET, VIRIDIAN = 0x08, 0x00, 0x01
ROUTE_ONE, ROUTE_TWO, ROUTE_ELEVEN, ROUTE_TWENTY_ONE = 0x0C, 0x0D, 0x16, 0x20
PALLET_SHORE = (6, 13)

_EXITS = {
    FUCHSIA: (MapExit(ROUTE_FIFTEEN, 39, 16, "right"), MapExit(ROUTE_FIFTEEN, 39, 17, "right")),
    0xB8: (MapExit(ROUTE_FIFTEEN, 7, 4, "right"), MapExit(ROUTE_FIFTEEN, 7, 5, "right")),
    ROUTE_FOURTEEN: (MapExit(ROUTE_THIRTEEN, 19, 12, "right"),),
    ROUTE_THIRTEEN: (MapExit(ROUTE_TWELVE, 51, 0, "up"),),
    ROUTE_TWELVE: (MapExit(ROUTE_ELEVEN, 0, 62, "left"),),
    0x54: (MapExit(ROUTE_ELEVEN, 0, 4, "left"), MapExit(ROUTE_ELEVEN, 0, 5, "left")),
    ROUTE_ELEVEN: (MapExit(0x55, 4, 5),),
    0x55: (MapExit(0xC5, 4, 4),),
    0xC5: (MapExit(0x2E, 5, 5),),
    0x2E: (MapExit(ROUTE_TWO, 2, 7, "down"), MapExit(ROUTE_TWO, 3, 7, "down")),
    0x31: (MapExit(ROUTE_TWO, 4, 7, "down"), MapExit(ROUTE_TWO, 5, 7, "down")),
    VIRIDIAN: (MapExit(ROUTE_ONE, 20, 35, "down"),),
    ROUTE_ONE: (MapExit(PALLET, 11, 35, "down"),),
    PALLET: (MapExit(ROUTE_TWENTY_ONE, 6, 17, "down"),),
    ROUTE_TWENTY_ONE: (MapExit(CINNABAR, 10, 89, "down"), MapExit(CINNABAR, 11, 89, "down")),
}


def cinnabar_tree(view: Observation) -> TreeApproach | None:
    if view.map_id != ROUTE_TWO:
        return None
    if view.y < 22:
        approach = ((15, 21), (15, 22), "down")
    elif view.y >= 39 and view.x >= 13:
        approach = ((13, 68), (12, 68), "left")
    else:
        return None
    return None if (*approach[1], True) in view.terrain_changes else approach


def cinnabar_shore(view: Observation) -> tuple[tuple[int, int], str] | None:
    if view.surfing:
        return None
    if view.map_id == PALLET:
        return PALLET_SHORE, "down"
    if view.map_id == ROUTE_TWENTY_ONE and 4 <= view.x <= 7 and view.y in (24, 25):
        return (view.x, view.y), "up" if view.y == 24 else "down"
    return None


def cinnabar_exits(view: Observation, topology: WorldTopology | None) -> tuple[MapExit, ...]:
    room = view.map_id
    if room == ROUTE_FIFTEEN:
        return (MapExit(0xB8, 7, 8, "right"), MapExit(0xB8, 7, 9, "right")) if view.x < 8 else (
            MapExit(ROUTE_FOURTEEN, 59, 8, "right"), MapExit(ROUTE_FOURTEEN, 59, 9, "right"),
        )
    if room == ROUTE_THIRTEEN and view.y == 4 and 0 <= view.x < 12:
        # The Bird Keeper closes this west-facing lane at (12, 4).
        # Return to Route 14 and use the path below it.
        return (MapExit(ROUTE_FOURTEEN, 0, 4, "left"),)
    if room == ROUTE_TWO:
        if view.y < 36:
            return (MapExit(0x31, 16, 35),)
        return tuple(MapExit(VIRIDIAN, x, 71, "down") for x in range(7, 10))
    if room == ROUTE_ELEVEN and view.x >= 58:
        return (MapExit(0x54, 58, 8, "left"), MapExit(0x54, 58, 9, "left"))
    if room in _EXITS:
        return _EXITS[room]
    if topology is None or view.last_outdoor is None:
        return ()
    return topology.exits_toward(room, view.last_outdoor, last_outdoor=view.last_outdoor)
