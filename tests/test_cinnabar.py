"""Check Cinnabar navigation after landing in the isolated Route 13 lane."""

from dataclasses import replace
from unittest import TestCase

from pocket_wayfinder.cinnabar import cinnabar_exits
from pocket_wayfinder.fuchsia import ROUTE_FOURTEEN, ROUTE_THIRTEEN, ROUTE_TWELVE
from pocket_wayfinder.model import Observation
from pocket_wayfinder.topology import MapExit


class CinnabarTests(TestCase):
    def test_route_thirteen_west_lane_returns_to_the_route_fourteen_approach(self):
        lane = Observation(map_id=ROUTE_THIRTEEN, x=0, y=4)
        west = (MapExit(ROUTE_FOURTEEN, 0, 4, "left"),)
        north = (MapExit(ROUTE_TWELVE, 51, 0, "up"),)
        self.assertEqual(cinnabar_exits(lane, None), west)
        self.assertEqual(cinnabar_exits(replace(lane, x=11), None), west)
        self.assertEqual(cinnabar_exits(replace(lane, y=6), None), north)
        self.assertEqual(cinnabar_exits(replace(lane, x=13), None), north)
        route_fourteen = Observation(map_id=ROUTE_FOURTEEN, x=19, y=4)
        self.assertEqual(cinnabar_exits(route_fourteen, None),
                         (MapExit(ROUTE_THIRTEEN, 19, 12, "right"),))
