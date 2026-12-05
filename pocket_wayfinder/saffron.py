"""Plan the visit to Saffron City through permitted in-game actions."""

from dataclasses import dataclass

from .celadon import (
    CELADON, CELADON_GYM, LAVENDER, ROUTE_EIGHT, ROUTE_SEVEN, TreeApproach, celadon_plan, westbound_passage,
)
from .model import DIRECTIONS, Decision, Observation
from .ship import Contact
from .topology import MapExit, WorldTopology
from .tower import has_poke_flute

WATER_GOAL = ("Get a drink for the Saffron gate guard.", "Comprar uma bebida para o guarda de Saffron.")
SAFFRON_GOAL = ("Enter Saffron City through the gate.", "Entrar em Saffron pelo portão.")
SILPH_GOAL = ("Drive Team Rocket out of Silph Co.", "Expulsar a Equipe Rocket da Silph Co.")
SABRINA_GOAL = ("Earn the Marsh Badge from Sabrina.", "Conquistar a Insígnia do Pântano de Sabrina.")

SAFFRON, WEST_GATE, EAST_GATE = 0x0A, 0x4C, 0x4F
MART_FIRST, MART_SECOND, MART_THIRD, MART_FOURTH = range(0x7A, 0x7E)
MART_ROOF, MART_FIFTH = 0x7E, 0x88
SAFFRON_GYM, SAFFRON_CENTER, SILPH_FIRST = 0xB2, 0xB6, 0xB5
SILPH_SECOND, SILPH_THIRD, SILPH_FOURTH, SILPH_FIFTH, SILPH_SIXTH, SILPH_SEVENTH, SILPH_EIGHTH = range(0xCF, 0xD6)
SILPH_NINTH, SILPH_ELEVENTH, SILPH_LIFT = 0xE9, 0xEB, 0xEC
_CLOSED_GATES = frozenset({SAFFRON, 0x46, 0x49, WEST_GATE, EAST_GATE})
_DRINKS = frozenset({"fresh water", "soda pop", "lemonade"})
_STAIRS_UP = {
    MART_FIRST: MapExit(MART_SECOND, 12, 1),
    MART_SECOND: MapExit(MART_THIRD, 16, 1),
    MART_THIRD: MapExit(MART_FOURTH, 12, 1),
    MART_FOURTH: MapExit(MART_FIFTH, 16, 1),
    MART_FIFTH: MapExit(MART_ROOF, 12, 1),
}
_STAIRS_DOWN = {
    MART_ROOF: MapExit(MART_FIFTH, 15, 2),
    MART_FIFTH: MapExit(MART_FOURTH, 16, 1),
    MART_FOURTH: MapExit(MART_THIRD, 12, 1),
    MART_THIRD: MapExit(MART_SECOND, 16, 1),
    MART_SECOND: MapExit(MART_FIRST, 12, 1),
}
_SILPH_UP = {
    SILPH_FIRST: MapExit(SILPH_SECOND, 26, 0, "up"),
    SILPH_SECOND: MapExit(SILPH_THIRD, 26, 0, "up"),
    SILPH_THIRD: MapExit(SILPH_FOURTH, 24, 0, "up"),
    SILPH_FOURTH: MapExit(SILPH_FIFTH, 26, 0, "up"),
    SILPH_FIFTH: MapExit(SILPH_SIXTH, 24, 0, "up"),
    SILPH_SIXTH: MapExit(SILPH_SEVENTH, 16, 0, "up"),
    SILPH_SEVENTH: MapExit(SILPH_EIGHTH, 16, 0, "up"),
    SILPH_EIGHTH: MapExit(SILPH_NINTH, 16, 0, "up"),
}
_SILPH_DOWN = {
    SILPH_SECOND: MapExit(SILPH_FIRST, 24, 0, "up"),
    SILPH_THIRD: MapExit(SILPH_SECOND, 26, 0, "up"),
    SILPH_FOURTH: MapExit(SILPH_THIRD, 24, 0, "up"),
    SILPH_FIFTH: MapExit(SILPH_FOURTH, 26, 0, "up"),
    SILPH_SIXTH: MapExit(SILPH_FIFTH, 14, 0, "up"),
    SILPH_SEVENTH: MapExit(SILPH_SIXTH, 22, 0, "up"),
    SILPH_EIGHTH: MapExit(SILPH_SEVENTH, 14, 0, "up"),
    SILPH_NINTH: MapExit(SILPH_EIGHTH, 16, 0, "up"),
}
_SABRINA_PADS = {
    (1, 2): (11, 15), (2, 2): (19, 15), (2, 1): (19, 11), (0, 1): (1, 11),
    (0, 0): (1, 5), (0, 2): (1, 17), (1, 0): (9, 5), (2, 0): (15, 3),
}
_SABRINA_EXIT_PADS = {
    (1, 1): (11, 11), (0, 0): (1, 3), (2, 0): (15, 3), (2, 1): (19, 9),
    (2, 2): (19, 17), (0, 1): (5, 9), (0, 2): (1, 17), (1, 0): (9, 3),
}


