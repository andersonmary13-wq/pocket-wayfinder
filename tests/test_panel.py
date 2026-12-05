from dataclasses import replace
import unittest

from PIL import Image

from pocket_wayfinder.model import Decision, Move, Observation, TeamMember
from pocket_wayfinder.panel import FRAME_SIZE, GAME_ORIGIN, GAME_SIZE, Panel
from pocket_wayfinder.translation import Translator


class PanelTests(unittest.TestCase):
    def setUp(self) -> None:
        self.panel = Panel()
        self.addCleanup(lambda: self.panel.close())
        self.game = bytes((19, 135, 77, 255)) * (GAME_SIZE[0] * GAME_SIZE[1])

    def frame(self, observation: Observation, decision: Decision | None = None) -> Image.Image:
        pixels = self.panel.render(self.game, observation, decision)
        self.assertEqual(len(pixels), FRAME_SIZE[0] * FRAME_SIZE[1] * 3)
        return Image.frombytes("RGB", FRAME_SIZE, pixels)

    def test_game_pixels_stay_clear_when_captions_change(self) -> None:
        observation = Observation(message="Sprout used Tackle!")
        with_caption = self.frame(observation)
        without_caption = self.frame(replace(observation, message=""))
        x, y = GAME_ORIGIN
        playfield = (x, y, x + 640, y + 576)
        self.assertEqual(with_caption.crop(playfield).tobytes(), without_caption.crop(playfield).tobytes())
        self.assertEqual(with_caption.getpixel((x + 639, y + 575)), (19, 135, 77))
        captions = (24, 604, 1256, 704)
        self.assertNotEqual(with_caption.crop(captions).tobytes(), without_caption.crop(captions).tobytes())
        self.assertEqual(len(without_caption.crop(captions).getcolors()), 1)
        caption_colors = {color for _, color in with_caption.crop(captions).getcolors()}
        self.assertIn((166, 229, 246), caption_colors)
        self.assertNotIn((245, 248, 254), caption_colors)

    def test_accents_render_with_six_team_members(self) -> None:
        self.panel.close()
        self.panel = Panel(translator=Translator({"Your next move?": "Ação: use uma Poção."}))
        members = tuple(TeamMember(f"Team-{index}", 7 + index, 7 * index, 55) for index in range(6))
        observation = Observation(team=members, badges=3, message="Your next move?")
        action = Decision(
            "a", "Recover before the next battle.", "Recuperar a equipe antes da próxima batalha.",
            "Use a Potion.", "Usar uma Poção.",
        )
        frame = self.frame(observation, action)
        portuguese = (166, 229, 246)
        for box in ((704, 16, 1236, 592), (44, 610, 1236, 698), (1024, 301, 1236, 350)):
            colors = frame.crop(box).getcolors(maxcolors=1280 * 720)
            self.assertIn(portuguese, (color for count, color in colors))
        font = self.panel._font(24)
        for accented, stripped in (("Poção", "Pocao"), ("Insígnias", "Insignias"), ("Ação", "Acao")):
            self.assertNotEqual(bytes(font.getmask(accented)), bytes(font.getmask(stripped)))

    def test_short_game_frame_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "RGBA game frame"):
            self.panel.render(self.game[:-1], Observation(), None)

    def test_live_message_replaces_bilingual_move_names(self) -> None:
        observation = Observation(mode="battle_moves", moves=(Move("Tackle", 32, 35),))
        self.assertEqual(self.panel._caption(observation), ("Moves: Tackle", "Golpes: Investida"))
        updated = replace(observation, mode="battle_dialogue", message="Birch used Tackle!")
        self.assertEqual(self.panel._caption(updated), ("", "Birch usou Investida!"))
        self.assertEqual(self.panel._caption(observation), ("Moves: Tackle", "Golpes: Investida"))

    def test_badge_value_counts_set_bits(self) -> None:
        first_pair = self.frame(Observation(badges=0b00000011))
        different_pair = self.frame(Observation(badges=0b00001001))
        single = self.frame(Observation(badges=0b00000001))
        self.assertEqual(first_pair.tobytes(), different_pair.tobytes())
        self.assertNotEqual(first_pair.tobytes(), single.tobytes())
