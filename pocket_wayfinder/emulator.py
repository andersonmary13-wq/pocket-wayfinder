"""Read the English Pokémon Red cartridge and control it through PyBoy."""

from hashlib import sha1
from io import BytesIO
from pathlib import Path
import re

from .model import BUTTONS, Move, Observation, TeamMember


ROM_SHA1 = "ea9bcae617fdf159b045185467ae58b2e4a48b9a"
ROM_SIZE = 1024 * 1024
SAMPLE_RATE = 48_000
PROJECT_ROOT = Path(__file__).resolve().parents[1]

# Addresses for the verified cartridge. Reference: pret/pokered, symbols branch.
# The tables themselves are read from the operator's cartridge at runtime.
MOVE_NAMES = 0x2C * 0x4000
MOVE_RECORDS = 0x0E * 0x4000
ITEM_NAMES = 0x472B
PLAYER_FACING = 0xC109
MENU_CURSOR = 0xCC26
ACTIVE_SLOT = 0xCC2F
LIST_OFFSET = 0xCC36
FONT_LOADED = 0xCFC4
ENEMY_NAME = 0xCFDA
ENEMY_HP = 0xCFE6
BATTLE_HP = 0xD015
BATTLE_MOVES = 0xD01C
BATTLE_LEVEL = 0xD022
BATTLE_MAX_HP = 0xD023
BATTLE_PP = 0xD02D
BATTLE_KIND = 0xD057
DISABLED_MOVE = 0xD06D
PARTY_COUNT = 0xD163
PARTY_START = 0xD16B
PARTY_NICKNAMES = 0xD2B5
BAG_COUNT = 0xD31D
BADGES = 0xD356
MAP_ID = 0xD35E
MAP_Y = 0xD361
MAP_X = 0xD362
MAP_HEIGHT = 0xD368
MAP_WIDTH = 0xD369
EVENT_FLAGS = 0xD747

FACING = {0: "down", 4: "up", 8: "left", 12: "right"}
EARLY_MAP_NAMES = {
    0x00: "Pallet Town",
    0x01: "Viridian City",
    0x02: "Pewter City",
    0x03: "Cerulean City",
    0x25: "Home, ground floor",
    0x26: "Home, upstairs",
    0x27: "Rival's house",
    0x28: "Oak's Lab",
    0x29: "Viridian Pokémon Center",
    0x2A: "Viridian Poké Mart",
    0x2F: "Viridian Forest north gate",
    0x31: "Route 2 gate",
    0x32: "Viridian Forest south gate",
    0x33: "Viridian Forest",
    0x36: "Pewter Gym",
    0x38: "Pewter Poké Mart",
    0x3A: "Pewter Pokémon Center",
    0x3B: "Mt. Moon",
}
STORY_EVENTS = {
    "starter_received": 0x22,
    "pokedex_received": 0x25,
    "parcel_delivered": 0x38,
    "parcel_received": 0x39,
    "brock_defeated": 0x77,
}

# This cartridge uses contiguous letter and digit ranges plus a few
# one-tile digraphs. Tile IDs in the frame and bytes in names share this encoding.
EXTRA_GLYPHS = {
    0x70: "‘", 0x71: "’", 0x72: "“", 0x73: "”", 0x75: "…",
    0x9A: "(", 0x9B: ")", 0x9C: ":", 0x9D: ";", 0x9E: "[", 0x9F: "]",
    0xBA: "é", 0xBB: "'d", 0xBC: "'l", 0xBD: "'s", 0xBE: "'t", 0xBF: "'v",
    0xE0: "'", 0xE1: "PK", 0xE2: "MN", 0xE3: "-", 0xE4: "'r", 0xE5: "'m",
    0xE6: "?", 0xE7: "!", 0xE8: ".", 0xEF: "♂", 0xF0: "¥",
    0xF1: "×", 0xF2: ".", 0xF3: "/", 0xF4: ",", 0xF5: "♀",
}
SCREEN_COLUMNS = 20
SCREEN_ROWS = 18
CURSOR_TILES = {0xEC, 0xED}
BATTLE_CURSOR_POSITIONS = ((9, 14), (9, 16), (15, 14), (15, 16))


