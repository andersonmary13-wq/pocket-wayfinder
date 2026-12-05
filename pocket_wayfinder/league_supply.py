"""Equip the team at the Indigo Plateau counter through its ordinary shop menus."""

import re

from .league import INDIGO_LOBBY
from .model import Decision, Observation
from .ship import Contact

LEAGUE_SUPPLY_GOAL = ("Stock Full Restores for the Elite Four.", "Comprar Restaurações Totais para a Elite dos Quatro.")
SHOP_INTERACTION = ("Speak to the Indigo clerk.", "Falar com o vendedor da Liga.")
FULL_RESTORE = "Full Restore"
_NUGGET = "Nugget"
_BAG_CAPACITY = 20
_TARGET_STOCK = 10
_RESTORE_PRICE = 3000
_NUGGET_PRICE = 5000
_FULL_RESTORE_ID = 0x10
_NUGGET_ID = 0x31
_STOCK = ("ULTRA BALL", "GREAT BALL", "FULL RESTORE", "MAX POTION", "FULL HEAL", "REVIVE", "MAX REPEL", "CANCEL")
_QUANTITY = re.compile(r"×\s*(\d{2})\s*¥\s*(\d+)")


def item_count(view: Observation, item: str) -> int:
    """Return the observed count for an item, or zero when it is absent."""
    name = item.casefold()
    return sum(amount for label, amount in zip(view.inventory, view.inventory_quantities)
               if label.casefold() == name and amount > 0)


def _sell_quantity(view: Observation) -> int:
    stock = item_count(view, FULL_RESTORE)
    if stock >= _TARGET_STOCK or view.money is None:
        return 0
    if (not stock and len(view.inventory) >= _BAG_CAPACITY
            or view.money < (_TARGET_STOCK - stock) * _RESTORE_PRICE):
        return item_count(view, _NUGGET)
    return 0


def _buy_quantity(view: Observation) -> int:
    stock = item_count(view, FULL_RESTORE)
    if view.money is None or (not stock and len(view.inventory) >= _BAG_CAPACITY):
        return 0
    return max(0, min(_TARGET_STOCK - stock, view.money // _RESTORE_PRICE))


def needs_league_supplies(view: Observation) -> bool:
    return view.map_id == INDIGO_LOBBY and bool(_sell_quantity(view) or _buy_quantity(view))


def league_supply_contacts() -> tuple[Contact, ...]:
    return (Contact(2, 5, "left"),)


def _decision(button: str, english: str, portuguese: str) -> Decision:
    return Decision(button, *LEAGUE_SUPPLY_GOAL, english, portuguese, 4, 17)


def _toward(value: int, target: int) -> str:
    return "up" if value > target else "down" if value < target else "a"


def _visible_index(rows: tuple[str, ...], listed: tuple[str, ...]) -> int | None:
    names = tuple(label.upper() for label in listed)
    return next((names.index(row) for row in rows if row in names), None)


def league_supply_action(view: Observation) -> Decision | None:
    """Handle the clerk's menus from their visible rows and observed quantities."""
    if view.map_id != INDIGO_LOBBY or view.battle_kind:
        return None
    rows = tuple(row.strip().upper() for row in view.screen_text)
    if "MONEY" not in rows:
        return None
    sell = _sell_quantity(view)
    buy = _buy_quantity(view)
    text = " ".join(rows)
    selling = "LIKE TO SELL" in text
    main_menu = "SELL" in rows and "QUIT" in rows and any(row == "BUY" or row.startswith("BUY ") for row in rows)
    if main_menu:
        if selling or "TAKE YOUR" in text or "WHAT WOULD" in text:
            return _decision("wait", "Wait for the item list.", "Aguardar a lista de itens.")
        target = 1 if sell else 0 if buy else 2
        return _decision(_toward(view.cursor, target), "Choose the shop action.", "Escolher a ação na loja.")

    choices = {label for label in ("YES", "NO") if any(re.search(rf"\b{label}$", row) for row in rows)}
    if choices == {"YES", "NO"}:
        offer = re.search(r"(THAT WILL BE|I CAN PAY YOU)\s*¥\s*(\d+)", text)
        if offer is not None:
            is_sale = offer[1] == "I CAN PAY YOU"
            quantity, unit_cost, item_id = (sell, _NUGGET_PRICE, _NUGGET_ID) if is_sale else (
                buy, _RESTORE_PRICE, _FULL_RESTORE_ID
            )
            valid = (quantity > 0 and view.shop_item_id == item_id and view.shop_quantity == quantity
                     and int(offer[2]) == quantity * unit_cost)
            return _decision(_toward(view.cursor, 0 if valid else 1), "Review the shop total.", "Conferir o total na loja.")
    if view.mode in ("dialogue", "yes_no", "transition"):
        return None

    amount = next((match for row in rows if (match := _QUANTITY.search(row))), None)
    if amount is not None:
        quantity, price = map(int, amount.groups())
        desired, unit_cost, item_id = (sell, _NUGGET_PRICE, _NUGGET_ID) if selling else (
            buy, _RESTORE_PRICE, _FULL_RESTORE_ID
        )
        if not desired or view.shop_item_id != item_id or price != quantity * unit_cost:
            return _decision("b", "Return to the item list.", "Voltar à lista de itens.")
        if view.shop_quantity != quantity:
            return _decision("wait", "Wait for the quantity to update.", "Aguardar a atualização da quantidade.")
        return _decision(_toward(desired, quantity), "Set the in-game quantity.", "Ajustar a quantidade no jogo.")

    listed = view.inventory if selling else _STOCK
    first = _visible_index(rows, listed)
    if first is None:
        return None
    if selling and sell:
        index = next(index for index, label in enumerate(listed) if label.casefold() == _NUGGET.casefold())
        target = index
    elif not selling and not sell and buy:
        target = _STOCK.index(FULL_RESTORE.upper())
    else:
        return _decision("b", "Close the item list.", "Fechar a lista de itens.")
    return _decision(_toward(first + view.cursor, target), "Select the item for this transaction.", "Selecionar o item da operação.")
