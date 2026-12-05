"""Read physical map transitions from the operator's verified cartridge.

These are candidate exits. Story conditions, terrain, and actors still constrain
which transitions the agent can reach through ordinary button inputs.
"""

from collections import defaultdict, deque
from dataclasses import dataclass
from functools import lru_cache

from .model import DIRECTIONS


# English Red ROM locations and field layouts are documented by pret/pokered
# (pokered.sym, macros/scripts/maps.asm, and constants/map_data_constants.asm).
_HEADER_POINTERS = 0x01AE
_HEADER_BANKS = 0xC23D
_MAP_COUNT = 0xF8
_TILESET_TABLE = 0xC7BE
_TILESET_COUNT = 24
_LAND_COLLISIONS = (0x0C7E, 0x0CA0)
_LEDGE_TILES = (0x1A6CF, 0x1A6F0)
_MANSION_3F = 0xD7
_MANSION_HOLE_COORDS = (0x52254, 0x5225B)
_MANSION_HOLE_DESTINATIONS = (0xA5, 0xA5, 0xD6)
_LAST_OUTDOOR_MAP = 0xFF
_BORDER_CONNECTIONS = ((8, "up"), (4, "down"), (2, "left"), (1, "right"))
_MOVEMENT_CELLS = ((0, 0, 4), (1, 0, 6), (0, 1, 12), (1, 1, 14))
_FACING_AND_HELD = {"down": (0, 0x80), "up": (4, 0x40), "left": (8, 0x20), "right": (12, 0x10)}


@dataclass(frozen=True)
class MapExit:
    destination: int
    x: int
    y: int
    button: str = ""


@dataclass(frozen=True)
class MapHeader:
    width: int
    height: int
    connections: tuple[tuple[str, int, int], ...]
    warps: tuple[tuple[int, int, int], ...]
    tileset: int = -1
    layout: int = -1


def _rom_address(bank: int, address: int) -> int:
    if address < 0x4000:
        return address
    if address < 0x8000:
        return bank * 0x4000 + address - 0x4000
    raise ValueError("Map pointer does not reference the cartridge.")


def _word(rom: bytes, offset: int) -> int:
    return int.from_bytes(rom[offset:offset + 2], "little")


def _signed(byte: int) -> int:
    return byte - 256 if byte >= 128 else byte


def _terminated_rows(rom: bytes, bounds: tuple[int, int], size: int) -> tuple[bytes, ...]:
    start, end = bounds
    rows = []
    for offset in range(start, min(end, len(rom)), size):
        if rom[offset] == 0xFF:
            return tuple(rows)
        if offset + size > min(end, len(rom)):
            break
        rows.append(rom[offset:offset + size])
    return ()


def _read_header(rom: bytes, map_id: int) -> MapHeader:
    bank = rom[_HEADER_BANKS + map_id]
    offset = _rom_address(bank, _word(rom, _HEADER_POINTERS + 2 * map_id))
    tileset, height, width = rom[offset:offset + 3]
    width *= 2
    height *= 2
    layout = _rom_address(bank, _word(rom, offset + 3))
    mask = rom[offset + 9]
    cursor = offset + 10
    connections = []
    for bit, direction in _BORDER_CONNECTIONS:
        if mask & bit:
            shift = _signed(rom[cursor + (8 if direction in ("up", "down") else 7)])
            connections.append((direction, rom[cursor], shift))
            cursor += 11

    object_offset = _rom_address(bank, _word(rom, cursor))
    warp_count = rom[object_offset + 1]
    if warp_count > 32:
        raise ValueError("Map object data contains too many warp records.")
    warps = []
    for start in range(object_offset + 2, object_offset + 2 + warp_count * 4, 4):
        y, x, _, target_map = rom[start:start + 4]
        if 0 <= x < width and 0 <= y < height:
            warps.append((target_map, x, y))
    return MapHeader(width, height, tuple(connections), tuple(warps), tileset, layout)


def _border_exits(source: MapHeader, target: MapHeader, map_id: int, direction: str, shift: int):
    if direction in ("up", "down"):
        line = 0 if direction == "up" else source.height - 1
        return tuple(MapExit(map_id, x, line, direction)
                     for x in range(max(0, -shift), min(source.width, target.width - shift)))
    column = 0 if direction == "left" else source.width - 1
    return tuple(MapExit(map_id, column, y, direction)
                 for y in range(max(0, -shift), min(source.height, target.height - shift)))


def _warp_exit(header: MapHeader, target: int, x: int, y: int) -> MapExit:
    sides = [direction for on_edge, direction in ((x == 0, "left"), (x == header.width - 1, "right"),
             (y == 0, "up"), (y == header.height - 1, "down")) if on_edge]
    return MapExit(target, x, y, sides[0] if len(sides) == 1 else "")


