"""Choose controller inputs from game observations and learned transitions."""

from collections import Counter
from dataclasses import dataclass
from heapq import heappop, heappush
import re
import unicodedata

from .model import DIRECTIONS, Decision, Move, Observation, TeamMember
from .translation import translated_term

PALLET, VIRIDIAN, PEWTER = 0x00, 0x01, 0x02
ROUTE_ONE, ROUTE_TWO = 0x0C, 0x0D
HOUSE, BEDROOM, LAB = 0x25, 0x26, 0x28
VIRIDIAN_CENTER, VIRIDIAN_MART = 0x29, 0x2A
NORTH_GATE, SOUTH_GATE, FOREST = 0x2F, 0x32, 0x33
GYM, PEWTER_CENTER = 0x36, 0x3A

# Dimensions and landmarks are interface facts for the English cartridge.
# Sources: pret/pokered constants/map_constants.asm and data/maps/objects/.
# Distances, movement costs, and rules belong to the agent.
ROOM_SIZE = {
    PALLET: (20, 18), VIRIDIAN: (40, 36), PEWTER: (40, 36),
    ROUTE_ONE: (20, 36), ROUTE_TWO: (20, 72),
    HOUSE: (8, 8), BEDROOM: (8, 8), LAB: (10, 12),
    VIRIDIAN_CENTER: (14, 8), VIRIDIAN_MART: (8, 8),
    NORTH_GATE: (10, 8), SOUTH_GATE: (10, 8), FOREST: (34, 48),
    GYM: (10, 14), PEWTER_CENTER: (14, 8),
}

START = ("Begin the adventure.", "Começar a aventura.")
STARTER = ("Choose a starter in Pallet Town.", "Escolher um inicial na Cidade de Pallet.")
PARCEL = ("Collect Oak's parcel in Viridian City.", "Buscar o pacote do Carvalho na Cidade de Viridian.")
DELIVER = ("Deliver Oak's parcel in Pallet Town.", "Entregar o pacote do Carvalho na Cidade de Pallet.")
FOREST_GOAL = ("Cross Viridian Forest to reach Pewter City.", "Atravessar a Floresta de Viridian para chegar à Cidade de Pewter.")
TRAIN = ("Train the team for the first Gym.", "Treinar a equipe para o primeiro ginásio.")
HEAL = ("Rest the team at a Pokémon Center.", "Recuperar a equipe em um Centro Pokémon.")
BROCK = ("Defeat Brock in Pewter City.", "Derrotar Brock no ginásio de Pewter.")
COMPLETE = ("Boulder Badge earned.", "Insígnia da Rocha conquistada.")

STEER = {
    "up": ("Move north", "Seguir para o norte"),
    "down": ("Move south", "Seguir para o sul"),
    "left": ("Move west", "Seguir para oeste"),
    "right": ("Move east", "Seguir para leste"),
}

ROCK_COUNTERS = {"BUBBLE", "VINE WHIP", "WATER GUN", "RAZOR LEAF", "SURF"}
READING_FRAMES = 90


@dataclass(frozen=True)
class Destination:
    x: int
    y: int
    button: str = ""


def _normalized(value: str) -> str:
    ascii_text = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    return " ".join(re.findall(r"[A-Z0-9]+", ascii_text.upper()))


def _safe_fraction(member: TeamMember) -> float:
    return member.hp / max(1, member.max_hp)


def _decision(button: str, goal: tuple[str, str], reason: tuple[str, str], hold: int = 2,
              settle: int = 14) -> Decision:
    return Decision(button, *goal, *reason, hold, settle)


