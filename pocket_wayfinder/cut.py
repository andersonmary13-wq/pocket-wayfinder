"""Operate Pokémon-catching, move-teaching, and field menus through buttons."""

from dataclasses import dataclass
import re
from unicodedata import normalize

from .model import Decision, Observation

BUY_BALL_GOAL = ("Buy Poké Balls for a Cut partner.", "Comprar Poké Bolas para obter um parceiro que use Corte.")
CATCH_ODDISH_GOAL = ("Catch an Oddish on Route 6.", "Capturar um Oddish na Rota 6.")
CUT_TEACH_GOAL = ("Teach Cut with HM01.", "Ensinar Corte com o HM01.")
CUT_FIELD_GOAL = ("Clear the way with Cut.", "Abrir caminho com Corte.")
SURF_FIELD_GOAL = ("Use Surf to cross the water.", "Usar Surfe para atravessar a água.")
STRENGTH_FIELD_GOAL = ("Use Strength to move a boulder.", "Usar Força para mover uma pedra.")
DIG_TEACH_GOAL = ("Teach Dig with TM28.", "Ensinar Escavação com o TM28.")
BUBBLE_BEAM_TEACH_GOAL = ("Teach BubbleBeam before the Champion.", "Ensinar Raio de Bolhas antes do Campeão.")
SURF_TEACH_GOAL = ("Teach Surf with HM03.", "Ensinar Surfe com o HM03.")
STRENGTH_TEACH_GOAL = ("Teach Strength with HM04.", "Ensinar Força com o HM04.")

_BALLS = frozenset({"POKE BALL", "POKEBALL", "GREAT BALL", "ULTRA BALL", "MASTER BALL"})
_FIELD_MOVES = frozenset({"CUT", "FLY", "SURF", "STRENGTH", "FLASH", "DIG", "TELEPORT", "SOFTBOILED", "SOFT BOILED"})
_BALL_SHOPS = {0x43, 0x5B}
_PURCHASE_AMOUNT = 5


@dataclass(frozen=True)
class MachineStep:
    decision: Decision
    machine_selected: bool = False

    @property
    def hm_selected(self) -> bool:
        return self.machine_selected


def _text(value: str) -> str:
    ascii_value = normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    return " ".join(re.findall(r"[A-Z0-9]+", ascii_value.upper()))


def _rows(view: Observation) -> tuple[str, ...]:
    return tuple(_text(value) for value in view.screen_text)


def _choose(button: str, goal: tuple[str, str], reason: tuple[str, str], *, hold: int = 2, settle: int = 18) -> Decision:
    return Decision(button, *goal, *reason, hold, settle)


def _slot(cursor: int, target: int) -> str:
    return "a" if cursor == target else "up" if cursor > target else "down"


def _move_user(view: Observation, name: str) -> int | None:
    return next((index for index, member in enumerate(view.team)
                 if any(_text(move.name) == name for move in member.moves)), None)


def knows_cut(view: Observation) -> bool:
    return _move_user(view, "CUT") is not None


def knows_surf(view: Observation) -> bool:
    return _move_user(view, "SURF") is not None


def knows_strength(view: Observation) -> bool:
    return _move_user(view, "STRENGTH") is not None


def _cut_candidate(view: Observation) -> int | None:
    return next((index for index, member in enumerate(view.team) if member.can_learn_cut), None)


def has_cut_candidate(view: Observation) -> bool:
    return _cut_candidate(view) is not None or knows_cut(view)


def _bag_index(view: Observation, labels: frozenset[str]) -> int | None:
    return next((index for index, item in enumerate(view.inventory) if _text(item) in labels), None)


def _machine_index(view: Observation, label: str) -> int | None:
    return _bag_index(view, frozenset({label, f"{label[:2]} {label[2:]}"}))


def knows_dig(view: Observation) -> bool:
    return _move_user(view, "DIG") is not None


def _dig_candidate(view: Observation) -> int | None:
    return next((index for index, member in enumerate(view.team) if member.can_learn_dig), None)


def can_teach_dig(view: Observation) -> bool:
    return not knows_dig(view) and _machine_index(view, "TM28") is not None and _dig_candidate(view) is not None


def has_poke_ball(view: Observation) -> bool:
    return _bag_index(view, _BALLS) is not None


