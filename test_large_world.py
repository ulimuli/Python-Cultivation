"""Large worlds contain distributed settlements and local-scale landscapes."""
from collections import Counter, defaultdict, deque
import unittest

from mao_generator import DEFAULT_WORLD_HEIGHT, DEFAULT_WORLD_WIDTH, Map_generator
from regions import REGION_INFO, region_layout


class LargeWorldTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.generator = Map_generator(seed=12,generation=6)
        cls.world = cls.generator.generate()
        cls.layout = region_layout(12, cls.generator.width, cls.generator.height)
        cls.towns = defaultdict(list)
        cls.region_cells = defaultdict(list)
        cls.counts = defaultdict(Counter)
        for row, tiles in enumerate(cls.world):
            for column, tile in enumerate(tiles):
                region = cls.layout.region((row, column))
                cls.region_cells[region].append((row, column))
                cls.counts[region][tile] += 1
                if tile in '29':
                    cls.towns[region].append((row, column))

    def test_default_world_is_nine_times_the_old_area_and_has_sixty_towns_per_region(self):
        self.assertEqual((self.generator.width, self.generator.height), (600, 600))
        self.assertEqual((DEFAULT_WORLD_WIDTH, DEFAULT_WORLD_HEIGHT), (600, 600))
        self.assertEqual(sum(map(len, self.world)), 360000)
        self.assertEqual(sum(map(len, self.towns.values())), 300)
        self.assertEqual(set(self.towns), set(REGION_INFO))
        for region in REGION_INFO:
            self.assertEqual(len(self.towns[region]), 60, region)

    def test_settlements_cover_their_regions_instead_of_clustering_at_the_centre(self):
        for region in REGION_INFO:
            towns, cells = self.towns[region], self.region_cells[region]
            for axis in (0, 1):
                occupied_span = max(p[axis] for p in towns)-min(p[axis] for p in towns)
                regional_span = max(p[axis] for p in cells)-min(p[axis] for p in cells)
                self.assertGreater(occupied_span, regional_span*.65, (region, axis))
            self.assertEqual({self.layout.district(p)[1] for p in towns}, {0, 1})

    def test_ordinary_southern_home_and_real_snow_and_oasis_settlements(self):
        start = self.generator.start_position
        self.assertEqual(self.layout.region(start), 'southern_border')
        self.assertEqual(self.world[start[0]][start[1]], '9')
        self.assertEqual(sum(row.count('9') for row in self.world), 1)
        self.assertTrue(any(self.world[r][c] in '01'
                            for r in range(start[0]-2, start[0]+3)
                            for c in range(start[1]-2, start[1]+3)))
        for region, habitat in (('northern_plains', 's'), ('western_desert', 'a')):
            self.assertTrue(any(self.world[r][c] == habitat
                for tr, tc in self.towns[region]
                for r in range(max(1, tr-2), min(self.generator.height-1, tr+3))
                for c in range(max(1, tc-2), min(self.generator.width-1, tc+3))), region)

    def test_more_islands_oases_and_river_branches_without_roads_or_passes(self):
        self.assertFalse(any(tile in '678' for row in self.world for tile in row))
        self.assertGreater(sum(row.count('5') for row in self.world), 5000)
        self.assertTrue(any('55555' in ''.join(row) for row in self.world))
        self.assertGreater(self._components('eastern_sea', '01329'), 20)
        self.assertGreater(self._components('western_desert', 'a'), 10)
        northern = self.counts['northern_plains']
        self.assertGreater(northern['0']/northern.total(), .5)
        self.assertGreater(self.counts['eastern_sea']['o']/self.counts['eastern_sea'].total(), .6)

    def _components(self, region, tiles):
        remaining = {p for p in self.region_cells[region] if self.world[p[0]][p[1]] in tiles}
        count = 0
        while remaining:
            pending = deque([remaining.pop()])
            while pending:
                r, c = pending.popleft()
                for point in ((r-1, c), (r+1, c), (r, c-1), (r, c+1)):
                    if point in remaining:
                        remaining.remove(point)
                        pending.append(point)
            count += 1
        return count

    def test_density_scales_with_world_area_and_explicit_counts_still_work(self):
        for options, expected in (({}, 75), ({'cities': 4}, 15), ({'settlements': 100}, 100)):
            generator = Map_generator(300, 300, seed=29, generation=6, **options)
            world = generator.generate()
            self.assertEqual(sum(row.count('2')+row.count('9') for row in world), expected)
        first = Map_generator(90, 90, cities=3, seed=77,generation=6).generate()
        self.assertEqual(first, Map_generator(90, 90, cities=3, seed=77,generation=6).generate())

    def test_old_generation_defaults_remain_two_hundred_tiles_and_thirty_seven_towns(self):
        generator = Map_generator(seed=12, generation=5)
        world = generator.generate()
        self.assertEqual((generator.width, generator.height), (200, 200))
        self.assertEqual(sum(row.count('2')+row.count('9') for row in world), 37)


if __name__ == '__main__':
    unittest.main()