@dataclass(frozen=True)
class SaffronPlan:
    exits: tuple[MapExit, ...] = ()
    contacts: tuple[Contact, ...] = ()
    interaction: tuple[str, str] | None = None
    tree: TreeApproach | None = None
    action: Decision | None = None


def _item_names(view: Observation) -> set[str]:
    return {" ".join(item.casefold().split()) for item in view.inventory}


def has_guard_drink(view: Observation) -> bool:
    return bool(_DRINKS & _item_names(view))


def needs_guard_drink(view: Observation) -> bool:
    return "saffron_gates_open" not in view.story_flags and not has_guard_drink(view)


def buy_fresh_water(view: Observation) -> Decision | None:
    """Select Fresh Water only from the rooftop vending machine's stock."""
    if (view.map_id != MART_ROOF or view.battle_kind or view.message
            or view.mode not in {"menu", "shop", "dialogue", "vending_menu"}):
        return None
    labels = ("fresh water", "soda pop", "lemonade")
    screen = " ".join(" ".join(view.screen_text).casefold().split())
    if not all(label in screen for label in labels):
        return None
    if has_guard_drink(view):
        return Decision("b", *WATER_GOAL, "Close the vending machine menu.", "Fechar o menu da máquina.", 2, 18)
    target = sum(screen.index(label) < screen.index(labels[0]) for label in labels)
    button = "a" if view.cursor == target else "up" if view.cursor > target else "down"
    return Decision(button, *WATER_GOAL, "Select Fresh Water.", "Selecionar Água Fresca.", 2, 18)


def _outdoor_exit(destination: int, columns: tuple[int, ...], y: int) -> SaffronPlan:
    return SaffronPlan(exits=tuple(MapExit(destination, x, y, "down") for x in columns))


def _mart_plan(view: Observation, topology: WorldTopology | None, taking_drink: bool) -> SaffronPlan | None:
    room = view.map_id
    if room == CELADON and taking_drink:
        return SaffronPlan(exits=(MapExit(MART_FIRST, 8, 13), MapExit(MART_FIRST, 10, 13)))
    if room == MART_ROOF and taking_drink:
        return SaffronPlan(contacts=(Contact(10, 2, "up"), Contact(11, 2, "up"), Contact(12, 3, "up")),
                           interaction=("Use the vending machine.", "Usar a máquina de bebidas."))
    if taking_drink and room in _STAIRS_UP:
        return SaffronPlan(exits=(_STAIRS_UP[room],))
    if room in _STAIRS_DOWN:
        return SaffronPlan(exits=(_STAIRS_DOWN[room],))
    if room == MART_FIRST:
        return _outdoor_exit(CELADON, (2, 3, 16, 17), 7)
    if taking_drink and topology is not None:
        return SaffronPlan(exits=topology.exits_toward(room, CELADON, last_outdoor=view.last_outdoor, blocked=_CLOSED_GATES))
    return None


def saffron_plan(view: Observation, topology: WorldTopology | None) -> SaffronPlan:
    """Get a drink if needed, then cross the gate that stands in the way."""
    room = view.map_id
    if room == SAFFRON:
        return SaffronPlan()
    if room == WEST_GATE:
        return SaffronPlan(exits=(MapExit(ROUTE_SEVEN, 5, 3, "right"), MapExit(ROUTE_SEVEN, 5, 4, "right")))
    if room == EAST_GATE:
        return SaffronPlan(exits=(MapExit(ROUTE_EIGHT, 0, 3, "left"), MapExit(ROUTE_EIGHT, 0, 4, "left")))
    taking_drink = needs_guard_drink(view)
    if room in (CELADON_GYM, CELADON):
        stage = celadon_plan(view, topology, heal=True)
        if stage.tree is not None or room == CELADON_GYM:
            return SaffronPlan(exits=stage.exits, tree=stage.tree)
    if taking_drink and (westward := westbound_passage(view)) is not None:
        return SaffronPlan(exits=westward)
    mart = _mart_plan(view, topology, taking_drink)
    if mart is not None:
        return mart
    if room == CELADON:
        return SaffronPlan(exits=(MapExit(ROUTE_SEVEN, 49, 10, "right"), MapExit(ROUTE_SEVEN, 49, 11, "right")))
    if room == ROUTE_SEVEN:
        if view.x >= 18:
            return SaffronPlan(exits=(MapExit(SAFFRON, 19, 9, "right"), MapExit(SAFFRON, 19, 10, "right")))
        return SaffronPlan(exits=(MapExit(WEST_GATE, 11, 9, "right"), MapExit(WEST_GATE, 11, 10, "right")))
    if room == LAVENDER:
        return SaffronPlan(exits=(MapExit(ROUTE_EIGHT, 0, 8, "left"),))
    if room == ROUTE_EIGHT:
        if view.x <= 1:
            return SaffronPlan(exits=(MapExit(SAFFRON, 0, 9, "left"), MapExit(SAFFRON, 0, 10, "left")))
        return SaffronPlan(exits=(MapExit(EAST_GATE, 8, 9, "left"), MapExit(EAST_GATE, 8, 10, "left")))
    if topology is None:
        return SaffronPlan()
    return SaffronPlan(exits=topology.exits_toward(room, SAFFRON, last_outdoor=view.last_outdoor))