class WorldTopology:
    def __init__(self, rom: bytes):
        self._rom = rom
        self._ledge_jumps = frozenset(_terminated_rows(rom, _LEDGE_TILES, 4))
        self._land_collisions = frozenset(
            (tileset, min(first, second), max(first, second))
            for tileset, first, second in _terminated_rows(rom, _LAND_COLLISIONS, 3)
        )
        self._headers: dict[int, MapHeader] = {}
        for map_id in range(_MAP_COUNT):
            try:
                header = _read_header(rom, map_id)
            except (IndexError, ValueError):
                continue
            if header.width and header.height:
                self._headers[map_id] = header
        self._routes: dict[int, tuple[MapExit, ...]] = {}
        self._arrivals: dict[int, set[int]] = defaultdict(set)
        for map_id, header in self._headers.items():
            exits = [_warp_exit(header, target, x, y) for target, x, y in header.warps if target in self._headers]
            if map_id == _MANSION_3F:
                # PokemonMansion3FDefaultScript handles these falls separately
                # from the map's ordinary stairs and doorway table.
                coords = _terminated_rows(rom, _MANSION_HOLE_COORDS, 2)
                exits.extend(MapExit(target, x, y) for (y, x), target in zip(coords, _MANSION_HOLE_DESTINATIONS)
                             if target in self._headers and x < header.width and y < header.height)
            for direction, destination, shift in header.connections:
                if destination in self._headers:
                    exits.extend(_border_exits(header, self._headers[destination], destination, direction, shift))
            self._routes[map_id] = tuple(exits)
            for exit in exits:
                self._arrivals[exit.destination].add(map_id)

    def dimensions(self, map_id: int) -> tuple[int, int]:
        header = self._headers.get(map_id)
        return (header.width, header.height) if header is not None else (0, 0)

    @lru_cache(maxsize=40)
    def _terrain_source(self, map_id: int) -> tuple[bytes, int, frozenset[int]] | None:
        header = self._headers.get(map_id)
        if header is None or not 0 <= header.tileset < _TILESET_COUNT:
            return None
        rom = self._rom
        table = _TILESET_TABLE + 12 * header.tileset
        layout_size = header.width * header.height // 4
        if table + 12 > len(rom) or not 0 <= header.layout <= len(rom) - layout_size:
            return None
        try:
            blocks = _rom_address(rom[table], _word(rom, table + 1))
            collision = _rom_address(3, _word(rom, table + 5))
            end = rom.index(0xFF, collision, collision + 96)
        except ValueError:
            return None
        return rom[header.layout:header.layout + layout_size], blocks, frozenset(rom[collision:end])

    @lru_cache(maxsize=40)
    def walkable_terrain(self, map_id: int) -> frozenset[tuple[int, int]]:
        """Return candidate walking tiles from the original, unmodified terrain."""
        source = self._terrain_source(map_id)
        if source is None:
            return frozenset()
        layout, blocks, passable = source
        row_size = self._headers[map_id].width // 2
        rom = self._rom
        terrain = set()
        for index, block in enumerate(layout):
            start = blocks + block * 16
            if start + 16 > len(rom):
                return frozenset()
            base_x, base_y = (index % row_size) * 2, (index // row_size) * 2
            for dx, dy, sample in _MOVEMENT_CELLS:
                if rom[start + sample] in passable:
                    terrain.add((base_x + dx, base_y + dy))
        return frozenset(terrain)

    def matches_layout(self, map_id: int, tileset: int, address: int) -> bool:
        header = self._headers.get(map_id)
        if header is None or header.tileset != tileset:
            return False
        pointer = header.layout if header.layout < 0x4000 else 0x4000 + header.layout % 0x4000
        return address == pointer

    def terrain_tile(self, map_id: int, live_layout: bytes, x: int, y: int) -> int | None:
        source = self._terrain_source(map_id)
        if source is None or len(source[0]) != len(live_layout):
            return None
        header = self._headers[map_id]
        if not (0 <= x < header.width and 0 <= y < header.height):
            return None
        block = live_layout[y // 2 * (header.width // 2) + x // 2]
        sample = _MOVEMENT_CELLS[(y % 2) * 2 + x % 2][2]
        address = source[1] + block * 16 + sample
        return self._rom[address] if address < len(self._rom) else None

    def terrain_step(self, map_id: int, x: int, y: int, direction: str, *,
                     map_blocks: bytes = b"") -> tuple[int, int] | None:
        """Predict a same-map walking step or ledge jump on the cartridge terrain."""
        source = self._terrain_source(map_id)
        if source is None or direction not in DIRECTIONS:
            return None
        layout, _, passable = source
        layout = map_blocks or layout
        header = self._headers[map_id]
        dx, dy = DIRECTIONS[direction]
        next_x, next_y = x + dx, y + dy
        standing = self.terrain_tile(map_id, layout, x, y)
        ahead = self.terrain_tile(map_id, layout, next_x, next_y)
        if standing is None or ahead is None:
            return None
        facing, held = _FACING_AND_HELD[direction]
        if header.tileset == 0 and bytes((facing, standing, ahead, held)) in self._ledge_jumps:
            landing_x, landing_y = next_x + dx, next_y + dy
            if 0 <= landing_x < header.width and 0 <= landing_y < header.height:
                return landing_x, landing_y
            return None
        pair = (header.tileset, min(standing, ahead), max(standing, ahead))
        if ahead not in passable or pair in self._land_collisions:
            return None
        return next_x, next_y

    def boulder_step_allowed(self, map_id: int, player: tuple[int, int], destination: tuple[int, int], *,
                             map_blocks: bytes = b"") -> bool:
        """Check the floor under the player against the tile beyond the boulder."""
        source = self._terrain_source(map_id)
        if source is None:
            return False
        layout, _, passable = source
        layout = map_blocks or layout
        standing = self.terrain_tile(map_id, layout, *player)
        ahead = self.terrain_tile(map_id, layout, *destination)
        if standing is None or ahead is None or ahead == 0x15 or ahead not in passable:
            return False
        pair = (self._headers[map_id].tileset, min(standing, ahead), max(standing, ahead))
        return pair not in self._land_collisions

    def terrain_changes(self, map_id: int, live_layout: bytes) -> tuple[tuple[int, int, bool], ...]:
        """Compare WRAM blocks with the original map and report changed walking cells."""
        source = self._terrain_source(map_id)
        if source is None:
            return ()
        layout, blocks, passable = source
        if len(live_layout) != len(layout) or live_layout == layout:
            return ()
        rom = self._rom
        row_size = self._headers[map_id].width // 2
        changes = []
        for index, (original, current) in enumerate(zip(layout, live_layout)):
            if original == current:
                continue
            before, after = blocks + original * 16, blocks + current * 16
            if max(before, after) + 16 > len(rom):
                continue
            base_x, base_y = (index % row_size) * 2, (index // row_size) * 2
            for dx, dy, sample in _MOVEMENT_CELLS:
                walkable = rom[after + sample] in passable
                if walkable != (rom[before + sample] in passable):
                    changes.append((base_x + dx, base_y + dy, walkable))
        return tuple(changes)

    @lru_cache(maxsize=8)
    def surfable_terrain(self, map_id: int) -> frozenset[tuple[int, int]]:
        """Read ocean tiles in the maps used for the Pallet sea crossing."""
        source = self._terrain_source(map_id)
        if source is None:
            return frozenset()
        width, height = self.dimensions(map_id)
        layout = source[0]
        return frozenset((x, y) for y in range(height) for x in range(width)
                         if self.terrain_tile(map_id, layout, x, y) == 0x14)

    def possible_exits(self, map_id: int, last_outdoor: int | None = None) -> tuple[MapExit, ...]:
        exits = self._routes.get(map_id, ())
        if last_outdoor not in self._headers or map_id not in self._headers:
            return exits
        header = self._headers[map_id]
        return exits + tuple(_warp_exit(header, last_outdoor, x, y) for target, x, y in header.warps
                             if target == _LAST_OUTDOOR_MAP)

    @lru_cache(maxsize=128)
    def _distances_to(self, destination: int, blocked: frozenset[int]) -> dict[int, int]:
        distances = {destination: 0}
        pending = deque([destination])
        while pending:
            reached = pending.popleft()
            for origin in self._arrivals.get(reached, ()):
                if origin not in blocked and origin not in distances:
                    distances[origin] = distances[reached] + 1
                    pending.append(origin)
        return distances

    def exits_toward(self, map_id: int, destination: int, *, last_outdoor: int | None = None,
                     blocked: frozenset[int] = frozenset()) -> tuple[MapExit, ...]:
        if map_id == destination or destination in blocked:
            return ()
        distances = self._distances_to(destination, blocked)
        exits = self.possible_exits(map_id, last_outdoor)
        candidates = tuple(exit for exit in exits if exit.destination in distances)
        if not candidates:
            return ()
        best = min(distances[exit.destination] for exit in candidates)
        return tuple(exit for exit in candidates if distances[exit.destination] == best)
