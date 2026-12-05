"""Check Celadon guidance at route, field, and conversation milestones."""

from dataclasses import replace
from unittest import TestCase

from pocket_wayfinder.celadon import (
    CELADON, CELADON_CENTER, CELADON_GYM, EAST_ENTRANCE, EAST_WEST_TUNNEL,
    LAVENDER, LAVENDER_CENTER, ROUTE_EIGHT, ROUTE_SEVEN, WEST_ENTRANCE,
    WEST_ENTRANCE_COPY, celadon_plan,
)
from pocket_wayfinder.model import Observation
from pocket_wayfinder.ship import Contact
from pocket_wayfinder.topology import MapExit


class CeladonPlanTests(TestCase):
    def test_uses_the_east_west_path_and_ignores_the_closed_city_gates(self):
        milestones = (
            (LAVENDER, MapExit(ROUTE_EIGHT, 0, 8, "left")),
            (ROUTE_EIGHT, MapExit(EAST_ENTRANCE, 13, 3)),
            (EAST_ENTRANCE, MapExit(EAST_WEST_TUNNEL, 4, 4)),
            (EAST_WEST_TUNNEL, MapExit(WEST_ENTRANCE, 2, 5)),
            (WEST_ENTRANCE, MapExit(ROUTE_SEVEN, 3, 7, "down")),
            (WEST_ENTRANCE_COPY, MapExit(ROUTE_SEVEN, 4, 7, "down")),
            (ROUTE_SEVEN, MapExit(CELADON, 0, 2, "left")),
        )
        for current, next_exit in milestones:
            with self.subTest(current=current):
                view = Observation(map_id=current, last_outdoor=ROUTE_EIGHT)
                plan = celadon_plan(view, None)
                self.assertIn(next_exit, plan.exits)
                self.assertEqual({exit.destination for exit in plan.exits}, {next_exit.destination})

    def test_city_route_observes_the_cut_tree_and_can_recover_from_the_other_side(self):
        approach = Observation(map_id=CELADON, x=36, y=31)
        self.assertEqual(celadon_plan(approach, None).tree, ((35, 31), (35, 32), "down"))
        opened = replace(approach, terrain_changes=((35, 32, True),))
        self.assertEqual(celadon_plan(opened, None).exits, (MapExit(CELADON_GYM, 12, 27),))
        south = replace(approach, x=12, y=28)
        self.assertEqual(celadon_plan(south, None).exits, (MapExit(CELADON_GYM, 12, 27),))
        self.assertEqual(celadon_plan(south, None, heal=True).tree, ((35, 33), (35, 32), "up"))
        self.assertEqual(celadon_plan(opened, None, heal=True).exits, (MapExit(CELADON_CENTER, 41, 9),))

    def test_gym_uses_a_second_tree_before_challenging_erika(self):
        entrance = Observation(map_id=CELADON_GYM, x=4, y=17, badges=7)
        self.assertEqual(celadon_plan(entrance, None).tree, ((5, 8), (5, 7), "up"))
        opened = replace(entrance, terrain_changes=((5, 7, True),))
        self.assertEqual(celadon_plan(opened, None).contacts, (Contact(4, 4, "up"),))
        self.assertIn("Desafiar Erika", celadon_plan(opened, None).interaction[1])
        beyond = replace(entrance, x=5, y=5)
        self.assertEqual(celadon_plan(beyond, None, heal=True).tree, ((5, 6), (5, 7), "down"))
        self.assertIn(MapExit(CELADON, 4, 17, "down"), celadon_plan(entrance, None, heal=True).exits)

    def test_rainbow_badge_finishes_the_episode_after_the_victory_flag(self):
        gym = Observation(map_id=CELADON_GYM, x=4, y=4, badges=7)
        self.assertTrue(celadon_plan(gym, None).contacts)
        won = replace(gym, story_flags=("erika_defeated",))
        self.assertTrue(celadon_plan(won, None).contacts)
        self.assertFalse(celadon_plan(replace(won, badges=15), None).contacts)

    def test_healing_can_use_lavender_without_entering_celadon(self):
        town = Observation(map_id=LAVENDER)
        center = replace(town, map_id=LAVENDER_CENTER)
        self.assertEqual(celadon_plan(town, None, heal=True).exits, (MapExit(LAVENDER_CENTER, 3, 5),))
        self.assertEqual(celadon_plan(center, None, heal=True).contacts, (Contact(3, 3, "up"),))
        self.assertIn(MapExit(LAVENDER, 3, 7, "down"), celadon_plan(center, None).exits)
