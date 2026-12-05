"""Check field navigation choices and parser fallbacks used by HM01."""

from dataclasses import replace
from unittest import TestCase

from pocket_wayfinder.cut import (
    buy_poke_balls, can_teach_dig, catch_oddish, has_cut_candidate, has_poke_ball,
    knows_cut, knows_dig, teach_bubble_beam, teach_cut, teach_dig, use_cut,
)
from pocket_wayfinder.model import Move, Observation, TeamMember


WARTORTLE = TeamMember("Wartortle", 27, 61, 69)
ODDISH = TeamMember("Oddish", 13, 29, 35, can_learn_cut=True)
DEX_MENU = ("POKéDEX", "POKéMON", "ITEM", "RED", "SAVE", "OPTION", "EXIT")


class CutTests(TestCase):
    def test_bubble_beam_targets_the_conscious_member_that_has_water_gun(self):
        first = replace(WARTORTLE, can_learn_bubble_beam=True, hp=0)
        second = replace(WARTORTLE, name="Blastoise", can_learn_bubble_beam=True,
                         moves=(Move("Water Gun", 0, 40),))
        view = Observation(mode="teach_hm", team=(first, second), inventory=("TM11",),
                           screen_text=("WARTORTLE 27", "ABLE", "BLASTOISE 63", "ABLE"), cursor=0)
        self.assertEqual(teach_bubble_beam(view).decision.button, "down")

    def test_selects_the_observed_hm_after_scrolling_the_bag(self):
        world = Observation(mode="overworld", team=(WARTORTLE, ODDISH),
                            inventory=("Potion", "TM34", "S.S. Ticket", "HM01"))
        self.assertEqual(teach_cut(world).decision.button, "start")
        menu = replace(world, mode="start_menu", screen_text=DEX_MENU, cursor=1)
        self.assertEqual(teach_cut(menu).decision.button, "down")
        bag = replace(world, mode="menu", screen_text=("TM34", "S.S. TICKET", "HM01", "CANCEL"), cursor=2)
        selected = teach_cut(bag)
        self.assertEqual(selected.decision.button, "a")
        self.assertTrue(selected.hm_selected)
        submenu = replace(bag, cursor=1, screen_text=("TM34", "HM01", "USE", "TOSS"))
        self.assertEqual(teach_cut(submenu).decision.button, "b")
        use = teach_cut(submenu, hm_selected=selected.hm_selected)
        self.assertEqual(use.decision.button, "up")
        self.assertTrue(use.hm_selected)
        self.assertEqual(teach_cut(replace(submenu, cursor=0), hm_selected=use.hm_selected).decision.button, "a")

    def test_eligibility_overrides_names_and_skips_incompatible_members(self):
        self.assertFalse(has_cut_candidate(Observation(team=(WARTORTLE, TeamMember("Diglett", 18, 29, 29)))))
        self.assertFalse(has_cut_candidate(Observation(team=(replace(WARTORTLE, name="Oddish"),))))
        party = Observation(mode="overworld", team=(WARTORTLE, replace(ODDISH, name="LEAF")), inventory=("HM01",))
        self.assertTrue(has_cut_candidate(party))
        self.assertEqual(teach_cut(party).decision.button, "start")
        self.assertEqual(teach_cut(replace(party, mode="teach_hm")).decision.button, "down")
        party = replace(party, mode="menu", screen_text=("WARTORTLE", "NOT ABLE", "LEAF", "ABLE", "Teach which Pokémon?"))
        self.assertEqual(teach_cut(party).decision.button, "down")
        self.assertEqual(teach_cut(replace(party, cursor=1)).decision.button, "a")
        rejected = replace(party, screen_text=("WARTORTLE", "NOT ABLE", "LEAF", "NOT ABLE"))
        self.assertEqual(teach_cut(rejected).decision.button, "b")

    def test_dig_uses_the_compatible_member_and_returns_from_the_consumed_machine(self):
        learner = replace(WARTORTLE, name="Shell", can_learn_dig=True)
        world = Observation(mode="overworld", team=(ODDISH, learner), inventory=("HM01", "TM28"))
        self.assertTrue(can_teach_dig(world))
        self.assertFalse(can_teach_dig(replace(world, team=(ODDISH,))))
        self.assertEqual(teach_dig(world).decision.button, "start")
        bag = replace(world, mode="menu", screen_text=("HM01", "TM28", "CANCEL"), cursor=1)
        selection = teach_dig(bag)
        self.assertTrue(selection.machine_selected)
        actions = replace(bag, screen_text=("HM01", "TM28", "USE", "TOSS"), cursor=0)
        self.assertEqual(teach_dig(actions).decision.button, "b")
        self.assertEqual(teach_dig(actions, tm_selected=selection.machine_selected).decision.button, "a")
        party = replace(world, mode="teach_hm", cursor=0,
                        screen_text=("ODDISH", "NOT ABLE", "SHELL", "ABLE"))
        self.assertEqual(teach_dig(party).decision.button, "down")
        visible_prompt = replace(party, mode="dialogue", message="Use TM on which POKéMON?")
        self.assertEqual(teach_dig(visible_prompt).decision.button, "down")
        forget = replace(party, mode="learn_move", message="Which move should be forgotten?")
        self.assertIsNone(teach_dig(forget))
        self.assertIsNone(teach_dig(replace(party, mode="dialogue", message="WARTORTLE is trying to learn DIG!")))
        learned = replace(learner, moves=(Move("Dig", 10, 100),))
        after = replace(world, mode="item_menu", team=(ODDISH, learned), inventory=("HM01",))
        self.assertTrue(knows_dig(after))
        self.assertFalse(can_teach_dig(after))
        self.assertEqual(teach_dig(after).decision.button, "b")

    def test_field_cut_requires_badge_and_uses_visible_move_position(self):
        carrier = replace(ODDISH, moves=(Move("Cut", 30, 50),))
        view = Observation(mode="overworld", team=(WARTORTLE, carrier), badges=1, facing="left")
        self.assertTrue(knows_cut(view))
        self.assertIsNone(use_cut(view, facing="up"))
        view = replace(view, badges=3)
        self.assertEqual(use_cut(view, facing="up").button, "up")
        self.assertEqual(use_cut(replace(view, facing="up"), facing="up").button, "start")
        roster = replace(view, mode="party_menu", screen_text=("WARTORTLE", "ODDISH"))
        self.assertEqual(use_cut(roster, facing="up").button, "down")
        actions = replace(roster, screen_text=("ODDISH", "FLASH", "CUT", "STATS", "SWITCH", "CANCEL"))
        self.assertEqual(use_cut(actions, facing="up").button, "down")
        selected = use_cut(replace(actions, cursor=1), facing="up")
        self.assertEqual(selected.button, "a")
        self.assertIn("Corte", selected.reason_pt)

    def test_shopping_selects_stock_and_increases_quantity_with_up(self):
        shop = Observation(mode="shop", map_id=0x43, cursor=1, screen_text=("BUY ¥3692", "SELL", "QUIT"))
        self.assertEqual(buy_poke_balls(shop).button, "up")
        self.assertIsNone(buy_poke_balls(replace(shop, map_id=0x44)))
        list_view = replace(shop, mode="menu", cursor=0,
                            screen_text=("MONEY", "BUY ¥3692", "POKé BALL", "¥200", "POTION", "¥300"))
        self.assertEqual(buy_poke_balls(list_view).button, "a")
        quantity = replace(list_view, screen_text=(*list_view.screen_text, "A ×01 ¥200"))
        self.assertEqual(buy_poke_balls(quantity).button, "up")
        target = replace(quantity, screen_text=(*list_view.screen_text, "A ×05 ¥1000"))
        self.assertEqual(buy_poke_balls(target).button, "a")
        sale = replace(list_view, mode="dialogue", cursor=1,
                       screen_text=("POKé BALL", "REPEL YES", "A NO", "That will be", "¥1000. OK?"))
        self.assertEqual(buy_poke_balls(sale).button, "up")
        bought = replace(list_view, inventory=("Poké Ball",))
        self.assertTrue(has_poke_ball(bought))
        self.assertEqual(buy_poke_balls(bought).button, "b")

    def test_capture_identifies_wild_oddish_and_avoids_knockout_risk(self):
        wild = Observation(mode="battle_menu", battle_kind=1, enemy_name="Oddish", enemy_hp=35,
                           moves=(Move("Bite", 20, 60), Move("Bubble", 25, 20)),
                           inventory=("Potion", "Poké Ball"))
        self.assertEqual(catch_oddish(wild).button, "a")
        self.assertEqual(catch_oddish(replace(wild, mode="battle_moves")).button, "down")
        low_hp = replace(wild, enemy_hp=16)
        self.assertEqual(catch_oddish(low_hp).button, "down")
        bag = replace(low_hp, mode="battle_items", cursor=1)
        self.assertEqual(catch_oddish(bag).button, "a")
        self.assertIn("Poké Ball", catch_oddish(bag).reason_en)
        self.assertEqual(catch_oddish(replace(wild, enemy_name="Pidgey")).button, "right")
        self.assertIsNone(catch_oddish(replace(wild, battle_kind=2)))
