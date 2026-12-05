"""Exercise emulator observation and I/O boundaries without a cartridge."""

from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from pocket_wayfinder.emulator import Emulator, _screen_tiles


def game_text(value: str) -> bytes:
    glyphs = {" ": 0x7F, "/": 0xF3, "!": 0xE7}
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
    emulator._move_powers = bytes((12, 27))
    emulator._item_names = ("", "Potion")
    return emulator


class EmulatorTests(unittest.TestCase):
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
