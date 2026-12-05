"""Plan Game Corner, the Lift Key, and Silph Scope using normal play."""

from dataclasses import dataclass
import re

from .celadon import CELADON, CELADON_GYM, TreeApproach, celadon_plan
from .model import Decision, Observation
from .ship import Contact
from .topology import MapExit, WorldTopology

ROCKET_HIDEOUT_GOAL = ("Find the Silph Scope in the Rocket Hideout.", "Encontrar a Silph Scope no esconderijo da Equipe Rocket.")
EXIT_HIDEOUT_GOAL = ("Leave the Rocket Hideout with the Silph Scope.", "Sair do esconderijo da Equipe Rocket com a Silph Scope.")

GAME_CORNER = 0x87
HIDEOUT_B1F, HIDEOUT_B2F, HIDEOUT_B3F, HIDEOUT_B4F, HIDEOUT_LIFT = range(0xC7, 0xCC)
_FLOOR_LABELS = {"B1F": HIDEOUT_B1F, "B2F": HIDEOUT_B2F, "B4F": HIDEOUT_B4F}
_LIFT_CONTACT = Contact(1, 2, "up")
_LIFT_REQUEST = ("Use the lift controls.", "Usar os controles do elevador.")


@dataclass(frozen=True)
class HideoutPlan:
    exits: tuple[MapExit, ...] = ()
    contacts: tuple[Contact, ...] = ()
    interaction: tuple[str, str] | None = None
    tree: TreeApproach | None = None
    action: Decision | None = None


@dataclass(frozen=True)
class LiftStep:
    decision: Decision
    destination: int | None = None


def _has_item(view: Observation, name: str) -> bool:
    return any(" ".join(item.casefold().split()) == name for item in view.inventory)


def has_silph_scope(view: Observation) -> bool:
    return _has_item(view, "silph scope")


def inside_hideout(view: Observation) -> bool:
    return view.map_id == GAME_CORNER or HIDEOUT_B1F <= view.map_id <= HIDEOUT_LIFT


def _towards_exit(destination: int, x: int, y: int, button: str = "") -> HideoutPlan:
    return HideoutPlan(exits=(MapExit(destination, x, y, button),))


def _game_corner(view: Observation, leaving: bool) -> HideoutPlan:
    if leaving:
        return HideoutPlan(exits=(MapExit(CELADON, 15, 17, "down"), MapExit(CELADON, 16, 17, "down")))
    if "rocket_hideout_found" in view.story_flags:
        return _towards_exit(HIDEOUT_B1F, 17, 4, "up")
    if "game_corner_guard_defeated" in view.story_flags:
        return HideoutPlan(contacts=(Contact(9, 5, "up"),),
                           interaction=("Press the switch behind the poster.", "Apertar o botão atrás do pôster."))
    return HideoutPlan(contacts=(Contact(9, 6, "up"), Contact(8, 5, "right")),
                       interaction=("Challenge the guard by the poster.", "Desafiar o guarda junto ao pôster."))


def _first_floor(view: Observation, has_key: bool, leaving: bool) -> HideoutPlan:
    guard_defeated = {"rocket_b1f_lift_guard_defeated", "rocket_hideout_entered"}.intersection(view.story_flags)
    behind_gate = view.x >= 22 and view.y >= 17
    if leaving and behind_gate and not guard_defeated:
        return HideoutPlan(contacts=(Contact(28, 19, "up"), Contact(27, 18, "right")),
                           interaction=("Challenge the guard by the lift.", "Desafiar o guarda do elevador."))
    if leaving:
        return _towards_exit(GAME_CORNER, 21, 2, "up")
    if has_key and behind_gate:
        return _towards_exit(HIDEOUT_LIFT, 24, 19, "up")
    return _towards_exit(HIDEOUT_B2F, 23, 2, "up")


