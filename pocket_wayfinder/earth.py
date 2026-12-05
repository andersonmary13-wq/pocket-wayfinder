"""Return north and navigate Viridian Gym's directional pads."""

from dataclasses import dataclass

from .cinnabar import CINNABAR, PALLET, PALLET_SHORE, ROUTE_ONE, ROUTE_TWENTY_ONE, VIRIDIAN
from .model import Decision, Observation
from .ship import Contact
from .topology import MapExit, WorldTopology

EARTH_GOAL = ("Earn the Earth Badge in Viridian City.", "Conquistar a Insígnia da Terra em Viridian.")
VIRIDIAN_GYM = 0x2D
VIRIDIAN_PADS = frozenset({
    (19, 11), (19, 1), (18, 2), (11, 2), (16, 10), (4, 6),
    (5, 13), (4, 14), (0, 15), (1, 15), (13, 16), (13, 17),
})
RETURN_SHORE = (10, 88)
_GYM_EXIT = (MapExit(VIRIDIAN, 16, 17, "down"), MapExit(VIRIDIAN, 17, 17, "down"))


@dataclass(frozen=True)
class EarthPlan:
    exits: tuple[MapExit, ...] = ()
    contacts: tuple[Contact, ...] = ()
    interaction: tuple[str, str] | None = None
    action: Decision | None = None
    shore: tuple[int, int] | None = None


def _pad(view: Observation, x: int, y: int, direction: str) -> EarthPlan:
    if (view.x, view.y) == (x, y):
        return EarthPlan(action=Decision(direction, *EARTH_GOAL, "Step onto the direction pad.",
                                         "Pisar na seta de direção.", hold_frames=8, settle_frames=210))
    return EarthPlan(exits=(MapExit(VIRIDIAN_GYM, x, y),))


def earth_plan(view: Observation, topology: WorldTopology | None, *, leaving: bool = False) -> EarthPlan:
    room = view.map_id
    if room == VIRIDIAN_GYM:
        if leaving:
            if view.x <= 10:
                return _pad(view, 10, 2, "right")
            if view.y <= 2:
                return _pad(view, 17, 2, "right")
            return EarthPlan(exits=_GYM_EXIT)
        if view.viridian_aisle_blocked and view.y >= 3:
            # Leaving the room restores defeated trainers to their original positions.
            return EarthPlan(exits=_GYM_EXIT)
        if (view.x, view.y) == (11, 1):
            return _pad(view, 11, 1, "down")
        if (view.x, view.y) == (17, 2):
            return _pad(view, 17, 2, "right")
        return EarthPlan(contacts=(Contact(2, 2, "up"), Contact(3, 1, "left")),
                         interaction=("Challenge Giovanni for the Earth Badge.", "Desafiar Giovanni pela Insígnia da Terra."))
    if room == CINNABAR:
        return EarthPlan(exits=(MapExit(ROUTE_TWENTY_ONE, 10, 0, "up"), MapExit(ROUTE_TWENTY_ONE, 11, 0, "up")))
    if room == ROUTE_TWENTY_ONE:
        if not view.surfing:
            if 4 <= view.x <= 7 and view.y in (24, 25):
                return EarthPlan(shore=(view.x, 24))
            return EarthPlan(shore=RETURN_SHORE)
        return EarthPlan(exits=(MapExit(PALLET, 6, 0, "up"),))
    if room == PALLET:
        if view.surfing:
            return EarthPlan(exits=(MapExit(PALLET, *PALLET_SHORE),))
        return EarthPlan(exits=(MapExit(ROUTE_ONE, 11, 0, "up"),))
    if topology is None:
        return EarthPlan()
    target = VIRIDIAN_GYM if room == VIRIDIAN else VIRIDIAN
    return EarthPlan(exits=topology.exits_toward(room, target, last_outdoor=view.last_outdoor))
