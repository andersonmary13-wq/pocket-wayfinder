"""Plan the trip from Bill's ticket to the S.S. Anne captain."""

from dataclasses import dataclass

from .model import Observation
from .topology import MapExit, WorldTopology

SHIP_GOAL = ("Get HM01 from the S.S. Anne captain.", "Receber o HM01 do capitão do S.S. Anne.")
EXIT_SHIP_GOAL = ("Return to Vermilion City with HM01.", "Voltar a Vermilion com o HM01.")

CERULEAN, VERMILION, SAFFRON = 0x03, 0x05, 0x0A
ROUTE_FIVE, ROUTE_SIX, ROUTE_TWENTY_FOUR, ROUTE_TWENTY_FIVE = 0x10, 0x11, 0x23, 0x24
TRASHED_HOUSE, TRASHED_HOUSE_COPY = 0x3E, 0x45
NORTH_HOUSE, SOUTH_HOUSE, TUNNEL = 0x47, 0x4A, 0x77
BILLS_HOUSE, DOCK = 0x58, 0x5E
SHIP_FIRST_DECK, SHIP_SECOND_DECK, CAPTAINS_ROOM = 0x5F, 0x60, 0x65
SHIP_BOW, SHIP_THIRD_DECK = 0x63, 0x61

# The gate guards bar the city at this point of the campaign. The North–South
# Underground Path stays available through the side entrances on Routes 5 and 6.
_CLOSED_GATES = frozenset({SAFFRON, 0x46, 0x49, 0x4D, 0x4F})
_NEXT_AREA = {
    ROUTE_TWENTY_FIVE: CERULEAN,
    ROUTE_TWENTY_FOUR: CERULEAN,
    ROUTE_FIVE: NORTH_HOUSE,
    NORTH_HOUSE: TUNNEL,
    TUNNEL: SOUTH_HOUSE,
    ROUTE_SIX: VERMILION,
    DOCK: SHIP_FIRST_DECK,
    SHIP_FIRST_DECK: SHIP_SECOND_DECK,
    SHIP_SECOND_DECK: CAPTAINS_ROOM,
}


@dataclass(frozen=True)
class Contact:
    x: int
    y: int
    facing: str


@dataclass(frozen=True)
class ShipPlan:
    exits: tuple[MapExit, ...] = ()
    contacts: tuple[Contact, ...] = ()
    interaction: tuple[str, str] | None = None


def received_hm01(view: Observation) -> bool:
    return "hm01_received" in view.story_flags


def aboard_ship(view: Observation) -> bool:
    return DOCK <= view.map_id <= 0x68


def leave_ship(view: Observation, topology: WorldTopology | None) -> tuple[MapExit, ...]:
    if view.map_id == DOCK:
        return (MapExit(VERMILION, 14, 0, "up"),)
    if view.map_id == CAPTAINS_ROOM:
        return (MapExit(SHIP_SECOND_DECK, 0, 7, "down"),)
    if view.map_id == SHIP_BOW:
        return (MapExit(SHIP_THIRD_DECK, 13, 6, "right"), MapExit(SHIP_THIRD_DECK, 13, 7, "right"))
    if topology is None:
        return ()
    return topology.exits_toward(view.map_id, DOCK, last_outdoor=view.last_outdoor)


def ship_plan(view: Observation, topology: WorldTopology | None) -> ShipPlan:
    """Return eligible exits or the local interaction for the current map."""
    if "ss_ticket_received" not in view.story_flags or received_hm01(view):
        return ShipPlan()
    room = view.map_id
    if room == CAPTAINS_ROOM:
        return ShipPlan(
            contacts=(Contact(4, 3, "up"), Contact(3, 2, "right"), Contact(5, 2, "left")),
            interaction=("Help the captain.", "Ajudar o capitão."),
        )
    if room == SHIP_BOW:
        return ShipPlan(exits=(MapExit(SHIP_THIRD_DECK, 13, 6, "right"),
                               MapExit(SHIP_THIRD_DECK, 13, 7, "right")))
    if room == CERULEAN and "cerulean_rocket_defeated" not in view.story_flags:
        # Bill's ticket moves the guard away from the front of the house.
        # The rear door opens onto the lane where the Rocket thief waits.
        if view.x >= 27 and view.y <= 10:
            return ShipPlan(
                contacts=(Contact(30, 7, "down"), Contact(30, 9, "up"), Contact(29, 8, "right")),
                interaction=("Confront the Rocket thief.", "Enfrentar o ladrão da Equipe Rocket."),
            )
        return ShipPlan(exits=(MapExit(TRASHED_HOUSE, 27, 11, "up"),))
    if room in (TRASHED_HOUSE, TRASHED_HOUSE_COPY):
        return ShipPlan(exits=(MapExit(CERULEAN, 3, 0, "up"),))
    if room == BILLS_HOUSE:
        return ShipPlan(exits=(MapExit(ROUTE_TWENTY_FIVE, 2, 7, "down"),
                               MapExit(ROUTE_TWENTY_FIVE, 3, 7, "down")))
    if room == SOUTH_HOUSE:
        # The exit script updates LAST_MAP to Route 6 even when the player
        # entered the building from the tunnel on the Route 5 side.
        return ShipPlan(exits=(MapExit(ROUTE_SIX, 3, 7, "down"), MapExit(ROUTE_SIX, 4, 7, "down")))
    if room == VERMILION:
        # The approach from (18, 30) invokes the sailor's ticket check.
        return ShipPlan(exits=(MapExit(DOCK, 18, 31, "down"),))
    if topology is None:
        return ShipPlan()
    if room == CERULEAN:
        destination = ROUTE_FIVE
    elif room in _NEXT_AREA:
        destination = _NEXT_AREA[room]
    else:
        aboard = SHIP_FIRST_DECK <= room <= 0x68
        destination = CAPTAINS_ROOM if aboard else view.last_outdoor
        if destination is None or destination in _CLOSED_GATES:
            destination = VERMILION
    exits = topology.exits_toward(room, destination, last_outdoor=view.last_outdoor, blocked=_CLOSED_GATES)
    return ShipPlan(exits=exits)