def inside_silph(view: Observation) -> bool:
    room = view.map_id
    return room == SILPH_FIRST or SILPH_SECOND <= room <= 0xD5 or 0xE9 <= room <= SILPH_LIFT


def silph_completed(view: Observation) -> bool:
    return "silph_giovanni_defeated" in view.story_flags


def can_enter_silph(view: Observation) -> bool:
    return inside_silph(view) or "fuji_rescued" in view.story_flags or has_poke_flute(view)


def _towards_exit(destination: int, x: int, y: int, button: str = "") -> SaffronPlan:
    return SaffronPlan(exits=(MapExit(destination, x, y, button),))


def _open_card_door(*positions: Contact) -> SaffronPlan:
    return SaffronPlan(contacts=positions, interaction=("Open the door with the Card Key.",
                                                        "Abrir a porta com o Cartão-Chave."))


def _step_on_trigger(view: Observation, x: int, y: int) -> SaffronPlan:
    if view.mode == "overworld" and (view.x, view.y) == (x, y):
        return SaffronPlan(action=Decision("wait", *SILPH_GOAL, "Wait for the encounter.",
                                           "Aguardar o encontro.", 1, 30))
    return _towards_exit(view.map_id, x, y)


def _silph_fifth_floor(view: Observation, has_key: bool, leaving: bool) -> SaffronPlan:
    # The stair landing and the item corridor are on opposite sides of the
    # east Rocket. The 9F pad reaches the bottom corridor without moving him.
    if view.x >= 8 and view.y >= 15:
        if has_key or leaving:
            return _towards_exit(SILPH_NINTH, 9, 15)
        return SaffronPlan(contacts=(Contact(22, 16, "left"), Contact(20, 16, "right")),
                           interaction=("Pick up the Card Key.", "Pegar o Cartão-Chave."))
    return SaffronPlan(exits=((_SILPH_DOWN if has_key or leaving else _SILPH_UP)[SILPH_FIFTH],))


def _silph_seventh_floor(view: Observation, has_key: bool, leaving: bool) -> SaffronPlan:
    if view.x >= 10 and view.y <= 5:
        return SaffronPlan(exits=((_SILPH_DOWN if has_key or leaving else _SILPH_UP)[SILPH_SEVENTH],))
    if view.x >= 15:
        if view.mode == "overworld" and (view.x, view.y) == (21, 15):
            return SaffronPlan(action=Decision("up", *SILPH_GOAL, "Step off the warp tile before returning.",
                                               "Sair do teletransporte antes de voltar.", 8, 16))
        return _towards_exit(SILPH_FIFTH, 21, 15)
    if leaving:
        return _towards_exit(SILPH_THIRD, 5, 3)
    if "silph_rival_defeated" not in view.story_flags:
        return _step_on_trigger(view, 3, 3)
    return _towards_exit(SILPH_ELEVENTH, 5, 7)


def _silph_top_floor(view: Observation, leaving: bool) -> SaffronPlan:
    if leaving:
        return _towards_exit(SILPH_SEVENTH, 3, 2)
    if silph_completed(view):
        return SaffronPlan(contacts=(Contact(8, 5, "left"), Contact(6, 5, "right")),
                           interaction=("Speak to the Silph president.", "Falar com o presidente da Silph."))
    if "silph_11f_door_open" not in view.story_flags and not (view.terrain_changes and (6, 13, True) in view.terrain_changes):
        return _open_card_door(Contact(6, 14, "up"), Contact(7, 14, "up"))
    return _step_on_trigger(view, 6, 13)


