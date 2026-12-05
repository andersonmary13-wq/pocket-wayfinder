"""Check story gates and transitions for the captain's HM01."""

from dataclasses import replace
from unittest import TestCase
from unittest.mock import Mock

from pocket_wayfinder.model import Observation
from pocket_wayfinder.ship import received_hm01, ship_plan
from pocket_wayfinder.topology import MapExit, WorldTopology


TICKET = ("ss_ticket_received",)


class ShipTests(TestCase):
    def test_ticket_is_required_and_hm01_ends_the_stage(self):
        captain = Observation(mode="overworld", map_id=0x65)
        self.assertFalse(ship_plan(captain, None).contacts)
        captain = replace(captain, story_flags=TICKET)
        ready = ship_plan(captain, None)
        self.assertTrue(any((spot.x, spot.y, spot.facing) == (4, 3, "up") for spot in ready.contacts))
        self.assertIn("captain", ready.interaction[0])
        self.assertFalse(received_hm01(captain))
        done = replace(captain, story_flags=(*TICKET, "hm01_received"))
        self.assertTrue(received_hm01(done))
        self.assertFalse(ship_plan(done, None).contacts)

    def test_cerulean_house_opens_the_rocket_approach(self):
        city = Observation(mode="overworld", map_id=0x03, x=25, y=12, story_flags=TICKET)
        self.assertEqual(ship_plan(city, None).exits, (MapExit(0x3E, 27, 11, "up"),))
        house = replace(city, map_id=0x3E, x=3, y=6)
        self.assertEqual(ship_plan(house, None).exits, (MapExit(0x03, 3, 0, "up"),))
        back_lane = replace(city, x=27, y=9)
        passage = ship_plan(back_lane, None)
        self.assertTrue(any((spot.x, spot.y, spot.facing) == (30, 9, "up") for spot in passage.contacts))
        self.assertIn("Rocket thief", passage.interaction[0])
        navigator = Mock(spec=WorldTopology)
        path = (MapExit(0x10, 30, 35, "down"),)
        navigator.exits_toward.return_value = path
        after_rocket = replace(back_lane, story_flags=(*TICKET, "cerulean_rocket_defeated"))
        self.assertEqual(ship_plan(after_rocket, navigator).exits, path)
        self.assertEqual(navigator.exits_toward.call_args.args, (0x03, 0x10))

    def test_underground_path_uses_side_entrances_and_keeps_saffron_blocked(self):
        navigator = Mock(spec=WorldTopology)
        for origin, destination in ((0x10, 0x47), (0x47, 0x77), (0x77, 0x4A), (0x11, 0x05)):
            with self.subTest(origin=origin):
                view = Observation(mode="overworld", map_id=origin, last_outdoor=0x10, story_flags=TICKET)
                navigator.exits_toward.return_value = (MapExit(destination, 3, 6),)
                plan = ship_plan(view, navigator)
                self.assertEqual(plan.exits[0].destination, destination)
                self.assertEqual(navigator.exits_toward.call_args.args, (origin, destination))
                self.assertTrue({0x0A, 0x46, 0x49}.issubset(navigator.exits_toward.call_args.kwargs["blocked"]))
        south_exit = Observation(map_id=0x4A, last_outdoor=0x10, story_flags=TICKET)
        self.assertTrue(all(exit.destination == 0x11 and exit.button == "down" for exit in ship_plan(south_exit, None).exits))

    def test_boarding_and_decks_have_consecutive_destinations(self):
        harbor = Observation(mode="overworld", map_id=0x05, x=18, y=29, story_flags=TICKET)
        self.assertEqual(ship_plan(harbor, None).exits, (MapExit(0x5E, 18, 31, "down"),))
        navigator = Mock(spec=WorldTopology)
        for room, goal in ((0x5E, 0x5F), (0x5F, 0x60), (0x60, 0x65), (0x67, 0x65)):
            with self.subTest(room=room):
                expected = (MapExit(goal, 2, 4),)
                navigator.exits_toward.return_value = expected
                view = replace(harbor, map_id=room, last_outdoor=0x05)
                self.assertEqual(ship_plan(view, navigator).exits, expected)
                self.assertEqual(navigator.exits_toward.call_args.args, (room, goal))