def _spinner_approach(view: Observation, x: int, y: int, direction: str, *, settle: int = 200) -> HideoutPlan:
    if view.mode == "overworld" and (view.x, view.y) == (x, y):
        return HideoutPlan(action=Decision(direction, *ROCKET_HIDEOUT_GOAL,
                                           "Ride the arrow tile to its stop.", "Seguir a seta do piso até a parada.", 8, settle))
    return _towards_exit(view.map_id, x, y)


def _second_floor(view: Observation, has_key: bool, leaving: bool) -> HideoutPlan:
    if leaving:
        return _towards_exit(HIDEOUT_B1F, 27, 8, "up")
    if not has_key:
        return _towards_exit(HIDEOUT_B3F, 21, 8, "up")
    # The B1F lift entrance is blocked from its stairs. The B2F lift is on
    # the far side of the arrow-floor maze, which the Lift Key makes usable.
    x, y = view.x, view.y
    if x >= 18 and y <= 15:
        return _spinner_approach(view, 18, 11, "left", settle=330)
    if x <= 4 and y <= 12:
        return _towards_exit(HIDEOUT_B2F, 3, 13)
    if x <= 4 and 13 <= y <= 14:
        return _spinner_approach(view, 4, 14, "right")
    if 9 <= x <= 10 and y == 16:
        return _spinner_approach(view, 10, 16, "right")
    if 14 <= x <= 15 and y == 18:
        return _spinner_approach(view, 14, 18, "left")
    if 11 <= x < 14 and y == 20:
        return _towards_exit(HIDEOUT_B2F, 14, 20)
    if x == 14 and 20 <= y <= 22:
        return _spinner_approach(view, 14, 22, "left")
    if x <= 10 and y == 24:
        return _spinner_approach(view, 10, 24, "down")
    if x < 19 and y >= 19:
        return _towards_exit(HIDEOUT_B2F, 19, 18)
    return _towards_exit(HIDEOUT_LIFT, 24, 19, "down")


def _third_floor(view: Observation, returning: bool) -> HideoutPlan:
    # Each approach enters a forced slide. Plan again from the observed stop.
    if returning:
        if view.y <= 11:
            return _towards_exit(HIDEOUT_B2F, 25, 6, "up")
        if 13 <= view.y <= 15 and 16 <= view.x <= 18:
            return _spinner_approach(view, 17, 13, "left")
        return _spinner_approach(view, 18, 17, "up")
    if view.y <= 12 and view.x >= 13:
        if view.x == 13 and view.y in (10, 11):
            return _spinner_approach(view, 13, 11, "left")
        return _towards_exit(HIDEOUT_B3F, 13, 10)
    if view.y <= 12 and view.x <= 10:
        return _spinner_approach(view, 10, 12, "down")
    if 13 <= view.y <= 15 and 12 <= view.x <= 14:
        return _towards_exit(HIDEOUT_B3F, 12, 16)
    if view.y == 16 and 10 <= view.x <= 12:
        return _towards_exit(HIDEOUT_B3F, 9, 16)
    if 16 <= view.y <= 18 and view.x <= 10:
        return _spinner_approach(view, 10, 18, "right")
    return _towards_exit(HIDEOUT_B4F, 19, 18, "up")


