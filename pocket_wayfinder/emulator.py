"""Read the English Pokémon Red cartridge and control it through PyBoy."""

from dataclasses import replace
from hashlib import sha1
from io import BytesIO
from math import prod
from pathlib import Path
import re

from .model import BUTTONS, DIRECTIONS, Move, Observation, TeamMember
from .topology import WorldTopology


ROM_SHA1 = "ea9bcae617fdf159b045185467ae58b2e4a48b9a"
ROM_SIZE = 1024 * 1024
SAMPLE_RATE = 48_000
PROJECT_ROOT = Path(__file__).resolve().parents[1]

# Addresses for the verified cartridge. Reference: pret/pokered, symbols branch.
# The tables themselves are read from the operator's cartridge at runtime.
MOVE_NAMES = 0x2C * 0x4000
MOVE_RECORDS = 0x0E * 0x4000
TYPE_EFFECTS = 0x0F * 0x4000 + (0x6474 - 0x4000)
BASE_STATS = 0x383DE
MEW_BASE_STATS = 0x425B
POKEDEX_ORDER = 0x41024
POKEMON_INDEX_COUNT = 190
BASE_STATS_RECORD_SIZE = 28
MACHINE_LEARNSET = 20
CUT_MACHINE = 50
BUBBLE_BEAM_MACHINE = 10
DIG_MACHINE = 27
SURF_MACHINE = 52
STRENGTH_MACHINE = 53
ITEM_NAMES = 0x472B
PLAYER_FACING = 0xC109
MAP_BLOCKS = 0xC6E8
MAP_BLOCKS_END = 0xCBFC
MAP_BORDER = 3
MENU_CURSOR = 0xCC26
ACTIVE_SLOT = 0xCC2F
LIST_OFFSET = 0xCC36
SELECTED_PARTY_MEMBER = 0xCF92
FONT_LOADED = 0xCFC4
ENEMY_NAME = 0xCFDA
ENEMY_HP = 0xCFE6
ENEMY_STATUS = 0xCFE9
ENEMY_TYPES = 0xCFEA
ENEMY_DEFENSE = 0xCFF8
ENEMY_SPECIAL = 0xCFFC
ENEMY_BATTLE_SCREENS = 0xD069
BATTLE_HP = 0xD015
BATTLE_STATUS = 0xD018
BATTLE_TYPES = 0xD019
BATTLE_MOVES = 0xD01C
BATTLE_LEVEL = 0xD022
BATTLE_MAX_HP = 0xD023
BATTLE_ATTACK = 0xD025
BATTLE_SPECIAL = 0xD02B
BATTLE_PP = 0xD02D
BATTLE_KIND = 0xD057
BATTLE_TYPE = 0xD05A
SAFARI_BATTLE_TYPE = 2
DISABLED_MOVE = 0xD06D
PARTY_COUNT = 0xD163
PARTY_START = 0xD16B
PARTY_NICKNAMES = 0xD2B5
BAG_COUNT = 0xD31D
BADGES = 0xD356
MAP_ID = 0xD35E
MAP_Y = 0xD361
MAP_X = 0xD362
LAST_OUTDOOR = 0xD365
MAP_TILESET = 0xD367
MAP_HEIGHT = 0xD368
MAP_WIDTH = 0xD369
MAP_DATA_PTR = 0xD36A
HALL_OF_FAME_TEAMS = 0xD5A2
PLAYER_MONEY = 0xD347
CURRENT_ITEM = 0xCF91
ITEM_QUANTITY = 0xCF96
LAST_BLACKOUT_MAP = 0xD719
VIRIDIAN_HIKER_MAP_Y = 0xC274
VIRIDIAN_HIKER_MAP_X = 0xC275
TOGGLEABLE_FLAGS = 0xD5A6
SHIP_2F_SCRIPT = 0xD665
WALK_BIKE_SURF_STATE = 0xD700
SAFARI_STEPS = 0xD70D
STATUS_FLAGS_1 = 0xD728
ELITE_FOUR_FLAGS = 0xD734
EVENT_FLAGS = 0xD747
GAME_CORNER_GUARD_TOGGLE = 0x46
TOWER_RARE_CANDY_TOGGLE = 0x3E
MANSION_SECRET_KEY_TOGGLE = 0xC2
SAFARI_GOLD_TEETH_TOGGLE = 0xCC

