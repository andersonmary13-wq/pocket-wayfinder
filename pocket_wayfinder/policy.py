"""Choose controller inputs from game observations and learned transitions."""

from collections import Counter
from dataclasses import dataclass
from heapq import heappop, heappush
import re
import unicodedata

from .celadon import CELADON, CELADON_CENTER, CELADON_GYM, ERIKA_GOAL, LAVENDER_CENTER, celadon_plan, westbound_passage
from .cinnabar import CINNABAR, CINNABAR_GOAL, ROUTE_TWENTY_ONE, cinnabar_exits, cinnabar_shore, cinnabar_tree
from .cut import (
    BUBBLE_BEAM_TEACH_GOAL, BUY_BALL_GOAL, CATCH_ODDISH_GOAL, CUT_TEACH_GOAL, DIG_TEACH_GOAL,
    STRENGTH_TEACH_GOAL, SURF_TEACH_GOAL, buy_poke_balls, can_teach_bubble_beam, can_teach_dig, catch_oddish,
    has_cut_candidate, has_poke_ball, knows_cut, knows_strength, knows_surf, teach_bubble_beam, teach_cut,
    teach_dig, teach_strength, teach_surf, use_cut, use_field_item, use_strength, use_surf,
)
from .earth import EARTH_GOAL, VIRIDIAN_GYM, VIRIDIAN_PADS, earth_plan
from .fuchsia import (
    FUCHSIA, FUCHSIA_CENTER, FUCHSIA_GOAL, FUCHSIA_GYM, KOGA_GOAL, SNORLAX_NORTH,
    blocked_by_snorlax, fuchsia_exits, koga_contacts,
)
from .league import (
    BATTLE_MEDICINE, HALL_OF_FAME, INDIGO, INDIGO_LOBBY, LANCE, LEAGUE_BATTLE_ROOMS, LEAGUE_GOAL, LEAGUE_REST_GOAL,
    LORELEI, VICTORY_FLOORS, league_plan, push_action, victory_recovery_step,
)
from .league_supply import LEAGUE_SUPPLY_GOAL, SHOP_INTERACTION, league_supply_action, league_supply_contacts, needs_league_supplies
from .mansion import BLAINE_GOAL, CINNABAR_GYM, MANSION_FLOORS, MANSION_GOAL, has_secret_key, mansion_menu_action, mansion_plan
from .model import DIRECTIONS, Decision, Move, Observation, TeamMember
from .rock_tunnel import (
    LAVENDER, ROCK_TUNNEL_GOAL, ROUTE_NINE, ROUTE_TEN, TUNNEL_BASEMENT, TUNNEL_CENTER, TUNNEL_GROUND,
    rock_tunnel_exits,
)
from .rocket_hideout import (
    EXIT_HIDEOUT_GOAL, HIDEOUT_LIFT, ROCKET_HIDEOUT_GOAL, choose_lift_floor, has_silph_scope,
    hideout_plan, inside_hideout,
)
from .saffron import (
    MART_FIFTH, MART_FIRST, MART_ROOF, SABRINA_GOAL, SAFFRON, SAFFRON_CENTER, SAFFRON_GOAL, SAFFRON_GYM,
    SILPH_GOAL, WATER_GOAL, SaffronPlan, buy_fresh_water, inside_silph, needs_guard_drink, sabrina_plan, saffron_plan,
    silph_completed, silph_plan,
)
from .safari import SAFARI_GOAL, WARDEN_GOAL, leave_safari_encounter, safari_plan
from .ship import EXIT_SHIP_GOAL, SHIP_GOAL, aboard_ship, leave_ship, received_hm01, ship_plan
from .surge import SURGE_GOAL, TREE, TREE_APPROACH, VERMILION_GYM, SurgePuzzle
from .topology import WorldTopology
from .tower import (
    FUJI_GOAL, MAROWAK_FLOOR, PURIFIED_FLOOR, PURIFIED_TILES, TOWER_LOBBY, TOWER_REST_GOAL, TOWER_TOP,
    has_poke_flute, tower_plan,
)
from .translation import translated_term

PALLET, VIRIDIAN, PEWTER = 0x00, 0x01, 0x02
ROUTE_ONE, ROUTE_TWO = 0x0C, 0x0D
CERULEAN, ROUTE_THREE, ROUTE_FOUR = 0x03, 0x0E, 0x0F
ROUTE_TWENTY_FOUR, ROUTE_TWENTY_FIVE = 0x23, 0x24
HOUSE, BEDROOM, LAB = 0x25, 0x26, 0x28
VIRIDIAN_CENTER, VIRIDIAN_MART = 0x29, 0x2A
NORTH_GATE, SOUTH_GATE, FOREST = 0x2F, 0x32, 0x33
GYM, PEWTER_CENTER = 0x36, 0x3A
MOON_GROUND, MOON_FIRST, MOON_SECOND = 0x3B, 0x3C, 0x3D
CERULEAN_CENTER, CERULEAN_GYM, MOON_CENTER = 0x40, 0x41, 0x44
BILLS_HOUSE = 0x58
VERMILION, ROUTE_SIX, VERMILION_CENTER, VERMILION_MART = 0x05, 0x11, 0x59, 0x5B
CINNABAR_CENTER = 0xAB
CENTERS = {
    VIRIDIAN_CENTER, PEWTER_CENTER, CERULEAN_CENTER, MOON_CENTER, VERMILION_CENTER,
    TUNNEL_CENTER, LAVENDER_CENTER, CELADON_CENTER, FUCHSIA_CENTER, CINNABAR_CENTER, SAFFRON_CENTER,
}
DEPARTMENT_STORE = {*range(MART_FIRST, MART_ROOF + 1), MART_FIFTH}
SAFFRON_GOALS = {WATER_GOAL, SAFFRON_GOAL, SILPH_GOAL, SABRINA_GOAL}
CELADON_HEALING_AREAS = {LAVENDER, LAVENDER_CENTER, CELADON, CELADON_CENTER, CELADON_GYM}
ODDISH_PATROL = ((18, 30), (19, 25))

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
    CERULEAN: (40, 36), ROUTE_THREE: (70, 18), ROUTE_FOUR: (90, 18),
    MOON_GROUND: (40, 36), MOON_FIRST: (28, 28), MOON_SECOND: (40, 36),
    CERULEAN_CENTER: (14, 8), CERULEAN_GYM: (10, 14), MOON_CENTER: (14, 8),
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
ROUTE_THREE_GOAL = ("Reach Mt. Moon through Route 3.", "Chegar ao Monte Lua pela Rota 3.")
FOSSIL = ("Find a fossil in Mt. Moon.", "Encontrar um fóssil no Monte Lua.")
EXIT_MOON = ("Leave Mt. Moon for Cerulean City.", "Sair do Monte Lua rumo à Cidade de Cerulean.")
TRAIN_MISTY = ("Train the team for the Cerulean Gym.", "Treinar a equipe para o ginásio de Cerulean.")
MISTY = ("Defeat Misty in Cerulean City.", "Derrotar Misty no ginásio de Cerulean.")
BILL = ("Help Bill and get the S.S. Ticket.", "Ajudar Bill e conseguir a passagem do S.S. Anne.")

STEER = {
    "up": ("Move north", "Seguir para o norte"),
    "down": ("Move south", "Seguir para o sul"),
    "left": ("Move west", "Seguir para oeste"),
    "right": ("Move east", "Seguir para leste"),
}

