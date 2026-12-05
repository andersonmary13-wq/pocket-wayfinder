from dataclasses import replace
from unittest import TestCase

from pocket_wayfinder.model import Observation
from pocket_wayfinder.surge import FIRST_LOCK, SECOND_LOCK, VERMILION_GYM, SurgePuzzle


class SurgePuzzleTests(TestCase):
    def test_first_lock_is_recorded_while_the_game_changes_screens(self):
        gym = Observation(mode="overworld", map_id=VERMILION_GYM, x=0, y=7, facing="right")
        puzzle = SurgePuzzle()
        found = replace(gym, mode="transition", story_flags=(FIRST_LOCK,))
        transition = replace(gym, mode="transition")
        puzzle.observe(gym, "a", transition)
        puzzle.observe(transition, "wait", found)
        self.assertEqual(puzzle.dump()["first"], 0)
        contacts, _ = puzzle.contacts(replace(found, mode="overworld"))
        self.assertTrue(any((c.x, c.y, c.facing) == (0, 7, "right") for c in contacts))

    def test_failed_second_check_resets_search_and_rotates_choices_for_that_can(self):
        gym = Observation(mode="overworld", map_id=VERMILION_GYM, x=0, y=7, facing="right")
        puzzle = SurgePuzzle()
        puzzle.observe(gym, "a", replace(gym, mode="dialogue", story_flags=(FIRST_LOCK,)))
        chosen, _ = puzzle.contacts(replace(gym, story_flags=(FIRST_LOCK,)))
        puzzle.observe(replace(gym, story_flags=(FIRST_LOCK,)), "a", replace(gym, mode="dialogue"))
        self.assertEqual(puzzle.dump(), {"checked": [], "first": None, "attempts": {0: 1}, "pending": None})
        resumed = SurgePuzzle()
        resumed.restore(puzzle.dump())
        resumed.observe(gym, "a", replace(gym, mode="dialogue", story_flags=(FIRST_LOCK,)))
        self.assertNotEqual(resumed.contacts(replace(gym, story_flags=(FIRST_LOCK,)))[0], chosen)
        _, challenge = resumed.contacts(replace(gym, story_flags=(FIRST_LOCK, SECOND_LOCK)))
        self.assertEqual(challenge[0], "Challenge Lt. Surge.")
