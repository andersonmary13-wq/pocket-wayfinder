"""Exercise the Indigo counter without depending on the cartridge."""

from dataclasses import replace
from unittest import TestCase

from pocket_wayfinder.league import INDIGO_LOBBY
from pocket_wayfinder.league_supply import FULL_RESTORE, item_count, league_supply_action, needs_league_supplies
from pocket_wayfinder.model import Observation


class LeagueSupplyTests(TestCase):
    def test_full_bag_sells_positive_nugget_before_buying(self):
        lobby = Observation(map_id=INDIGO_LOBBY, mode="shop", money=40000, inventory=("Nugget",) + ("Other",) * 19,
                            inventory_quantities=(1,) * 20, screen_text=("MONEY", "BUY ¥40000", "SELL", "QUIT"))
        self.assertTrue(needs_league_supplies(lobby))
        self.assertEqual(league_supply_action(lobby).button, "down")
        self.assertEqual(league_supply_action(replace(lobby, cursor=1)).button, "a")
        sale = replace(lobby, mode="dialogue", shop_item_id=0x31, shop_quantity=1,
                       screen_text=("MONEY", "NUGGET YES", "S ×01 NO", "I can pay you", "¥5000 for that."))
        self.assertEqual(league_supply_action(sale).button, "a")
        self.assertEqual(league_supply_action(replace(sale, screen_text=(*sale.screen_text[:-1], "¥1000 for that."))).button, "down")
        self.assertEqual(league_supply_action(replace(sale, shop_item_id=0xC4)).button, "down")
        blocked = replace(lobby, inventory_quantities=(0,) + (1,) * 19)
        self.assertFalse(needs_league_supplies(blocked))
        sold = replace(lobby, inventory=lobby.inventory[1:], inventory_quantities=(1,) * 19)
        self.assertEqual(league_supply_action(sold).button, "a")

    def test_buy_menu_uses_different_cursors_for_stock_and_quantity(self):
        stock = Observation(map_id=INDIGO_LOBBY, mode="menu", money=12000,
                            screen_text=("MONEY", "BUY ¥12000", "GREAT BALL", "¥600", "FULL RESTORE", "¥3000", "MAX POTION"))
        self.assertEqual(league_supply_action(stock).button, "down")
        self.assertEqual(league_supply_action(replace(stock, cursor=1)).button, "a")
        quantity = replace(stock, shop_item_id=0x10, shop_quantity=1,
                           screen_text=(*stock.screen_text, "×01 ¥3000"))
        self.assertEqual(league_supply_action(quantity).button, "up")
        self.assertEqual(league_supply_action(replace(quantity, shop_quantity=4, screen_text=("MONEY", "×04 ¥12000"))).button, "a")
        self.assertEqual(league_supply_action(replace(quantity, screen_text=("MONEY", "×01 ¥2500"))).button, "b")

    def test_confirmation_compares_current_total_and_leaves_shop_after_purchase(self):
        prompt = Observation(map_id=INDIGO_LOBBY, mode="dialogue", money=12000, shop_item_id=0x10, shop_quantity=4,
                             screen_text=("MONEY", "MAX POTI YES", "F ×04 NO", "That will be", "¥12000. OK?"))
        self.assertEqual(league_supply_action(prompt).button, "a")
        self.assertEqual(league_supply_action(replace(prompt, money=9000)).button, "down")
        outdated = replace(prompt, money=3000, shop_item_id=0x03, shop_quantity=5,
                           screen_text=("MONEY", "GREAT BA YES", "M ×05 NO", "That will be", "¥3000. OK?"))
        self.assertEqual(league_supply_action(outdated).button, "down")
        purchased = replace(prompt, money=0, inventory=(FULL_RESTORE,), inventory_quantities=(4,),
                            screen_text=("MONEY", "BUY ¥0", "SELL", "QUIT"), mode="shop", cursor=2)
        self.assertEqual(item_count(purchased, FULL_RESTORE), 4)
        self.assertFalse(needs_league_supplies(purchased))
        self.assertEqual(league_supply_action(purchased).button, "a")
        self.assertFalse(needs_league_supplies(replace(prompt, map_id=0)))
