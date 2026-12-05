"""Collect Cinnabar's key through the Mansion and open Blaine's quiz gates."""

from collections import deque
from dataclasses import dataclass

from .cinnabar import CINNABAR
from .model import DIRECTIONS, Decision, Observation
from .ship import Contact
from .topology import MapExit, WorldTopology


MANSION_GOAL = ("Find the Secret Key in Pokémon Mansion.", "Encontrar a Chave Secreta na Mansão Pokémon.")
BLAINE_GOAL = ("Earn the Volcano Badge from Blaine.", "Conquistar a Insígnia do Vulcão de Blaine.")
CINNABAR_GYM = 0xA6
MANSION_1F, MANSION_2F, MANSION_3F, MANSION_B1F = 0xA5, 0xD6, 0xD7, 0xD8
MANSION_FLOORS = frozenset((MANSION_1F, MANSION_2F, MANSION_3F, MANSION_B1F))

_SWITCH = ("Press the statue switch.", "Pressionar o interruptor da estátua.")
_PICK_UP_KEY = ("Pick up the Secret Key.", "Pegar a Chave Secreta.")
_QUIZ = ("Use the quiz machine.", "Usar a máquina do quiz.")
_TALK_TO_BLAINE = ("Challenge Blaine.", "Desafiar Blaine.")

_FRONT_EXIT = tuple(MapExit(CINNABAR, x, 27, "down") for x in range(4, 8))
_REAR_EXIT = (MapExit(CINNABAR, 26, 27, "down"), MapExit(CINNABAR, 27, 27, "down"))
_GYM_EXIT = (MapExit(CINNABAR, 16, 17, "down"), MapExit(CINNABAR, 17, 17, "down"))
_KEY_CONTACTS = (Contact(5, 12, "down"), Contact(4, 13, "right"),
                 Contact(6, 13, "left"), Contact(5, 14, "up"))
_BLAINE_CONTACTS = (Contact(3, 4, "up"), Contact(2, 3, "right"), Contact(4, 3, "left"))

# The native hidden-event coordinates are for the machines themselves. Each
# contact stands one tile south because the interaction requires facing north.
_QUIZ_CONTACTS = (
    Contact(15, 8, "up"), Contact(10, 2, "up"), Contact(9, 8, "up"),
    Contact(9, 14, "up"), Contact(1, 14, "up"), Contact(1, 8, "up"),
)
_QUIZ_ANSWERS = (0, 1, 1, 1, 0, 1)
_QUIZ_FLAGS = tuple(f"cinnabar_gate_{number}_open" for number in range(1, 7))


@dataclass(frozen=True)
class MansionPlan:
    exits: tuple[MapExit, ...] = ()
    contacts: tuple[Contact, ...] = ()
    interaction: tuple[str, str] | None = None


def has_secret_key(view: Observation) -> bool:
    return "secret_key_collected" in view.story_flags or any(
        name.casefold() == "secret key" for name in view.inventory
    )


def _next_quiz(view: Observation) -> int | None:
    return next((index for index, flag in enumerate(_QUIZ_FLAGS) if flag not in view.story_flags), None)


def _reachable_tiles(view: Observation, topology: WorldTopology | None) -> set[tuple[int, int]] | None:
    if topology is None:
        return None
    terrain = set(topology.walkable_terrain(view.map_id))
    if not terrain:
        return None
    for x, y, walkable in view.terrain_changes:
        if walkable:
            terrain.add((x, y))
        else:
            terrain.discard((x, y))

    # Stairs, pits, and exits may be reachable goals but cannot connect two
    # regions on the same floor. Start tiles are exempt after arrival.
    terminals = {(warp.x, warp.y) for warp in topology.possible_exits(view.map_id, view.last_outdoor)}
    if view.map_id == MANSION_B1F and not has_secret_key(view):
        terrain.discard((5, 13))
    start = (view.x, view.y)
    reached = {start}
    pending = deque([start])
    while pending:
        x, y = pending.popleft()
        for dx, dy in DIRECTIONS.values():
            tile = (x + dx, y + dy)
            if tile not in terrain or tile in reached:
                continue
            reached.add(tile)
            if tile not in terminals:
                pending.append(tile)
    return reached