def buy_poke_balls(view: Observation) -> Decision | None:
    """Buy a small set of Poké Balls at a supported in-game shop."""
    if view.map_id not in _BALL_SHOPS or view.battle_kind:
        return None
    rows = _rows(view)
    labels = " ".join(rows)
    prices = sum(row.count("¥") for row in view.screen_text)
    shop_menu = view.mode == "shop" or {"BUY", "SELL", "QUIT"}.issubset(rows)
    stock_menu = view.mode == "shop_stock" or (view.mode == "menu" and prices >= 2)
    if has_poke_ball(view):
        if shop_menu or stock_menu:
            return _choose("b", BUY_BALL_GOAL, ("Leave the shop menu.", "Sair do menu da loja."))
        return None
    confirmation = view.mode == "yes_no" or {"YES", "NO"}.issubset(labels.split())
    if confirmation and "THAT WILL BE" in labels:
        return _choose(_slot(view.cursor, 0), BUY_BALL_GOAL, ("Confirm the in-game purchase.", "Confirmar a compra dentro do jogo."))
    if shop_menu:
        return _choose(_slot(view.cursor, 0), BUY_BALL_GOAL, ("Open the purchase list.", "Abrir a lista de compras."))
    if stock_menu or view.mode == "shop_quantity":
        for row in view.screen_text:
            amount = re.search(r"[×xX]\s*(\d{1,2})\s+¥", row)
            if amount is not None:
                quantity = int(amount[1])
                button = "a" if quantity == _PURCHASE_AMOUNT else "up" if quantity < _PURCHASE_AMOUNT else "down"
                return _choose(button, BUY_BALL_GOAL,
                               ("Set the Poké Ball quantity.", "Ajustar a quantidade de Poké Bolas."))
        if any(row in {"POKE BALL", "POKEBALL"} for row in rows):
            return _choose(_slot(view.cursor, 0), BUY_BALL_GOAL, ("Select Poké Ball in the stock list.", "Selecionar Poké Bola na lista da loja."))
        return _choose("up", BUY_BALL_GOAL, ("Scroll to Poké Ball.", "Subir até Poké Bola."))
    return None


def _visible_bag_cursor(view: Observation, rows: tuple[str, ...]) -> int | None:
    if view.mode == "item_menu":
        return view.cursor
    # The old recognizer labels the bag "menu" and exposes the cursor within
    # the window. The names of the visible items recover the scroll offset.
    for line in rows:
        for index, item in enumerate(view.inventory):
            item_name = _text(item)
            if item_name and re.fullmatch(re.escape(item_name) + r"(?: X? ?\d+)?", line):
                return index + view.cursor
    return None


def use_field_item(view: Observation, labels: tuple[str, str], goal: tuple[str, str], *,
                   selected: bool = False) -> MachineStep | None:
    """Open the bag and use the named item through the regular field menus."""
    if view.battle_kind or view.mode in ("dialogue", "yes_no", "transition"):
        return None
    english, portuguese = labels
    index = _bag_index(view, frozenset({_text(english)}))
    if index is None:
        return None
    rows = _rows(view)
    if view.mode == "overworld":
        return MachineStep(_choose("start", goal, ("Open the field menu.", "Abrir o menu de campo.")))
    if view.mode == "start_menu" and "ITEM" in rows:
        target = 2 if "POKEDEX" in rows else 1
        return MachineStep(_choose(_slot(view.cursor, target), goal, ("Open the bag.", "Abrir a bolsa.")))
    if view.mode == "item_action" or {"USE", "TOSS"}.issubset(rows):
        if not selected:
            return MachineStep(_choose("b", goal, ("Return to the bag.", "Voltar à bolsa.")))
        button = _slot(view.cursor, 0)
        return MachineStep(_choose(button, goal, (f"Use {english}.", f"Usar {portuguese}.")), machine_selected=button != "a")
    if view.mode in ("item_menu", "menu"):
        cursor = _visible_bag_cursor(view, rows)
        if cursor is not None:
            button = _slot(cursor, index)
            return MachineStep(_choose(button, goal, (f"Select {english}.", f"Selecionar {portuguese}.")),
                               machine_selected=button == "a")
    return None


def teach_cut(view: Observation, *, hm_selected: bool = False) -> MachineStep | None:
    """Select HM01 and its recipient, leaving game dialogue to the main policy."""
    return _teach_machine(view, "HM01", CUT_TEACH_GOAL, _cut_candidate(view), knows_cut(view), hm_selected)


def teach_dig(view: Observation, *, tm_selected: bool = False) -> MachineStep | None:
    """Select TM28 and an eligible recipient, leaving normal dialogue to the main policy."""
    return _teach_machine(view, "TM28", DIG_TEACH_GOAL, _dig_candidate(view), knows_dig(view), tm_selected)

