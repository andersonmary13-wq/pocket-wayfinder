"""Check the hideout's progression from game observations and item state."""

from dataclasses import replace
from unittest import TestCase

from pocket_wayfinder.celadon import CELADON, CELADON_GYM
from pocket_wayfinder.model import Observation
from pocket_wayfinder.rocket_hideout import (
    GAME_CORNER, HIDEOUT_B1F, HIDEOUT_B2F, HIDEOUT_B3F, HIDEOUT_B4F, HIDEOUT_LIFT,
    choose_lift_floor, has_silph_scope, hideout_plan, inside_hideout,
)
from pocket_wayfinder.ship import Contact
from pocket_wayfinder.topology import MapExit


class RocketHideoutTests(TestCase):
    def test_game_corner_requires_guard_and_switch_before_stairs(self):
        gym = Observation(mode="overworld", map_id=CELADON_GYM, x=4, y=4, badges=15)
        self.assertEqual(hideout_plan(gym, None).tree, ((5, 6), (5, 7), "down"))
        city = replace(gym, map_id=CELADON, x=12, y=28)
        self.assertEqual(hideout_plan(city, None).tree, ((35, 33), (35, 32), "up"))
        corner = replace(gym, map_id=GAME_CORNER)
        self.assertTrue(inside_hideout(corner))
        self.assertIn(Contact(9, 6, "up"), hideout_plan(corner, None).contacts)
        defeated = replace(corner, story_flags=("game_corner_guard_defeated",))
        self.assertEqual(hideout_plan(defeated, None).contacts, (Contact(9, 5, "up"),))
        opened = replace(corner, story_flags=("rocket_hideout_found",))
        self.assertEqual(hideout_plan(opened, None).exits, (MapExit(HIDEOUT_B1F, 17, 4, "up"),))

    def test_chooses_different_stairs_and_spinner_approaches_when_returning_with_key(self):
        first = Observation(map_id=HIDEOUT_B1F)
        self.assertEqual(hideout_plan(first, None).exits, (MapExit(HIDEOUT_B2F, 23, 2, "up"),))
        second = replace(first, map_id=HIDEOUT_B2F)
        self.assertEqual(hideout_plan(second, None).exits, (MapExit(HIDEOUT_B3F, 21, 8, "up"),))
        returned = replace(second, x=21, y=8, inventory=("Lift Key",))
        self.assertEqual(hideout_plan(returned, None).exits, (MapExit(HIDEOUT_B2F, 18, 11),))
        spinner = replace(first, mode="overworld", map_id=HIDEOUT_B3F, x=13, y=11)
        wrong_lane = replace(spinner, x=15)
        self.assertEqual(hideout_plan(wrong_lane, None).exits, (MapExit(HIDEOUT_B3F, 13, 10),))
        correct_lane = replace(spinner, y=10)
        self.assertEqual(hideout_plan(correct_lane, None).exits, (MapExit(HIDEOUT_B3F, 13, 11),))
        first_slide = hideout_plan(spinner, None).action
        self.assertEqual(first_slide.button, "left")
        self.assertGreaterEqual(first_slide.settle_frames, 100)
        first_stop = replace(spinner, x=10, y=11)
        self.assertEqual(hideout_plan(first_stop, None).exits, (MapExit(HIDEOUT_B3F, 10, 12),))
        second_slide = replace(spinner, x=10, y=12)
        self.assertEqual(hideout_plan(second_slide, None).action.button, "down")
        second_stop = replace(spinner, x=14, y=13)
        self.assertEqual(hideout_plan(second_stop, None).exits, (MapExit(HIDEOUT_B3F, 12, 16),))
        turn = replace(spinner, x=12, y=16)
        self.assertEqual(hideout_plan(turn, None).exits, (MapExit(HIDEOUT_B3F, 9, 16),))
        final_slide = replace(spinner, x=10, y=18)
        self.assertEqual(hideout_plan(final_slide, None).action.button, "right")
        final_stop = replace(spinner, x=15, y=22)
        self.assertEqual(hideout_plan(final_stop, None).exits, (MapExit(HIDEOUT_B4F, 19, 18, "up"),))
        return_slide = replace(spinner, x=18, y=17, inventory=("Lift Key",))
        self.assertEqual(hideout_plan(return_slide, None).action.button, "up")

    def test_b2f_arrows_reach_lift_and_b1f_guard_unlocks_the_return_path(self):
        maze = Observation(map_id=HIDEOUT_B2F, mode="overworld", inventory=("Lift Key",))
        slides = ((18, 11, "left"), (4, 14, "right"), (10, 16, "right"),
                  (14, 18, "left"), (14, 22, "left"), (10, 24, "down"))
        for x, y, button in slides:
            with self.subTest(position=(x, y)):
                self.assertEqual(hideout_plan(replace(maze, x=x, y=y), None).action.button, button)
        self.assertEqual(hideout_plan(replace(maze, x=24, y=18), None).exits, (MapExit(HIDEOUT_LIFT, 24, 19, "down"),))
        north_circuit = replace(maze, map_id=HIDEOUT_B1F, x=10, y=19)
        self.assertEqual(hideout_plan(north_circuit, None).exits, (MapExit(HIDEOUT_B2F, 23, 2, "up"),))
        lift_lobby = replace(maze, map_id=HIDEOUT_B1F, x=24, y=19, inventory=("Lift Key", "Silph Scope"))
        self.assertIn(Contact(27, 18, "right"), hideout_plan(lift_lobby, None, leaving=True).contacts)
        opened = replace(lift_lobby, story_flags=("rocket_b1f_lift_guard_defeated",))
        self.assertEqual(hideout_plan(opened, None, leaving=True).exits, (MapExit(GAME_CORNER, 21, 2, "up"),))

    def test_lift_key_and_scope_require_collection_after_their_battles(self):
        west = Observation(map_id=HIDEOUT_B4F, x=10, y=3)
        self.assertIn(Contact(11, 3, "up"), hideout_plan(west, None).contacts)
        dropped = replace(west, story_flags=("rocket_lift_key_dropped",))
        self.assertEqual(hideout_plan(dropped, None).contacts, (Contact(10, 3, "up"),))
        obtained = replace(dropped, inventory=("Lift Key",))
        self.assertEqual(hideout_plan(obtained, None).exits, (MapExit(HIDEOUT_B3F, 19, 10, "up"),))
        east = replace(obtained, x=24, y=15)
        self.assertEqual(hideout_plan(east, None).contacts, (Contact(23, 13, "up"),))
        left_defeated = replace(east, story_flags=("rocket_b4f_guard_0_defeated",))
        self.assertEqual(hideout_plan(left_defeated, None).contacts, (Contact(26, 13, "up"),))
        guards_defeated = replace(east, mode="overworld", story_flags=("rocket_b4f_guard_0_defeated", "rocket_b4f_guard_1_defeated"))
        self.assertEqual(hideout_plan(guards_defeated, None).action.button, "wait")
        self.assertIsNone(hideout_plan(replace(guards_defeated, mode="battle_dialogue"), None).action)
        opened = replace(east, story_flags=("rocket_guard_door_open",))
        self.assertEqual(hideout_plan(opened, None).contacts,
                         (Contact(24, 3, "right"), Contact(26, 3, "left"), Contact(25, 2, "down")))
        boss_defeated = replace(east, story_flags=("rocket_giovanni_defeated",))
        self.assertFalse(has_silph_scope(boss_defeated))
        self.assertEqual(hideout_plan(boss_defeated, None).contacts, (Contact(25, 3, "up"),))
        scope = replace(boss_defeated, inventory=("Lift Key", "Silph Scope"))
        self.assertTrue(has_silph_scope(scope))
        self.assertEqual(hideout_plan(scope, None, leaving=True).exits, (MapExit(HIDEOUT_LIFT, 25, 15, "down"),))

    def test_selects_the_displayed_lift_floor_and_exits_through_lift_doors(self):
        lift = Observation(map_id=HIDEOUT_LIFT, mode="menu", screen_text=("B1F", "B2F", "B4F", "EXIT"),
                           inventory=("Lift Key",))
        self.assertEqual(hideout_plan(lift, None).contacts, (Contact(1, 2, "up"),))
        self.assertEqual(choose_lift_floor(lift).decision.button, "down")
        self.assertIsNone(choose_lift_floor(lift).destination)
        confirmed = choose_lift_floor(replace(lift, cursor=2))
        self.assertEqual(confirmed.decision.button, "a")
        self.assertEqual(confirmed.destination, HIDEOUT_B4F)
        self.assertEqual(choose_lift_floor(lift, leaving=True).destination, HIDEOUT_B1F)
        exits = hideout_plan(lift, None, lift_destination=confirmed.destination).exits
        self.assertIn(MapExit(HIDEOUT_B4F, 2, 1, "up"), exits)
        self.assertIsNone(choose_lift_floor(replace(lift, screen_text=("B1F", "B2F"))))
        self.assertIsNone(choose_lift_floor(replace(lift, inventory=())))
