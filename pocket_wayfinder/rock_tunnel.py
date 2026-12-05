"""Route from Vermilion to Lavender through the north entrance of Rock Tunnel."""

from .model import Observation
from .ship import NORTH_HOUSE, SOUTH_HOUSE, TUNNEL
from .topology import MapExit, WorldTopology

ROCK_TUNNEL_GOAL = ("Reach Lavender Town through Rock Tunnel.", "Chegar a Lavender pelo Túnel de Pedra.")
LAVENDER = 0x04
ROUTE_NINE, ROUTE_TEN = 0x14, 0x15
TUNNEL_CENTER, TUNNEL_GROUND, TUNNEL_BASEMENT = 0x51, 0x52, 0xE8

_NEXT_MAP = {
    0x5C: 0x05,
    0x05: 0x11,
    0x11: SOUTH_HOUSE,
    SOUTH_HOUSE: TUNNEL,
    TUNNEL: NORTH_HOUSE,
    0x10: 0x03,
    0x03: ROUTE_NINE,
    ROUTE_NINE: ROUTE_TEN,
    TUNNEL_CENTER: ROUTE_TEN,
}
_BOUNDARY = {
    0x03: (MapExit(ROUTE_NINE, 39, 16, "right"), MapExit(ROUTE_NINE, 39, 17, "right")),
    0x10: (MapExit(0x03, 17, 0, "up"), MapExit(0x03, 18, 0, "up")),
    ROUTE_NINE: (MapExit(ROUTE_TEN, 59, 8, "right"), MapExit(ROUTE_TEN, 59, 9, "right")),
    0x16: (MapExit(0x05, 0, 5, "left"), MapExit(0x05, 0, 6, "left")),
    NORTH_HOUSE: (MapExit(0x10, 3, 7, "down"), MapExit(0x10, 4, 7, "down")),
    # Separate sections of each floor share a map ID. The path search picks
    # the eligible ladder reachable from the player's current section.
    TUNNEL_GROUND: (
        MapExit(TUNNEL_BASEMENT, 37, 3), MapExit(TUNNEL_BASEMENT, 17, 11), MapExit(ROUTE_TEN, 15, 33, "down"),
    ),
    TUNNEL_BASEMENT: (MapExit(TUNNEL_GROUND, 27, 3), MapExit(TUNNEL_GROUND, 3, 3)),
}


def rock_tunnel_exits(view: Observation, topology: WorldTopology | None, *, heal: bool = False) -> tuple[MapExit, ...]:
    room = view.map_id
    if room == ROUTE_TEN:
        if view.y >= 53:
            return tuple(MapExit(LAVENDER, x, 71, "down") for x in range(6, 10))
        return (MapExit(TUNNEL_CENTER, 11, 19),) if heal else (MapExit(TUNNEL_GROUND, 8, 17),)
    if room in _BOUNDARY:
        return _BOUNDARY[room]
    if topology is None:
        return ()
    target = _NEXT_MAP.get(room, view.last_outdoor)
    if target is None or target == room:
        return ()
    return topology.exits_toward(room, target, last_outdoor=view.last_outdoor)
