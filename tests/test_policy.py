"""Exercise decisions against independent observation fixtures."""

from dataclasses import replace
import json
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from pocket_wayfinder.cut import BUBBLE_BEAM_TEACH_GOAL
from pocket_wayfinder.earth import EARTH_GOAL, VIRIDIAN_GYM, earth_plan
from pocket_wayfinder.fuchsia import FUCHSIA_GOAL, ROUTE_FIFTEEN, ROUTE_TWELVE
from pocket_wayfinder.league import LEAGUE_GOAL, VICTORY_SECOND, VICTORY_THIRD, victory_recovery_step
from pocket_wayfinder.model import DIRECTIONS, Move, Observation, TeamMember
from pocket_wayfinder.policy import HEAL, Destination, Policy
from pocket_wayfinder.topology import MapExit


class PolicyTests(TestCase):
    def test_victory_road_recovery_respects_the_blocked_passage(self):
        tiles = {(x, 1) for x in range(1, 24)} | {(23, y) for y in range(2, 8)} | {(4, 0), (5, 0)}

        def step(_room, x, y, direction, *, map_blocks):
            dx, dy = DIRECTIONS[direction]
            next_tile = (x + dx, y + dy)
            return next_tile if next_tile in tiles else None

        topology = SimpleNamespace(terrain_step=step, possible_exits=lambda _room: (
            MapExit(VICTORY_THIRD, 1, 1), MapExit(VICTORY_THIRD, 23, 7),
        ))
        northwest = Observation(map_id=VICTORY_SECOND, x=5, y=1, boulders=((6, 1),),
                                story_flags=("victory_road_2_switch_a",))
        self.assertEqual(victory_recovery_step(northwest, topology), "left")
        blocked_by_trainer = {(VICTORY_SECOND, 5, 1, "left"): 2}
        self.assertEqual(victory_recovery_step(northwest, topology, obstacles=blocked_by_trainer), "up")
        self.assertEqual(victory_recovery_step(replace(northwest, x=1), topology), "right")
        self.assertIsNone(victory_recovery_step(replace(northwest, boulders=()), topology))

    def test_strength_push_waits_for_the_animation_and_switch(self):
        policy = Policy(campaign=True, topology=SimpleNamespace())
        view = Observation(mode="overworld", map_id=VICTORY_THIRD, x=22, y=4,
                           boulders=((22, 3),), strength_active=True)
        with patch("pocket_wayfinder.policy.push_action", return_value="up"):
            push = policy._final_route_action(view, LEAGUE_GOAL)
            walk = policy._final_route_action(replace(view, x=23), LEAGUE_GOAL)
        waiting = policy._final_route_action(replace(view, boulders=((3, 5),)), LEAGUE_GOAL)
        self.assertEqual((push.button, push.hold_frames, push.settle_frames), ("up", 4, 88))
        self.assertEqual((walk.hold_frames, walk.settle_frames), (8, 14))
        self.assertEqual(waiting.button, "wait")

    def test_enters_the_route_gates_in_the_direction_of_travel(self):
        policy = Policy(campaign=True)
        north = Observation(mode="overworld", badges=15, map_id=ROUTE_TWELVE, x=11, y=15)
        east = replace(north, map_id=ROUTE_FIFTEEN, x=14, y=8)
        self.assertEqual(policy._walk(north, FUCHSIA_GOAL).button, "down")
        self.assertEqual(policy._walk(east, FUCHSIA_GOAL).button, "left")

    def test_leaves_the_teaching_roster_after_learning_strength(self):
        policy = Policy(campaign=True)
        moves = (Move("Cut", 30, 50), Move("Surf", 15, 95), Move("Strength", 15, 80))
        view = Observation(
            mode="dialogue", map_id=0x9B, badges=0x3F, team=(TeamMember("Blastoise", 47, 144, 144, moves),),
            inventory=("HM04", "Silph Scope", "Poké Flute"),
            story_flags=("ss_ticket_received", "hm01_received", "hm03_received", "hm04_received",
                         "gold_teeth_collected", "saffron_gates_open", "silph_giovanni_defeated"),
            screen_text=("BLASTOISE 47", "ABLE", "Use TM on which", "POKéMON?"),
        )
        self.assertEqual(policy.choose(view).button, "b")

    def test_returns_to_league_after_loss_and_registers_the_viridian_center(self):
        policy = Policy(campaign=True)
        moves = (Move("Cut", 30, 50), Move("Surf", 15, 95), Move("Strength", 15, 80))
        view = Observation(
            mode="overworld", map_id=8, badges=0xFF, team=(TeamMember("Blastoise", 56, 175, 175, moves),),
            inventory=("Silph Scope", "Poké Flute"),
            story_flags=("ss_ticket_received", "hm01_received", "hm03_received", "hm04_received"),
            last_blackout_map=8,
        )
        self.assertEqual(policy._goal(view), EARTH_GOAL)
        viridian = replace(view, map_id=1)
        self.assertEqual(policy._goal(viridian), HEAL)
        self.assertEqual(policy._goal(replace(viridian, last_blackout_map=1)), LEAGUE_GOAL)

    def test_leaves_viridian_gym_while_the_hiker_blocks_the_upper_aisle(self):
        blocked = Observation(mode="overworld", map_id=VIRIDIAN_GYM, x=10, y=4, viridian_aisle_blocked=True)
        self.assertTrue(all(exit.button == "down" for exit in earth_plan(blocked, None).exits))
        reentered = replace(blocked, viridian_aisle_blocked=False)
        self.assertTrue(earth_plan(reentered, None).contacts)

    def test_bubble_beam_replaces_water_gun_instead_of_another_weak_move(self):
        view = Observation(mode="learn_move", moves=(Move("Tail Whip", 2, 0), Move("Water Gun", 0, 40)),
                           cursor=1)
        self.assertEqual(Policy._replace_move(view, BUBBLE_BEAM_TEACH_GOAL).reason_en, "Replace Water Gun.")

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

    def test_campaign_exits_the_first_gym_after_earning_the_badge(self):
        screen = Observation(mode="overworld", map_id=0x36, x=4, y=12, badges=1,
                             team=(TeamMember("Squirtle", 13, 25, 30),))
        plan = Policy(campaign=True).choose(screen)
        self.assertEqual(plan.button, "down")
        self.assertIn("Mt. Moon", plan.goal_en)
        self.assertEqual(Policy().choose(screen).button, "wait")

    def test_campaign_waits_for_the_forest_entrance_coordinates_to_update(self):
        gate = Observation(mode="overworld", map_id=0x32, x=5, y=1,
                           team=(TeamMember("Squirtle", 13, 35, 37),), story_flags=("parcel_delivered",))
        policy = Policy(campaign=True)
        tentative = replace(gate, map_id=0x33, y=0)
        policy.learn(gate, policy.choose(gate), tentative)
        waiting = policy.choose(tentative)
        self.assertEqual(waiting.button, "wait")
        arrived = replace(tentative, x=16, y=46)
        policy.learn(tentative, waiting, arrived)
        self.assertNotEqual(policy.choose(arrived).button, "down")

    def test_campaign_fossil_landmarks_depend_on_observed_flags(self):
        screen = Observation(mode="overworld", map_id=0x3D, x=13, y=8, badges=1, facing="left",
                             team=(TeamMember("Wartortle", 17, 37, 40),))
        policy = Policy(campaign=True)
        self.assertIn("Challenge", policy.choose(screen).reason_en)
        guard_defeated = replace(screen, x=12, y=7, facing="up", story_flags=("fossil_guard_defeated",))
        self.assertIn("Dome Fossil", policy.choose(guard_defeated).reason_en)
        obtained = replace(guard_defeated, inventory=("Dome Fossil",))
        self.assertIn("Cerulean City", policy.choose(obtained).goal_en)

    def test_campaign_returns_through_the_cave_if_a_blackout_leaves_it_west(self):
        policy = Policy(campaign=True)
        west = Observation(mode="overworld", map_id=0x0F, x=18, y=6, badges=1,
                           team=(TeamMember("Wartortle", 26, 65, 65),), story_flags=("fossil_chosen",))
        self.assertEqual(policy.choose(west).button, "up")
        east = replace(west, x=88, y=10)
        self.assertEqual(policy.choose(east).button, "right")

    def test_campaign_prefers_a_neutral_move_against_misty(self):
        screen = Observation(mode="battle_moves", map_id=0x41, badges=1, battle_kind=2, enemy_name="Starmie",
                             team=(TeamMember("Wartortle", 24, 43, 62),),
                             moves=(Move("Water Gun", 18, 40), Move("Tackle", 30, 35)))
        policy = Policy(campaign=True)
        self.assertEqual(policy.choose(screen).button, "down")
        self.assertIn("Tackle", policy.choose(replace(screen, cursor=1)).reason_en)
        approach = replace(screen, mode="overworld", x=5, y=2, facing="left")
        self.assertIn("Challenge Misty", policy.choose(approach).reason_en)
        won = replace(screen, mode="overworld", badges=3)
        self.assertIn("Pokémon Center", policy.choose(won).goal_en)
        recovered = replace(won, team=(replace(won.team[0], hp=won.team[0].max_hp),))
        self.assertIn("Help Bill", policy.choose(recovered).goal_en)

    def test_campaign_helps_bill_in_the_observed_stage(self):
        policy = Policy(campaign=True)
        view = Observation(mode="overworld", map_id=0x58, x=6, y=6, facing="up", badges=3,
                           map_width=8, map_height=8, team=(TeamMember("Wartortle", 27, 62, 70),))
        self.assertEqual(policy.choose(view).reason_en, "Speak to Bill.")
        ready = replace(view, x=1, y=5, story_flags=("bill_separator_ready",))
        self.assertEqual(policy.choose(ready).reason_en, "Use the cell separator.")
        separated = replace(ready, story_flags=("bill_separator_ready", "bill_separator_used"))
        self.assertEqual(policy.choose(separated).button, "wait")
        restored = replace(separated, x=4, story_flags=(*separated.story_flags, "bill_met"))
        self.assertEqual(policy.choose(restored).reason_en, "Ask Bill for the ticket.")
        obtained = replace(restored, story_flags=(*restored.story_flags, "ss_ticket_received"))
        self.assertIn("S.S. Anne", policy.choose(obtained).goal_en)
        captain = replace(obtained, map_id=0x65, x=4, y=3)
        self.assertEqual(policy.choose(captain).reason_en, "Help the captain.")
        received = replace(captain, story_flags=(*captain.story_flags, "hm01_received"))
        self.assertIn("Return to Vermilion City", policy.choose(received).goal_en)
        in_town = replace(received, map_id=5, x=11, y=18)
        self.assertIn("Buy Poké Balls", policy.choose(in_town).goal_en)
        has_balls = replace(in_town, inventory=("Poké Ball",))
        self.assertIn("Catch an Oddish", policy.choose(has_balls).goal_en)

    def test_path_refuses_a_learned_warp_to_the_wrong_map(self):
        policy = Policy(campaign=True)
        view = Observation(mode="overworld", map_id=3, x=1, y=0, map_width=3, map_height=2)
        policy.transitions[(3, 1, 0, "down")] = (35, 0, 0)
        requested = Destination(1, 1, "down", warp_map=36)
        self.assertIn(policy._path_to(view, (requested,)), ("left", "right"))
        self.assertEqual(policy._path_to(view, (replace(requested, warp_map=35),)), "down")

    def test_recovers_a_land_route_after_a_blackout_and_a_moved_trainer(self):
        topology = SimpleNamespace(
            possible_exits=lambda *_: (),
            walkable_terrain=lambda _: frozenset({(0, 0), (1, 0), (2, 0), (3, 0)}),
            terrain_step=lambda _, x, y, direction: (x + 1, y) if direction == "right" else None,
        )
        view = Observation(mode="overworld", map_id=24, x=0, y=0, badges=3, map_width=4, map_height=1)
        policy = Policy(campaign=True, topology=topology)
        policy.transitions[(24, 1, 0, "right")] = (4, 3, 6)
        policy.obstacles[(24, 2, 0, "right")] = 3
        self.assertEqual(policy._path_to(view, (Destination(3, 0),)), "right")

    def test_surf_path_cannot_dismount_then_walk_back_onto_water(self):
        topology = SimpleNamespace(
            possible_exits=lambda *_: (),
            walkable_terrain=lambda _: frozenset({(1, 1), (3, 1)}),
            surfable_terrain=lambda _: frozenset({(0, 1), (0, 2), (1, 2), (2, 2), (2, 1)}),
            terrain_step=lambda *_: None,
        )
        view = Observation(mode="overworld", map_id=32, x=0, y=1, badges=16 | 2,
                           map_width=4, map_height=3, surfing=True)
        policy = Policy(campaign=True, topology=topology)
        self.assertEqual(policy._path_to(view, (Destination(3, 1),)), "down")

    def test_field_move_opens_a_route_even_after_the_tree_blocked_it(self):
        topology = SimpleNamespace(
            possible_exits=lambda *_: (),
            walkable_terrain=lambda _: frozenset({(0, 0), (0, 2)}),
            terrain_step=lambda *_: None,
        )
        policy = Policy(campaign=True, topology=topology)
        view = Observation(mode="overworld", map_id=6, x=0, y=0, facing="up", badges=3, map_width=1, map_height=3)
        goal = (Destination(0, 2),)
        decision = policy._movement(view, ("Travel", "Viajar"), "down")
        policy.learn(view, decision, replace(view, facing="down"))
        self.assertEqual(policy.obstacles[(6, 0, 0, "down")], 0)
        policy.obstacles[(6, 0, 0, "down")] = 4
        self.assertIsNone(policy._path_to(view, goal))
        cleared = replace(view, terrain_changes=((0, 1, True),))
        self.assertEqual(policy._path_to(cleared, goal), "down")

    def test_campaign_move_ranking_uses_effectiveness_and_accuracy(self):
        policy = Policy(campaign=True)
        resistant = Move("Water Gun", 20, 40, effectiveness=0.5, stab=True, type_id=21)
        effective = Move("Bite", 20, 60, effectiveness=1, accuracy=0.99, type_id=0)
        view = Observation(mode="battle_moves", map_id=0x41, badges=1,
                           moves=(resistant, effective), cursor=1, enemy_name="Starmie")
        self.assertEqual(policy.choose(view).reason_en, "Use Bite.")

    def test_switch_confirmation_survives_labels_with_underlying_dialogue(self):
        policy = Policy(campaign=True)
        policy.unchanged = 6
        view = Observation(mode="battle_party", battle_kind=2, badges=3, cursor=0,
                           screen_text=("WARTORTLE", "ODDISH", "SWITCH", "Choose a P STATS", "CANCEL"))
        self.assertEqual(policy.choose(view).reason_en, "Confirm the switch.")
        self.assertEqual(policy.choose(view).button, "a")

    def test_move_learning_replaces_a_support_move_before_damaging_moves(self):
        screen = Observation(mode="learn_move", map_id=0x3D, cursor=0, badges=1,
                             moves=(Move("Tackle", 35, 35), Move("Tail Whip", 30, 0),
                                    Move("Bubble", 0, 20), Move("Water Gun", 20, 40)))
        policy = Policy(campaign=True)
        self.assertEqual(policy.choose(screen).button, "down")
        replacement = policy.choose(replace(screen, cursor=1))
        self.assertEqual(replacement.button, "a")
        self.assertIn("Tail Whip", replacement.reason_en)

    def test_campaign_rests_before_the_cave_and_saves_pp_for_trainers(self):
        policy = Policy(campaign=True)
        entry = Observation(mode="overworld", map_id=0x0F, x=11, y=6, badges=1,
                            team=(TeamMember("Wartortle", 20, 41, 50),))
        self.assertIn("Rest", policy.choose(entry).goal_en)
        wild = replace(entry, mode="battle_menu", map_id=0x3B, battle_kind=1, cursor=3,
                       moves=(Move("Tackle", 12, 35),))
        self.assertIn("Save the team's", policy.choose(wild).reason_en)
        trainer = replace(wild, battle_kind=2, cursor=0)
        self.assertIn("move list", policy.choose(trainer).reason_en)
