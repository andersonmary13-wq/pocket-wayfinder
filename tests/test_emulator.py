"""Exercise emulator observation and I/O boundaries without a cartridge."""

from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from pocket_wayfinder.emulator import Emulator, _rom_machine_compatible, _rom_moves, _rom_type_multipliers, _screen_tiles


def game_text(value: str) -> bytes:
    glyphs = {" ": 0x7F, "/": 0xF3, "!": 0xE7, "-": 0xE3, "×": 0xF1}
    for first, alphabet in (
        (0x80, "ABCDEFGHIJKLMNOPQRSTUVWXYZ"), (0xA0, "abcdefghijklmnopqrstuvwxyz"), (0xF6, "0123456789")
    ):
        glyphs.update({letter: first + index for index, letter in enumerate(alphabet)})
    return bytes(glyphs[letter] for letter in value)


def put_text(memory: bytearray, row: int, column: int, value: str) -> None:
    start = 0x9800 + 32 * row + column
    data = game_text(value)
    memory[start:start + len(data)] = data


def emulator_with_test_screen() -> Emulator:
    emulator = Emulator.__new__(Emulator)
    memory = bytearray(0x10000)
    memory[0xFF40] = 0x80
    memory[0xD368:0xD36A] = b"\x09\x0a"
    memory[0xD35E] = 2
    memory[0xD361:0xD363] = b"\x04\x07"
    memory[0xCFC4] = 1
    emulator._pyboy = SimpleNamespace(
        memory=memory,
        screen=SimpleNamespace(tilemap_position_list=[[0, 0, 0, 0]] * 144),
    )
    emulator._move_names = ("", "Test move", "Other move")
    emulator._move_data = ((12, 0, 1.0), (27, 0, 1.0))
    emulator._type_multipliers = {}
    emulator._cut_compatible = frozenset()
    emulator._dig_compatible = frozenset()
    emulator._bubble_beam_compatible = frozenset()
    emulator._surf_compatible = frozenset()
    emulator._strength_compatible = frozenset()
    emulator._item_names = ("", "Potion")
    emulator.topology = Mock()
    emulator.topology.dimensions.return_value = (0, 0)
    return emulator


