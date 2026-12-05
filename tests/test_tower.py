from dataclasses import replace
from unittest import TestCase

from pocket_wayfinder.model import Observation
from pocket_wayfinder.ship import Contact
from pocket_wayfinder.topology import MapExit
from pocket_wayfinder.tower import FUJIS_HOUSE, MAROWAK_FLOOR, TOWER_TOP, has_poke_flute, tower_plan


class TowerPlanTests(TestCase):
    def test_picks_up_the_item_that_blocks_the_sixth_floor_aisle(self):
        floor = Observation(map_id=MAROWAK_FLOOR)
        self.assertEqual(tower_plan(floor, None).contacts, (Contact(6, 7, "down"),))
        cleared = replace(floor, story_flags=("tower_rare_candy_collected",))
        self.assertEqual(tower_plan(cleared, None).exits, (MapExit(MAROWAK_FLOOR, 10, 16),))

    def test_returns_through_the_passage_that_avoids_saffron(self):
        expected = {0x06: 0x12, 0x12: 0x4D, 0x4D: 0x79, 0x79: 0x50, 0x50: 0x13, 0x13: 0x04, 0x04: 0x8E}
        for room, target in expected.items():
            with self.subTest(room=room):
                exits = tower_plan(Observation(map_id=room), None).exits
                self.assertEqual({exit.destination for exit in exits}, {target})

    def test_talks_to_fuji_after_the_guard_sequence_and_observes_flute(self):
        view = Observation(map_id=TOWER_TOP)
        for expected, flag in enumerate(
            ("tower_rocket_1_defeated", "tower_rocket_2_defeated", "tower_rocket_3_defeated"), start=1
        ):
            self.assertIn("Rocket", tower_plan(view, None).interaction[0])
            view = replace(view, story_flags=(*view.story_flags, flag))
            self.assertEqual(len(view.story_flags), expected)
        self.assertIn("return home", tower_plan(view, None).interaction[0])
        home = replace(view, map_id=FUJIS_HOUSE)
        self.assertIn("Speak to Mr. Fuji", tower_plan(home, None).interaction[0])
        rewarded = replace(home, inventory=("Poké Flute",))
        self.assertTrue(has_poke_flute(rewarded))
        self.assertFalse(tower_plan(rewarded, None).contacts)
