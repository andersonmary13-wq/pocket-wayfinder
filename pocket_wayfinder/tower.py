"""Plan the return to Lavender and the rescue at Pokémon Tower."""

from dataclasses import dataclass
import unicodedata

from .celadon import CELADON, EAST_ENTRANCE, EAST_WEST_TUNNEL, LAVENDER, ROUTE_EIGHT, ROUTE_SEVEN, WEST_ENTRANCE
from .model import Observation
from .ship import Contact
from .topology import MapExit, WorldTopology

FUJI_GOAL = ("Rescue Mr. Fuji and receive the Poké Flute.", "Resgatar o Sr. Fuji e receber a Poké Flauta.")
TOWER_REST_GOAL = ("Rest in the purified area.", "Recuperar a equipe na área purificada.")
TOWER_LOBBY, MAROWAK_FLOOR, TOWER_TOP, FUJIS_HOUSE = 0x8E, 0x93, 0x94, 0x95
PURIFIED_FLOOR = 0x92
PURIFIED_TILES = ((10, 8), (11, 8), (10, 9), (11, 9))

_BACK_TO_LAVENDER = {
    CELADON: (MapExit(ROUTE_SEVEN, 49, 10, "right"), MapExit(ROUTE_SEVEN, 49, 11, "right")),
    ROUTE_SEVEN: (MapExit(WEST_ENTRANCE, 5, 13),),
    WEST_ENTRANCE: (MapExit(EAST_WEST_TUNNEL, 4, 4),),
    EAST_WEST_TUNNEL: (MapExit(EAST_ENTRANCE, 47, 2),),
    EAST_ENTRANCE: (MapExit(ROUTE_EIGHT, 3, 7, "down"), MapExit(ROUTE_EIGHT, 4, 7, "down")),
    ROUTE_EIGHT: (MapExit(LAVENDER, 59, 8, "right"),),
}
_TOWER_ROCKETS = (
    ("tower_rocket_1_defeated", Contact(10, 11, "left")),
    ("tower_rocket_2_defeated", Contact(11, 9, "right")),
    ("tower_rocket_3_defeated", Contact(10, 7, "left")),
)


@dataclass(frozen=True)
class TowerPlan:
    exits: tuple[MapExit, ...] = ()
    contacts: tuple[Contact, ...] = ()
    interaction: tuple[str, str] | None = None


def has_poke_flute(view: Observation) -> bool:
    if "poke_flute_received" in view.story_flags:
        return True
    return any(unicodedata.normalize("NFKD", item).encode("ascii", "ignore").decode().casefold()
               .replace(" ", "") == "pokeflute" for item in view.inventory)


def tower_plan(view: Observation, topology: WorldTopology | None) -> TowerPlan:
    if has_poke_flute(view):
        return TowerPlan()
    room = view.map_id
    if room == MAROWAK_FLOOR and "tower_marowak_defeated" not in view.story_flags:
        if "tower_rare_candy_collected" not in view.story_flags:
            return TowerPlan(contacts=(Contact(6, 7, "down"),),
                             interaction=("Pick up the item blocking the aisle.",
                                          "Recolher o item que bloqueia a passagem."))
        return TowerPlan(exits=(MapExit(room, 10, 16),))
    if room == FUJIS_HOUSE:
        return TowerPlan(contacts=(Contact(3, 2, "up"), Contact(2, 1, "right"), Contact(4, 1, "left")),
                         interaction=("Speak to Mr. Fuji.", "Falar com o Sr. Fuji."))
    if room == TOWER_TOP:
        for flag, position in _TOWER_ROCKETS:
            if flag not in view.story_flags:
                return TowerPlan(contacts=(position,),
                                 interaction=("Challenge the Rocket guard.", "Desafiar o guarda da Equipe Rocket."))
        return TowerPlan(contacts=(Contact(10, 4, "up"),),
                         interaction=("Ask Mr. Fuji to return home.", "Pedir ao Sr. Fuji para voltar para casa."))
    if room in _BACK_TO_LAVENDER:
        return TowerPlan(exits=_BACK_TO_LAVENDER[room])
    if room == LAVENDER:
        destination = MapExit(FUJIS_HOUSE, 7, 9) if "fuji_rescued" in view.story_flags else MapExit(TOWER_LOBBY, 14, 5)
        return TowerPlan(exits=(destination,))
    if topology is None:
        return TowerPlan()
    destination = TOWER_TOP if TOWER_LOBBY <= room < TOWER_TOP else view.last_outdoor
    if destination is None or destination == room:
        return TowerPlan()
    return TowerPlan(exits=topology.exits_toward(room, destination, last_outdoor=view.last_outdoor))