def _battle_water_candidate(view: Observation) -> int | None:
    return next((slot for slot, member in enumerate(view.team)
                 if member.hp and member.can_learn_bubble_beam
                 and any(_text(move.name) == "WATER GUN" for move in member.moves)), None)


def can_teach_bubble_beam(view: Observation) -> bool:
    return _machine_index(view, "TM11") is not None and _battle_water_candidate(view) is not None


def teach_bubble_beam(view: Observation, *, tm_selected: bool = False) -> MachineStep | None:
    return _teach_machine(view, "TM11", BUBBLE_BEAM_TEACH_GOAL, _battle_water_candidate(view), False, tm_selected,
                          preserve_learner=True)


def teach_surf(view: Observation, *, hm_selected: bool = False) -> MachineStep | None:
    learner = next((slot for slot, member in enumerate(view.team) if member.can_learn_surf), None)
    return _teach_machine(view, "HM03", SURF_TEACH_GOAL, learner, knows_surf(view), hm_selected)


def teach_strength(view: Observation, *, hm_selected: bool = False) -> MachineStep | None:
    learner = next((slot for slot, member in enumerate(view.team) if member.can_learn_strength), None)
    return _teach_machine(view, "HM04", STRENGTH_TEACH_GOAL, learner, knows_strength(view), hm_selected)


def _teach_machine(view: Observation, label: str, goal: tuple[str, str], learner: int | None,
                   move_known: bool, machine_selected: bool, *, preserve_learner: bool = False) -> MachineStep | None:
    if view.battle_kind or view.mode in {"yes_no", "learn_move", "transition"}:
        return None
    rows = _rows(view)
    bag_menu = view.mode in ("item_menu", "item_action") or (view.mode == "menu" and _visible_bag_cursor(view, rows) is not None)
    if move_known:
        if bag_menu or view.mode in ("party_menu", "start_menu"):
            return MachineStep(_choose("b", goal, ("Close the teaching menu.", "Fechar o menu de ensino.")))
        return None
    bag_index = _machine_index(view, label)
    if bag_index is None:
        return None

    eligibility = [status == "ABLE" for row in rows for status in re.findall(r"\b(?:NOT ABLE|ABLE)\s*$", row)]
    if len(eligibility) == len(view.team) and view.team:
        if preserve_learner:
            if learner is not None and not eligibility[learner]:
                learner = None
        else:
            learner = next((index for index, able in enumerate(eligibility) if able), None)
    recipient_menu = view.mode == "teach_hm" or bool(eligibility) and (
        view.mode in {"menu", "party_menu"} or "USE TM ON WHICH POKEMON" in _text(view.message)
    )
    if recipient_menu:
        if learner is None:
            return MachineStep(_choose("b", goal, ("Leave the menu with no eligible member.", "Sair do menu sem um membro compatível.")))
        return MachineStep(_choose(_slot(view.cursor, learner), goal,
                                   ("Teach the move to the eligible Pokémon.", "Ensinar o golpe ao Pokémon compatível.")))
    if learner is None:
        return None
    if view.mode == "overworld":
        return MachineStep(_choose("start", goal, (f"Open the menu for {label}.", f"Abrir o menu para usar o {label}.")))
    if view.mode == "start_menu":
        if "ITEM" not in rows:
            return None
        target = 2 if "POKEDEX" in rows else 1
        return MachineStep(_choose(_slot(view.cursor, target), goal, ("Open the Item menu.", "Abrir o menu de itens.")))
    if view.mode == "item_action" or {"USE", "TOSS"}.issubset(rows):
        if not machine_selected:
            return MachineStep(_choose("b", goal, (f"Return to the bag to select {label}.", f"Voltar à bolsa para selecionar o {label}.")))
        button = _slot(view.cursor, 0)
        return MachineStep(_choose(button, goal, (f"Use {label}.", f"Usar o {label}.")), machine_selected=button != "a")
    if bag_menu:
        cursor = _visible_bag_cursor(view, rows)
        if cursor is not None:
            button = _slot(cursor, bag_index)
            return MachineStep(_choose(button, goal, (f"Select {label} in the bag.", f"Selecionar o {label} na bolsa.")), machine_selected=button == "a")
    return None


def use_cut(view: Observation, *, facing: str) -> Decision | None:
    """Use Cut when the caller has selected a reachable tree approach."""
    return _party_field_move(view, facing, ("Cut", "Corte"), 2, CUT_FIELD_GOAL,
                             ("Face the tree.", "Virar para a árvore."),
                             ("Use Cut on the tree.", "Usar Corte na árvore."))