class EmulatorTests(unittest.TestCase):
    def test_victory_road_rocks_use_the_first_sprite_record_for_identification(self):
        memory = bytearray(0x10000)
        memory[0xD4E1] = 7
        for slot, x, y in ((5, 5, 15), (6, 14, 2), (7, 2, 10)):
            memory[0xC100 + 16 * slot] = 0x3F
            memory[0xC204 + 16 * slot] = y + 4
            memory[0xC205 + 16 * slot] = x + 4
        self.assertEqual(Emulator._boulder_positions(memory, 0x6C, 20, 18, False),
                         ((5, 15), (14, 2), (2, 10)))

    def test_early_dialogue_distinguishes_transition_and_empty_message_box(self):
        emulator = emulator_with_test_screen()
        memory = emulator._pyboy.memory
        self.assertEqual(emulator.observe().mode, "transition")
        for row, corners in ((12, (0x79, 0x7B)), (17, (0x7D, 0x7E))):
            memory[0x9800 + 32 * row] = corners[0]
            memory[0x9800 + 32 * row + 19] = corners[1]
        view = emulator.observe()
        self.assertEqual((view.mode, view.message), ("dialogue", ""))

    def test_starter_inspection_is_a_separate_mode_in_the_lab(self):
        emulator = emulator_with_test_screen()
        memory = emulator._pyboy.memory
        memory[0xD35E] = 0x28
        for row, corners in ((0, (0x63, 0x65)), (17, (0x6C, 0x6E))):
            memory[0x9800 + 32 * row] = corners[0]
            memory[0x9800 + 32 * row + 19] = corners[1]
        put_text(memory, 2, 9, "TEST NAME")
        self.assertEqual(emulator.observe().mode, "starter_preview")
        memory[0xD35E] = 2
        self.assertEqual(emulator.observe().mode, "menu")

    def test_dialogue_is_cleared_when_its_visible_box_changes(self):
        emulator = emulator_with_test_screen()
        memory = emulator._pyboy.memory
        for row, corners in ((12, (0x79, 0x7B)), (17, (0x7D, 0x7E))):
            memory[0x9800 + 32 * row] = corners[0]
            memory[0x9800 + 32 * row + 19] = corners[1]
        put_text(memory, 14, 1, "A test message")
        put_text(memory, 16, 1, "ends here!")
        before = emulator.observe()
        self.assertEqual(before.position, (2, 7, 4))
        self.assertEqual(before.mode, "dialogue")
        self.assertEqual(before.message, "A test message ends here!")
        memory[0x9800 + 32 * 12] = 0
        after = emulator.observe()
        self.assertEqual(after.message, "")
        self.assertNotEqual(after.mode, "dialogue")

    def test_battle_menu_and_move_cursor_are_zero_based(self):
        emulator = emulator_with_test_screen()
        memory = emulator._pyboy.memory
        memory[0xD057] = 2
        memory[0xD01C:0xD020] = bytes((1, 2, 0, 0))
        memory[0xD02D:0xD031] = bytes((0b11000101, 3, 0, 0))
        memory[0xD06D] = 0x21
        put_text(memory, 14, 10, "FIGHT")
        put_text(memory, 14, 16, "PKMN")
        put_text(memory, 16, 10, "ITEM")
        put_text(memory, 16, 16, "RUN")
        memory[0x9800 + 16 * 32 + 15] = 0xED
        menu = emulator.observe()
        self.assertEqual((menu.mode, menu.cursor, menu.battle_kind), ("battle_menu", 3, 2))
        self.assertEqual([(move.pp, move.power) for move in menu.moves], [(5, 12), (0, 27)])
        memory[0x9800:0x9C00] = bytes(0x400)
        put_text(memory, 14, 1, "TYPE/")
        memory[0xCC26] = 2
        moves = emulator.observe()
        self.assertEqual((moves.mode, moves.cursor), ("battle_moves", 1))

        memory[0x9800:0x9C00] = bytes(0x400)
        memory[0x9800 + 32 * 12 + 10] = 0x7D
        put_text(memory, 13, 6, "TEST MOVE")
        put_text(memory, 14, 6, "OTHER MOVE")
        put_text(memory, 11, 1, "disabled!")
        self.assertEqual(emulator.observe().mode, "battle_moves")

    def test_safari_battle_uses_its_own_cursor_positions_and_never_borrows_party_moves(self):
        emulator = emulator_with_test_screen()
        memory = emulator._pyboy.memory
        memory[0xD057] = 1
        memory[0xD05A] = 2
        memory[0xD01C:0xD020] = bytes((1, 2, 0, 0))
        for row, corners in ((12, (0x79, 0x7B)), (17, (0x7D, 0x7E))):
            memory[0x9800 + 32 * row] = corners[0]
            memory[0x9800 + 32 * row + 19] = corners[1]
        put_text(memory, 14, 2, "BALL×30")
        put_text(memory, 14, 14, "BAIT")
        put_text(memory, 16, 2, "THROW ROCK")
        put_text(memory, 16, 14, "RUN")
        for cursor, (column, row) in enumerate(((1, 14), (1, 16), (13, 14), (13, 16))):
            cursor_offset = 0x9800 + 32 * row + column
            memory[cursor_offset] = 0xED
            view = emulator.observe()
            self.assertEqual((view.mode, view.cursor, view.moves), ("safari_battle", cursor, ()))
            memory[cursor_offset] = 0
        memory[0xD05A] = 0
        self.assertEqual(emulator.observe().mode, "battle_dialogue")
        memory[0xD05A] = 2
        put_text(memory, 14, 2, "Wild foe")
        self.assertEqual(emulator.observe().mode, "battle_dialogue")

    def test_disabled_panel_with_altered_corner_uses_complete_move_list(self):
        emulator = emulator_with_test_screen()
        memory = emulator._pyboy.memory
        memory[0xD057] = 1
        memory[0xD01C:0xD020] = bytes((1, 2, 0, 0))
        memory[0xD06D] = 0x21
        memory[0xCC26] = 2
        memory[0x9800 + 32 * 12 + 10] = 0x7E
        put_text(memory, 10, 1, "disabled!")
        for row, text in enumerate(("TEST MOVE", "OTHER MOVE", "-", "-"), 13):
            put_text(memory, row, 6, text)
        view = emulator.observe()
        self.assertEqual((view.mode, view.cursor), ("battle_moves", 1))
        self.assertEqual(view.moves[1].pp, 0)

        memory[0x9800:0x9C00] = bytes(0x400)
        for row, corners in ((12, (0x79, 0x7B)), (17, (0x7D, 0x7E))):
            memory[0x9800 + 32 * row] = corners[0]
            memory[0x9800 + 32 * row + 19] = corners[1]
        put_text(memory, 10, 1, "disabled!")
        put_text(memory, 14, 1, "Test move is")
        put_text(memory, 16, 1, "disabled!")
        view = emulator.observe()
        self.assertEqual((view.mode, view.message), ("battle_dialogue", "Test move is disabled!"))

    def test_party_observation_reads_current_hp_and_event_bits(self):
        emulator = emulator_with_test_screen()
        memory = emulator._pyboy.memory
        memory[0xCFC4] = 0
        memory[0xD163] = 1
        memory[0xD16C:0xD16E] = bytes((0, 12))
        memory[0xD18C:0xD18F] = bytes((5, 0, 20))
        nickname = game_text("TEST") + b"\x50"
        memory[0xD2B5:0xD2B5 + len(nickname)] = nickname
        memory[0xD356] = 1
        memory[0xD747 + 4] = 0x24
        memory[0xD747 + 7] = 0x01
        memory[0xD747 + 14] = 0x80
        observed = emulator.observe()
        member, = observed.team
        self.assertEqual((member.name, member.hp, member.max_hp, member.level), ("Test", 12, 20, 5))
        self.assertEqual(observed.mode, "overworld")
        self.assertEqual(observed.badges, 1)
        self.assertEqual(
            set(observed.story_flags),
            {"starter_received", "pokedex_received", "parcel_delivered", "brock_defeated"},
        )

    def test_battle_hud_does_not_look_like_the_party_menu(self):
        emulator = emulator_with_test_screen()
        memory = emulator._pyboy.memory
        memory[0xD057] = 2
        memory[0xD163] = 1
        memory[0xD2B5:0xD2BA] = game_text("TEST") + b"\x50"
        put_text(memory, 7, 10, "TEST")
        put_text(memory, 10, 12, "12/20")
        self.assertEqual(emulator.observe().mode, "battle_dialogue")

        memory[0x9800:0x9C00] = bytes(0x400)
        put_text(memory, 0, 3, "TEST")
        put_text(memory, 1, 12, "12/20")
        self.assertEqual(emulator.observe().mode, "battle_party")

    def test_observes_map_dimensions_and_moon_cerulean_progress_bits(self):
        emulator = emulator_with_test_screen()
        memory = emulator._pyboy.memory
        memory[0xD35E] = 0x3D
        # The loaded map ID may change before the WRAM header is copied.
        memory[0xD368:0xD36A] = bytes((4, 4))
        emulator.topology.dimensions.return_value = (40, 36)
        for bit in (0x098, 0x0BF, 0x55B, 0x55C, 0x55E, 0x579, 0x57F):
            memory[0xD747 + bit // 8] |= 1 << (bit % 8)
        view = emulator.observe()
        emulator.topology.dimensions.assert_called_once_with(0x3D)
        self.assertEqual((view.map_name, view.map_width, view.map_height), ("Mt. Moon B2F", 40, 36))
        self.assertEqual(
            set(view.story_flags),
            {"cerulean_rival_defeated", "misty_defeated", "bill_separator_used", "ss_ticket_received", "bill_separator_ready",
             "fossil_guard_defeated", "fossil_chosen"},
        )

    def test_ship_progress_distinguishes_rival_win_hm_and_departure(self):
        emulator = emulator_with_test_screen()
        memory = emulator._pyboy.memory
        memory[0xD35E] = 0x65
        memory[0xD665] = 2
        self.assertEqual(emulator.observe().map_name, "S.S. Anne captain's room")
        self.assertNotIn("ship_rival_defeated", emulator.observe().story_flags)
        memory[0xD665] = 3
        self.assertEqual(emulator.observe().story_flags, ("ship_rival_defeated",))
        memory[0xD665] = 4
        memory[0xD747 + 0x5E0 // 8] = 1
        self.assertEqual(set(emulator.observe().story_flags), {"ship_rival_defeated", "hm01_received"})
        memory[0xD747 + 0x5E2 // 8] |= 1 << (0x5E2 % 8)
        self.assertIn("ship_departed", emulator.observe().story_flags)

    def test_gym_locks_and_rocket_progress_are_independent_game_events(self):
        emulator = emulator_with_test_screen()
        memory = emulator._pyboy.memory
        for bit in (0x161, 0x167, 0x1A9, 0x1B9, 0x677, 0x6A6, 0x6A7):
            memory[0xD747 + bit // 8] |= 1 << (bit % 8)
        self.assertEqual(set(emulator.observe().story_flags), {
            "surge_first_lock_open", "surge_defeated", "erika_defeated",
            "rocket_hideout_found", "rocket_hideout_entered",
            "rocket_lift_key_dropped", "rocket_giovanni_defeated",
        })
        memory[0xD747 + 0x160 // 8] |= 1 << (0x160 % 8)
        memory[0xD747 + 0x161 // 8] &= ~(1 << (0x161 % 8))
        memory[0xD747 + 0x6A5 // 8] |= 1 << (0x6A5 % 8)
        view = emulator.observe()
        self.assertIn("surge_second_lock_open", view.story_flags)
        self.assertIn("rocket_guard_door_open", view.story_flags)
        self.assertNotIn("surge_first_lock_open", view.story_flags)

    def test_tower_rescue_and_flute_remain_separate_from_rocket_victories(self):
        emulator = emulator_with_test_screen()
        memory = emulator._pyboy.memory
        memory[0xD35E] = 0x94
        events = (
            (0x111, "tower_rocket_1_defeated"),
            (0x112, "tower_rocket_2_defeated"),
            (0x113, "tower_rocket_3_defeated"),
            (0x117, "fuji_rescued"),
            (0x128, "poke_flute_received"),
        )
        observed = set()
        for bit, flag in events:
            memory[0xD747 + bit // 8] |= 1 << (bit % 8)
            observed.add(flag)
            self.assertEqual(set(emulator.observe().story_flags), observed)
        self.assertEqual(emulator.observe().map_name, "Pokémon Tower 7F")

    def test_tower_item_toggle_and_victory_road_boulder_event_are_independent(self):
        emulator = emulator_with_test_screen()
        memory = emulator._pyboy.memory
        memory[0xD5AD] = 0xA0
        memory[0xD747 + 0x661 // 8] = 0x02
        self.assertEqual(emulator.observe().story_flags, ())
        memory[0xD5AD] |= 0x40
        self.assertEqual(emulator.observe().story_flags, ("tower_rare_candy_collected",))
        memory[0xD747 + 0x666 // 8] |= 0x40
        self.assertEqual(set(emulator.observe().story_flags), {
            "tower_rare_candy_collected", "victory_road_boulder_dropped",
        })

    def test_game_corner_guard_toggle_and_hideout_guards_advance_independently(self):
        emulator = emulator_with_test_screen()
        memory = emulator._pyboy.memory
        memory[0xD5AE] = 0x20
        self.assertNotIn("game_corner_guard_defeated", emulator.observe().story_flags)
        memory[0xD5AE] |= 0x40
        self.assertIn("game_corner_guard_defeated", emulator.observe().story_flags)
        self.assertNotIn("rocket_hideout_found", emulator.observe().story_flags)
        events = (
            (0x675, "rocket_b1f_lift_guard_defeated"),
            (0x6A2, "rocket_b4f_guard_0_defeated"),
            (0x6A3, "rocket_b4f_guard_1_defeated"),
        )
        observed = {"game_corner_guard_defeated"}
        for bit, flag in events:
            memory[0xD747 + bit // 8] |= 1 << (bit % 8)
            observed.add(flag)
            self.assertEqual(set(emulator.observe().story_flags), observed)

    def test_safari_rewards_and_snorlax_completion_are_independent(self):
        emulator = emulator_with_test_screen()
        memory = emulator._pyboy.memory
        memory[0xD35E] = 0xDE
        memory[0xD5BF] = 0x28
        memory[0xD747 + 0x48E // 8] = 1 << (0x48E % 8)
        self.assertEqual(emulator.observe().story_flags, ())
        self.assertEqual(emulator.observe().map_name, "Safari Zone secret house")

        memory[0xD5BF] |= 0x10
        events = (
            (0x880, "hm03_received"),
            (0x239, "gold_teeth_delivered"),
            (0x238, "hm04_received"),
            (0x48F, "route12_snorlax_cleared"),
        )
        observed = {"gold_teeth_collected"}
        self.assertEqual(set(emulator.observe().story_flags), observed)
        for bit, flag in events:
            memory[0xD747 + bit // 8] |= 1 << (bit % 8)
            observed.add(flag)
            self.assertEqual(set(emulator.observe().story_flags), observed)

    def test_mansion_switch_key_and_blaine_gate_events_are_separate(self):
        emulator = emulator_with_test_screen()
        memory = emulator._pyboy.memory
        memory[0xD35E] = 0xD8
        memory[0xD5BE] = 0x0A
        memory[0xD747 + 0x2A8 // 8] = 1
        self.assertEqual(emulator.observe().story_flags, ())
        self.assertEqual(emulator.observe().map_name, "Pokémon Mansion B1F")
        memory[0xD5BE] |= 0x04
        observed = {"secret_key_collected"}
        self.assertEqual(set(emulator.observe().story_flags), observed)
        events = ((0x278, "mansion_switch_on"), (0x299, "blaine_defeated"), *(
            (0x2A8 + number, f"cinnabar_gate_{number}_open") for number in range(1, 7)
        ))
        for bit, flag in events:
            memory[0xD747 + bit // 8] |= 1 << (bit % 8)
            observed.add(flag)
            self.assertEqual(set(emulator.observe().story_flags), observed)
        memory[0xD747 + 0x278 // 8] &= 0xFE
        self.assertNotIn("mansion_switch_on", emulator.observe().story_flags)

    def test_saffron_gate_silph_and_sabrina_events_do_not_overlap(self):
        emulator = emulator_with_test_screen()
        memory = emulator._pyboy.memory
        memory[0xD35E] = 0xEB
        memory[0xD728] = 0xA1
        self.assertEqual(emulator.observe().story_flags, ())
        self.assertEqual(emulator.observe().map_name, "Silph Co. 11F")
        memory[0xD728] |= 0x40
        observed = {"saffron_gates_open"}
        self.assertEqual(set(emulator.observe().story_flags), observed)
        events = (
            (0x708, "silph_3f_door_1_open"), (0x709, "silph_3f_door_2_open"),
            (0x740, "silph_rival_defeated"), (0x788, "silph_11f_door_open"),
            (0x78D, "silph_president_reward_received"), (0x78F, "silph_giovanni_defeated"),
            (0x361, "sabrina_defeated"),
        )
        for bit, flag in events:
            memory[0xD747 + bit // 8] |= 1 << (bit % 8)
            observed.add(flag)
            self.assertEqual(set(emulator.observe().story_flags), observed)

    def test_safari_step_budget_is_big_endian_and_valid_only_during_admission(self):
        emulator = emulator_with_test_screen()
        memory = emulator._pyboy.memory
        memory[0xD70D] = 1
        memory[0xD70E] = 246
        self.assertIsNone(emulator.observe().safari_steps_remaining)
        byte = 0xD747 + 0x24F // 8
        memory[byte] = 0x80
        observation = emulator.observe()
        self.assertIn("safari_active", observation.story_flags)
        self.assertEqual(observation.safari_steps_remaining, 502)
        memory[0xD70D] = memory[0xD70E] = 0
        self.assertEqual(emulator.observe().safari_steps_remaining, 0)
        memory[byte] = 0x40
        self.assertIsNone(emulator.observe().safari_steps_remaining)
        self.assertNotIn("safari_active", emulator.observe().story_flags)

    def test_machine_compatibility_uses_species_identity_and_the_correct_machine_bit(self):
        rom = bytearray(0x41100)
        rom[0x41024:0x41028] = bytes((5, 0, 151, 8))
        rom[0x383DE + 4 * 28 + 26] = 0x14
        rom[0x383DE + 7 * 28 + 26] = 0x28
        rom[0x383DE + 7 * 28 + 23] = 0x08
        rom[0x425B + 26] = 0x24
        self.assertEqual(_rom_machine_compatible(rom, 50), frozenset({1, 3}))
        self.assertEqual(_rom_machine_compatible(rom, 27), frozenset({4}))
        self.assertEqual(_rom_machine_compatible(rom, 52), frozenset({1}))
        self.assertEqual(_rom_machine_compatible(rom, 53), frozenset({3, 4}))

        emulator = emulator_with_test_screen()
        emulator._cut_compatible = _rom_machine_compatible(rom, 50)
        emulator._dig_compatible = _rom_machine_compatible(rom, 27)
        emulator._surf_compatible = _rom_machine_compatible(rom, 52)
        emulator._strength_compatible = _rom_machine_compatible(rom, 53)
        memory = emulator._pyboy.memory
        memory[0xD163] = 2
        memory[0xD16B] = 1
        memory[0xD197] = 4
        team = emulator.observe().team
        self.assertEqual([member.can_learn_cut for member in team], [True, False])
        self.assertEqual([member.can_learn_dig for member in team], [False, True])
        self.assertEqual([member.can_learn_surf for member in team], [True, False])
        self.assertEqual([member.can_learn_strength for member in team], [False, True])

    def test_surfing_and_strength_are_independent_field_states(self):
        emulator = emulator_with_test_screen()
        memory = emulator._pyboy.memory
        for movement, status, expected in (
            (0, 0x02, (False, False)),
            (1, 0x01, (False, True)),
            (2, 0x02, (True, False)),
            (2, 0x03, (True, True)),
        ):
            memory[0xD700] = movement
            memory[0xD728] = status
            view = emulator.observe()
            self.assertEqual((view.surfing, view.strength_active), expected)
        memory[0xD368] = 0
        view = emulator.observe()
        self.assertFalse(view.surfing)
        self.assertFalse(view.strength_active)

    def test_battle_status_uses_the_active_and_opposing_structs(self):
        emulator = emulator_with_test_screen()
        memory = emulator._pyboy.memory
        memory[0xD163] = 2
        memory[0xD16F] = 0x40
        memory[0xD19B] = 0x08
        memory[0xD057] = 2
        memory[0xCC2F] = 1
        memory[0xD022] = 16
        memory[0xD018] = 0x03
        memory[0xCFE9] = 0x10

        view = emulator.observe()
        self.assertEqual([member.status for member in view.team], [0x40, 0x03])
        self.assertEqual(view.enemy_status, 0x10)
        memory[0xD057] = 0
        view = emulator.observe()
        self.assertEqual([member.status for member in view.team], [0x40, 0x08])
        self.assertEqual(view.enemy_status, 0)

    def test_current_collision_uses_loaded_blocks_and_is_hidden_during_transitions(self):
        emulator = emulator_with_test_screen()
        memory = emulator._pyboy.memory
        memory[0xCFC4] = 0
        memory[0xD368:0xD36C] = bytes((2, 2, 0xE4, 0x51))
        memory[0xD361:0xD363] = bytes((1, 1))
        memory[0xC109] = 12  # Facing right.
        memory[0xC703:0xC705] = bytes((12, 34))
        memory[0xC70B:0xC70D] = bytes((56, 78))
        emulator.topology.dimensions.return_value = (4, 4)
        emulator.topology.matches_layout.return_value = True
        emulator.topology.terrain_tile.return_value = 0x3D
        emulator.topology.terrain_changes.return_value = ((2, 1, True),)
        view = emulator.observe()
        self.assertTrue(view.cuttable_ahead)
        self.assertEqual(view.terrain_changes, ((2, 1, True),))
        emulator.topology.matches_layout.assert_called_once_with(2, 0, 0x51E4)
        emulator.topology.terrain_tile.assert_called_once_with(2, bytes((12, 34, 56, 78)), 2, 1)

        memory[0xD362] = 4
        view = emulator.observe()
        self.assertEqual(view.mode, "transition")
        self.assertFalse(view.cuttable_ahead)
        self.assertEqual(view.terrain_changes, ())
        self.assertEqual(emulator.topology.terrain_tile.call_count, 1)

    def test_last_outdoor_map_is_read_from_the_interior_warp_state(self):
        emulator = emulator_with_test_screen()
        memory = emulator._pyboy.memory
        memory[0xD35E] = 0x58
        memory[0xD365] = 0x24
        self.assertEqual(emulator.observe().last_outdoor, 0x24)
        memory[0xD368:0xD36A] = bytes(2)
        self.assertIsNone(emulator.observe().last_outdoor)

    def test_new_map_with_old_out_of_bounds_coordinates_remains_a_transition(self):
        emulator = emulator_with_test_screen()
        memory = emulator._pyboy.memory
        memory[0xD35E] = 0x28
        memory[0xCFC4] = 0
        memory[0xD362] = 12
        emulator.topology.dimensions.return_value = (10, 12)
        self.assertEqual(emulator.observe().mode, "transition")
        memory[0xD362] = 5
        self.assertEqual(emulator.observe().mode, "overworld")

    def test_simulated_hall_of_fame_requires_the_post_credits_marker_and_entry(self):
        emulator = emulator_with_test_screen()
        memory = emulator._pyboy.memory
        memory[0xD35E] = 0x76
        memory[0xD747 + 0x901 // 8] |= 1 << (0x901 % 8)
        self.assertIn("champion_defeated", emulator.observe().story_flags)
        self.assertNotIn("hall_of_fame", emulator.observe().story_flags)
        memory[0xD5A2] = 1
        self.assertNotIn("hall_of_fame", emulator.observe().story_flags)
        memory[0xD734] = 1
        self.assertIn("hall_of_fame", emulator.observe().story_flags)
        memory[0xD5A2] = 0
        self.assertNotIn("hall_of_fame", emulator.observe().story_flags)

    def test_move_replacement_menu_uses_party_moves_and_zero_based_cursor(self):
        emulator = emulator_with_test_screen()
        memory = emulator._pyboy.memory
        names = ("One", "Two", "Three", "Four")
        emulator._move_names = ("", *names)
        emulator._move_data = tuple((power, 0, 1.0) for power in (10, 20, 30, 40))
        memory[0xD163] = 1
        memory[0xD173:0xD177] = bytes((1, 2, 3, 4))
        memory[0xD188:0xD18C] = bytes((17, 18, 19, 20))
        memory[0xCC26] = 2
        for row, corners in ((7, (0x79, 0x7B)), (12, (0x7D, 0x7E))):
            memory[0x9800 + 32 * row + 4] = corners[0]
            memory[0x9800 + 32 * row + 19] = corners[1]
        for row, name in enumerate(names, 8):
            put_text(memory, row, 6, name)
        view = emulator.observe()
        self.assertEqual((view.mode, view.cursor), ("learn_move", 2))
        self.assertEqual(view.moves, view.team[0].moves)
        self.assertEqual([(move.name, move.pp) for move in view.moves], list(zip(names, (17, 18, 19, 20))))

    def test_technical_and_hidden_machine_items_have_their_cartridge_numbers(self):
        emulator = emulator_with_test_screen()
        memory = emulator._pyboy.memory
        memory[0xD31D:0xD326] = bytes((4, 0x01, 3, 0xC4, 1, 0xC8, 1, 0xFA, 1))
        self.assertEqual(emulator.observe().inventory, ("Potion", "HM01", "HM05", "TM50"))

    def test_move_records_read_base_accuracy_and_terminate_the_type_table(self):
        rom = bytearray(0x3E480)
        rom[0x38000:0x38006] = bytes((1, 0x10, 65, 0x12, 230, 15))
        rom[0x3E474:0x3E47E] = bytes((0x12, 7, 20, 0x12, 8, 5, 0x12, 9, 0, 0xFF))
        self.assertEqual(_rom_moves(rom)[0], (65, 0x12, 230 / 256))
        self.assertEqual(_rom_type_multipliers(rom), {(0x12, 7): 2.0, (0x12, 8): 0.5, (0x12, 9): 0.0})

    def test_active_battle_moves_observe_stab_dual_types_and_immunity(self):
        emulator = emulator_with_test_screen()
        memory = emulator._pyboy.memory
        emulator._move_data = ((12, 7, 191 / 256), (27, 8, 255 / 256))
        emulator._type_multipliers = {(7, 10): 2.0, (7, 11): 2.0, (8, 10): 0.0}
        memory[0xD057] = 2
        memory[0xD019:0xD01B] = bytes((7, 7))
        memory[0xCFEA:0xCFEC] = bytes((10, 11))
        memory[0xD01C:0xD020] = bytes((1, 2, 0, 0))
        memory[0xD02D:0xD031] = bytes((8, 9, 0, 0))
        first, second = emulator.observe().moves
        self.assertEqual((first.type_id, first.effectiveness, first.accuracy, first.stab), (7, 4.0, 191 / 256, True))
        self.assertEqual((second.type_id, second.effectiveness, second.accuracy, second.stab), (8, 0.0, 255 / 256, False))
        memory[0xCFEB] = 10
        self.assertEqual(emulator.observe().moves[0].effectiveness, 2.0)

    def test_tile_sampling_wraps_scrolled_background_and_uses_window(self):
        emulator = emulator_with_test_screen()
        pyboy = emulator._pyboy
        memory = pyboy.memory
        memory[0xFF40] = 0xE0
        pyboy.screen.tilemap_position_list = [[248, 248, 8, 8]] * 144
        memory[0x9800 + 31 * 32 + 31] = 0x81
        memory[0x9800 + 31 * 32] = 0x82
        memory[0x9C00] = 0x83
        visible = _screen_tiles(pyboy)
        self.assertEqual(visible[0][:2], bytes((0x81, 0x82)))
        self.assertEqual(visible[1][1], 0x83)

    def test_sound_excludes_unused_bytes_and_press_uses_public_button_api(self):
        emulator = Emulator.__new__(Emulator)
        emulator._pyboy = Mock()
        emulator._pyboy.sound = SimpleNamespace(
            raw_buffer=memoryview(bytes((128, 7, 254, 2, 99, 99))).cast("b"),
            raw_buffer_head=4,
        )
        self.assertEqual(emulator.audio(), bytes((128, 7, 254, 2)))
        emulator.press("a", 3)
        emulator.press("wait", 1)
        emulator._pyboy.button.assert_called_once_with("a", delay=3)
        emulator.close()
        emulator._pyboy.stop.assert_called_once_with(save=False)


if __name__ == "__main__":
    unittest.main()