class Policy:
    def __init__(self) -> None:
        self.transitions: dict[tuple[int, int, int, str], tuple[int, int, int]] = {}
        self.obstacles: Counter[tuple[int, int, int, str]] = Counter()
        self.visits: Counter[tuple[int, int, int]] = Counter()
        self.unchanged = 0
        self.battle_intent = ""
        self.forest_exit_reached = False
        self.patrol_target = 0
        self.shown_message = ""

    def choose(self, observation: Observation) -> Decision:
        goal = self._goal(observation)
        view = _normalized(" ".join(observation.screen_text))
        message = observation.message
        if message and message != self.shown_message:
            self.shown_message = message
            return _decision("wait", goal, ("Let viewers read the message.", "Dar tempo para ler a mensagem."), settle=READING_FRAMES)
        if not message:
            self.shown_message = ""
        if observation.mode == "boot":
            return self._boot(observation, view)
        if observation.mode == "transition":
            return _decision("wait", goal, ("Wait for the scene to appear.", "Aguardar a cena aparecer."))
        if observation.mode == "starter_preview":
            return _decision("a", goal, ("Continue after inspecting the starter.", "Continuar depois de examinar o inicial."), settle=28)
        if observation.mode == "yes_no":
            return self._answer(observation, goal, view)
        if observation.mode.startswith("battle"):
            return self._battle(observation, goal, view)
        if observation.mode == "dialogue":
            if "YES" in view.split() and "NO" in view.split():
                return self._answer(observation, goal, view)
            return self._dialogue(goal)
        if observation.mode != "overworld":
            return _decision("b", goal, ("Close the menu.", "Fechar o menu."))
        if goal == COMPLETE:
            return _decision("wait", goal, ("Keep the team at the checkpoint.", "Manter a equipe no ponto de retomada."), settle=60)
        return self._walk(observation, goal)

    def _goal(self, view: Observation) -> tuple[str, str]:
        if view.mode == "boot":
            return START
        if view.badges & 1 or "brock_defeated" in view.story_flags:
            return COMPLETE
        if not view.team:
            return STARTER
        healthiest = max(_safe_fraction(member) for member in view.team)
        if view.map_id in (VIRIDIAN, VIRIDIAN_CENTER, PEWTER, PEWTER_CENTER, GYM) and healthiest < 0.55:
            return HEAL
        if "parcel_delivered" not in view.story_flags and "pokedex_received" not in view.story_flags:
            has_parcel = any(_normalized(item) == "OAK S PARCEL" for item in view.inventory)
            if has_parcel or "parcel_received" in view.story_flags:
                return DELIVER
            if view.map_id in (PALLET, VIRIDIAN, ROUTE_ONE, HOUSE, BEDROOM, LAB, VIRIDIAN_MART):
                return PARCEL
        if view.map_id in (PEWTER, GYM):
            return BROCK if self._ready_for_gym(view) else TRAIN
        if self.forest_exit_reached and view.map_id in (ROUTE_TWO, NORTH_GATE, FOREST):
            if not self._ready_for_gym(view) and healthiest >= 0.55:
                return TRAIN
        return FOREST_GOAL

    @staticmethod
    def _ready_for_gym(observation: Observation) -> bool:
        # A lower-level Water starter can exploit Brock's Rock/Ground team.
        for member in observation.team:
            if not member.hp:
                continue
            name = _normalized(member.name)
            threshold = 9 if name.startswith(("SQUIRTLE", "WARTORTLE")) else 13
            if member.level >= threshold:
                return True
        return False

    def _boot(self, view: Observation, text: str) -> Decision:
        if "NEW NAME" in text:
            if view.cursor == 0:
                return _decision("down", START, ("Select a preset name.", "Selecionar um nome predefinido."))
            return _decision("a", START, ("Confirm the preset name.", "Confirmar o nome predefinido."))
        if "NEW GAME" in text or "CONTINUE" in text:
            return _decision("a", START, ("Confirm the highlighted game.", "Confirmar a partida selecionada."), settle=24)
        if view.message:
            return self._dialogue(START)
        button = "a" if self.unchanged % 3 == 2 else "start"
        return _decision(button, START, ("Advance the opening screen.", "Avançar na tela de abertura."), settle=24)

    @staticmethod
    def _answer(view: Observation, goal: tuple[str, str], text: str) -> Decision:
        prompt = f"{text} {_normalized(view.message)}"
        retain_name = "NICKNAME" in prompt
        retain_member = view.battle_kind != 0 and ("CHANGE" in prompt or "SWITCH" in prompt)
        target = int(retain_name or retain_member)
        if view.cursor != target:
            button = "down" if target else "up"
            return _decision(button, goal, ("Move to the intended answer.", "Ir para a resposta escolhida."))
        if retain_name:
            reason = ("Keep the species name.", "Manter o nome da espécie.")
        elif retain_member:
            reason = ("Keep the active Pokémon.", "Manter o Pokémon ativo.")
        else:
            reason = ("Confirm the interaction.", "Confirmar a interação.")
        return _decision("a", goal, reason)

    def _dialogue(self, goal: tuple[str, str]) -> Decision:
        if self.unchanged % 5 == 3:
            return _decision("wait", goal, ("Allow the current scene to finish.", "Aguardar o fim da cena atual."), settle=26)
        button = "b" if self.unchanged % 5 == 4 else "a"
        return _decision(button, goal, ("Advance the current message.", "Avançar a mensagem atual."))

    def _battle(self, view: Observation, goal: tuple[str, str], text: str) -> Decision:
        if view.mode == "battle_dialogue":
            return self._dialogue(goal)
        if self.unchanged >= 4 and view.mode != "battle_menu":
            button = "a" if self.unchanged % 2 else "b"
            return _decision(button, goal, ("Recover from the unchanged battle screen.", "Sair da tela de batalha que ficou parada."))
        if view.mode == "battle_moves":
            return self._choose_move(view, goal)
        if view.mode == "battle_party":
            return self._choose_party(view, goal, text)
        if view.mode == "battle_items":
            return self._choose_item(view, goal)
        if view.mode != "battle_menu" or not view.team:
            return self._dialogue(goal)

        active = min(max(0, view.active_slot), len(view.team) - 1)
        endangered = _safe_fraction(view.team[active]) <= 0.36
        reserves = any(member.hp > 0 and slot != active for slot, member in enumerate(view.team))
        potion = any(_normalized(item) == "POTION" for item in view.inventory)
        damaging_pp = any(move.pp > 0 and move.power > 0 for move in view.moves)
        if endangered and view.battle_kind == 1 and goal not in (TRAIN, BROCK):
            slot, intent = 3, "run"
        elif endangered and potion:
            slot, intent = 1, "heal"
        elif reserves and (endangered or not damaging_pp):
            slot, intent = 2, "switch"
        else:
            slot, intent = 0, "fight"

        if view.cursor != slot:
            if view.cursor // 2 != slot // 2:
                button = "right" if slot >= 2 else "left"
            else:
                button = "down" if slot % 2 else "up"
            return _decision(button, goal, ("Move the battle cursor.", "Mover o cursor da batalha."))
        self.battle_intent = intent
        reason = {
            "run": ("Try to escape with a weakened team.", "Tentar fugir com a equipe enfraquecida."),
            "heal": ("Open the bag for a Potion.", "Abrir a bolsa para usar uma Poção."),
            "switch": ("Find a teammate able to continue.", "Escolher outro membro em condições de lutar."),
            "fight": ("Open the move list.", "Abrir a lista de golpes."),
        }[intent]
        return _decision("a", goal, reason)

    def _choose_move(self, view: Observation, goal: tuple[str, str]) -> Decision:
        usable = [(index, move) for index, move in enumerate(view.moves) if move.pp > 0]
        if not usable:
            return _decision("a", goal, ("Confirm the available battle action.", "Confirmar a ação de batalha disponível."))

        def score(move: Move) -> int:
            rock_enemy = _normalized(view.enemy_name) in {"GEODUDE", "ONIX"}
            base = move.power
            if rock_enemy and _normalized(move.name) in ROCK_COUNTERS:
                base *= 4
            return base

        slot, move = max(usable, key=lambda pair: (score(pair[1]), pair[1].pp, -pair[0]))
        label = translated_term(move.name)
        reason = (f"Use {move.name}.", f"Usar {label}.")
        if view.cursor != slot:
            direction = "up" if slot < view.cursor else "down"
            return _decision(direction, goal, (f"Select {move.name}.", f"Selecionar {label}."))
        return _decision("a", goal, reason, settle=28)

    def _choose_party(self, view: Observation, goal: tuple[str, str], text: str) -> Decision:
        if not view.team:
            return _decision("b", goal, ("Leave the empty party menu.", "Sair do menu de equipe vazia."))
        if "SWITCH STATS CANCEL" in text:
            button = "a" if view.cursor == 0 else "up"
            return _decision(button, goal, ("Confirm the switch.", "Confirmar a troca."))

        active = min(max(0, view.active_slot), len(view.team) - 1)
        reserves = [(index, member) for index, member in enumerate(view.team) if member.hp and index != active]
        if self.battle_intent == "heal":
            slot = active
            reason = ("Use the Potion on the active Pokémon.", "Usar a Poção no Pokémon ativo.")
        elif reserves:
            slot, member = max(reserves, key=lambda pair: (pair[1].level, _safe_fraction(pair[1])))
            reason = (f"Send {member.name} into battle.", f"Enviar {member.name} para a batalha.")
        else:
            return _decision("b", goal, ("Return to the battle menu.", "Voltar ao menu de batalha."))
        button = "a" if view.cursor == slot else "up" if slot < view.cursor else "down"
        return _decision(button, goal, reason)

    def _choose_item(self, view: Observation, goal: tuple[str, str]) -> Decision:
        if self.battle_intent != "heal":
            return _decision("b", goal, ("Return to the battle menu.", "Voltar ao menu de batalha."))
        for index, item in enumerate(view.inventory):
            if _normalized(item) == "POTION":
                button = "a" if view.cursor == index else "up" if index < view.cursor else "down"
                return _decision(button, goal, ("Select a Potion.", "Selecionar uma Poção."))
        return _decision("b", goal, ("There is no Potion left.", "As Poções acabaram."))

    def _walk(self, view: Observation, goal: tuple[str, str]) -> Decision:
        destinations, interaction = self._destinations(view, goal)
        for destination in destinations:
            if (view.x, view.y) != (destination.x, destination.y):
                continue
            if interaction:
                button = "a" if not view.facing or view.facing == destination.button else destination.button
                # A short press faces an obstacle or person without walking past it.
                return _decision(button, goal, interaction, hold=1, settle=24)
            if destination.button and self.obstacles[(*view.position, destination.button)] < 2:
                return self._movement(view, goal, destination.button)

        if interaction:
            destinations = tuple(Destination(destination.x, destination.y) for destination in destinations)
        direction = self._path_to(view, destinations)
        if direction is None:
            direction = self._explore(view)
        return self._movement(view, goal, direction)

    def _destinations(self, view: Observation, goal: tuple[str, str]) -> tuple[tuple[Destination, ...], tuple[str, str] | None]:
        room = view.map_id
        no_conversation = None
        if room == BEDROOM:
            return (Destination(7, 1, "up"),), no_conversation
        if room == HOUSE:
            return (Destination(3, 7, "down"), Destination(2, 7, "down")), no_conversation
        if room == LAB:
            if goal == STARTER:
                return (Destination(7, 4, "up"),), ("Inspect the water starter.", "Examinar o inicial de água.")
            if goal == DELIVER:
                return (Destination(5, 3, "up"),), ("Talk to Professor Oak.", "Falar com o Professor Carvalho.")
            return (Destination(4, 11, "down"), Destination(5, 11, "down")), no_conversation
        if room == PALLET:
            if goal == DELIVER:
                return (Destination(12, 11, "up"),), no_conversation
            if goal == STARTER:
                return tuple(Destination(x, 1, "up") for x in range(7, 14)), no_conversation
            return self._north_edge(room), no_conversation
        if room == ROUTE_ONE:
            return self._south_edge(room) if goal == DELIVER else self._north_edge(room), no_conversation
        if room == VIRIDIAN:
            if goal == DELIVER:
                return self._south_edge(room, 11, 28), no_conversation
            if goal == PARCEL:
                return (Destination(29, 19, "up"),), no_conversation
            if goal == HEAL:
                return (Destination(23, 25, "up"),), no_conversation
            return self._north_edge(room, 12, 26), no_conversation
        if room == VIRIDIAN_MART:
            if goal == PARCEL:
                return (Destination(1, 5, "left"),), ("Talk to the shop clerk.", "Falar com o atendente da loja.")
            return (Destination(4, 7, "down"), Destination(3, 7, "down")), no_conversation
        if room in (VIRIDIAN_CENTER, PEWTER_CENTER):
            if max((_safe_fraction(member) for member in view.team), default=1) < 0.98:
                return (Destination(3, 3, "up"),), ("Speak to the nurse.", "Pedir atendimento à enfermeira.")
            return (Destination(3, 7, "down"), Destination(4, 7, "down")), no_conversation
        if room == ROUTE_TWO:
            if view.y > 27:
                return (Destination(3, 43, "up"),), no_conversation
            if goal == TRAIN:
                return (Destination(3, 11, "up"),), no_conversation
            return self._north_edge(room, 0, 10), no_conversation
        if room in (SOUTH_GATE, NORTH_GATE):
            if room == NORTH_GATE and goal == TRAIN:
                return (Destination(4, 7, "down"), Destination(5, 7, "down")), no_conversation
            return (Destination(4, 0, "up"), Destination(5, 0, "up")), no_conversation
        if room == FOREST:
            if goal == TRAIN:
                destination = (Destination(5, 16), Destination(5, 5))[self.patrol_target]
                return (destination,), no_conversation
            return (Destination(1, 0, "up"), Destination(2, 0, "up")), no_conversation
        if room == PEWTER:
            if goal == HEAL:
                return (Destination(13, 25, "up"),), no_conversation
            if goal == TRAIN:
                return self._south_edge(room, 10, 23), no_conversation
            return (Destination(16, 17, "up"),), no_conversation
        if room == GYM:
            if goal in (HEAL, TRAIN):
                return (Destination(4, 13, "down"), Destination(5, 13, "down")), no_conversation
            return (Destination(4, 2, "up"),), ("Challenge Brock.", "Desafiar Brock.")
        return (), no_conversation

    @staticmethod
    def _north_edge(room: int, first: int = 0, end: int | None = None) -> tuple[Destination, ...]:
        width, _ = ROOM_SIZE[room]
        return tuple(Destination(x, 0, "up") for x in range(first, width if end is None else end))

    @staticmethod
    def _south_edge(room: int, first: int = 0, end: int | None = None) -> tuple[Destination, ...]:
        width, height = ROOM_SIZE[room]
        return tuple(Destination(x, height - 1, "down") for x in range(first, width if end is None else end))

    def _path_to(self, view: Observation, destinations: tuple[Destination, ...]) -> str | None:
        width, height = ROOM_SIZE.get(view.map_id, (0, 0))
        if not destinations or not (0 <= view.x < width and 0 <= view.y < height):
            return None
        goals = {(dest.x, dest.y): dest for dest in destinations if (dest.x, dest.y) != (view.x, view.y)
                 and (not dest.button or self.obstacles[(view.map_id, dest.x, dest.y, dest.button)] < 2)}
        if not goals:
            return None

        # Traverse observed edges cheaply, infer only unseen adjacent edges, and
        # prefer another route whenever the controller has found a blocked step.
        start = (view.x, view.y)
        frontier = [(0, *start, "")]
        best_cost = {start: 0}
        while frontier:
            cost, x, y, first = heappop(frontier)
            if cost != best_cost[(x, y)]:
                continue
            if (x, y) in goals:
                return first
            for button, (dx, dy) in DIRECTIONS.items():
                key = (view.map_id, x, y, button)
                if self.obstacles[key] >= 2:
                    continue
                step = self.transitions.get(key, (view.map_id, x + dx, y + dy))
                next_map, next_x, next_y = step
                if next_map != view.map_id:
                    # Stepping on a doorway activates it before the coordinate is
                    # ever observable. Reuse that learned step toward the door.
                    door = goals.get((x + dx, y + dy))
                    if door is None or not door.button:
                        continue
                    next_x, next_y = door.x, door.y
                if not (0 <= next_x < width and 0 <= next_y < height):
                    continue
                next_cost = cost + (1 if key in self.transitions else 3) + 6 * self.obstacles[key]
                if next_cost < best_cost.get((next_x, next_y), float("inf")):
                    best_cost[(next_x, next_y)] = next_cost
                    heappush(frontier, (next_cost, next_x, next_y, first or button))
        return None

    def _explore(self, view: Observation) -> str:
        def cost(button: str) -> tuple[int, str]:
            dx, dy = DIRECTIONS[button]
            edge = (*view.position, button)
            end = self.transitions.get(edge, (view.map_id, view.x + dx, view.y + dy))
            return 4 * self.obstacles[edge] + self.visits[end], button

        return min(DIRECTIONS, key=cost)

    def _movement(self, view: Observation, goal: tuple[str, str], direction: str) -> Decision:
        english, portuguese = STEER[direction]
        avoided = any(self.obstacles[(*view.position, button)] >= 2 for button in DIRECTIONS)
        reason = (
            english + (" along a different route." if avoided else "."),
            portuguese + (" por outro caminho." if avoided else "."),
        )
        return _decision(direction, goal, reason, hold=8, settle=14)

    def learn(self, before: Observation, decision: Decision, after: Observation) -> bool:
        changed = self._state_for_progress(before) != self._state_for_progress(after)
        if changed:
            self.unchanged = 0
        elif decision.button != "wait" or decision.settle_frames != READING_FRAMES:
            self.unchanged += 1
        if after.map_id == PEWTER and after.mode == "overworld":
            self.forest_exit_reached = True
        if after.mode == "overworld" and before.position != after.position:
            self.visits[after.position] += 1
        if (decision.goal_en == TRAIN[0] and after.map_id == FOREST
                and (after.x, after.y) == ((5, 16), (5, 5))[self.patrol_target]):
            self.patrol_target ^= 1
        hp_increased = sum(member.hp for member in after.team) > sum(member.hp for member in before.team)
        if after.mode == "overworld" or (self.battle_intent == "heal" and hp_increased):
            self.battle_intent = ""
        if before.mode == "overworld" and decision.button in DIRECTIONS:
            key = (*before.position, decision.button)
            if before.position == after.position and after.mode == "overworld":
                self.obstacles[key] += 1
            elif before.position != after.position and after.mode == "overworld":
                self.transitions[key] = after.position
                self.obstacles.pop(key, None)
        return changed

    @staticmethod
    def _state_for_progress(view: Observation) -> tuple:
        menu_text = view.screen_text if view.mode != "overworld" else ()
        return (view.mode, view.position, view.facing, view.badges, view.team, view.moves,
                view.active_slot, view.enemy_name, view.enemy_hp, view.battle_kind,
                view.cursor, menu_text, view.message, view.inventory, view.story_flags)

    def dump(self) -> dict:
        return {
            "transitions": [[list(edge), list(target)] for edge, target in sorted(self.transitions.items())],
            "obstacles": [[list(edge), count] for edge, count in sorted(self.obstacles.items())],
            "visits": [[list(position), count] for position, count in sorted(self.visits.items())],
            "unchanged": self.unchanged,
            "battle_intent": self.battle_intent,
            "forest_exit_reached": self.forest_exit_reached,
            "patrol_target": self.patrol_target,
            "shown_message": self.shown_message,
        }

    def restore(self, value: dict) -> None:
        self.transitions = {tuple(edge): tuple(target) for edge, target in value.get("transitions", [])}
        self.obstacles = Counter({tuple(edge): count for edge, count in value.get("obstacles", [])})
        self.visits = Counter({tuple(position): count for position, count in value.get("visits", [])})
        self.unchanged = value.get("unchanged", 0)
        self.battle_intent = value.get("battle_intent", "")
        self.forest_exit_reached = value.get("forest_exit_reached", False)
        self.patrol_target = int(bool(value.get("patrol_target", 0)))
        self.shown_message = value.get("shown_message", "")