def _floor_options(view: Observation) -> tuple[MansionPlan, ...]:
    room = view.map_id
    key = has_secret_key(view)
    switch_on = "mansion_switch_on" in view.story_flags
    if room == MANSION_1F:
        if key:
            return MansionPlan(exits=_REAR_EXIT), MansionPlan(exits=_FRONT_EXIT)
        return (
            MansionPlan(exits=(MapExit(MANSION_B1F, 21, 23),)),
            MansionPlan(exits=(MapExit(MANSION_2F, 5, 10),)),
            MansionPlan(contacts=(Contact(2, 6, "up"),), interaction=_SWITCH),
        )
    if room == MANSION_2F:
        return (
            MansionPlan(exits=(MapExit(MANSION_3F, 6, 1),)),
            MansionPlan(contacts=(Contact(2, 12, "up"),), interaction=_SWITCH),
            MansionPlan(exits=(MapExit(MANSION_1F, 5, 10),)),
        )
    if room == MANSION_3F:
        statue = MansionPlan(contacts=(Contact(10, 6, "up"),), interaction=_SWITCH)
        drop = MansionPlan(exits=(MapExit(MANSION_1F, 16, 14), MapExit(MANSION_1F, 17, 14)))
        stairs = MansionPlan(exits=(MapExit(MANSION_2F, 6, 1), MapExit(MANSION_2F, 7, 10),
                                   MapExit(MANSION_2F, 25, 14)))
        return (drop, statue, stairs) if switch_on else (statue, stairs)

    south_statue = MansionPlan(contacts=(Contact(18, 26, "up"),), interaction=_SWITCH)
    north_statue = MansionPlan(contacts=(Contact(20, 4, "up"),), interaction=_SWITCH)
    if key:
        stairs = MansionPlan(exits=(MapExit(MANSION_1F, 23, 22),))
        return (stairs, north_statue, south_statue) if switch_on else (south_statue, stairs, north_statue)
    pickup = MansionPlan(contacts=_KEY_CONTACTS, interaction=_PICK_UP_KEY)
    return (pickup, south_statue, north_statue) if switch_on else (pickup, north_statue, south_statue)


def mansion_plan(view: Observation, topology: WorldTopology | None) -> MansionPlan:
    room = view.map_id
    if room == CINNABAR_GYM:
        if "blaine_defeated" in view.story_flags or view.badges & 0x40:
            return MansionPlan(exits=_GYM_EXIT)
        quiz = _next_quiz(view)
        if quiz is not None:
            return MansionPlan(contacts=(_QUIZ_CONTACTS[quiz],), interaction=_QUIZ)
        return MansionPlan(contacts=_BLAINE_CONTACTS, interaction=_TALK_TO_BLAINE)
    if room == CINNABAR:
        exit = MapExit(CINNABAR_GYM, 18, 3) if has_secret_key(view) else MapExit(MANSION_1F, 6, 3)
        return MansionPlan(exits=(exit,))
    if room not in MANSION_FLOORS:
        if topology is None:
            return MansionPlan()
        return MansionPlan(exits=topology.exits_toward(room, CINNABAR, last_outdoor=view.last_outdoor))

    reachable = _reachable_tiles(view, topology)
    for option in _floor_options(view):
        if reachable is None:
            return option
        exits = tuple(exit for exit in option.exits if (exit.x, exit.y) in reachable)
        contacts = tuple(contact for contact in option.contacts if (contact.x, contact.y) in reachable)
        if exits or contacts:
            return MansionPlan(exits, contacts, option.interaction)
    return MansionPlan()


def mansion_menu_action(view: Observation) -> Decision | None:
    """Confirm a Mansion switch or select the native Cinnabar quiz answer."""
    if view.mode not in ("yes_no", "dialogue", "menu"):
        return None
    if view.mode != "yes_no":
        endings = {row.upper().split()[-1] for row in view.screen_text if row.split()}
        if not {"YES", "NO"} <= endings:
            return None
    if view.map_id in MANSION_FLOORS:
        button = "a" if view.cursor == 0 else "up"
        return Decision(button, *MANSION_GOAL, *_SWITCH)
    if view.map_id != CINNABAR_GYM:
        return None
    quiz = _next_quiz(view)
    if quiz is None:
        return None
    answer = _QUIZ_ANSWERS[quiz]
    button = "a" if view.cursor == answer else "down" if answer else "up"
    return Decision(button, *BLAINE_GOAL, "Answer Blaine's quiz.", "Responder ao quiz do Blaine.")
