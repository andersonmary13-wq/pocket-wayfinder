"""Check Saffron's drink, Card Key, scripted battles, and gym warp goals."""

from dataclasses import replace
from unittest import TestCase

from pocket_wayfinder.celadon import CELADON, EAST_ENTRANCE, EAST_WEST_TUNNEL, LAVENDER, ROUTE_EIGHT, ROUTE_SEVEN, WEST_ENTRANCE
from pocket_wayfinder.model import Observation
from pocket_wayfinder.saffron import (
    EAST_GATE, MART_FIFTH, MART_ROOF, SAFFRON, SAFFRON_GYM, SILPH_ELEVENTH, SILPH_FIFTH, SILPH_FIRST,
    SILPH_FOURTH, SILPH_NINTH, SILPH_SECOND, SILPH_SEVENTH, SILPH_SIXTH, SILPH_THIRD, WEST_GATE,
    buy_fresh_water, has_guard_drink,
    can_enter_silph, needs_guard_drink, sabrina_plan, saffron_plan, silph_completed, silph_plan,
)
from pocket_wayfinder.ship import Contact
from pocket_wayfinder.topology import MapExit


class SaffronTests(TestCase):
    def test_vending_machine_buys_one_drink_and_leaves_purchase_text_to_dialogue(self):
        roof = Observation(map_id=MART_ROOF, mode="menu", cursor=1,
                           screen_text=("MONEY", "FRESH WATER", "¥200", "SODA POP", "¥300", "LEMONADE", "¥350", "CANCEL"))
        self.assertEqual(buy_fresh_water(roof).button, "up")
        self.assertEqual(buy_fresh_water(replace(roof, cursor=0)).button, "a")
        bought = replace(roof, inventory=("Fresh Water",))
        self.assertTrue(has_guard_drink(bought))
        self.assertFalse(needs_guard_drink(bought))
        self.assertEqual(buy_fresh_water(bought).button, "b")
        self.assertIsNone(buy_fresh_water(replace(bought, mode="dialogue", message="FRESH WATER popped out!")))
        self.assertEqual(saffron_plan(bought, None).exits, (MapExit(MART_FIFTH, 15, 2),))

    def test_gate_approaches_carry_the_drink_in_the_correct_direction(self):
        west = Observation(map_id=ROUTE_SEVEN, inventory=("Fresh Water",))
        east = replace(west, map_id=ROUTE_EIGHT, x=14)
        self.assertIn(MapExit(WEST_GATE, 11, 10, "right"), saffron_plan(west, None).exits)
        self.assertIn(MapExit(EAST_GATE, 8, 10, "left"), saffron_plan(east, None).exits)
        opened = replace(west, map_id=WEST_GATE, inventory=(), story_flags=("saffron_gates_open",))
        self.assertFalse(needs_guard_drink(opened))
        self.assertIn(MapExit(ROUTE_SEVEN, 5, 4, "right"), saffron_plan(opened, None).exits)
        self.assertIn(MapExit(ROUTE_EIGHT, 0, 4, "left"),
                      saffron_plan(replace(opened, map_id=EAST_GATE), None).exits)
        self.assertIn(MapExit(ROUTE_SEVEN, 49, 11, "right"), saffron_plan(replace(opened, map_id=CELADON), None).exits)
        beyond_west = replace(opened, map_id=ROUTE_SEVEN, x=18, y=10)
        self.assertIn(MapExit(SAFFRON, 19, 10, "right"), saffron_plan(beyond_west, None).exits)
        beyond_east = replace(opened, map_id=ROUTE_EIGHT, x=1, y=10)
        self.assertIn(MapExit(SAFFRON, 0, 10, "left"), saffron_plan(beyond_east, None).exits)

    def test_silph_entrance_opens_after_rescuing_fuji(self):
        city = Observation(map_id=SAFFRON, inventory=("Silph Scope",), story_flags=("saffron_gates_open",))
        self.assertFalse(can_enter_silph(city))
        self.assertFalse(silph_plan(city, None).exits)
        rescued = replace(city, story_flags=(*city.story_flags, "fuji_rescued"))
        self.assertTrue(can_enter_silph(rescued))
        self.assertTrue(silph_plan(rescued, None).exits)
        self.assertTrue(can_enter_silph(replace(city, inventory=("Poké Flute",))))

    def test_after_fuji_the_route_for_water_uses_the_westbound_subway(self):
        town = Observation(map_id=LAVENDER, badges=15, story_flags=("fuji_rescued", "poke_flute_received"))
        stages = ((LAVENDER, MapExit(ROUTE_EIGHT, 0, 8, "left")),
                  (ROUTE_EIGHT, MapExit(EAST_ENTRANCE, 13, 3)),
                  (EAST_ENTRANCE, MapExit(EAST_WEST_TUNNEL, 4, 4)),
                  (EAST_WEST_TUNNEL, MapExit(WEST_ENTRANCE, 2, 5)),
                  (WEST_ENTRANCE, MapExit(ROUTE_SEVEN, 3, 7, "down")),
                  (ROUTE_SEVEN, MapExit(CELADON, 0, 2, "left")))
        for room, exit in stages:
            with self.subTest(room=room):
                self.assertIn(exit, saffron_plan(replace(town, map_id=room), None).exits)

    def test_card_key_and_rival_determine_which_stair_or_teleporter_to_use(self):
        floor = Observation(map_id=SILPH_THIRD, x=20, y=1)
        self.assertEqual(silph_plan(floor, None).exits, (MapExit(SILPH_FOURTH, 24, 0, "up"),))
        stairs = replace(floor, map_id=SILPH_FIFTH, x=26, y=1)
        self.assertEqual(silph_plan(stairs, None).exits, (MapExit(SILPH_SIXTH, 24, 0, "up"),))
        ninth = replace(floor, map_id=SILPH_NINTH, x=16, y=1)
        self.assertEqual(silph_plan(ninth, None).exits, (MapExit(SILPH_FIFTH, 17, 15),))
        key_room = replace(floor, map_id=SILPH_FIFTH, x=9, y=15)
        self.assertIn(Contact(22, 16, "left"), silph_plan(key_room, None).contacts)
        picked_up = replace(key_room, inventory=("Card Key",))
        self.assertEqual(silph_plan(picked_up, None).exits, (MapExit(SILPH_NINTH, 9, 15),))
        retry = replace(picked_up, map_id=SILPH_FIRST, x=16, y=10)
        self.assertEqual(silph_plan(retry, None).exits, (MapExit(SILPH_SECOND, 26, 0, "up"),))
        floor_two = replace(retry, map_id=SILPH_SECOND)
        self.assertEqual(silph_plan(floor_two, None).exits, (MapExit(SILPH_THIRD, 26, 0, "up"),))
        with_key = replace(floor, inventory=("Card Key",))
        self.assertIn(Contact(18, 8, "left"), silph_plan(with_key, None).contacts)
        door_open = replace(with_key, story_flags=("silph_3f_door_2_open",))
        self.assertEqual(silph_plan(door_open, None).exits, (MapExit(SILPH_THIRD, 18, 8),))
        at_door = replace(door_open, mode="overworld", x=18, y=8)
        self.assertEqual(silph_plan(at_door, None).action.button, "left")
        in_door = replace(at_door, x=17)
        self.assertEqual(silph_plan(in_door, None).action.button, "left")
        self.assertEqual(silph_plan(in_door, None, leaving=True).action.button, "right")
        back_east = replace(in_door, x=18)
        self.assertEqual(silph_plan(back_east, None, leaving=True).exits,
                         (MapExit(SILPH_SECOND, 26, 0, "up"),))
        beyond_door = replace(door_open, x=16, y=8)
        self.assertEqual(silph_plan(beyond_door, None).exits, (MapExit(SILPH_SEVENTH, 11, 11),))
        rival_room = replace(with_key, map_id=SILPH_SEVENTH, x=5, y=3)
        self.assertEqual(silph_plan(rival_room, None).exits, (MapExit(SILPH_SEVENTH, 3, 3),))
        won = replace(rival_room, story_flags=("silph_rival_defeated",))
        self.assertEqual(silph_plan(won, None).exits, (MapExit(SILPH_ELEVENTH, 5, 7),))

    def test_giovanni_is_scripted_and_the_correct_pad_exits_afterward(self):
        top = Observation(map_id=SILPH_ELEVENTH, x=3, y=2, inventory=("Card Key",))
        self.assertIn(Contact(6, 14, "up"), silph_plan(top, None).contacts)
        unlocked = replace(top, story_flags=("silph_11f_door_open",))
        self.assertEqual(silph_plan(unlocked, None).exits, (MapExit(SILPH_ELEVENTH, 6, 13),))
        won = replace(top, story_flags=("silph_giovanni_defeated",))
        self.assertTrue(silph_completed(won))
        self.assertIn(Contact(8, 5, "left"), silph_plan(won, None).contacts)
        self.assertEqual(silph_plan(won, None, leaving=True).exits, (MapExit(SILPH_SEVENTH, 3, 2),))

    def test_sabrina_uses_each_rooms_observed_warp_position(self):
        gym = Observation(map_id=SAFFRON_GYM, mode="overworld", x=9, y=16, badges=31)
        for start, pad in (((9, 16), (11, 15)), ((19, 17), (19, 15)), ((19, 9), (19, 11)),
                           ((1, 9), (1, 11)), ((5, 5), (1, 5))):
            with self.subTest(start=start):
                view = replace(gym, x=start[0], y=start[1])
                self.assertEqual(sabrina_plan(view, None).exits, (MapExit(SAFFRON_GYM, *pad),))
        adjacent = replace(gym, x=11, y=16)
        self.assertEqual(sabrina_plan(adjacent, None).action.button, "up")
        leader = replace(gym, x=11, y=11)
        self.assertEqual(sabrina_plan(leader, None).contacts, (Contact(9, 9, "up"),))
        self.assertFalse(sabrina_plan(replace(leader, badges=63), None).contacts)