def _fourth_floor(view: Observation, has_key: bool, leaving: bool) -> HideoutPlan:
    flags = view.story_flags
    if view.x < 22:
        if has_key or leaving:
            return _towards_exit(HIDEOUT_B3F, 19, 10, "up")
        if "rocket_lift_key_dropped" in flags:
            return HideoutPlan(contacts=(Contact(10, 3, "up"),),
                               interaction=("Pick up the Lift Key.", "Pegar a Chave do Elevador."))
        return HideoutPlan(contacts=(Contact(11, 3, "up"), Contact(12, 2, "left")),
                           interaction=("Challenge the Rocket carrying the Lift Key.", "Desafiar o Rocket com a Chave do Elevador."))
    if leaving:
        return _towards_exit(HIDEOUT_LIFT, 25, 15, "down")
    if "rocket_giovanni_defeated" in flags:
        return HideoutPlan(contacts=(Contact(25, 3, "up"),),
                           interaction=("Pick up the Silph Scope.", "Pegar a Silph Scope."))
    if "rocket_guard_door_open" not in flags:
        left_defeated = "rocket_b4f_guard_0_defeated" in flags
        if left_defeated and "rocket_b4f_guard_1_defeated" in flags:
            if view.mode != "overworld":
                return HideoutPlan()
            return HideoutPlan(action=Decision("wait", *ROCKET_HIDEOUT_GOAL, "Wait for the door to open.",
                                               "Aguardar a abertura da porta.", 1, 30))
        guard = Contact(26, 13, "up") if left_defeated else Contact(23, 13, "up")
        return HideoutPlan(contacts=(guard,), interaction=("Challenge the guard by Giovanni's room.",
                                                        "Desafiar o guarda da sala de Giovanni."))
    return HideoutPlan(contacts=(Contact(24, 3, "right"), Contact(26, 3, "left"), Contact(25, 2, "down")),
                       interaction=("Challenge Giovanni.", "Desafiar Giovanni."))


def choose_lift_floor(view: Observation, *, leaving: bool = False) -> LiftStep | None:
    """Select a floor only when the three labels of the unlocked lift are visible."""
    if view.map_id != HIDEOUT_LIFT or not _has_item(view, "lift key") or view.mode not in {"menu", "dialogue", "elevator_menu"}:
        return None
    floors = tuple(dict.fromkeys(re.findall(r"\bB[124]F\b", " ".join(view.screen_text).upper())))
    if set(floors) != _FLOOR_LABELS.keys():
        return None
    floor = "B1F" if leaving else "B4F"
    target = floors.index(floor)
    button = "a" if view.cursor == target else "up" if view.cursor > target else "down"
    goal = EXIT_HIDEOUT_GOAL if leaving else ROCKET_HIDEOUT_GOAL
    decision = Decision(button, *goal, f"Select {floor} in the lift.", f"Selecionar {floor} no elevador.", 2, 32)
    return LiftStep(decision, _FLOOR_LABELS[floor] if button == "a" else None)


def hideout_plan(view: Observation, topology: WorldTopology | None, *,
                 lift_destination: int | None = None, leaving: bool = False) -> HideoutPlan:
    """Route on observed inventory and events; use the menu for lift travel."""
    room = view.map_id
    has_key = _has_item(view, "lift key")
    if room == GAME_CORNER:
        return _game_corner(view, leaving)
    if room == HIDEOUT_B1F:
        return _first_floor(view, has_key, leaving)
    if room == HIDEOUT_B2F:
        return _second_floor(view, has_key, leaving)
    if room == HIDEOUT_B3F:
        return _third_floor(view, returning=has_key or leaving)
    if room == HIDEOUT_B4F:
        return _fourth_floor(view, has_key, leaving)
    if room == HIDEOUT_LIFT:
        if lift_destination is not None:
            return HideoutPlan(exits=(MapExit(lift_destination, 2, 1, "up"), MapExit(lift_destination, 3, 1, "up")))
        return HideoutPlan(contacts=(_LIFT_CONTACT,), interaction=_LIFT_REQUEST)
    if leaving:
        return HideoutPlan()
    if room in {CELADON_GYM, CELADON}:
        stage = celadon_plan(view, topology, heal=True)
        if stage.tree is not None or room == CELADON_GYM:
            return HideoutPlan(exits=stage.exits, tree=stage.tree)
        return _towards_exit(GAME_CORNER, 28, 19)
    if topology is not None:
        return HideoutPlan(exits=topology.exits_toward(room, CELADON, last_outdoor=view.last_outdoor,
                                                    blocked=frozenset({0x0A, 0x4C, 0x4F})))
    return HideoutPlan()
