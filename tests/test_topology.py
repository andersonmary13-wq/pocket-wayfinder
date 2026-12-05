import unittest

from pocket_wayfinder.topology import MapExit, WorldTopology


def cartridge_fixture() -> bytes:
    rom = bytearray(0x10000)
    header_records = {
        0: bytes((0, 3, 4, 0, 0, 0, 0, 0, 0, 8, 1, 0, 0, 0, 0, 0, 0, 0, 254, 0, 0)),
        1: bytes((0, 4, 3, 0, 0, 0, 0, 0, 0, 0)),
        2: bytes((0, 3, 3, 0, 0, 0, 0, 0, 0, 0)),
    }
    warp_records = {0: (5, 2, 0, 2), 1: (2, 3, 0, 2), 2: (5, 3, 0, 255)}
    for map_id, header in header_records.items():
        address = 0x4100 + map_id * 48
        objects = 0x4500 + map_id * 16
        index = 0x01AE + map_id * 2
        rom[index:index + 2] = address.to_bytes(2, "little")
        rom[0xC23D + map_id] = 1
        record = header + objects.to_bytes(2, "little")
        rom[address:address + len(record)] = record
        rom[objects:objects + 6] = bytes((0, 1, *warp_records[map_id]))
    return bytes(rom)


def terrain_cartridge_fixture() -> bytes:
    rom = bytearray(cartridge_fixture())
    rom[0x4103:0x4105] = (0x4800).to_bytes(2, "little")
    rom[0x4800:0x480C] = bytes((1, 0, *([1] * 10)))
    rom[0xC7BE:0xC7CA] = bytes((1, 0, 0x49, 0, 0, 0, 0x30, 0, 0, 0, 0, 0))
    rom[0x3000:0x3002] = bytes((9, 255))
    rom[0x4900:0x4910] = bytes((9, 9, 9, 9, 0, 9, 9, 0, 9, 9, 9, 9, 9, 0, 0, 9))
    return bytes(rom)


def directional_terrain_fixture() -> bytes:
    rom = bytearray(terrain_cartridge_fixture())
    rom.extend(bytes(0x1A6F0 - len(rom)))
    rom[0x4800:0x480C] = bytes((0, *([1] * 11)))
    rom[0x4904] = 0x39
    rom[0x4906] = 0x52
    rom[0x490C] = 0x37
    rom[0x490E] = 0x51
    rom[0x4914] = 0x39
    rom[0x3000:0x3004] = bytes((0x39, 0x52, 0x51, 0xFF))
    rom[0x0C7E:0x0C85] = bytes((0, 0x39, 0x52, 0, 0x37, 0x39, 0xFF))
    rom[0x1A6CF:0x1A6D4] = bytes((0, 0x39, 0x37, 0x80, 0xFF))
    return bytes(rom)


class WorldTopologyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.world = WorldTopology(cartridge_fixture())

    def test_connection_is_limited_to_the_overlapping_border(self):
        exits = self.world.exits_toward(0, 1)
        self.assertEqual(exits, tuple(MapExit(1, x, 0, "up") for x in range(2, 8)))

    def test_route_selects_the_fewest_transitions(self):
        self.assertEqual(self.world.exits_toward(0, 2), (MapExit(2, 2, 5, "down"),))
        self.assertEqual(self.world.exits_toward(0, 2, blocked=frozenset({2})), ())

    def test_indoor_exit_uses_the_observed_outdoor_map(self):
        self.assertEqual(self.world.possible_exits(2), ())
        self.assertEqual(self.world.exits_toward(2, 1, last_outdoor=0), (MapExit(0, 3, 5, "down"),))

    def test_mansion_holes_are_scripted_exits_from_the_third_floor_only(self):
        rom = bytearray(cartridge_fixture())
        rom.extend(bytes(0x5225B - len(rom)))
        for map_id in (0xA5, 0xD6, 0xD7):
            pointer = 0x01AE + 2 * map_id
            rom[pointer:pointer + 2] = (0x4350).to_bytes(2, "little")
            rom[0xC23D + map_id] = 1
        rom[0x4350:0x435C] = bytes((0, 9, 15, 0, 0, 0, 0, 0, 0, 0, 0x60, 0x45))
        rom[0x52254:0x5225B] = bytes((14, 16, 14, 17, 14, 19, 0xFF))
        world = WorldTopology(rom)
        self.assertEqual(world.possible_exits(0xD7), (
            MapExit(0xA5, 16, 14), MapExit(0xA5, 17, 14), MapExit(0xD6, 19, 14),
        ))
        self.assertEqual(world.possible_exits(0xD6), ())
        self.assertEqual(world.exits_toward(0xD7, 0xD6), (MapExit(0xD6, 19, 14),))

    def test_terrain_uses_only_the_lower_left_subtile_of_each_cell(self):
        self.assertEqual(WorldTopology(terrain_cartridge_fixture()).walkable_terrain(0), frozenset({(3, 0), (2, 1)}))

    def test_live_block_replacements_produce_only_deltas_in_walkability(self):
        world = WorldTopology(terrain_cartridge_fixture())
        self.assertTrue(world.matches_layout(0, 0, 0x4800))
        self.assertFalse(world.matches_layout(0, 0, 0x4700))
        self.assertFalse(world.matches_layout(0, 1, 0x4800))
        layout = bytes((0, 1, *([1] * 10)))
        self.assertEqual(world.terrain_tile(0, layout, 1, 0), 9)
        self.assertIsNone(world.terrain_tile(0, layout, 8, 0))
        self.assertEqual(world.terrain_changes(0, layout), (
            (1, 0, True), (0, 1, True), (3, 0, False), (2, 1, False),
        ))
        self.assertEqual(world.terrain_changes(0, b""), ())

    def test_ledge_is_directed_and_precedes_pair_and_floor_checks(self):
        world = WorldTopology(directional_terrain_fixture())
        self.assertNotIn((0, 1), world.walkable_terrain(0))
        self.assertEqual(world.terrain_step(0, 0, 0, "down"), (0, 2))
        self.assertIsNone(world.terrain_step(0, 0, 2, "up"))
        self.assertIsNone(world.terrain_step(0, 1, 1, "left"))

    def test_land_pair_blocks_both_orders_without_blocking_other_walkable_edges(self):
        world = WorldTopology(directional_terrain_fixture())
        self.assertIn((0, 0), world.walkable_terrain(0))
        self.assertIn((1, 0), world.walkable_terrain(0))
        self.assertIsNone(world.terrain_step(0, 0, 0, "right"))
        self.assertIsNone(world.terrain_step(0, 1, 0, "left"))
        self.assertEqual(world.terrain_step(0, 1, 0, "down"), (1, 1))
        self.assertIsNone(world.terrain_step(0, 0, 0, "up"))

    def test_live_replacement_changes_the_collision_pair_for_the_same_coordinates(self):
        rom = bytearray(directional_terrain_fixture())
        rom[0x4924] = 0x39
        rom[0x4926] = 0x39
        layout = bytes((2, *([1] * 11)))
        world = WorldTopology(bytes(rom))
        self.assertIsNone(world.terrain_step(0, 0, 0, "right"))
        self.assertEqual(world.terrain_step(0, 0, 0, "right", map_blocks=layout), (1, 0))
        self.assertFalse(world.boulder_step_allowed(0, (0, 0), (1, 0)))
        self.assertTrue(world.boulder_step_allowed(0, (0, 0), (1, 0), map_blocks=layout))