def use_surf(view: Observation, *, facing: str) -> Decision | None:
    """Use Surf from a shore selected by the campaign route."""
    return _party_field_move(view, facing, ("Surf", "Surfe"), 16, SURF_FIELD_GOAL,
                             ("Face the water.", "Virar para a água."),
                             ("Use Surf from the shore.", "Usar Surfe na margem."))


def use_strength(view: Observation) -> Decision | None:
    return _party_field_move(view, view.facing or "up", ("Strength", "Força"), 8, STRENGTH_FIELD_GOAL,
                             ("Face the boulder.", "Virar para a pedra."),
                             ("Use Strength.", "Usar Força."))


def _party_field_move(view: Observation, facing: str, labels: tuple[str, str], badge: int,
                      goal: tuple[str, str], turn: tuple[str, str], apply: tuple[str, str]) -> Decision | None:
    english, portuguese = labels
    name = _text(english)
    carrier = _move_user(view, name)
    if carrier is None or view.battle_kind or not view.badges & badge:
        return None
    rows = _rows(view)
    if view.mode == "overworld":
        if view.facing != facing:
            return _choose(facing, goal, turn, hold=1)
        return _choose("start", goal, (f"Open the Pokémon menu for {english}.", f"Abrir o menu Pokémon para usar {portuguese}."))
    if view.mode == "start_menu":
        if not {"POKEMON", "PKMN"}.intersection(rows):
            return None
        target = 1 if "POKEDEX" in rows else 0
        return _choose(_slot(view.cursor, target), goal, ("Open the team roster.", "Abrir a lista da equipe."))
    if view.mode in ("party_menu", "party_action"):
        if ("STATS" in rows and "CANCEL" in rows) or view.mode == "party_action":
            visible = tuple(move for row in rows for move in sorted(_FIELD_MOVES)
                            if row == move or row.endswith(f" {move}"))
            if name not in visible:
                return _choose("b", goal, (f"Return to the roster for the {english} user.", f"Voltar à equipe para escolher quem usa {portuguese}."))
            return _choose(_slot(view.cursor, visible.index(name)), goal, apply)
        return _choose(_slot(view.cursor, carrier), goal, (f"Select the Pokémon that knows {english}.", f"Selecionar o Pokémon que conhece {portuguese}."))
    return None


def _battle_button(cursor: int, target: int) -> str:
    if cursor // 2 != target // 2:
        return "right" if target >= 2 else "left"
    return _slot(cursor, target)


def _weak_hit(view: Observation) -> int | None:
    if view.enemy_hp <= 26:
        return None
    # The campaign's trained starter can knock out a low-level Oddish with
    # a neutral move. A weak resisted Water move reduces that risk.
    options = [(index, move.power) for index, move in enumerate(view.moves)
               if move.pp > 0 and _text(move.name) in {"BUBBLE", "WATER GUN"} and 0 < move.power <= 40]
    return min(options, key=lambda option: option[1])[0] if options else None


def catch_oddish(view: Observation) -> Decision | None:
    """Catch an observed wild Oddish, using the current battle menu cursor."""
    ball = _bag_index(view, _BALLS)
    if view.battle_kind != 1 or ball is None:
        return None
    oddish = _text(view.enemy_name) == "ODDISH" and view.enemy_hp > 0
    if view.mode == "battle_menu":
        if not oddish:
            return _choose(_battle_button(view.cursor, 3), CATCH_ODDISH_GOAL,
                           ("Leave the other encounter.", "Sair do outro encontro."))
        if _weak_hit(view) is not None:
            return _choose(_battle_button(view.cursor, 0), CATCH_ODDISH_GOAL,
                           ("Look for a gentle attack.", "Procurar um golpe leve."))
        return _choose(_battle_button(view.cursor, 1), CATCH_ODDISH_GOAL,
                       ("Open the bag to catch Oddish.", "Abrir a bolsa para capturar Oddish."))
    if view.mode == "battle_moves" and oddish:
        move = _weak_hit(view)
        if move is None:
            return _choose("b", CATCH_ODDISH_GOAL, ("Return to the battle menu.", "Voltar ao menu de batalha."))
        return _choose(_slot(view.cursor, move), CATCH_ODDISH_GOAL,
                       ("Weaken Oddish with a light hit.", "Enfraquecer Oddish com um golpe leve."))
    if view.mode == "battle_items" and oddish:
        return _choose(_slot(view.cursor, ball), CATCH_ODDISH_GOAL,
                       ("Throw a Poké Ball at Oddish.", "Lançar uma Poké Bola para capturar Oddish."))
    return None
