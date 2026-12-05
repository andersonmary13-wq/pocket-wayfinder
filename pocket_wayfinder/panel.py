"""Render a 720p bilingual stream without writing over the emulated screen."""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .model import Decision, Observation
from .translation import Translator, clean_message, translated_term

FRAME_SIZE = (1280, 720)
PIXEL_FORMAT = "rgb24"
GAME_SIZE = (160, 144)
GAME_ORIGIN = (24, 16)
GAME_SCALE = 4

_BACKGROUND = "#0a101d"
_SURFACE = "#142135"
_OUTLINE = "#324c69"
_ENGLISH = "#f5f8fe"
_PORTUGUESE = "#a6e5f6"
_AMBER = "#f5c980"


def _wrapped(text: str, width: int, font: ImageFont.FreeTypeFont) -> list[str]:
    lines = []
    line = ""
    for word in text.split():
        candidate = f"{line} {word}" if line else word
        if line and font.getlength(candidate) > width:
            lines.append(line)
            candidate = word
        line = candidate
    if line:
        lines.append(line)
    return lines


class Panel:
    def __init__(
        self,
        font_path: str | Path | None = None,
        translator: Translator | None = None,
    ) -> None:
        self._translator = translator if translator is not None else Translator()
        self._font_path = str(font_path) if font_path is not None else self._find_font()
        self._fonts: dict[int, ImageFont.FreeTypeFont] = {}
        self._last_content = None
        self._background: Image.Image | None = None

    @staticmethod
    def _find_font() -> str | None:
        for name in ("DejaVuSans.ttf", "LiberationSans-Regular.ttf", "arial.ttf"):
            try:
                ImageFont.truetype(name, 24)
                return name
            except OSError:
                continue
        return None

    def _font(self, size: int) -> ImageFont.FreeTypeFont:
        if size not in self._fonts:
            if self._font_path is not None:
                self._fonts[size] = ImageFont.truetype(self._font_path, size)
            else:
                self._fonts[size] = ImageFont.load_default(size=size)
        return self._fonts[size]

    @staticmethod
    def _card(draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int]) -> None:
        draw.rounded_rectangle(box, radius=12, fill=_SURFACE, outline=_OUTLINE, width=1)

    def _pair(
        self,
        draw: ImageDraw.ImageDraw,
        box: tuple[int, int, int, int],
        english: str,
        portuguese: str,
        *,
        size: int,
    ) -> None:
        x, y, right, bottom = box
        width, height = right - x, bottom - y
        for point_size in range(size, 9, -1):
            font = self._font(point_size)
            en_lines = _wrapped(english, width, font)
            pt_lines = _wrapped(portuguese, width, font)
            line_height = point_size + max(3, point_size // 5)
            lines = en_lines + pt_lines
            fits_width = all(font.getlength(line) <= width for line in lines)
            if fits_width and len(lines) * line_height <= height:
                break
        else:
            raise ValueError("Panel text exceeds the supported caption or status length.")
        y += (height - len(lines) * line_height) // 2
        for group, color in ((en_lines, _ENGLISH), (pt_lines, _PORTUGUESE)):
            for line in group:
                draw.text((x, y), line, font=font, fill=color, anchor="lt")
                y += line_height

    def _team(self, draw: ImageDraw.ImageDraw, observation: Observation) -> None:
        self._card(draw, (686, 292, 1256, 592))
        self._pair(draw, (706, 302, 954, 350), "Team", "Equipe", size=20)
        badges = observation.badges.bit_count()
        self._pair(
            draw, (1024, 302, 1236, 350),
            f"Badges: {badges}", f"Insígnias: {badges}", size=20,
        )
        if not observation.team:
            self._pair(
                draw, (706, 383, 1236, 438), "No team yet.", "Equipe ainda vazia.", size=20,
            )
            return
        for index, member in enumerate(observation.team[:6]):
            x = 704 + (index % 2) * 273
            y = 352 + (index // 2) * 74
            draw.rounded_rectangle((x, y, x + 260, y + 67), radius=8, fill=_BACKGROUND)
            name = member.name or "Pokémon"
            name_font = self._font(19)
            if name_font.getlength(name) > 240:
                name_font = self._font(15)
            draw.text((x + 10, y + 6), name, font=name_font, fill=_AMBER, anchor="lt")
            self._pair(
                draw, (x + 10, y + 26, x + 250, y + 65),
                f"Lv. {member.level} · HP {member.hp}/{member.max_hp}",
                f"Nv. {member.level} · PS {member.hp}/{member.max_hp}", size=16,
            )

    def _layout(
        self,
        observation: Observation,
        decision: Decision | None,
        caption_en: str,
        caption_pt: str,
    ) -> Image.Image:
        image = Image.new("RGB", FRAME_SIZE, _BACKGROUND)
        draw = ImageDraw.Draw(image)
        self._card(draw, (686, 16, 1256, 142))
        self._card(draw, (686, 154, 1256, 280))
        goal_en = decision.goal_en if decision is not None else "Observe the game."
        goal_pt = decision.goal_pt if decision is not None else "Observar o jogo."
        reason_en = decision.reason_en if decision is not None else "Waiting for the first observation."
        reason_pt = decision.reason_pt if decision is not None else "Aguardando a primeira observação."
        self._pair(
            draw, (706, 27, 1236, 131), f"Goal: {goal_en}", f"Objetivo: {goal_pt}", size=25,
        )
        self._pair(
            draw, (706, 165, 1236, 269),
            f"AI decision: {reason_en}", f"Decisão da IA: {reason_pt}", size=25,
        )
        self._team(draw, observation)
        if caption_en or caption_pt:
            self._card(draw, (24, 604, 1256, 704))
            self._pair(draw, (44, 610, 1236, 698), caption_en, caption_pt, size=26)
        return image

    def _caption(self, observation: Observation) -> tuple[str, str]:
        message = clean_message(observation.message)
        translation = self._translator.translate(message)
        if message:
            if translation is None:
                translation = "Tradução indisponível para esta mensagem."
            return "", translation or "Traduzindo…"

        if observation.mode == "battle_moves" and observation.moves:
            names = [move.name for move in observation.moves]
            original = " · ".join(names)
            localized = " · ".join(map(translated_term, names))
            if original != localized:
                return f"Moves: {original}", f"Golpes: {localized}"
        if observation.mode == "battle_items" and 0 <= observation.cursor < len(observation.inventory):
            item = observation.inventory[observation.cursor]
            localized = translated_term(item)
            if item != localized:
                return f"Item: {item}", f"Item: {localized}"
        location = observation.map_name
        localized = translated_term(location)
        if location != localized:
            return f"Location: {location}", f"Local: {localized}"
        return "", ""

    def render(
        self, game_rgba: bytes, observation: Observation, decision: Decision | None,
    ) -> bytes:
        if len(game_rgba) != GAME_SIZE[0] * GAME_SIZE[1] * 4:
            raise ValueError("Expected a 160-by-144 RGBA game frame.")
        caption_en, caption_pt = self._caption(observation)
        content = (observation.team, observation.badges, decision, caption_en, caption_pt)
        if self._background is None or content != self._last_content:
            self._background = self._layout(observation, decision, caption_en, caption_pt)
            self._last_content = content

        game = Image.frombytes("RGBA", GAME_SIZE, game_rgba).convert("RGB")
        scaled_size = (GAME_SIZE[0] * GAME_SCALE, GAME_SIZE[1] * GAME_SCALE)
        scaled = game.resize(scaled_size, Image.Resampling.NEAREST)
        self._background.paste(scaled, GAME_ORIGIN)
        return self._background.tobytes()

    def close(self) -> None:
        self._translator.close()
