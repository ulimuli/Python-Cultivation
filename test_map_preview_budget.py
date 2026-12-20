"""Large window previews bound terrain work while retaining precise features."""
import unittest

from chunk_world import ChunkTerrain
from map_modes import WorldEconomy
from map_rendering import FrameRequest, render_frame


class CountedTerrain:
    def __init__(self, terrain):
        self.terrain = terrain
        self.queries = 0

    def __getattr__(self, name):
        return getattr(self.terrain, name)

    def sample_tile(self, row, column):
        self.queries += 1
        return self.terrain.sample_tile(row, column)


class MapPreviewBudgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.terrain = ChunkTerrain(184)
        cls.economy = WorldEconomy(184, generation=7)
        cls.economy.attach(cls.terrain)
        cls.economy.hubs = dict.fromkeys(cls.terrain.settlements[::3])
        cls.request = FrameRequest((0, 0, 16000, 16000), 762, 212,
                                   'Regions', 'All goods', preview_limit=24000)
        counted = CountedTerrain(cls.terrain)
        cls.cells = render_frame(cls.economy, counted, cls.request)
        cls.query_count = counted.queries

    def assert_coordinates_in_bins(self, cells, request):
        top, left, bottom, right = request.bounds
        rows, columns = bottom-top, right-left
        self.assertEqual(len(cells), request.height)
        for y, line in enumerate(cells):
            self.assertEqual(len(line), request.width)
            for x, (_, _, coord) in enumerate(line):
                row, column = coord
                self.assertLessEqual(top+y*rows//request.height, row)
                self.assertLess(row, top+(y+1)*rows//request.height)
                self.assertLessEqual(left+x*columns//request.width, column)
                self.assertLess(column, left+(x+1)*columns//request.width)

    def feature_bin(self, coord):
        row, column = coord
        return ((row+1)*self.request.height-1)//16000, ((column+1)*self.request.width-1)//16000

    def test_full_window_limits_ground_sampling_to_under_one_hundred_thousand(self):
        self.assertLess(self.query_count, 100000)
        self.assertLess(self.query_count, 762*212*4/6)
        self.assertEqual(sum(len(line) for line in self.cells), 762*212)

    def test_every_settlement_and_city_bin_retains_an_exact_feature_coordinate(self):
        settlement_bins, city_bins = {}, {}
        for coord in self.terrain.settlements:
            settlement_bins.setdefault(self.feature_bin(coord), set()).add(coord)
        for coord in self.economy.hubs:
            city_bins.setdefault(self.feature_bin(coord), set()).add(coord)
        for (y, x), coordinates in settlement_bins.items():
            glyph, color, coord = self.cells[y][x]
            if (y, x) in city_bins:
                self.assertEqual((glyph, color), ('@', '#ffc76b'))
                self.assertIn(coord, city_bins[y, x])
            else:
                self.assertEqual((glyph, color), ('V', '#d6b76d'))
                self.assertIn(coord, coordinates)
        self.assertEqual({self.feature_bin(cell[2]) for line in self.cells for cell in line
                          if cell[0] in ('V', '@')}, set(settlement_bins))

    def test_every_emitted_coordinate_stays_inside_its_actual_display_bin(self):
        self.assert_coordinates_in_bins(self.cells, self.request)

    def test_all_regions_and_both_sides_of_all_regional_walls_remain_visible(self):
        glyphs = {cell[0] for line in self.cells for cell in line}
        self.assertTrue(set('nswec') <= glyphs, glyphs)
        self.assertTrue(set('CNSEW') <= glyphs, glyphs)
        self.assertTrue({'V', '@'} <= glyphs)

    def test_terrain_preview_retains_regional_ground_rivers_and_walls(self):
        request = FrameRequest(self.request.bounds, 762, 212, 'Terrain', 'All goods', preview_limit=24000)
        counted = CountedTerrain(self.terrain)
        cells = render_frame(self.economy, counted, request)
        glyphs = {cell[0] for line in cells for cell in line}
        self.assertTrue(set('0135dsoaCNSEW') <= glyphs, glyphs)
        self.assertLess(counted.queries, 100000)
        self.assert_coordinates_in_bins(cells, request)

    def test_local_one_tile_per_letter_remains_exact_above_preview_budget(self):
        bounds = (7880, 7760, 8092, 8522)
        limited = FrameRequest(bounds, 762, 212, 'Terrain', 'All goods', preview_limit=24000)
        exact = FrameRequest(bounds, 762, 212, 'Terrain', 'All goods', preview_limit=None)
        counted = CountedTerrain(self.terrain)
        actual = render_frame(self.economy, counted, limited)
        self.assertEqual(counted.queries, 762*212)
        expected = render_frame(self.economy, self.terrain, exact)
        self.assertEqual(actual, expected)
        self.assert_coordinates_in_bins(actual, limited)
        for y, line in enumerate(actual):
            for x, cell in enumerate(line):
                self.assertEqual(cell[2], (bounds[0]+y, bounds[1]+x))


if __name__ == '__main__':
    unittest.main()