def _silph_third_floor(view: Observation, leaving: bool) -> SaffronPlan:
    if leaving and view.x >= 18:
        return SaffronPlan(exits=(_SILPH_DOWN[SILPH_THIRD],))
    if not leaving and view.x <= 16:
        return _towards_exit(SILPH_SEVENTH, 11, 11)
    if "silph_3f_door_2_open" not in view.story_flags and (17, 8, True) not in view.terrain_changes:
        return _open_card_door(Contact(16, 8, "right"), Contact(16, 9, "right")) if leaving else _open_card_door(
            Contact(18, 8, "left"), Contact(18, 9, "left"))
    approach = (16, 8) if leaving else (18, 8)
    if view.mode == "overworld" and view.x in (approach[0], 17) and view.y in (8, 9):
        direction = "right" if leaving else "left"
        return SaffronPlan(action=Decision(direction, *SILPH_GOAL, "Cross the unlocked door.",
                                           "Passar pela porta destrancada.", 8, 18))
    return _towards_exit(SILPH_THIRD, *approach)


def silph_plan(view: Observation, topology: WorldTopology | None, *, leaving: bool = False) -> SaffronPlan:
    """Find the Card Key and use the accessible teleporters to reach Giovanni."""
    room = view.map_id
    if room == SAFFRON:
        return _towards_exit(SILPH_FIRST, 18, 21) if can_enter_silph(view) else SaffronPlan()
    if room == SILPH_FIRST and leaving:
        return _outdoor_exit(SAFFRON, (10, 11), 17)
    if room == SILPH_ELEVENTH:
        return _silph_top_floor(view, leaving)
    has_key = "card key" in _item_names(view)
    if room == SILPH_SEVENTH:
        return _silph_seventh_floor(view, has_key, leaving)
    if room == SILPH_FIFTH:
        return _silph_fifth_floor(view, has_key, leaving)
    if room == SILPH_NINTH and not has_key and not leaving:
        return _towards_exit(SILPH_FIFTH, 17, 15)
    if has_key and room == SILPH_THIRD:
        return _silph_third_floor(view, leaving)
    if not leaving and room in _SILPH_UP and (not has_key or room in (SILPH_FIRST, SILPH_SECOND)):
        return SaffronPlan(exits=(_SILPH_UP[room],))
    if room in _SILPH_DOWN:
        return SaffronPlan(exits=(_SILPH_DOWN[room],))
    if not inside_silph(view):
        return saffron_plan(view, topology)
    if topology is not None:
        target = SILPH_FIRST if leaving else SILPH_THIRD if has_key else SILPH_FIFTH
        return SaffronPlan(exits=topology.exits_toward(room, target, last_outdoor=view.last_outdoor))
    return SaffronPlan()


def _gym_pad(view: Observation, topology: WorldTopology | None, pad: tuple[int, int]) -> SaffronPlan:
    for direction, (dx, dy) in DIRECTIONS.items():
        if view.mode == "overworld" and (view.x + dx, view.y + dy) == pad:
            return SaffronPlan(action=Decision(direction, *SABRINA_GOAL, "Step on the warp tile.",
                                               "Pisar no teletransporte.", 8, 28))
    if topology is None:
        return _towards_exit(SAFFRON_GYM, *pad)
    walkable = topology.walkable_terrain(SAFFRON_GYM)
    approaches = tuple(MapExit(SAFFRON_GYM, pad[0] - dx, pad[1] - dy) for dx, dy in DIRECTIONS.values()
                       if (pad[0] - dx, pad[1] - dy) in walkable)
    return SaffronPlan(exits=approaches)


def sabrina_plan(view: Observation, topology: WorldTopology | None, *, leaving: bool = False) -> SaffronPlan:
    """Work through the gym's rooms using the visible position after each warp."""
    if not leaving and view.badges & 32:
        return SaffronPlan()
    room = view.map_id
    if inside_silph(view):
        return silph_plan(view, topology, leaving=True)
    if room == SAFFRON:
        return _towards_exit(SAFFRON_GYM, 34, 3) if not leaving else _towards_exit(SAFFRON_CENTER, 9, 29)
    if room == SAFFRON_CENTER:
        if leaving:
            return SaffronPlan(contacts=(Contact(3, 3, "up"),),
                               interaction=("Ask the nurse to heal the team.", "Pedir à enfermeira para recuperar a equipe."))
        return _outdoor_exit(SAFFRON, (3, 4), 7)
    if room != SAFFRON_GYM:
        return saffron_plan(view, topology)
    x_region = 0 if view.x <= 6 else 1 if view.x <= 12 else 2
    region = (x_region, view.y // 6)
    if region == (1, 1) and not leaving:
        return SaffronPlan(contacts=(Contact(9, 9, "up"),), interaction=("Challenge Sabrina.", "Desafiar Sabrina."))
    if region == (1, 2) and leaving:
        return _outdoor_exit(SAFFRON, (8, 9), 17)
    pad = (_SABRINA_EXIT_PADS if leaving else _SABRINA_PADS).get(region)
    return _gym_pad(view, topology, pad) if pad is not None else SaffronPlan()
