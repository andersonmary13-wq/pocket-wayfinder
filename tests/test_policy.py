"""Exercise decisions against independent observation fixtures."""

from dataclasses import replace
import json
from unittest import TestCase

from pocket_wayfinder.model import Move, Observation, TeamMember
from pocket_wayfinder.policy import Policy


class PolicyTests(TestCase):
    def test_opening_name_choice_responds_to_cursor(self):
        policy = Policy()
        screen = Observation(mode="boot", screen_text=("NEW NAME", "RED", "ASH"))
        self.assertEqual(policy.choose(screen).button, "down")
        self.assertEqual(policy.choose(replace(screen, cursor=1)).button, "a")

    def test_collision_changes_route_and_survives_serialization(self):
        policy = Policy()
        screen = Observation(mode="overworld", map_id=0, x=10, y=2, facing="up")
        first = policy.choose(screen)
        self.assertEqual(first.button, "up")
        self.assertFalse(policy.learn(screen, first, screen))
        self.assertFalse(policy.learn(screen, first, screen))
        fallback = policy.choose(screen)
        self.assertIn(fallback.button, {"left", "right"})
        self.assertIn("different route", fallback.reason_en)
        restored = Policy()
        restored.restore(json.loads(json.dumps(policy.dump())))
        self.assertEqual(restored.choose(screen), fallback)

    def test_observed_doorway_remains_available_for_same_destination(self):
        policy = Policy()
        team = (TeamMember("Squirtle", 5, 20, 20),)
        outside = Observation(mode="overworld", map_id=0, x=12, y=12, team=team,
                              inventory=("Oak's Parcel",))
        inside = replace(outside, map_id=0x28, x=5, y=10)
        entry = policy.choose(outside)
        self.assertEqual(entry.button, "up")
        self.assertTrue(policy.learn(outside, entry, inside))
        self.assertEqual(policy.choose(outside).button, "up")

    def test_observed_parcel_changes_goal_and_triggers_oak_interaction(self):
        policy = Policy()
        team = (TeamMember("Squirtle", 5, 20, 20),)
        outside = Observation(mode="overworld", map_id=1, x=29, y=21, team=team)
        self.assertIn("Collect", policy.choose(outside).goal_en)
        near_oak = replace(outside, map_id=0x28, x=5, y=3, facing="up",
                           inventory=("Oak's Parcel",))
        proposal = policy.choose(near_oak)
        self.assertEqual(proposal.button, "a")
        self.assertIn("Professor Oak", proposal.reason_en)
        self.assertIn("Professor Carvalho", proposal.reason_pt)

    def test_pending_text_uses_confirmation_and_eventually_changes_action(self):
        policy = Policy()
        screen = Observation(mode="dialogue", message="An observed message.")
        reading = policy.choose(screen)
        self.assertEqual(reading.button, "wait")
        self.assertGreaterEqual(reading.settle_frames, 80)
        self.assertFalse(policy.learn(screen, reading, screen))
        self.assertEqual(policy.choose(screen).button, "a")
        for _ in range(3):
            policy.learn(screen, policy.choose(screen), screen)
        self.assertEqual(policy.choose(screen).button, "wait")
        advanced = replace(screen, message="The page changed.")
        self.assertTrue(policy.learn(screen, policy.choose(screen), advanced))
        self.assertEqual(policy.choose(advanced).button, "wait")

    def test_accepting_starter_does_not_start_a_naming_session(self):
        policy = Policy()
        starter = Observation(mode="starter_preview", map_id=0x28, x=7, y=4)
        self.assertEqual(policy.choose(starter).button, "a")
        question = replace(starter, mode="yes_no", screen_text=("YES", "NO"),
                           message="Give a nickname?")
        self.assertEqual(policy.choose(question).button, "wait")
        self.assertEqual(policy.choose(question).button, "down")
        confirmation = policy.choose(replace(question, cursor=1))
        self.assertEqual(confirmation.button, "a")
        self.assertIn("species name", confirmation.reason_en)

    def test_move_choice_uses_pp_enemy_and_cursor(self):
        policy = Policy()
        screen = Observation(mode="battle_moves", battle_kind=2, enemy_name="Onix",
                             moves=(Move("Tackle", 20, 35), Move("Bubble", 10, 20),
                                    Move("Water Gun", 0, 40)))
        self.assertEqual(policy.choose(screen).button, "down")
        selected = policy.choose(replace(screen, cursor=1))
        self.assertEqual(selected.button, "a")
        self.assertIn("Bubble", selected.reason_en)
        self.assertIn("Bolhas", selected.reason_pt)
        self.assertEqual(policy.choose(replace(screen, enemy_name="Pidgey")).button, "a")

    def test_battle_inventory_and_forced_switch_use_active_slot_and_health(self):
        policy = Policy()
        battle = Observation(mode="battle_menu", cursor=0, battle_kind=2,
                             team=(TeamMember("Pidgey", 6, 14, 20), TeamMember("Squirtle", 8, 4, 28)),
                             active_slot=1, moves=(Move("Bubble", 12, 20),), inventory=("Potion",))
        self.assertEqual(policy.choose(battle).button, "down")
        self.assertIn("Potion", policy.choose(replace(battle, cursor=1)).reason_en)
        self.assertEqual(policy.choose(replace(battle, mode="battle_items")).button, "a")
        target = replace(battle, mode="battle_party")
        self.assertEqual(policy.choose(target).button, "down")
        recovered = replace(target, team=(battle.team[0], replace(battle.team[1], hp=24)))
        self.assertTrue(policy.learn(target, policy.choose(target), recovered))
        fainted = replace(recovered, cursor=1, team=(battle.team[0], replace(battle.team[1], hp=0)))
        self.assertEqual(policy.choose(fainted).button, "up")

    def test_boulder_badge_is_a_checkpoint_instead_of_discarding_progress(self):
        policy = Policy()
        screen = Observation(mode="overworld", map_id=0x36, badges=1)
        self.assertEqual(policy.choose(screen).button, "wait")
        self.assertIn("Insígnia", policy.choose(screen).goal_pt)