ROCK_COUNTERS = {"BUBBLE", "VINE WHIP", "WATER GUN", "RAZOR LEAF", "SURF"}
WATER_MOVES = {"BUBBLE", "BUBBLEBEAM", "WATER GUN", "SURF", "HYDRO PUMP"}
WATER_COUNTERS = {"VINE WHIP", "RAZOR LEAF", "THUNDERSHOCK", "THUNDER SHOCK", "THUNDERBOLT"}
WATER_OPPONENTS = {"STARYU", "STARMIE", "HORSEA", "SEADRA", "GOLDEEN", "TENTACOOL", "POLIWAG"}
READING_FRAMES = 90


@dataclass(frozen=True)
class Destination:
    x: int
    y: int
    button: str = ""
    warp_map: int | None = None


def _normalized(value: str) -> str:
    ascii_text = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    return " ".join(re.findall(r"[A-Z0-9]+", ascii_text.upper()))


def _safe_fraction(member: TeamMember) -> float:
    return member.hp / max(1, member.max_hp)


def _decision(button: str, goal: tuple[str, str], reason: tuple[str, str], hold: int = 2,
              settle: int = 14) -> Decision:
    return Decision(button, *goal, *reason, hold, settle)


class Policy:
    def __init__(self, *, campaign: bool = False, topology: WorldTopology | None = None) -> None:
        self.campaign = campaign
        self.topology = topology
        self.transitions: dict[tuple[int, int, int, str], tuple[int, int, int]] = {}
        self.obstacles: Counter[tuple[int, int, int, str]] = Counter()
        self.visits: Counter[tuple[int, int, int]] = Counter()
        self.unchanged = 0
        self.battle_intent = ""
        self.forest_exit_reached = False
        self.patrol_target = 0
        self.shown_message = ""
        self.cerulean_reached = False
        self.lavender_reached = False
        self.cerulean_patrol_target = 0
        self.oddish_patrol_target = 0
        self.hm_selected = False
        self.tm_selected = False
        self.flute_selected = False
        self.lift_destination: int | None = None
        self.surge = SurgePuzzle()
        self.arriving_map = -1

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
        if observation.mode == "learn_move":
            return self._replace_move(observation, goal)
        if goal == LEAGUE_GOAL and observation.map_id == HALL_OF_FAME and observation.mode in ("overworld", "menu"):
            return _decision("a", goal, ("Advance the Hall of Fame presentation.",
                                         "Avançar a apresentação do Hall da Fama."), settle=30)
        if self.campaign and observation.map_id == INDIGO_LOBBY:
            action = league_supply_action(observation)
            if action is not None:
                return action
        if goal in (SAFARI_GOAL, WARDEN_GOAL):
            action = leave_safari_encounter(observation)
            if action is not None:
                return action
        if goal in (BUY_BALL_GOAL, CATCH_ODDISH_GOAL):
            action = buy_poke_balls(observation)
            if action is None and goal == CATCH_ODDISH_GOAL:
                action = catch_oddish(observation)
            if action is not None:
                return action
        tree = self._field_tree(observation, goal)
        at_tree = tree is not None and (observation.x, observation.y) == tree[0]
        if goal == CUT_TEACH_GOAL or (goal in (SURGE_GOAL, ROCK_TUNNEL_GOAL, ERIKA_GOAL) and not at_tree
                                     and observation.mode != "overworld"):
            step = teach_cut(observation, hm_selected=self.hm_selected)
            if step is not None:
                self.hm_selected = step.hm_selected
                return step.decision
        if goal in (DIG_TEACH_GOAL, BUBBLE_BEAM_TEACH_GOAL):
            teach_move = teach_dig if goal == DIG_TEACH_GOAL else teach_bubble_beam
            step = teach_move(observation, tm_selected=self.tm_selected)
            if step is not None:
                self.tm_selected = step.machine_selected
                return step.decision
        if goal in (SURF_TEACH_GOAL, STRENGTH_TEACH_GOAL):
            teach_move = teach_surf if goal == SURF_TEACH_GOAL else teach_strength
            step = teach_move(observation, hm_selected=self.hm_selected)
            if step is not None:
                self.hm_selected = step.machine_selected
                return step.decision
        if goal == CINNABAR_GOAL:
            shore = cinnabar_shore(observation)
            if shore is not None and shore[0] == (observation.x, observation.y):
                action = use_surf(observation, facing=shore[1])
                if action is not None:
                    return action
        if goal == FUCHSIA_GOAL and blocked_by_snorlax(observation):
            if (observation.x, observation.y) == SNORLAX_NORTH:
                step = use_field_item(observation, ("Poké Flute", "Poké Flauta"), goal, selected=self.flute_selected)
                if step is not None:
                    self.flute_selected = step.machine_selected
                    return step.decision
        if goal in (ROCKET_HIDEOUT_GOAL, EXIT_HIDEOUT_GOAL):
            leaving = goal == EXIT_HIDEOUT_GOAL
            floor = choose_lift_floor(observation, leaving=leaving)
            if floor is not None:
                if floor.destination is not None:
                    self.lift_destination = floor.destination
                return floor.decision
            if observation.mode == "overworld":
                stage = hideout_plan(observation, self.topology, lift_destination=self.lift_destination, leaving=leaving)
                if stage.action is not None:
                    return stage.action
        if goal in (MANSION_GOAL, BLAINE_GOAL):
            action = mansion_menu_action(observation)
            if action is not None:
                return action
        if goal in SAFFRON_GOALS:
            action = buy_fresh_water(observation) if goal == WATER_GOAL else None
            if action is not None:
                return action
            if observation.mode == "overworld":
                stage = self._saffron_stage(observation, goal)
                if stage.action is not None:
                    return stage.action
        if goal in (EARTH_GOAL, LEAGUE_GOAL):
            action = self._final_route_action(observation, goal)
            if action is not None:
                return action
        if tree is not None and at_tree:
            facing = tree[2]
            if observation.mode != "overworld" or observation.cuttable_ahead or observation.facing != facing:
                action = use_cut(observation, facing=facing)
                if action is not None:
                    return action
        if self.campaign and not observation.battle_kind and goal not in (
            CUT_TEACH_GOAL, DIG_TEACH_GOAL, SURF_TEACH_GOAL, STRENGTH_TEACH_GOAL, BUBBLE_BEAM_TEACH_GOAL
        ):
            words = set(view.split())
            completed_roster = observation.mode == "dialogue" and "USE TM ON WHICH POKEMON" in view
            open_bag = observation.mode == "menu" and (
                (observation.map_id == LANCE and "lance_defeated" in observation.story_flags)
                or ("CANCEL" in words and any(re.fullmatch(r"[HT]M\d{2}", word) for word in words))
            )
            if completed_roster or open_bag:
                return _decision("b", goal, ("Close the completed teaching menu.", "Fechar o menu após ensinar o golpe."))
        if self.campaign and observation.mode == "menu":
            # This state includes modal animations without a recognised menu.
            # Confirm rather than cancel, because cancel can interrupt evolution.
            return _decision("a", goal, ("Continue the current scene.", "Continuar a cena atual."))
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
        if (goal == TOWER_REST_GOAL and observation.map_id == PURIFIED_FLOOR
                and (observation.x, observation.y) in PURIFIED_TILES):
            return _decision("wait", goal, ("Let the team recover.", "Aguardar a recuperação da equipe."), settle=30)
        if goal == COMPLETE:
            return _decision("wait", goal, ("Keep the team at the checkpoint.", "Manter a equipe no ponto de retomada."), settle=60)
        if (goal == BILL and observation.map_id == BILLS_HOUSE
                and "bill_separator_used" in observation.story_flags
                and "bill_met" not in observation.story_flags):
            return _decision("wait", goal, ("Wait for Bill to leave the machine.", "Aguardar Bill sair da máquina."), settle=40)
        return self._walk(observation, goal)

    def _goal(self, view: Observation) -> tuple[str, str]:
        if view.mode == "boot":
            return START
        if self.campaign and view.badges & 1:
            return self._campaign_goal(view)
        if not self.campaign and (view.badges & 1 or "brock_defeated" in view.story_flags):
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

    @staticmethod
    def _has_fossil(view: Observation) -> bool:
        return "fossil_chosen" in view.story_flags or any(
            _normalized(item) in {"DOME FOSSIL", "HELIX FOSSIL"} for item in view.inventory
        )

    @staticmethod
    def _misty_ready(view: Observation) -> bool:
        for member in view.team:
            if not member.hp:
                continue
            advantage = any(move.pp > 0 and _normalized(move.name) in WATER_COUNTERS for move in member.moves)
            if member.level >= (18 if advantage else 24):
                return True
        return False

    @staticmethod
    def _needs_campaign_healing(view: Observation) -> bool:
        if not view.team:
            return False
        if max(map(_safe_fraction, view.team)) < 0.48:
            return True
        move_lists = [member.moves for member in view.team if member.moves and member.hp]
        return bool(move_lists and max(
            sum(move.pp for move in moves if move.power > 0) for moves in move_lists
        ) < 8)

    def _needs_lead_recovery(self, view: Observation) -> bool:
        if not view.team:
            return False
        lead = max(view.team, key=lambda member: member.level)
        return bool(lead.status or _safe_fraction(lead) < 0.72 or self._needs_campaign_healing(view))

    def _campaign_goal(self, view: Observation) -> tuple[str, str]:
        if view.badges & 2:
            if "ss_ticket_received" in view.story_flags:
                if not received_hm01(view):
                    if view.map_id in (VERMILION, VERMILION_CENTER):
                        for member in view.team:
                            if _safe_fraction(member) < 0.9:
                                return HEAL
                            effective_pp = sum(move.pp for move in member.moves if move.power >= 35)
                            if member.moves and effective_pp < 12:
                                return HEAL
                    return SHIP_GOAL
                if aboard_ship(view):
                    return EXIT_SHIP_GOAL
                if knows_cut(view):
                    if view.badges & 4:
                        if view.badges & 8:
                            return self._late_campaign_goal(view)
                        if view.map_id in CELADON_HEALING_AREAS:
                            home = LAVENDER if view.map_id in (LAVENDER, LAVENDER_CENTER) else CELADON
                            if view.last_blackout_map not in (None, home) or self._needs_lead_recovery(view):
                                return HEAL
                            return ERIKA_GOAL
                        if westbound_passage(view) is not None:
                            return ERIKA_GOAL
                        if view.map_id in (ROUTE_TEN, TUNNEL_CENTER) and view.y < 42:
                            if view.team and (self._needs_lead_recovery(view)
                                              or _safe_fraction(max(view.team, key=lambda member: member.level)) < 0.95):
                                return HEAL
                        return ROCK_TUNNEL_GOAL
                    if view.map_id in (VERMILION, VERMILION_CENTER, VERMILION_GYM) and self._needs_lead_recovery(view):
                        return HEAL
                    if can_teach_dig(view):
                        return DIG_TEACH_GOAL
                    return SURGE_GOAL
                if has_cut_candidate(view):
                    return CUT_TEACH_GOAL
                return CATCH_ODDISH_GOAL if has_poke_ball(view) else BUY_BALL_GOAL
            leaving_cerulean = view.map_id in (CERULEAN, CERULEAN_CENTER, CERULEAN_GYM)
            needs_recovery = self._needs_campaign_healing(view)
            missing_hp = any(_safe_fraction(member) < 0.98 for member in view.team)
            if leaving_cerulean and (needs_recovery or missing_hp):
                return HEAL
            return BILL
        room = view.map_id
        needs_healing = self._needs_campaign_healing(view)
        if room in CENTERS or room in (GYM, PEWTER, CERULEAN, CERULEAN_GYM):
            if needs_healing:
                return HEAL
        if room in (CERULEAN, CERULEAN_GYM):
            return MISTY if self._misty_ready(view) else TRAIN_MISTY
        if room == ROUTE_FOUR:
            if view.x < 24 and needs_healing:
                return HEAL
            if self._has_fossil(view) or self.cerulean_reached:
                if self.cerulean_reached and not needs_healing and not self._misty_ready(view):
                    return TRAIN_MISTY
                return EXIT_MOON
            missing_health = any(_safe_fraction(member) < 0.98 for member in view.team)
            return HEAL if needs_healing or missing_health else FOSSIL
        if room in (MOON_GROUND, MOON_FIRST, MOON_SECOND):
            return EXIT_MOON if self._has_fossil(view) else FOSSIL
        if room == ROUTE_THREE and view.x < 18 and needs_healing:
            return HEAL
        return ROUTE_THREE_GOAL

    def _late_campaign_goal(self, view: Observation) -> tuple[str, str]:
        room = view.map_id
        if not has_silph_scope(view):
            if room in (CELADON, CELADON_GYM, CELADON_CENTER) and self._needs_lead_recovery(view):
                return HEAL
            return ROCKET_HIDEOUT_GOAL
        if inside_hideout(view):
            return EXIT_HIDEOUT_GOAL
        if room in DEPARTMENT_STORE or (room == CELADON and needs_guard_drink(view)):
            return WATER_GOAL
        if not has_poke_flute(view):
            if room in (LAVENDER, LAVENDER_CENTER) and self._needs_lead_recovery(view):
                return HEAL
            if room in (PURIFIED_FLOOR, MAROWAK_FLOOR) and self._needs_lead_recovery(view):
                return TOWER_REST_GOAL
            return FUJI_GOAL
        if not view.badges & 32 or room == SAFFRON_GYM or inside_silph(view):
            if room not in (SAFFRON, SAFFRON_CENTER, SAFFRON_GYM) and not inside_silph(view):
                return WATER_GOAL if needs_guard_drink(view) else SAFFRON_GOAL
            if room in (SAFFRON, SAFFRON_CENTER) and self._needs_lead_recovery(view):
                return HEAL
            if not silph_completed(view) or inside_silph(view):
                return SILPH_GOAL
            return SABRINA_GOAL
        if not view.badges & 16:
            if room in (FUCHSIA, FUCHSIA_GYM, FUCHSIA_CENTER):
                return HEAL if self._needs_lead_recovery(view) else KOGA_GOAL
            return FUCHSIA_GOAL
        if not {"hm03_received", "gold_teeth_collected"}.issubset(view.story_flags) and "hm04_received" not in view.story_flags:
            return SAFARI_GOAL
        if "hm04_received" not in view.story_flags:
            return WARDEN_GOAL
        if not knows_surf(view):
            return SURF_TEACH_GOAL
        if not knows_strength(view):
            return STRENGTH_TEACH_GOAL
        if not view.badges & 64:
            if room in (FUCHSIA, FUCHSIA_CENTER, VIRIDIAN, VIRIDIAN_CENTER) and self._needs_lead_recovery(view):
                return HEAL
            if room in (CINNABAR, CINNABAR_CENTER) and self._needs_lead_recovery(view):
                return HEAL
            if room in (CINNABAR, CINNABAR_CENTER, CINNABAR_GYM) or room in MANSION_FLOORS:
                return BLAINE_GOAL if has_secret_key(view) else MANSION_GOAL
            return CINNABAR_GOAL
        if room in (VIRIDIAN, VIRIDIAN_CENTER):
            new_base = view.badges & 128 and view.last_blackout_map not in (None, VIRIDIAN, INDIGO)
            if new_base or self._needs_lead_recovery(view):
                return HEAL
        if not view.badges & 128 or room in (VIRIDIAN_GYM, CINNABAR, CINNABAR_CENTER, ROUTE_TWENTY_ONE, PALLET, ROUTE_ONE):
            return EARTH_GOAL
        if room == INDIGO_LOBBY:
            recovering = any(member.hp < member.max_hp or member.status for member in view.team)
            new_base = view.last_blackout_map not in (None, INDIGO)
            if recovering or new_base or self._needs_campaign_healing(view):
                return LEAGUE_REST_GOAL
            if needs_league_supplies(view):
                return LEAGUE_SUPPLY_GOAL
        if room == LANCE and "lance_defeated" in view.story_flags and can_teach_bubble_beam(view):
            return BUBBLE_BEAM_TEACH_GOAL
        return LEAGUE_GOAL

    def _saffron_stage(self, view: Observation, goal: tuple[str, str]) -> SaffronPlan:
        if goal == SILPH_GOAL:
            return silph_plan(view, self.topology, leaving=silph_completed(view))
        if goal == SABRINA_GOAL:
            return sabrina_plan(view, self.topology, leaving=bool(view.badges & 32))
        return saffron_plan(view, self.topology)

    def _final_route_action(self, view: Observation, goal: tuple[str, str]) -> Decision | None:
        if goal == EARTH_GOAL:
            stage = earth_plan(view, self.topology, leaving=bool(view.badges & 128))
            if view.mode == "overworld" and stage.action is not None:
                return stage.action
            if not view.surfing and stage.shore == (view.x, view.y):
                return use_surf(view, facing="up")
            return None
        stage = league_plan(view, self.topology)
        if not view.surfing and stage.shore == (view.x, view.y):
            return use_surf(view, facing="up")
        if view.map_id in VICTORY_FLOORS and self.arriving_map == view.map_id:
            return None
        if view.mode == "overworld" and self.topology is not None:
            direction = victory_recovery_step(view, self.topology, obstacles=self.obstacles)
            if direction is not None:
                return self._movement(view, goal, direction)
        if stage.push_toward is None:
            return None
        if not view.strength_active:
            return use_strength(view)
        if view.mode == "overworld" and self.topology is not None:
            if stage.push_toward in view.boulders:
                return _decision("wait", goal, ("Let the puzzle register the boulder.",
                                                "Aguardar o jogo registrar a pedra."), settle=88)
            direction = push_action(self.topology, view.map_id, (view.x, view.y), view.boulders,
                                    stage.push_toward, view.terrain_changes, view.map_blocks)
            if direction is not None:
                dx, dy = DIRECTIONS[direction]
                if (view.x + dx, view.y + dy) in view.boulders:
                    # The cartridge animates a push before updating the boulder and player tiles.
                    return _decision(direction, goal, ("Push the boulder one tile.",
                                                       "Empurrar a pedra um espaço."), hold=4, settle=88)
                return self._movement(view, goal, direction)
            direction = victory_recovery_step(view, self.topology, unsolved=True, obstacles=self.obstacles)
            if direction is not None:
                return self._movement(view, goal, direction)
        return None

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
        button = "b" if self.unchanged % 5 == 4 and not self.campaign else "a"
        return _decision(button, goal, ("Advance the current message.", "Avançar a mensagem atual."))

    def _battle(self, view: Observation, goal: tuple[str, str], text: str) -> Decision:
        if view.mode == "battle_dialogue":
            words = set(text.split())
            if {"YES", "NO"} <= words and {"CHANGE", "SWITCH"} & words:
                return self._answer(view, goal, text)
            return self._dialogue(goal)
        if view.mode == "battle_party" and {"SWITCH", "STATS", "CANCEL"}.issubset(text.split()):
            button = "a" if view.cursor == 0 else "up"
            return _decision(button, goal, ("Confirm the switch.", "Confirmar a troca."))
        if self.unchanged >= 4 and view.mode != "battle_menu":
            button = "a" if self.unchanged % 2 else "b"
            return _decision(button, goal, ("Recover from the unchanged battle screen.", "Sair da tela de batalha que ficou parada."))
        if view.mode == "battle_moves":
            return self._choose_move(view, goal)
        if view.mode == "battle_party":
            return self._choose_party(view, goal)
        if view.mode == "battle_items":
            return self._choose_item(view, goal)
        if view.mode != "battle_menu" or not view.team:
            return self._dialogue(goal)

        active = min(max(0, view.active_slot), len(view.team) - 1)
        endangered = _safe_fraction(view.team[active]) <= 0.36
        reserves = [member for slot, member in enumerate(view.team) if slot != active and member.hp > 0]
        stronger_reserve = any(_safe_fraction(member) > _safe_fraction(view.team[active]) + 0.10
                               for member in reserves)
        medicine = self._battle_medicine(view, goal)
        treat_now = endangered
        if medicine is not None and goal == LEAGUE_GOAL and view.map_id in LEAGUE_BATTLE_ROOMS:
            patient = view.team[active]
            treat_now = _safe_fraction(patient) <= 0.55 or bool(
                patient.status and _normalized(medicine[1]) == "FULL RESTORE"
            )
        damaging_pp = any(move.pp > 0 and move.power > 0 and move.effectiveness > 0 for move in view.moves)
        enemy = _normalized(view.enemy_name)
        conserve = self.campaign and view.team[active].level >= 20 and (
            view.map_id in (MOON_GROUND, MOON_FIRST, MOON_SECOND, TUNNEL_GROUND, TUNNEL_BASEMENT)
            or goal in (BILL, SHIP_GOAL) or view.surfing
            or (view.map_id == ROUTE_TWENTY_ONE and goal in (CINNABAR_GOAL, EARTH_GOAL))
            or (TOWER_LOBBY <= view.map_id <= TOWER_TOP and enemy in {"GASTLY", "HAUNTER"})
        )
        mandatory_ghost = self.campaign and view.map_id == MAROWAK_FLOOR and enemy == "MAROWAK"
        if view.battle_kind == 1 and not mandatory_ghost and (conserve or (endangered and goal not in (TRAIN, BROCK))):
            slot, intent = 3, "run"
        elif treat_now and medicine is not None:
            slot, intent = 1, "heal"
        elif (endangered and stronger_reserve) or (reserves and not damaging_pp):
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
            "run": ("Save the team's strength for the next trainer.", "Poupar a equipe para o próximo treinador.") if conserve else (
                "Try to escape with a weakened team.", "Tentar fugir com a equipe enfraquecida."),
            "heal": (
                f"Open the bag for {medicine[1]}.", f"Abrir a bolsa para usar {translated_term(medicine[1])}."
            ) if medicine is not None else ("Open the bag.", "Abrir a bolsa."),
            "switch": ("Find a teammate able to continue.", "Escolher outro membro em condições de lutar."),
            "fight": ("Open the move list.", "Abrir a lista de golpes."),
        }[intent]
        return _decision("a", goal, reason)

    def _choose_move(self, view: Observation, goal: tuple[str, str]) -> Decision:
        usable = [(index, move) for index, move in enumerate(view.moves) if move.pp > 0]
        if not usable:
            return _decision("a", goal, ("Confirm the available battle action.", "Confirmar a ação de batalha disponível."))

        def score(move: Move) -> float:
            if self.campaign and move.type_id is not None:
                name = _normalized(move.name)
                bonus = 1.5 if move.stab else 1.0
                value = move.power * move.effectiveness * bonus
                if goal == LEAGUE_GOAL:
                    if move.damage_estimate is not None:
                        value = move.damage_estimate
                    if view.map_id == LORELEI:
                        # Save physical PP for Gyarados and Ground PP for Agatha.
                        reserve = {"DIG": 6, "STRENGTH": 9, "SURF": 10}.get(name, 0)
                        if name == "DIG":
                            value *= 0.82
                        if move.pp <= reserve:
                            value *= 0.6
                return value * move.accuracy
            enemy = _normalized(view.enemy_name)
            name = _normalized(move.name)
            if enemy in {"GEODUDE", "ONIX"} and name in ROCK_COUNTERS:
                return move.power * 4
            if self.campaign and enemy in WATER_OPPONENTS:
                if name in WATER_COUNTERS:
                    return move.power * 2
                if name in WATER_MOVES:
                    return move.power // 2
            return move.power

        finishing_moves = []
        if goal == LEAGUE_GOAL and view.enemy_hp > 0:
            finishing_moves = [(index, move) for index, move in usable if move.accuracy >= 0.85 and (
                move.damage_estimate >= view.enemy_hp if move.damage_estimate is not None
                else view.enemy_hp <= 12 and score(move) >= 5 * view.enemy_hp
            )]
        if finishing_moves:
            slot, move = max(finishing_moves, key=lambda pair: (pair[1].pp, score(pair[1]), -pair[0]))
        else:
            slot, move = max(usable, key=lambda pair: (score(pair[1]), pair[1].pp, -pair[0]))
        label = translated_term(move.name)
        reason = (f"Use {move.name}.", f"Usar {label}.")
        if view.cursor != slot:
            direction = "up" if slot < view.cursor else "down"
            return _decision(direction, goal, (f"Select {move.name}.", f"Selecionar {label}."))
        return _decision("a", goal, reason, settle=28)

    @staticmethod
    def _replace_move(view: Observation, goal: tuple[str, str]) -> Decision:
        if not view.moves:
            return _decision("b", goal, ("Keep the existing moves.", "Manter os golpes atuais."))

        def usefulness(pair: tuple[int, Move]) -> tuple[int, int]:
            slot, move = pair
            name = _normalized(move.name)
            if goal == BUBBLE_BEAM_TEACH_GOAL and name == "WATER GUN":
                return -1, slot
            essential = 200 if name in {"CUT", "DIG", "FLASH", "SURF", "STRENGTH"} else (
                100 if name in ROCK_COUNTERS or name in WATER_COUNTERS else 0
            )
            return move.power + essential, slot

        slot, move = min(enumerate(view.moves), key=usefulness)
        button = "a" if view.cursor == slot else "up" if slot < view.cursor else "down"
        label = translated_term(move.name)
        return _decision(button, goal, (f"Replace {move.name}.", f"Substituir {label}."))

    def _choose_party(self, view: Observation, goal: tuple[str, str]) -> Decision:
        if not view.team:
            return _decision("b", goal, ("Leave the empty party menu.", "Sair do menu de equipe vazia."))

        active = min(max(0, view.active_slot), len(view.team) - 1)
        reserves = [(index, member) for index, member in enumerate(view.team) if member.hp and index != active]
        if self.battle_intent == "heal":
            slot = active
            reason = ("Treat the active Pokémon.", "Recuperar o Pokémon ativo.")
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
        medicine = self._battle_medicine(view, goal)
        if medicine is None:
            return _decision("b", goal, ("No healing item remains.", "Os itens de recuperação acabaram."))
        index, name = medicine
        button = "a" if view.cursor == index else "up" if index < view.cursor else "down"
        return _decision(button, goal, (f"Select {name}.", f"Selecionar {translated_term(name)}."))

    @staticmethod
    def _battle_medicine(view: Observation, goal: tuple[str, str]) -> tuple[int, str] | None:
        available = {_normalized(item): index for index, item in enumerate(view.inventory)
                     if index >= len(view.inventory_quantities) or view.inventory_quantities[index] > 0}
        choices = BATTLE_MEDICINE if goal == LEAGUE_GOAL and view.map_id in LEAGUE_BATTLE_ROOMS else ("Potion",)
        return next(((available[key], name) for name in choices if (key := _normalized(name)) in available), None)

    def _walk(self, view: Observation, goal: tuple[str, str]) -> Decision:
        if self.campaign and self.arriving_map == view.map_id:
            return _decision("wait", goal, ("Wait for the new map to settle.", "Aguardar a entrada no novo mapa."), settle=40)
        if self.campaign and view.badges & 1 and view.map_id in ROOM_SIZE:
            width, height = ROOM_SIZE[view.map_id]
            if not (0 <= view.x < width and 0 <= view.y < height):
                return _decision("wait", goal, ("Read the new area.", "Observar a nova área."))
        destinations, interaction = self._destinations(view, goal)
        for destination in destinations:
            if (view.x, view.y) != (destination.x, destination.y):
                continue
            if interaction:
                button = "a" if not view.facing or view.facing == destination.button else destination.button
                # A short press faces an obstacle or person without walking past it.
                return _decision(button, goal, interaction, hold=1, settle=24)
            if destination.button:
                edge = (*view.position, destination.button)
                learned_map = self.transitions.get(edge, view.position)[0]
                if (self.obstacles[edge] < 2
                        and (destination.warp_map is None or learned_map in (view.map_id, destination.warp_map))):
                    return self._movement(view, goal, destination.button)

        if interaction:
            destinations = tuple(Destination(destination.x, destination.y) for destination in destinations)
        direction = self._path_to(view, destinations)
        if direction is None:
            direction = self._explore(view, destinations)
        return self._movement(view, goal, direction)

    def _destinations(self, view: Observation, goal: tuple[str, str]) -> tuple[tuple[Destination, ...], tuple[str, str] | None]:
        room = view.map_id
        no_conversation = None
        if self.campaign and view.badges & 1:
            onward = self._campaign_destinations(view, goal)
            if onward is not None:
                return onward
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
        if room in CENTERS:
            if goal == HEAL or max((_safe_fraction(member) for member in view.team), default=1) < 0.98:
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

    def _campaign_destinations(self, view: Observation, goal: tuple[str, str]) -> tuple[tuple[Destination, ...], tuple[str, str] | None] | None:
        room = view.map_id
        if goal == SHIP_GOAL:
            stage = ship_plan(view, self.topology)
            if stage.contacts:
                return tuple(Destination(point.x, point.y, point.facing) for point in stage.contacts), stage.interaction
            return tuple(Destination(exit.x, exit.y, exit.button, exit.destination) for exit in stage.exits), None
        if goal == EXIT_SHIP_GOAL:
            exits = leave_ship(view, self.topology)
            return tuple(Destination(exit.x, exit.y, exit.button, exit.destination) for exit in exits), None
        if goal == BUY_BALL_GOAL:
            if room == VERMILION_MART:
                return (Destination(2, 5, "left"),), ("Speak to the clerk.", "Falar com o atendente.")
            return self._travel_toward(view, VERMILION_MART), None
        if goal == CATCH_ODDISH_GOAL:
            if room == ROUTE_SIX:
                return (Destination(*ODDISH_PATROL[self.oddish_patrol_target]),), None
            return self._travel_toward(view, ROUTE_SIX), None
        if goal == SURGE_GOAL:
            if room == VERMILION_GYM:
                contacts, reason = self.surge.contacts(view)
                return tuple(Destination(point.x, point.y, point.facing) for point in contacts), reason
            tree = self._field_tree(view, goal)
            if tree is not None:
                return (Destination(*tree[0]),), None
            return self._travel_toward(view, VERMILION_GYM), None
        if goal == ROCK_TUNNEL_GOAL or (goal == HEAL and room == ROUTE_TEN):
            tree = self._field_tree(view, goal)
            if tree is not None:
                return (Destination(*tree[0]),), None
            exits = rock_tunnel_exits(view, self.topology, heal=goal == HEAL)
            return tuple(Destination(exit.x, exit.y, exit.button, exit.destination) for exit in exits), None
        if goal == ERIKA_GOAL or (goal == HEAL and room in CELADON_HEALING_AREAS):
            stage = celadon_plan(view, self.topology, heal=goal == HEAL)
            if stage.tree is not None:
                return (Destination(*stage.tree[0]),), None
            if stage.contacts:
                return tuple(Destination(point.x, point.y, point.facing) for point in stage.contacts), stage.interaction
            return tuple(Destination(exit.x, exit.y, exit.button, exit.destination) for exit in stage.exits), None
        if goal in (ROCKET_HIDEOUT_GOAL, EXIT_HIDEOUT_GOAL):
            stage = hideout_plan(view, self.topology, lift_destination=self.lift_destination,
                                 leaving=goal == EXIT_HIDEOUT_GOAL)
            if stage.tree is not None:
                return (Destination(*stage.tree[0]),), None
            if stage.contacts:
                return tuple(Destination(point.x, point.y, point.facing) for point in stage.contacts), stage.interaction
            return tuple(Destination(exit.x, exit.y, exit.button, exit.destination) for exit in stage.exits), None
        if goal == FUJI_GOAL:
            stage = tower_plan(view, self.topology)
            if stage.contacts:
                return tuple(Destination(point.x, point.y, point.facing) for point in stage.contacts), stage.interaction
            return tuple(Destination(exit.x, exit.y, exit.button, exit.destination) for exit in stage.exits), None
        if goal == TOWER_REST_GOAL:
            if room != PURIFIED_FLOOR:
                return self._travel_toward(view, PURIFIED_FLOOR), None
            return tuple(Destination(x, y) for x, y in PURIFIED_TILES), None
        if goal in SAFFRON_GOALS:
            stage = self._saffron_stage(view, goal)
            if stage.tree is not None:
                return (Destination(*stage.tree[0]),), None
            if stage.contacts:
                return tuple(Destination(point.x, point.y, point.facing) for point in stage.contacts), stage.interaction
            return tuple(Destination(exit.x, exit.y, exit.button, exit.destination) for exit in stage.exits), None
        if goal == FUCHSIA_GOAL:
            if blocked_by_snorlax(view):
                return (Destination(*SNORLAX_NORTH),), None
            return tuple(Destination(exit.x, exit.y, exit.button, exit.destination)
                         for exit in fuchsia_exits(view, self.topology)), None
        if goal == KOGA_GOAL:
            if room == FUCHSIA_GYM:
                return tuple(Destination(point.x, point.y, point.facing) for point in koga_contacts()), (
                    "Challenge Koga.", "Desafiar Koga.",
                )
            return self._travel_toward(view, FUCHSIA_GYM), None
        if goal in (SAFARI_GOAL, WARDEN_GOAL):
            stage = safari_plan(view, self.topology, returning=goal == WARDEN_GOAL)
            if stage.contacts:
                return tuple(Destination(point.x, point.y, point.facing) for point in stage.contacts), stage.interaction
            return tuple(Destination(exit.x, exit.y, exit.button, exit.destination) for exit in stage.exits), None
        if goal == CINNABAR_GOAL:
            tree = cinnabar_tree(view)
            if tree is not None:
                return (Destination(*tree[0]),), None
            shore = cinnabar_shore(view)
            if shore is not None:
                return (Destination(*shore[0]),), None
            return tuple(Destination(exit.x, exit.y, exit.button, exit.destination)
                         for exit in cinnabar_exits(view, self.topology)), None
        if goal in (MANSION_GOAL, BLAINE_GOAL):
            if room == CINNABAR_CENTER:
                return self._travel_toward(view, CINNABAR), None
            stage = mansion_plan(view, self.topology)
            if stage.contacts:
                return tuple(Destination(point.x, point.y, point.facing) for point in stage.contacts), stage.interaction
            return tuple(Destination(exit.x, exit.y, exit.button, exit.destination) for exit in stage.exits), None
        if goal == LEAGUE_SUPPLY_GOAL:
            contacts = league_supply_contacts()
            return tuple(Destination(point.x, point.y, point.facing) for point in contacts), SHOP_INTERACTION
        if goal in (EARTH_GOAL, LEAGUE_GOAL, LEAGUE_REST_GOAL):
            if goal == EARTH_GOAL:
                stage = earth_plan(view, self.topology, leaving=bool(view.badges & 128))
            else:
                stage = league_plan(view, self.topology, heal=goal == LEAGUE_REST_GOAL)
            if stage.shore is not None:
                return (Destination(*stage.shore),), None
            if stage.contacts:
                return tuple(Destination(point.x, point.y, point.facing) for point in stage.contacts), stage.interaction
            return tuple(Destination(exit.x, exit.y, exit.button, exit.destination) for exit in stage.exits), None
        if goal == BILL:
            if room == ROUTE_TWENTY_FOUR:
                # The eastbound path begins beyond the trainers at the bridge.
                return tuple(Destination(19, y, "right", ROUTE_TWENTY_FIVE) for y in range(3, 10)), None
            if room != BILLS_HOUSE:
                return self._travel_toward(view, BILLS_HOUSE), None
            if "bill_met" in view.story_flags:
                return (Destination(4, 5, "up"),), ("Ask Bill for the ticket.", "Pedir a passagem a Bill.")
            if "bill_separator_ready" in view.story_flags:
                return (Destination(1, 5, "up"),), ("Use the cell separator.", "Usar o separador de células.")
            return (Destination(6, 6, "up"),), ("Speak to Bill.", "Falar com Bill.")
        if view.badges & 2 and goal == HEAL and room not in CENTERS:
            if room == SAFFRON:
                return self._travel_toward(view, SAFFRON_CENTER), None
            if room == VIRIDIAN:
                return self._travel_toward(view, VIRIDIAN_CENTER), None
            if room == CINNABAR:
                return self._travel_toward(view, CINNABAR_CENTER), None
            if room in (FUCHSIA, FUCHSIA_GYM):
                return self._travel_toward(view, FUCHSIA_CENTER), None
            if room in (VERMILION, VERMILION_GYM):
                tree = self._field_tree(view, goal)
                if tree is not None:
                    return (Destination(*tree[0]),), None
                return self._travel_toward(view, VERMILION_CENTER), None
            if room == ROUTE_TWENTY_FOUR:
                # The Nugget Bridge is the walkable approach to this border.
                return (Destination(10, 35, "down"), Destination(11, 35, "down")), None
            return self._travel_toward(view, CERULEAN_CENTER), None
        if room == GYM:
            return (Destination(4, 13, "down"), Destination(5, 13, "down")), None
        if room == PEWTER:
            if goal == HEAL:
                return (Destination(13, 25, "up"),), None
            return self._side_edge(room, "right", 8, 27), None
        if room == ROUTE_THREE:
            if goal == HEAL:
                return self._side_edge(room, "left", 0, 18), None
            return self._north_edge(room, 50, 70), None
        if room == ROUTE_FOUR:
            if goal == HEAL:
                return (Destination(11, 5, "up"),), None
            # The mountain separates the two halves. A blackout can return
            # the player to its west side even after obtaining a fossil.
            if goal == FOSSIL or view.x < 24:
                return (Destination(18, 5, "up"),), None
            if goal == TRAIN_MISTY:
                return ((Destination(69, 9), Destination(78, 12))[self.cerulean_patrol_target],), None
            return self._side_edge(room, "right", 4, 18), None
        if room == MOON_GROUND:
            return (Destination(5, 5, "up"),), None
        if room == MOON_FIRST:
            # The exit ladders share the map ID with a disconnected west chamber.
            if goal == EXIT_MOON and view.x >= 23 and view.y <= 5:
                return (Destination(27, 3, "up"),), None
            return (Destination(17, 11, "up"),), None
        if room == MOON_SECOND:
            if goal == EXIT_MOON:
                return (Destination(5, 7, "up"),), None
            if "fossil_guard_defeated" in view.story_flags:
                return (Destination(12, 7, "up"),), ("Inspect the Dome Fossil.", "Examinar o Fóssil Domo.")
            return (Destination(13, 8, "left"),), ("Challenge the fossil guard.", "Desafiar o guardião dos fósseis.")
        if room == CERULEAN:
            if goal == HEAL:
                return (Destination(19, 17, "up"),), None
            if goal == TRAIN_MISTY:
                return self._side_edge(room, "left", 8, 26), None
            return (Destination(30, 19, "up"),), None
        if room == CERULEAN_GYM:
            if goal in (HEAL, TRAIN_MISTY):
                return (Destination(4, 13, "down"), Destination(5, 13, "down")), None
            approaches = (Destination(4, 3, "up"), Destination(5, 2, "left"),
                          Destination(4, 1, "down"), Destination(3, 2, "right"))
            return approaches, ("Challenge Misty.", "Desafiar Misty.")
        return None

    @staticmethod
    def _field_tree(view: Observation, goal: tuple[str, str]) -> tuple[tuple[int, int], tuple[int, int], str] | None:
        point = None
        if view.map_id in (CELADON, CELADON_GYM) and goal in (ERIKA_GOAL, HEAL):
            return celadon_plan(view, None, heal=goal == HEAL).tree
        if view.map_id in (CELADON, CELADON_GYM) and goal == ROCKET_HIDEOUT_GOAL:
            return hideout_plan(view, None).tree
        if goal == CINNABAR_GOAL:
            return cinnabar_tree(view)
        if goal in (WATER_GOAL, SAFFRON_GOAL):
            return saffron_plan(view, None).tree
        if view.map_id == VERMILION:
            gym_side = view.x <= 15 and view.y >= 18
            if goal == SURGE_GOAL and not gym_side:
                point = TREE_APPROACH, TREE, "down"
            elif goal in (ROCK_TUNNEL_GOAL, HEAL) and gym_side and knows_cut(view):
                point = (15, 19), TREE, "up"
        elif view.map_id == ROUTE_NINE and goal == ROCK_TUNNEL_GOAL and view.x < 5 and view.y < 12:
            point = (4, 8), (5, 8), "right"
        if point is not None and (*point[1], True) not in view.terrain_changes:
            return point
        return None

    def _travel_toward(self, view: Observation, destination: int) -> tuple[Destination, ...]:
        if self.topology is None:
            return ()
        exits = self.topology.exits_toward(view.map_id, destination, last_outdoor=view.last_outdoor)
        return tuple(Destination(exit.x, exit.y, exit.button, warp_map=exit.destination) for exit in exits)

    @staticmethod
    def _side_edge(room: int, button: str, first: int, end: int) -> tuple[Destination, ...]:
        width, _ = ROOM_SIZE[room]
        x = 0 if button == "left" else width - 1
        return tuple(Destination(x, y, button) for y in range(first, end))

    @staticmethod
    def _north_edge(room: int, first: int = 0, end: int | None = None) -> tuple[Destination, ...]:
        width, _ = ROOM_SIZE[room]
        return tuple(Destination(x, 0, "up") for x in range(first, width if end is None else end))

    @staticmethod
    def _south_edge(room: int, first: int = 0, end: int | None = None) -> tuple[Destination, ...]:
        width, height = ROOM_SIZE[room]
        return tuple(Destination(x, height - 1, "down") for x in range(first, width if end is None else end))

    def _path_to(self, view: Observation, destinations: tuple[Destination, ...]) -> str | None:
        width, height = (view.map_width, view.map_height) if view.map_width and view.map_height else ROOM_SIZE.get(view.map_id, (0, 0))
        if not destinations or not (0 <= view.x < width and 0 <= view.y < height):
            return None
        goals = {(dest.x, dest.y): dest for dest in destinations if (dest.x, dest.y) != (view.x, view.y)
                 and (not dest.button or self.obstacles[(view.map_id, dest.x, dest.y, dest.button)] < 2)}
        if not goals:
            return None

        terrain = frozenset()
        water = frozenset()
        incidental_warps = frozenset()
        crossing_tiles = None
        changed_tiles = frozenset()
        if self.topology is not None and (view.badges & 2 or view.map_id == ROUTE_THREE):
            terrain = self.topology.walkable_terrain(view.map_id)
            if view.surfing:
                water = self.topology.surfable_terrain(view.map_id)
            if terrain and view.terrain_changes:
                changed_tiles = frozenset((x, y) for x, y, _ in view.terrain_changes)
                terrain = terrain.union((x, y) for x, y, walkable in view.terrain_changes if walkable)
                terrain = terrain.difference((x, y) for x, y, walkable in view.terrain_changes if not walkable)
            exits = self.topology.possible_exits(view.map_id, view.last_outdoor)
            crossing_tiles = frozenset((exit.x, exit.y, exit.destination) for exit in exits)
            incidental_warps = frozenset((exit.x, exit.y) for exit in exits
                                         if not exit.button and (exit.x, exit.y) not in goals)
        direction = self._route_to(view, width, height, goals, terrain, water, changed_tiles,
                                   incidental_warps, crossing_tiles)
        if direction is None and terrain:
            # A trainer can move during a battle, freeing a previously blocked tile.
            direction = self._route_to(view, width, height, goals, terrain, water, changed_tiles,
                                       incidental_warps, crossing_tiles, retry_obstacles=True)
        return direction

    def _route_to(self, view: Observation, width: int, height: int,
                  goals: dict[tuple[int, int], Destination],
                  terrain: frozenset[tuple[int, int]],
                  water: frozenset[tuple[int, int]],
                  changed_tiles: frozenset[tuple[int, int]],
                  incidental_warps: frozenset[tuple[int, int]],
                  crossing_tiles: frozenset[tuple[int, int, int]] | None,
                  *, retry_obstacles: bool = False) -> str | None:
        # Traverse observed edges cheaply, infer only unseen adjacent edges, and
        # prefer another route whenever the controller has found a blocked step.
        start = (view.x, view.y, view.surfing)
        frontier = [(0, *start, "")]
        best_cost = {start: 0}
        while frontier:
            cost, x, y, surfing, first = heappop(frontier)
            if cost != best_cost[(x, y, surfing)]:
                continue
            if (x, y) in goals:
                return first
            for button, (dx, dy) in DIRECTIONS.items():
                if self._backs_into_forest_entrance(view.map_id, x, y, button):
                    continue
                key = (view.map_id, x, y, button)
                adjacent = (x + dx, y + dy)
                if view.map_id == VIRIDIAN_GYM and adjacent in VIRIDIAN_PADS:
                    continue
                opened = adjacent in changed_tiles and adjacent in terrain
                if self.obstacles[key] >= 2 and not opened and not retry_obstacles:
                    continue
                step = self.transitions.get(key)
                if step is not None and step[0] != view.map_id and crossing_tiles is not None:
                    if (x, y, step[0]) not in crossing_tiles and (*adjacent, step[0]) not in crossing_tiles:
                        # A blackout sends the player to a Pokémon Center without a doorway.
                        step = None
                validate_live_step = view.map_blocks and step == (view.map_id, *adjacent)
                observed = step is not None
                if step is None or validate_live_step:
                    tile = adjacent
                    if (terrain and self.topology is not None and not surfing
                            and (view.map_blocks or not changed_tiles.intersection(((x, y), tile)))):
                        if view.map_blocks:
                            predicted = self.topology.terrain_step(view.map_id, x, y, button, map_blocks=view.map_blocks)
                        else:
                            predicted = self.topology.terrain_step(view.map_id, x, y, button)
                        if predicted is not None:
                            tile = predicted
                        else:
                            door = goals.get(tile)
                            if door is None or door.warp_map in (None, view.map_id):
                                continue
                    step = (view.map_id, *tile)
                next_map, next_x, next_y = step
                if next_map != view.map_id:
                    # Stepping on a doorway activates it before the coordinate is
                    # ever observable. Reuse that learned step toward the door.
                    door = goals.get((x + dx, y + dy))
                    if door is None:
                        continue
                    if door.warp_map is not None and door.warp_map != next_map:
                        continue
                    if door.warp_map is None and not door.button:
                        continue
                    next_x, next_y = door.x, door.y
                if not (0 <= next_x < width and 0 <= next_y < height):
                    continue
                tile = (next_x, next_y)
                if tile in changed_tiles and tile not in terrain:
                    continue
                if tile in incidental_warps and not observed:
                    continue
                if tile in water and not surfing:
                    continue
                if terrain and tile not in terrain and tile not in water and tile not in goals and not observed:
                    continue
                next_cost = cost + (1 if observed else 3) + 6 * self.obstacles[key]
                destination = (next_x, next_y, surfing and tile in water)
                if next_cost < best_cost.get(destination, float("inf")):
                    best_cost[destination] = next_cost
                    heappush(frontier, (next_cost, *destination, first or button))
        return None

    def _explore(self, view: Observation, destinations: tuple[Destination, ...] = ()) -> str:
        target_maps = {destination.warp_map for destination in destinations if destination.warp_map is not None}
        def cost(button: str) -> tuple[int, str]:
            dx, dy = DIRECTIONS[button]
            edge = (*view.position, button)
            end = self.transitions.get(edge, (view.map_id, view.x + dx, view.y + dy))
            wrong_map = end[0] != view.map_id and end[0] not in target_maps
            return 4 * self.obstacles[edge] + self.visits[end] + (32 if wrong_map else 0), button

        options = (button for button in DIRECTIONS
                   if not self._backs_into_forest_entrance(view.map_id, view.x, view.y, button))
        return min(options, key=cost)

    def _backs_into_forest_entrance(self, room: int, x: int, y: int, button: str) -> bool:
        return self.campaign and room == FOREST and 15 <= x <= 18 and y == 46 and button == "down"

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
        if self.campaign:
            self.surge.observe(before, decision.button, after)
        if changed:
            self.unchanged = 0
        elif decision.button != "wait" or decision.settle_frames != READING_FRAMES:
            self.unchanged += 1
        if before.map_id != after.map_id:
            self.arriving_map = after.map_id
            if before.map_id == HIDEOUT_LIFT:
                self.lift_destination = None
        elif self.arriving_map == after.map_id and decision.button == "wait":
            self.arriving_map = -1
        if after.map_id == PEWTER and after.mode == "overworld":
            self.forest_exit_reached = True
        if self.campaign and after.map_id == CERULEAN and after.mode == "overworld":
            self.cerulean_reached = True
        if self.campaign and after.map_id == LAVENDER and after.mode == "overworld":
            self.lavender_reached = True
        if (decision.goal_en == TRAIN_MISTY[0] and after.map_id == ROUTE_FOUR
                and (after.x, after.y) == ((69, 9), (78, 12))[self.cerulean_patrol_target]):
            self.cerulean_patrol_target ^= 1
        if (decision.goal_en == CATCH_ODDISH_GOAL[0] and after.map_id == ROUTE_SIX
                and (after.x, after.y) == ODDISH_PATROL[self.oddish_patrol_target]):
            self.oddish_patrol_target ^= 1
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
            if before.position == after.position and after.mode == "overworld" and before.facing == after.facing:
                self.obstacles[key] += 1
            elif before.position != after.position and (after.mode == "overworld" or before.map_id != after.map_id):
                self.transitions[key] = after.position
                self.obstacles.pop(key, None)
        return changed

    @staticmethod
    def _state_for_progress(view: Observation) -> tuple:
        menu_text = view.screen_text if view.mode != "overworld" else ()
        return (view.mode, view.position, view.facing, view.badges, view.team, view.moves,
                view.active_slot, view.enemy_name, view.enemy_hp, view.battle_kind,
                view.cursor, menu_text, view.message, view.inventory, view.inventory_quantities,
                view.money, view.story_flags)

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
            "cerulean_reached": self.cerulean_reached,
            "lavender_reached": self.lavender_reached,
            "cerulean_patrol_target": self.cerulean_patrol_target,
            "oddish_patrol_target": self.oddish_patrol_target,
            "hm_selected": self.hm_selected,
            "tm_selected": self.tm_selected,
            "flute_selected": self.flute_selected,
            "lift_destination": self.lift_destination,
            "surge": self.surge.dump(),
            "arriving_map": self.arriving_map,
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
        self.cerulean_reached = value.get("cerulean_reached", False)
        self.lavender_reached = bool(value.get("lavender_reached", False))
        self.cerulean_patrol_target = int(bool(value.get("cerulean_patrol_target", 0)))
        self.oddish_patrol_target = int(bool(value.get("oddish_patrol_target", 0)))
        self.hm_selected = bool(value.get("hm_selected", False))
        self.tm_selected = bool(value.get("tm_selected", False))
        self.flute_selected = bool(value.get("flute_selected", False))
        self.lift_destination = value.get("lift_destination")
        self.surge.restore(value.get("surge", {}))
        self.arriving_map = value.get("arriving_map", -1)