def _text(data: bytes, *, terminated: bool = False) -> str:
    if terminated:
        data = data.split(b"\x50", 1)[0]
    result = []
    for value in data:
        if 0x80 <= value <= 0x99:
            result.append(chr(ord("A") + value - 0x80))
        elif 0xA0 <= value <= 0xB9:
            result.append(chr(ord("a") + value - 0xA0))
        elif 0xF6 <= value <= 0xFF:
            result.append(chr(ord("0") + value - 0xF6))
        else:
            result.append(EXTRA_GLYPHS.get(value, " "))
    return " ".join("".join(result).split())


def _name(data: bytes) -> str:
    name = _text(data, terminated=True)
    if name.isupper():
        return " ".join(word.capitalize() for word in name.split())
    return name


def _rom_names(rom: bytes, offset: int, count: int) -> tuple[str, ...]:
    bank_end = (offset // 0x4000 + 1) * 0x4000
    regions = rom[offset:bank_end].split(b"\x50", count)
    return ("", *(" ".join(word.capitalize() for word in _text(region).split()) for region in regions[:count]))


def _private_file(path: Path, kind: str, size: int) -> bytes:
    source = path.expanduser().resolve(strict=True)
    if source.is_relative_to(PROJECT_ROOT):
        raise ValueError(f"Keep the {kind} outside the project worktree")
    with source.open("rb") as stream:
        data = stream.read(size + 1)
    if len(data) != size:
        raise ValueError(f"The {kind} must be exactly {size} bytes")
    return data


def _word(memory, address: int) -> int:
    return (memory[address] << 8) | memory[address + 1]


def _screen_tiles(pyboy) -> tuple[bytes, ...]:
    """Sample the active background or window tile at the center of each cell."""
    memory = pyboy.memory
    lcd = memory[0xFF40]
    if not lcd & 0x80:
        return (bytes(SCREEN_COLUMNS),) * SCREEN_ROWS
    lower = bytes(memory[0x9800:0x9C00])
    upper = bytes(memory[0x9C00:0xA000])
    background = upper if lcd & 0x08 else lower
    window = upper if lcd & 0x40 else lower
    positions = pyboy.screen.tilemap_position_list
    rows = []
    for row in range(SCREEN_ROWS):
        y = row * 8 + 4
        scroll_x, scroll_y, window_x, window_y = positions[y]
        tiles = bytearray()
        for column in range(SCREEN_COLUMNS):
            x = column * 8 + 4
            if lcd & 0x20 and y >= window_y and x >= window_x:
                index = ((y - window_y) // 8) * 32 + (x - window_x) // 8
                tiles.append(window[index])
            else:
                index = (((y + scroll_y) // 8) % 32) * 32 + ((x + scroll_x) // 8) % 32
                tiles.append(background[index])
        rows.append(bytes(tiles))
    return tuple(rows)


def _has_message_box(tiles: tuple[bytes, ...]) -> bool:
    return (tiles[12][0], tiles[12][-1], tiles[17][0], tiles[17][-1]) == (0x79, 0x7B, 0x7D, 0x7E)


def _message(tiles: tuple[bytes, ...]) -> str:
    """Decode the two printed rows only while the full-width message box is visible."""
    if not _has_message_box(tiles):
        return ""
    return " ".join(line for line in map(_text, (tiles[14][1:-1], tiles[16][1:-1])) if line)


def _menu_mode(
    tiles: tuple[bytes, ...],
    rows: tuple[str, ...],
    team: tuple[TeamMember, ...],
    moves: tuple[Move, ...],
    inventory: tuple[str, ...],
    map_id: int,
    in_battle: bool,
    font_loaded: bool,
) -> str:
    labels = " ".join(rows).upper()
    words = frozenset(re.findall(r"[A-ZÉ]+", labels))
    item_names = {item.upper() for item in inventory}
    upper_rows = tuple(line.upper() for line in rows)
    if map_id < 0:
        return "boot"
    if (in_battle or font_loaded) and {"YES", "NO"} <= set(upper_rows):
        return "yes_no"
    if not in_battle and not font_loaded:
        return "overworld"

    # The roster starts on the top edge with its first nickname in column 3.
    # The battle HUD also contains a nickname and HP, lower and farther right.
    roster_top = bool(team) and _text(tiles[0][3:13]).casefold() == team[0].name.casefold()
    party_menu = roster_top and (
        ("CHOOSE" in words and bool({"POKÉMON", "PKMN"} & words))
        or "SWITCH" in words
        or "STATS" in words
        or sum(bool(re.search(r"\d+\s*/\s*\d+", row)) for row in rows) >= len(team)
    )
    if in_battle:
        if {"FIGHT", "ITEM", "PKMN", "RUN"} <= words:
            return "battle_menu"
        # The type panel is replaced by a warning when the cursor highlights a
        # disabled move. Its move-list frame and visible rows still identify it.
        move_rows = tuple(_text(row[6:-1]).upper() for row in tiles[13:17])
        move_list = tiles[12][10] == 0x7D and any(move.name.upper() in move_rows for move in moves)
        if "TYPE/" in labels or move_list:
            return "battle_moves"
        if party_menu:
            return "battle_party"
        if ("CANCEL" in words or "×" in labels) and any(item in labels for item in item_names):
            return "battle_items"
        return "battle_dialogue"
    if {"BUY", "SELL", "QUIT"} <= words:
        return "shop"
    if {"SAVE", "OPTION", "EXIT"} <= words:
        return "start_menu"
    if party_menu:
        return "party_menu"
    if _has_message_box(tiles):
        return "dialogue"
    if map_id == 0x28 and not team:
        # Oak's starter inspection temporarily opens the Pokédex frame.
        dex_corners = (tiles[0][0], tiles[0][-1], tiles[17][0], tiles[17][-1])
        if dex_corners == (0x63, 0x65, 0x6C, 0x6E):
            return "starter_preview"
    if not rows:
        return "transition"
    return "menu"


def _menu_cursor(memory, tiles: tuple[bytes, ...], mode: str) -> int:
    if mode == "battle_menu":
        for index, (column, row) in enumerate(BATTLE_CURSOR_POSITIONS):
            if tiles[row][column] in CURSOR_TILES:
                return index
    if mode == "battle_moves":
        return max(0, memory[MENU_CURSOR] - 1)
    if mode == "battle_items":
        return memory[MENU_CURSOR] + memory[LIST_OFFSET]
    return memory[MENU_CURSOR]


class Emulator:
    """One isolated emulator session with no implicit cartridge save writes."""

    def __init__(self, rom: Path, *, battery_save: Path | None = None):
        rom_bytes = _private_file(rom, "ROM", ROM_SIZE)
        if sha1(rom_bytes, usedforsecurity=False).hexdigest() != ROM_SHA1:
            raise ValueError("Expected the verified English Pokémon Red cartridge")
        ram_file = None
        if battery_save is not None:
            ram_file = BytesIO(_private_file(battery_save, "battery save", 32 * 1024))

        try:
            from pyboy import PyBoy
        except ImportError as exc:
            raise RuntimeError("Install PyBoy 2.9.0 to run the real cartridge") from exc

        self._move_names = _rom_names(rom_bytes, MOVE_NAMES, 165)
        self._move_powers = rom_bytes[MOVE_RECORDS + 2:MOVE_RECORDS + 165 * 6:6]
        self._item_names = _rom_names(rom_bytes, ITEM_NAMES, 97)
        self._pyboy = PyBoy(
            BytesIO(rom_bytes), ram_file=ram_file, window="null", cgb=False,
            sound_emulated=True, sound_sample_rate=SAMPLE_RATE,
        )
        sound = self._pyboy.sound
        screen = self._pyboy.screen
        if sound.raw_buffer_format != "b" or screen.raw_buffer_format != "RGBA":
            self.close()
            raise RuntimeError("The emulator exposed an unsupported audio or video format")
        self.sample_rate = sound.sample_rate
        self._pyboy.set_emulation_speed(0)

    def press(self, button: str, hold_frames: int) -> None:
        if button not in BUTTONS or hold_frames < 1:
            raise ValueError("The button and its frame duration must be valid")
        if button != "wait":
            self._pyboy.button(button, delay=hold_frames)

    def tick(self) -> bool:
        return self._pyboy.tick(1, render=True, sound=True)

    def video(self) -> bytes:
        return bytes(self._pyboy.screen.raw_buffer)

    def audio(self) -> bytes:
        sound = self._pyboy.sound
        return bytes(sound.raw_buffer[:sound.raw_buffer_head])

    def save(self) -> bytes:
        state = BytesIO()
        self._pyboy.save_state(state)
        return state.getvalue()

    def load(self, data: bytes) -> None:
        self._pyboy.load_state(BytesIO(data))
        for button in BUTTONS - {"wait"}:
            self._pyboy.button_release(button)

    def close(self) -> None:
        self._pyboy.stop(save=False)

    def _team(self, memory, active_slot: int | None) -> tuple[TeamMember, ...]:
        members = []
        count = memory[PARTY_COUNT]
        for slot in range(count if 0 <= count <= 6 else 0):
            start = PARTY_START + 44 * slot
            name_start = PARTY_NICKNAMES + 11 * slot
            nickname = _name(bytes(memory[name_start:name_start + 11]))
            hp = _word(memory, start + 1)
            level = memory[start + 33]
            max_hp = _word(memory, start + 34)
            if slot == active_slot and memory[BATTLE_LEVEL]:
                hp = _word(memory, BATTLE_HP)
                level = memory[BATTLE_LEVEL]
                max_hp = _word(memory, BATTLE_MAX_HP)
            members.append(TeamMember(nickname or f"Party member {slot + 1}", level, hp, max_hp))
        return tuple(members)

    def _moves(self, memory) -> tuple[Move, ...]:
        disabled = memory[DISABLED_MOVE] >> 4
        moves = []
        for slot in range(4):
            move = memory[BATTLE_MOVES + slot]
            if 0 < move < len(self._move_names):
                pp = 0 if disabled == slot + 1 else memory[BATTLE_PP + slot] & 0x3F
                moves.append(Move(self._move_names[move], pp, self._move_powers[move - 1]))
        return tuple(moves)

    def _inventory(self, memory) -> tuple[str, ...]:
        count = memory[BAG_COUNT]
        items = []
        for slot in range(count if 0 <= count <= 20 else 0):
            item = memory[BAG_COUNT + 1 + 2 * slot]
            if 0 < item < len(self._item_names):
                name = self._item_names[item]
            else:
                name = f"Item {item:02X}"
            items.append(name)
        return tuple(items)

    def observe(self) -> Observation:
        memory = self._pyboy.memory
        in_world = bool(memory[MAP_HEIGHT] and memory[MAP_WIDTH])
        battle_kind = memory[BATTLE_KIND] if in_world else 0
        in_battle = battle_kind in (1, 2)
        active_slot = memory[ACTIVE_SLOT] if in_battle else 0
        team = self._team(memory, active_slot if in_battle else None) if in_world else ()
        inventory = self._inventory(memory) if in_world else ()
        tiles = _screen_tiles(self._pyboy)
        rows = tuple(line for line in map(_text, tiles) if line)
        message = _message(tiles)
        moves = self._moves(memory) if in_battle else ()
        map_id = memory[MAP_ID] if in_world else -1
        mode = _menu_mode(tiles, rows, team, moves, inventory, map_id, in_battle, bool(memory[FONT_LOADED] & 1))
        if mode not in {"boot", "dialogue", "yes_no", "battle_dialogue"}:
            message = ""
        map_name = EARLY_MAP_NAMES.get(map_id, f"Map {map_id:02X}")
        if 0x0C <= map_id <= 0x24:
            map_name = f"Route {map_id - 0x0B}"
        flags = tuple(
            name for name, bit in STORY_EVENTS.items()
            if in_world and memory[EVENT_FLAGS + bit // 8] & (1 << (bit % 8))
        )
        return Observation(
            mode=mode,
            map_id=map_id,
            map_name=map_name if in_world else "",
            x=memory[MAP_X] if in_world else -1,
            y=memory[MAP_Y] if in_world else -1,
            facing=FACING.get(memory[PLAYER_FACING], "") if in_world else "",
            badges=memory[BADGES] if in_world else 0,
            team=team,
            moves=moves,
            enemy_hp=_word(memory, ENEMY_HP) if in_battle else 0,
            battle_kind=battle_kind,
            cursor=_menu_cursor(memory, tiles, mode),
            screen_text=rows if mode != "overworld" else (),
            message=message,
            inventory=inventory,
            story_flags=flags,
            active_slot=active_slot,
            enemy_name=_name(bytes(memory[ENEMY_NAME:ENEMY_NAME + 11])) if in_battle else "",
        )
