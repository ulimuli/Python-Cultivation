"""Pass-free terrain keeps geography intact and applies shared speed penalties."""
from pathlib import Path
import copy
import math
import tempfile
import unittest

from geography import BASE_TRAVEL_HOURS, Geography, TERRAIN_SPEED
from Map import Map
from mao_generator import Map_generator, restore_missing_river


class SimpleTravelTests(unittest.TestCase):
    def test_mountains_and_water_slow_travel_without_blocking_it(self):
        terrain = [list('333333333'), list('32035o123'), list('333333333')]
        geo = Geography(terrain, 1, generation=4)
        route = geo.route((1, 1), (1, 7))
        self.assertEqual(route['path'], [(1, c) for c in range(1, 8)])
        self.assertEqual(route['hours'], 12+24+24+24+18+12)
        for code in ('3', '5', 'o'):
            coord = (1, terrain[1].index(code, 1))
            self.assertEqual(geo.speed_factor(coord), .5)
            self.assertEqual(geo.step_hours(coord, coord), 24)

    def test_all_biomes_share_one_distance_and_speed_formula(self):
        tiles = '01235678dsoa'
        width = len(tiles)+2
        terrain = [list('3'*width), list('3'+tiles+'3'), list('3'*width)]
        geo = Geography(terrain, 1, generation=4)
        for column, tile in enumerate(tiles, start=1):
            with self.subTest(tile=tile):
                self.assertEqual(geo.step_hours((1, 1), (1, column)),
                                 round(BASE_TRAVEL_HOURS/TERRAIN_SPEED[tile]))
        self.assertEqual(geo.step_hours((1, 1), (1, 3)), BASE_TRAVEL_HOURS)

    def test_legacy_rules_remain_available_for_freight_contracts(self):
        terrain = [list('3333333'), list('3268233'), list('3333333')]
        old = Geography(terrain, 1, generation=4, travel_version=1)
        new = Geography(terrain, 1, generation=4)
        self.assertEqual(old.route((1, 1), (1, 4)),
                         {'path': [(1, 1), (1, 2), (1, 3), (1, 4)],
                          'hours': 16, 'risk': 6})
        self.assertEqual(new.route((1, 1), (1, 4))['hours'], 48)
        blocked = [list('33333'), list('32323'), list('33333')]
        self.assertIsNone(Geography(blocked, 1, travel_version=1).route((1, 1), (1, 3)))
        self.assertEqual(Geography(blocked, 1).route((1, 1), (1, 3))['hours'], 36)

    def test_new_generation_preserves_mountains_and_rivers_without_passes(self):
        for generation in (4, 5):
            with self.subTest(generation=generation):
                kwargs = dict(width=60, height=50, cities=4, seed=12, generation=generation)
                new = Map_generator(**kwargs).generate()
                old = Map_generator(**kwargs, travel_version=1).generate()
                restored = [[{'7': '3', '8': '5'}.get(tile, tile) for tile in row]
                            for row in old]
                self.assertEqual(new, restored)
                self.assertFalse(any(tile in ('7', '8') for row in new for tile in row))
                self.assertTrue(any(tile == '5' for row in new for tile in row))
                self.assertTrue(any(tile == '3' for row in new[1:-1] for tile in row[1:-1]))

    def test_player_can_cross_terrain_but_cannot_leave_world(self):
        current = Map()
        current.terrain = [list('3333333'), list('3235o23'), list('3333333')]
        current.player_pos = (1, 1)
        for _ in range(4):
            self.assertTrue(current.move_player('right'))
        self.assertFalse(current.move_player('right'))
        self.assertFalse(current.move_player('up'))
        self.assertFalse(current.move_player('down'))
        geo = Geography(current.terrain, 1)
        self.assertIsNone(geo.step_hours((1, 1), (0, 1)))
        self.assertIsNone(geo.step_hours((1, 1), (1, 6)))

    def test_text_map_import_turns_old_passes_into_ordinary_terrain(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as directory:
            filename = Path(directory)/'map.txt'
            filename.write_text('333333\n397823\n333333\n', encoding='utf-8')
            current = Map()
            current.load_map(filename)
            self.assertEqual(current.terrain[1], list('303523'))
            self.assertTrue(current.can_move_to(1, 2))
            self.assertTrue(current.can_move_to(1, 3))

    def test_river_restoration_preserves_funded_legacy_journeys(self):
        world = ([list('3'*90)] + [list('3'+'0'*88+'3') for _ in range(88)]
                 + [list('3'*90)])
        start, end = (45, 8), (45, 70)
        # Old fast road tiles favor a detour; the new speed rules favor going
        # straight. Plain tiles in that detour are inside the restored channel.
        for column in range(8, 71):
            if not 26 <= column <= 40:
                world[40][column] = '6'
        for row, column in (start, end):
            world[row][column] = '2'
        original = copy.deepcopy(world)
        old_geo = Geography(world, 71, travel_version=1)
        route = dict(start=list(start), end=list(end), legacy_travel={})
        for direction, origin, target in (('forward', start, end), ('reverse', end, start)):
            old = old_geo.route(origin, target)
            route['legacy_travel'][direction] = dict(
                path=[list(point) for point in old['path']], hours=old['hours'],
                days=max(1, math.ceil(old['hours']/12)),
                step_hours=[old_geo.step_hours(a, b)
                            for a, b in zip(old['path'], old['path'][1:])])
        untouched = copy.deepcopy(route)
        unprotected = restore_missing_river(world, 71, start,
            routes=[dict(start=list(start), end=list(end))], travel_version=2)
        self.assertTrue(any(unprotected[r][c] != world[r][c]
                            for r, c in route['legacy_travel']['forward']['path']))
        restored = restore_missing_river(world, 71, start, routes=[route], travel_version=2)
        self.assertTrue(any('5' in row for row in restored))
        self.assertEqual(world, original)
        self.assertEqual(route, untouched)
        restored_geo = Geography(restored, 71, travel_version=1)
        for journey in route['legacy_travel'].values():
            for r, c in journey['path']:
                self.assertEqual(restored[r][c], world[r][c])
            self.assertEqual(journey['step_hours'],
                [restored_geo.step_hours(a, b)
                 for a, b in zip(journey['path'], journey['path'][1:])])


if __name__ == '__main__':
    unittest.main()
