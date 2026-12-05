"""Collect both Safari rewards and take the Gold Teeth to the Warden."""

from dataclasses import dataclass

from .fuchsia import FUCHSIA, SAFARI_GATE, WARDENS_HOUSE
from .model import Decision, Observation
from .ship import Contact
from .topology import MapExit, WorldTopology

SAFARI_GOAL = ("Find Surf and the Gold Teeth in the Safari Zone.", "Encontrar Surfe e os Dentes de Ouro na Zona Safari.")
WARDEN_GOAL = ("Return the Gold Teeth to the Warden.", "Devolver os Dentes de Ouro ao Guarda.")
EAST, NORTH, WEST, CENTER, SECRET_HOUSE = 0xD9, 0xDA, 0xDB, 0xDC, 0xDE

_ENTER = {
    SAFARI_GATE: (MapExit(CENTER, 3, 0, "up"), MapExit(CENTER, 4, 0, "up")),
    CENTER: (MapExit(EAST, 29, 11, "right"),),
    EAST: (MapExit(NORTH, 0, 4, "left"),),
    NORTH: (MapExit(WEST, 3, 35, "down"),),
}
_LEAVE = {
    SECRET_HOUSE: (MapExit(WEST, 2, 7, "down"), MapExit(WEST, 3, 7, "down")),
    WEST: (MapExit(NORTH, 20, 0, "up"), MapExit(NORTH, 21, 0, "up")),
    NORTH: (MapExit(EAST, 39, 30, "right"),),
    EAST: (MapExit(CENTER, 0, 23, "left"),),
    CENTER: (MapExit(SAFARI_GATE, 14, 25, "down"), MapExit(SAFARI_GATE, 15, 25, "down")),
    SAFARI_GATE: (MapExit(FUCHSIA, 3, 5, "down"), MapExit(FUCHSIA, 4, 5, "down")),
}


@dataclass(frozen=True)
class SafariPlan:
    exits: tuple[MapExit, ...] = ()
    contacts: tuple[Contact, ...] = ()
    interaction: tuple[str, str] | None = None


def safari_plan(view: Observation, topology: WorldTopology | None, *, returning: bool = False) -> SafariPlan:
    room = view.map_id
    if returning and room == WARDENS_HOUSE:
        return SafariPlan(contacts=(Contact(2, 4, "up"),),
                          interaction=("Give the Gold Teeth to the Warden.", "Entregar os Dentes de Ouro ao Guarda."))
    if returning and room in _LEAVE:
        return SafariPlan(exits=_LEAVE[room])
    if not returning:
        if room == WEST:
            if "gold_teeth_collected" not in view.story_flags:
                return SafariPlan(contacts=(Contact(20, 7, "left"),),
                                  interaction=("Pick up the Gold Teeth.", "Pegar os Dentes de Ouro."))
            return SafariPlan(exits=(MapExit(SECRET_HOUSE, 3, 3, "up"),))
        if room == SECRET_HOUSE:
            return SafariPlan(contacts=(Contact(3, 4, "up"),),
                              interaction=("Speak to the Safari attendant.", "Falar com o atendente da Zona Safari."))
        if room in _ENTER:
            return SafariPlan(exits=_ENTER[room])
    if topology is None:
        return SafariPlan()
    destination = WARDENS_HOUSE if returning else SAFARI_GATE
    return SafariPlan(exits=topology.exits_toward(room, destination, last_outdoor=view.last_outdoor))


def leave_safari_encounter(view: Observation) -> Decision | None:
    if view.mode != "safari_battle" or "safari_active" not in view.story_flags:
        return None
    button = "a" if view.cursor == 3 else "right" if view.cursor < 2 else "down"
    return Decision(button, *SAFARI_GOAL, "Leave the Safari encounter.", "Sair do encontro da Zona Safari.")