FACING = {0: "down", 4: "up", 8: "left", 12: "right"}
MAP_NAMES = {
    0x00: "Pallet Town",
    0x01: "Viridian City",
    0x02: "Pewter City",
    0x03: "Cerulean City",
    0x04: "Lavender Town",
    0x05: "Vermilion City",
    0x06: "Celadon City",
    0x07: "Fuchsia City",
    0x08: "Cinnabar Island",
    0x09: "Indigo Plateau",
    0x0A: "Saffron City",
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
    0x3B: "Mt. Moon 1F",
    0x3C: "Mt. Moon B1F",
    0x3D: "Mt. Moon B2F",
    0x40: "Cerulean Pokémon Center",
    0x41: "Cerulean Gym",
    0x44: "Mt. Moon Pokémon Center",
    0x47: "Underground Path, Route 5 entrance",
    0x4A: "Underground Path, Route 6 entrance",
    0x51: "Rock Tunnel Pokémon Center",
    0x52: "Rock Tunnel 1F",
    0x58: "Bill's house",
    0x59: "Vermilion Pokémon Center",
    0x5C: "Vermilion Gym",
    0x5E: "Vermilion Dock",
    0x5F: "S.S. Anne 1F",
    0x60: "S.S. Anne 2F",
    0x65: "S.S. Anne captain's room",
    0x6C: "Victory Road 1F",
    0x71: "Lance's room",
    0x76: "Hall of Fame",
    0x77: "Underground Path, north–south passage",
    0x78: "Champion's room",
    0x85: "Celadon Pokémon Center",
    0x86: "Celadon Gym",
    0x87: "Celadon Game Corner",
    0x8D: "Lavender Pokémon Center",
    0x8E: "Pokémon Tower 1F",
    0x8F: "Pokémon Tower 2F",
    0x90: "Pokémon Tower 3F",
    0x91: "Pokémon Tower 4F",
    0x92: "Pokémon Tower 5F",
    0x93: "Pokémon Tower 6F",
    0x94: "Pokémon Tower 7F",
    0x95: "Mr. Fuji's house",
    0x9A: "Fuchsia Pokémon Center",
    0x9B: "Warden's house",
    0x9C: "Safari Zone gate",
    0x9D: "Fuchsia Gym",
    0xA5: "Pokémon Mansion 1F",
    0xA6: "Cinnabar Gym",
    0xAB: "Cinnabar Pokémon Center",
    0xAE: "Indigo Plateau lobby",
    0xB2: "Saffron Gym",
    0xB5: "Silph Co. 1F",
    0xB6: "Saffron Pokémon Center",
    0xC2: "Victory Road 2F",
    0xC6: "Victory Road 3F",
    0xC7: "Rocket Hideout B1F",
    0xC8: "Rocket Hideout B2F",
    0xC9: "Rocket Hideout B3F",
    0xCA: "Rocket Hideout B4F",
    0xCB: "Rocket Hideout elevator",
    0xCF: "Silph Co. 2F",
    0xD0: "Silph Co. 3F",
    0xD1: "Silph Co. 4F",
    0xD2: "Silph Co. 5F",
    0xD3: "Silph Co. 6F",
    0xD4: "Silph Co. 7F",
    0xD5: "Silph Co. 8F",
    0xD6: "Pokémon Mansion 2F",
    0xD7: "Pokémon Mansion 3F",
    0xD8: "Pokémon Mansion B1F",
    0xD9: "Safari Zone East",
    0xDA: "Safari Zone North",
    0xDB: "Safari Zone West",
    0xDC: "Safari Zone Center",
    0xDE: "Safari Zone secret house",
    0xE8: "Rock Tunnel B1F",
    0xE9: "Silph Co. 9F",
    0xEA: "Silph Co. 10F",
    0xEB: "Silph Co. 11F",
    0xF5: "Lorelei's room",
    0xF6: "Bruno's room",
    0xF7: "Agatha's room",
}
STORY_EVENTS = {
    "starter_received": 0x22,
    "pokedex_received": 0x25,
    "parcel_delivered": 0x38,
    "parcel_received": 0x39,
    "brock_defeated": 0x77,
    "cerulean_rival_defeated": 0x098,
    "cerulean_rocket_defeated": 0x0A7,
    "misty_defeated": 0x0BF,
    "tower_marowak_defeated": 0x10F,
    "tower_rocket_1_defeated": 0x111,
    "tower_rocket_2_defeated": 0x112,
    "tower_rocket_3_defeated": 0x113,
    "fuji_rescued": 0x117,
    "poke_flute_received": 0x128,
    "surge_second_lock_open": 0x160,
    "surge_first_lock_open": 0x161,
    "surge_defeated": 0x167,
    "erika_defeated": 0x1A9,
    "rocket_hideout_found": 0x1B9,
    "hm04_received": 0x238,
    "gold_teeth_delivered": 0x239,
    "safari_active": 0x24F,
    "mansion_switch_on": 0x278,
    "blaine_defeated": 0x299,
    "cinnabar_gate_1_open": 0x2A9,
    "cinnabar_gate_2_open": 0x2AA,
    "cinnabar_gate_3_open": 0x2AB,
    "cinnabar_gate_4_open": 0x2AC,
    "cinnabar_gate_5_open": 0x2AD,
    "cinnabar_gate_6_open": 0x2AE,
    "sabrina_defeated": 0x361,
    "route12_snorlax_cleared": 0x48F,
    "victory_road_2_switch_a": 0x538,
    "victory_road_2_switch_b": 0x53F,
    "bill_met": 0x550,
    "bill_separator_used": 0x55B,
    "ss_ticket_received": 0x55C,
    "bill_separator_ready": 0x55E,
    "fossil_guard_defeated": 0x579,
    "hm01_received": 0x5E0,
    "ship_departed": 0x5E2,
    "victory_road_3_switch": 0x660,
    "victory_road_boulder_dropped": 0x666,
    "rocket_b1f_lift_guard_defeated": 0x675,
    "rocket_hideout_entered": 0x677,
    "rocket_b4f_guard_0_defeated": 0x6A2,
    "rocket_b4f_guard_1_defeated": 0x6A3,
    "rocket_guard_door_open": 0x6A5,
    "rocket_lift_key_dropped": 0x6A6,
    "rocket_giovanni_defeated": 0x6A7,
    "silph_3f_door_1_open": 0x708,
    "silph_3f_door_2_open": 0x709,
    "silph_rival_defeated": 0x740,
    "silph_11f_door_open": 0x788,
    "silph_president_reward_received": 0x78D,
    "silph_giovanni_defeated": 0x78F,
    "hm03_received": 0x880,
    "lorelei_defeated": 0x8E1,
    "bruno_defeated": 0x8E9,
    "agatha_defeated": 0x8F1,
    "lance_defeated": 0x8FE,
    "champion_defeated": 0x901,
    "victory_road_1_switch": 0x917,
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
SAFARI_CURSOR_POSITIONS = ((1, 14), (1, 16), (13, 14), (13, 16))
CUT_TILES = {0: frozenset({0x3D, 0x52}), 7: frozenset({0x50})}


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


def _rom_moves(rom: bytes) -> tuple[tuple[int, int, float], ...]:
    # A regular hit check accepts random bytes strictly below its threshold.
    # This is the base chance before accuracy stages and move-specific rules.
    return tuple(
        (rom[address + 2], rom[address + 3], rom[address + 4] / 256)
        for address in range(MOVE_RECORDS, MOVE_RECORDS + 165 * 6, 6)
    )


def _rom_type_multipliers(rom: bytes) -> dict[tuple[int, int], float]:
    multipliers = {}
    address = TYPE_EFFECTS
    while rom[address] != 0xFF:
        attack_type, defense_type, tenths = rom[address:address + 3]
        multipliers[attack_type, defense_type] = tenths / 10
        address += 3
    return multipliers


def _rom_machine_compatible(rom: bytes, machine: int) -> frozenset[int]:
    # Machine numbers are one-based in the interface and zero-based in the learnset.
    # Mew has a separate base-stats record outside the Pokédex-ordered table.
    byte, bit = divmod(machine, 8)
    compatible = set()
    order = rom[POKEDEX_ORDER:POKEDEX_ORDER + POKEMON_INDEX_COUNT]
    for species, dex in enumerate(order, 1):
        if 1 <= dex <= 151:
            base = MEW_BASE_STATS if dex == 151 else BASE_STATS + (dex - 1) * BASE_STATS_RECORD_SIZE
            if rom[base + MACHINE_LEARNSET + byte] & (1 << bit):
                compatible.add(species)
    return frozenset(compatible)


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


def _flag_active(memory, base: int, bit: int) -> bool:
    return bool(memory[base + bit // 8] & (1 << (bit % 8)))


def _map_blocks(memory, width: int, height: int) -> bytes:
    stride = width + 2 * MAP_BORDER
    first = MAP_BLOCKS + MAP_BORDER * stride + MAP_BORDER
    end = first + (height - 1) * stride + width
    if end > MAP_BLOCKS_END:
        return b""
    return b"".join(bytes(memory[address:address + width]) for address in range(first, end, stride))


def _story_flags(memory) -> tuple[str, ...]:
    flags = [name for name, bit in STORY_EVENTS.items() if _flag_active(memory, EVENT_FLAGS, bit)]
    if memory[STATUS_FLAGS_1] & 0x40:
        flags.append("saffron_gates_open")
    if _flag_active(memory, TOGGLEABLE_FLAGS, TOWER_RARE_CANDY_TOGGLE):
        flags.append("tower_rare_candy_collected")
    if _flag_active(memory, EVENT_FLAGS, 0x57E) or _flag_active(memory, EVENT_FLAGS, 0x57F):
        flags.append("fossil_chosen")
    # The post-victory script hides the normally visible Game Corner guard.
    if _flag_active(memory, TOGGLEABLE_FLAGS, GAME_CORNER_GUARD_TOGGLE):
        flags.append("game_corner_guard_defeated")
    if _flag_active(memory, TOGGLEABLE_FLAGS, MANSION_SECRET_KEY_TOGGLE):
        flags.append("secret_key_collected")
    # The Safari Zone item object is hidden when Gold Teeth enter the bag.
    if _flag_active(memory, TOGGLEABLE_FLAGS, SAFARI_GOLD_TEETH_TOGGLE):
        flags.append("gold_teeth_collected")
    # The ship's upper deck advances to the exit script only after a win.
    if memory[SHIP_2F_SCRIPT] in (3, 4):
        flags.append("ship_rival_defeated")
    # The entry counter rises at the beginning of the ceremony. The cartridge
    # only sets the league marker after registering the team and rolling credits.
    if memory[HALL_OF_FAME_TEAMS] and memory[ELITE_FOUR_FLAGS] & 1:
        flags.append("hall_of_fame")
    return tuple(flags)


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


def _message(tiles: tuple[bytes, ...], *, covered_corner: bool = False) -> str:
    """Decode the two printed rows only while the full-width message box is visible."""
    lower_box = (tiles[12][0], tiles[17][0], tiles[17][-1]) == (0x79, 0x7D, 0x7E)
    if not (_has_message_box(tiles) or (covered_corner and lower_box)):
        return ""
    return " ".join(line for line in map(_text, (tiles[14][1:-1], tiles[16][1:-1])) if line)


def _move_forget_menu(tiles: tuple[bytes, ...], moves: tuple[Move, ...]) -> bool:
    if len(moves) != 4:
        return False
    frame = (tiles[7][4], tiles[7][-1], tiles[12][4], tiles[12][-1])
    return frame == (0x79, 0x7B, 0x7D, 0x7E) and all(
        _text(row[6:-1]).casefold() == move.name.casefold()
        for row, move in zip(tiles[8:12], moves)
    )


def _menu_mode(
    tiles: tuple[bytes, ...],
    rows: tuple[str, ...],
    team: tuple[TeamMember, ...],
    moves: tuple[Move, ...],
    inventory: tuple[str, ...],
    map_id: int,
    in_battle: bool,
    font_loaded: bool,
    *,
    safari_battle: bool,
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
    if safari_battle:
        upper = _text(tiles[14][1:-1])
        lower = _text(tiles[16][1:-1])
        if (_has_message_box(tiles) and upper.startswith("BALL×") and upper.endswith("BAIT")
                and lower.startswith("THROW ROCK") and lower.endswith("RUN")):
            return "safari_battle"
        return "battle_dialogue"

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
        # disabled move. The warning can also change the adjoining box corner.
        move_rows = tuple(_text(row[6:-1]).upper() for row in tiles[13:17])
        move_names = tuple(move.name.upper() for move in moves)
        complete_list = bool(move_names) and move_rows == move_names + ("-",) * (4 - len(move_names))
        partial_list = tiles[12][10] == 0x7D and any(name in move_rows for name in move_names)
        if "TYPE/" in labels or complete_list or partial_list:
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
    if mode in ("battle_menu", "safari_battle"):
        positions = SAFARI_CURSOR_POSITIONS if mode == "safari_battle" else BATTLE_CURSOR_POSITIONS
        for index, (column, row) in enumerate(positions):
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
        self._move_data = _rom_moves(rom_bytes)
        self._type_multipliers = _rom_type_multipliers(rom_bytes)
        self._cut_compatible = _rom_machine_compatible(rom_bytes, CUT_MACHINE)
        self._dig_compatible = _rom_machine_compatible(rom_bytes, DIG_MACHINE)
        self._bubble_beam_compatible = _rom_machine_compatible(rom_bytes, BUBBLE_BEAM_MACHINE)
        self._surf_compatible = _rom_machine_compatible(rom_bytes, SURF_MACHINE)
        self._strength_compatible = _rom_machine_compatible(rom_bytes, STRENGTH_MACHINE)
        self._item_names = _rom_names(rom_bytes, ITEM_NAMES, 97)
        self.topology = WorldTopology(rom_bytes)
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

    def rehearse(self, frames: int) -> bool:
        """Advance a silent diagnostic run and render its last frame for observation."""
        return self._pyboy.tick(frames, render=True, sound=False)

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
            status = memory[start + 4]
            if slot == active_slot and memory[BATTLE_LEVEL]:
                hp = _word(memory, BATTLE_HP)
                level = memory[BATTLE_LEVEL]
                max_hp = _word(memory, BATTLE_MAX_HP)
                status = memory[BATTLE_STATUS]
            moves = self._moves(memory, start + 8, start + 29, user_types=tuple(memory[start + 5:start + 7]))
            members.append(TeamMember(
                nickname or f"Party member {slot + 1}", level, hp, max_hp, moves,
                can_learn_cut=memory[start] in self._cut_compatible,
                can_learn_dig=memory[start] in self._dig_compatible,
                status=status,
                can_learn_surf=memory[start] in self._surf_compatible,
                can_learn_strength=memory[start] in self._strength_compatible,
                can_learn_bubble_beam=memory[start] in self._bubble_beam_compatible,
            ))
        return tuple(members)

    def _moves(
        self,
        memory,
        names_address: int,
        pp_address: int,
        *,
        disabled: int = 0,
        user_types: tuple[int, ...] = (),
        opponent_types: tuple[int, ...] = (),
    ) -> tuple[Move, ...]:
        moves = []
        distinct_defenses = set(opponent_types)
        for slot in range(4):
            move = memory[names_address + slot]
            if 0 < move < len(self._move_names):
                pp = 0 if disabled == slot + 1 else memory[pp_address + slot] & 0x3F
                power, move_type, accuracy = self._move_data[move - 1]
                effectiveness = prod(
                    (self._type_multipliers.get((move_type, defense_type), 1.0) for defense_type in distinct_defenses),
                    start=1.0,
                )
                moves.append(Move(
                    self._move_names[move], pp, power, effectiveness=effectiveness, accuracy=accuracy,
                    stab=bool(power and move_type in user_types), type_id=move_type,
                ))
        return tuple(moves)

    def _inventory(self, memory) -> tuple[tuple[str, ...], tuple[int, ...]]:
        count = memory[BAG_COUNT]
        items, quantities = [], []
        for slot in range(count if 0 <= count <= 20 else 0):
            item = memory[BAG_COUNT + 1 + 2 * slot]
            if 0 < item < len(self._item_names):
                name = self._item_names[item]
            elif 0xC4 <= item <= 0xC8:
                name = f"HM{item - 0xC3:02d}"
            elif 0xC9 <= item <= 0xFA:
                name = f"TM{item - 0xC8:02d}"
            else:
                name = f"Item {item:02X}"
            items.append(name)
            quantities.append(memory[BAG_COUNT + 2 + 2 * slot])
        return tuple(items), tuple(quantities)

    @staticmethod
    def _estimated_damage(move: Move, level: int, attack: int, defense: int) -> int | None:
        if not level or not attack or not defense:
            return None
        if not move.power or not move.effectiveness:
            return 0
        if max(attack, defense) >= 256:
            attack //= 4
            defense = max(1, defense // 4)
        damage = min(997, (2 * level // 5 + 2) * move.power * attack // defense // 50) + 2
        if move.stab:
            damage += damage // 2
        return int(damage * move.effectiveness) * 217 // 255

    def _terrain_observation(
        self, memory, map_id: int, width: int, height: int, x: int, y: int, facing: str,
    ) -> tuple[bool, tuple[tuple[int, int, bool], ...], bytes]:
        tileset = memory[MAP_TILESET]
        layout_address = memory[MAP_DATA_PTR] | (memory[MAP_DATA_PTR + 1] << 8)
        if (
            (width, height) != (2 * memory[MAP_WIDTH], 2 * memory[MAP_HEIGHT])
            or not memory[0xFF40] & 0x80
            or not self.topology.matches_layout(map_id, tileset, layout_address)
        ):
            return False, (), b""
        layout = _map_blocks(memory, width // 2, height // 2)
        cuttable = False
        if tileset in CUT_TILES and facing in DIRECTIONS:
            dx, dy = DIRECTIONS[facing]
            front = self.topology.terrain_tile(map_id, layout, x + dx, y + dy)
            cuttable = front in CUT_TILES[tileset]
        return cuttable, self.topology.terrain_changes(map_id, layout), layout

    @staticmethod
    def _boulder_positions(memory, map_id: int, width: int, height: int, dropped: bool) -> tuple[tuple[int, int], ...]:
        if map_id not in (0x6C, 0xC2, 0xC6):
            return ()
        positions = []
        for slot in range(1, min(memory[0xD4E1], 15) + 1):
            if (map_id == 0xC2 and slot == 13 and not dropped) or (map_id == 0xC6 and slot == 10 and dropped):
                continue
            address = 0xC200 + 16 * slot
            if memory[0xC100 + 16 * slot] != 0x3F:
                continue
            x, y = memory[address + 5] - 4, memory[address + 4] - 4
            if 0 <= x < width and 0 <= y < height:
                positions.append((x, y))
        return tuple(positions)

    def observe(self) -> Observation:
        memory = self._pyboy.memory
        in_world = bool(memory[MAP_HEIGHT] and memory[MAP_WIDTH])
        battle_kind = memory[BATTLE_KIND] if in_world else 0
        in_battle = battle_kind in (1, 2)
        safari_battle = in_battle and memory[BATTLE_TYPE] == SAFARI_BATTLE_TYPE
        has_active_slot = in_battle and not safari_battle
        active_slot = memory[ACTIVE_SLOT] if has_active_slot else 0
        team = self._team(memory, active_slot if has_active_slot else None) if in_world else ()
        inventory, quantities = self._inventory(memory) if in_world else ((), ())
        cash = bytes(memory[PLAYER_MONEY:PLAYER_MONEY + 3]).hex() if in_world else ""
        tiles = _screen_tiles(self._pyboy)
        rows = tuple(line for line in map(_text, tiles) if line)
        moves = self._moves(
            memory, BATTLE_MOVES, BATTLE_PP,
            disabled=memory[DISABLED_MOVE] >> 4,
            user_types=tuple(memory[BATTLE_TYPES:BATTLE_TYPES + 2]),
            opponent_types=tuple(memory[ENEMY_TYPES:ENEMY_TYPES + 2]),
        ) if has_active_slot else ()
        if moves:
            screens = memory[ENEMY_BATTLE_SCREENS]
            physical = _word(memory, BATTLE_ATTACK), _word(memory, ENEMY_DEFENSE) * (2 if screens & 4 else 1)
            special = _word(memory, BATTLE_SPECIAL), _word(memory, ENEMY_SPECIAL) * (2 if screens & 2 else 1)
            moves = tuple(replace(move, damage_estimate=self._estimated_damage(
                move, memory[BATTLE_LEVEL], *(special if move.type_id is not None and move.type_id >= 20 else physical)
            )) for move in moves)
        map_id = memory[MAP_ID] if in_world else -1
        map_width, map_height = self.topology.dimensions(map_id)
        x = memory[MAP_X] if in_world else -1
        y = memory[MAP_Y] if in_world else -1
        learner = memory[SELECTED_PARTY_MEMBER]
        learning = learner < len(team) and _move_forget_menu(tiles, team[learner].moves)
        if learning:
            mode = "learn_move"
            moves = team[learner].moves
        else:
            mode = _menu_mode(
                tiles, rows, team, moves, inventory, map_id, in_battle, bool(memory[FONT_LOADED] & 1),
                safari_battle=safari_battle,
            )
        # The new map ID can precede its spawn coordinates during a warp.
        if mode == "overworld" and map_width and map_height and (x >= map_width or y >= map_height):
            mode = "transition"
        facing = FACING.get(memory[PLAYER_FACING], "") if in_world else ""
        cuttable_ahead, terrain_changes, map_blocks = (
            self._terrain_observation(memory, map_id, map_width, map_height, x, y, facing)
            if mode == "overworld" and map_width and map_height else (False, (), b"")
        )
        message = (
            _message(tiles, covered_corner=learning)
            if mode in {"boot", "dialogue", "yes_no", "battle_dialogue", "learn_move"}
            else ""
        )
        map_name = MAP_NAMES.get(map_id, f"Map {map_id:02X}")
        if 0x0C <= map_id <= 0x24:
            map_name = f"Route {map_id - 0x0B}"
        story_flags = _story_flags(memory) if in_world else ()
        return Observation(
            mode=mode,
            map_id=map_id,
            map_name=map_name if in_world else "",
            x=x,
            y=y,
            facing=facing,
            badges=memory[BADGES] if in_world else 0,
            team=team,
            moves=moves,
            enemy_hp=_word(memory, ENEMY_HP) if in_battle else 0,
            battle_kind=battle_kind,
            cursor=_menu_cursor(memory, tiles, mode),
            screen_text=rows if mode != "overworld" else (),
            message=message,
            inventory=inventory,
            story_flags=story_flags,
            active_slot=active_slot,
            enemy_name=_name(bytes(memory[ENEMY_NAME:ENEMY_NAME + 11])) if in_battle else "",
            map_width=map_width,
            map_height=map_height,
            last_outdoor=memory[LAST_OUTDOOR] if in_world else None,
            cuttable_ahead=cuttable_ahead,
            terrain_changes=terrain_changes,
            map_blocks=map_blocks,
            enemy_status=memory[ENEMY_STATUS] if in_battle else 0,
            safari_steps_remaining=_word(memory, SAFARI_STEPS) if "safari_active" in story_flags else None,
            surfing=in_world and memory[WALK_BIKE_SURF_STATE] == 2,
            strength_active=in_world and bool(memory[STATUS_FLAGS_1] & 1),
            boulders=self._boulder_positions(memory, map_id, map_width, map_height,
                                            "victory_road_boulder_dropped" in story_flags) if mode == "overworld" else (),
            viridian_aisle_blocked=(map_id == 0x2D and memory[VIRIDIAN_HIKER_MAP_X] == 10 + 4
                                    and memory[VIRIDIAN_HIKER_MAP_Y] in (2 + 4, 3 + 4)),
            last_blackout_map=memory[LAST_BLACKOUT_MAP] if in_world else None,
            inventory_quantities=quantities,
            money=int(cash) if cash.isdecimal() else None,
            shop_item_id=memory[CURRENT_ITEM] if map_id == 0xAE else None,
            shop_quantity=memory[ITEM_QUANTITY] if map_id == 0xAE else None,
        )
