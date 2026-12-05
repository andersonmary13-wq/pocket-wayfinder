"""Exercise Cinnabar's progression with ordinary map and menu observations."""

from dataclasses import replace
from unittest import TestCase
from unittest.mock import Mock

from pocket_wayfinder.mansion import (
    CINNABAR_GYM, MANSION_1F, MANSION_2F, MANSION_3F, MANSION_B1F,
    has_secret_key, mansion_menu_action, mansion_plan,
)
from pocket_wayfinder.model import Observation
from pocket_wayfinder.ship import Contact
from pocket_wayfinder.topology import MapExit, WorldTopology


def terrain_at(*tiles: tuple[int, int], warps: tuple[MapExit, ...] = ()) -> WorldTopology:
    topology = Mock(spec=WorldTopology)
    topology.walkable_terrain.return_value = frozenset(tiles)
    topology.possible_exits.return_value = warps
    return topology


class MansionTests(TestCase):
    def test_town_uses_mansion_until_key_and_gym_afterwards(self):
        town = Observation(map_id=8)
        first = mansion_plan(town, None)
        self.assertEqual(first.exits, (MapExit(MANSION_1F, 6, 3),))
        for state in (
            replace(town, inventory=("Potion", "Secret Key")),
            replace(town, story_flags=("secret_key_collected",)),
        ):
            self.assertTrue(has_secret_key(state))
            self.assertEqual(mansion_plan(state, None).exits, (MapExit(CINNABAR_GYM, 18, 3),))

    def test_entrance_stairs_and_basement_landing_use_separate_regions(self):
        up = MapExit(MANSION_2F, 5, 10)
        down = MapExit(MANSION_B1F, 21, 23)
        topology = terrain_at((5, 10), (5, 11), (20, 23), (21, 23), warps=(up, down))
        floor = Observation(map_id=MANSION_1F, x=5, y=11)
        self.assertEqual(mansion_plan(floor, topology).exits, (up,))
        self.assertEqual(mansion_plan(replace(floor, x=20, y=23), topology).exits, (down,))

    def test_second_floor_excludes_incidental_stairs_and_obeys_closed_gate(self):
        third = MapExit(MANSION_3F, 6, 1)
        incidental = MapExit(MANSION_3F, 6, 2)
        topology = terrain_at((6, 3), (6, 2), (6, 1), warps=(third, incidental))
        floor = Observation(map_id=MANSION_2F, x=6, y=3)
        self.assertFalse(mansion_plan(floor, topology).exits)
        topology.possible_exits.return_value = (third,)
        self.assertEqual(mansion_plan(floor, topology).exits, (third,))
        floor = replace(floor, terrain_changes=((6, 2, False),))
        self.assertFalse(mansion_plan(floor, topology).exits)

    def test_third_floor_opens_the_drop_with_the_statue(self):
        drop = MapExit(MANSION_1F, 16, 14)
        topology = terrain_at((10, 6), *((x, 6) for x in range(11, 17)), *((16, y) for y in range(7, 15)))
        floor = Observation(map_id=MANSION_3F, x=10, y=6)
        self.assertEqual(mansion_plan(floor, topology).contacts, (Contact(10, 6, "up"),))
        switched = replace(floor, story_flags=("mansion_switch_on",))
        self.assertEqual(mansion_plan(switched, topology).exits, (drop,))

    def test_basement_selects_reachable_switch_key_or_return_stairs(self):
        south = Contact(18, 26, "up")
        north = Contact(20, 4, "up")
        stairs = MapExit(MANSION_1F, 23, 22)
        topology = terrain_at((18, 26), (20, 4), (5, 12), (22, 22), (23, 22), warps=(stairs,))
        floor = Observation(map_id=MANSION_B1F, x=18, y=26, story_flags=("mansion_switch_on",))
        self.assertEqual(mansion_plan(floor, topology).contacts, (south,))
        floor = replace(floor, x=20, y=4, story_flags=())
        self.assertEqual(mansion_plan(floor, topology).contacts, (north,))
        floor = replace(floor, x=5, y=12, story_flags=("mansion_switch_on",))
        self.assertEqual(mansion_plan(floor, topology).contacts, (Contact(5, 12, "down"),))
        floor = replace(floor, x=20, y=4, story_flags=("mansion_switch_on", "secret_key_collected"))
        self.assertEqual(mansion_plan(floor, topology).contacts, (north,))
        floor = replace(floor, x=18, y=26, story_flags=("secret_key_collected",))
        self.assertEqual(mansion_plan(floor, topology).contacts, (south,))
        floor = replace(floor, story_flags=("mansion_switch_on", "secret_key_collected"))
        floor = replace(floor, x=22, y=22)
        self.assertEqual(mansion_plan(floor, topology).exits, (stairs,))

    def test_quiz_uses_six_upward_contacts_and_the_native_answer_order(self):
        expected = (((15, 8), 0), ((10, 2), 1), ((9, 8), 1),
                    ((9, 14), 1), ((1, 14), 0), ((1, 8), 1))
        gym = Observation(map_id=CINNABAR_GYM, mode="yes_no")
        for number, ((x, y), answer) in enumerate(expected, 1):
            self.assertEqual(mansion_plan(gym, None).contacts, (Contact(x, y, "up"),))
            selected = mansion_menu_action(replace(gym, cursor=answer))
            self.assertEqual(selected.button, "a")
            moved = mansion_menu_action(replace(gym, cursor=1 - answer))
            self.assertEqual(moved.button, "down" if answer else "up")
            gym = replace(gym, story_flags=(*gym.story_flags, f"cinnabar_gate_{number}_open"))
        self.assertIsNone(mansion_menu_action(gym))
        self.assertIn(Contact(3, 4, "up"), mansion_plan(gym, None).contacts)
        self.assertTrue(mansion_plan(replace(gym, badges=0x40), None).exits)

    def test_hidden_switch_confirms_overlaid_yes_and_no_rows(self):
        view = Observation(map_id=MANSION_B1F, mode="dialogue", screen_text=("Switch YES", "Press it? NO"))
        self.assertEqual(mansion_menu_action(view).button, "a")
        self.assertEqual(mansion_menu_action(replace(view, cursor=1)).button, "up")
        self.assertIsNone(mansion_menu_action(replace(view, map_id=8)))
        self.assertIsNone(mansion_menu_action(replace(view, screen_text=("There is a switch.",))))
