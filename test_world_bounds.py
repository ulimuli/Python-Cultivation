import unittest
from test_large_world_view import PreviewWorld, PreviewEconomy, ReadOnlyEconomy, CountedRow
from world_view import overview


class BoundedWorld:
    """Only point queries are supported, so a whole-world scan fails loudly."""
    is_chunked = True
    width = height = 16000

    def __init__(self, tiles=None, settlements=(), layout=None):
        self.tiles = tiles or {}
        self.settlements = tuple(settlements)
        self.layout = layout
        self.reads = []

    def __getitem__(self, row):
        raise AssertionError('Only bounded point samples may be requested.')

    def sample_tile(self, row, column):
        self.reads.append((row, column))
        return self.tiles.get((row, column), '0')


class BoundedWorldViewTests(unittest.TestCase):
    def assert_bin_coordinates(self, cells, bounds):
        top, left, bottom, right = bounds
        height, width = len(cells), len(cells[0])
        for y, line in enumerate(cells):
            for x, (_, _, (row, column)) in enumerate(line):
                self.assertLessEqual(top+y*(bottom-top)//height, row)
                self.assertLess(row, top+(y+1)*(bottom-top)//height)
                self.assertLessEqual(left+x*(right-left)//width, column)
                self.assertLess(column, left+(x+1)*(right-left)//width)

    def test_exact_local_chunk_view_samples_each_tile_once(self):
        class NoFrontierSearch:
            def region(self, coord):
                raise AssertionError('Exact local terrain needs no region bisection.')

        tiles = {(8001, 9001): '5', (8002, 9002): 'a', (8003, 9003): 'N'}
        terrain = BoundedWorld(tiles, layout=NoFrontierSearch())
        bounds = (8000, 9000, 8004, 9005)
        cells = overview(ReadOnlyEconomy(), terrain, None, mode='Terrain',
                         width=5, height=4, bounds=bounds)
        self.assertEqual(len(terrain.reads), 20)
        self.assertEqual(len(set(terrain.reads)), 20)
        self.assertEqual(cells[1][1][0], '5')
        self.assertEqual(cells[2][2][0], 'a')
        self.assertEqual(cells[3][3][0], 'N')
        self.assert_bin_coordinates(cells, bounds)

    def test_subrectangle_keeps_absolute_feature_coordinates_and_filters_others(self):
        villages = ((100, 200), (102, 202), (104, 204), (106, 206),
                    (99, 199), (108, 208))
        terrain = BoundedWorld(settlements=villages)
        economy = ReadOnlyEconomy(villages, hubs=((102, 202), (99, 199)))
        cells = overview(economy, terrain, (106, 206),
                         markers=((104, 204), (108, 208), (20, 20)),
                         width=4, height=4, bounds=(100, 200, 108, 208))
        by_coord = {cell[2]: cell[0] for line in cells for cell in line}
        self.assertEqual(by_coord[(100, 200)], 'V')
        self.assertEqual(by_coord[(102, 202)], '@')
        self.assertEqual(by_coord[(104, 204)], '>')
        self.assertEqual(by_coord[(106, 206)], '*')
        self.assertTrue(all(100 <= row < 108 and 200 <= col < 208
                            for row, col in terrain.reads))
        self.assertEqual(sum(cell[0] == '>' for line in cells for cell in line), 1)
        self.assert_bin_coordinates(cells, (100, 200, 108, 208))

    def test_offscreen_player_and_recipe_queries_are_filtered(self):
        villages = ((100, 200), (102, 202), (20, 20), (108, 208))
        terrain = BoundedWorld(settlements=villages)
        economy = ReadOnlyEconomy(villages)
        economy.recipes = {(102, 202): (('Metal path', 1, 'Common'),)}
        cells = overview(economy, terrain, (20, 20), mode='Production',
                         group='Metal path', width=2, height=2,
                         bounds=(100, 200, 108, 208))
        self.assertEqual(cells[0][0][0], 'M')
        self.assertEqual(cells[0][0][2], (102, 202))
        self.assertEqual(economy.recipe_queries, [(100, 200), (102, 202)])
        self.assertNotIn('*', {cell[0] for line in cells for cell in line})
        self.assert_bin_coordinates(cells, (100, 200, 108, 208))

    def test_shifted_uneven_bins_have_exact_inverse(self):
        terrain = BoundedWorld()
        bounds = (10, 20, 15, 27)
        cells = overview(ReadOnlyEconomy(), terrain, (12, 23),
                         width=3, height=2, bounds=bounds)
        self.assertEqual(cells[1][1][0], '*')
        self.assertEqual(cells[1][1][2], (12, 23))
        self.assert_bin_coordinates(cells, bounds)

    def test_dense_view_scans_only_selected_rows_and_columns(self):
        terrain = [CountedRow(['0'] * 30) for _ in range(20)]
        terrain[5][8:10] = ['5', '5']
        terrain[7][12] = 'a'
        cells = overview(ReadOnlyEconomy(), terrain, None, mode='Terrain',
                         width=3, height=2, bounds=(5, 7, 9, 13))
        self.assertFalse(any(row.scans for row in terrain))
        self.assertEqual(cells[0][0][0], '5')
        self.assertEqual(cells[1][2][0], 'a')
        self.assert_bin_coordinates(cells, (5, 7, 9, 13))

    def test_bounds_clamp_to_world_and_resolution_to_visible_tiles(self):
        terrain = [['0'] * 7 for _ in range(5)]
        cells = overview(ReadOnlyEconomy(), terrain, None, mode='Terrain',
                         width=80, height=32, bounds=(-10, -10, 2, 3))
        self.assertEqual((len(cells), len(cells[0])), (2, 3))
        self.assert_bin_coordinates(cells, (0, 0, 2, 3))
        cells = overview(ReadOnlyEconomy(), terrain, None,
                         bounds=(4, 6, 99, 99))
        self.assertEqual(cells[0][0][2], (4, 6))
        for bounds in ((5, 0, 7, 7), (0, 7, 5, 9), (3, 3, 2, 2)):
            with self.subTest(bounds=bounds), self.assertRaises(ValueError):
                overview(ReadOnlyEconomy(), terrain, None, bounds=bounds)

    def test_wall_from_neighbor_bin_is_never_drawn_outside_its_real_bin(self):
        class Frontier:
            def region(self, coord):
                return 'left' if coord[1] < 51 else 'right'

        terrain = BoundedWorld({(r, 51): 'N' for r in range(10, 14)}, layout=Frontier())
        bounds = (10, 40, 14, 60)
        cells = overview(ReadOnlyEconomy(), terrain, None, mode='Terrain',
                         width=4, height=2, bounds=bounds)
        self.assertTrue(any(line[2][0] == 'N' for line in cells))
        self.assertTrue(all(line[1][0] != 'N' for line in cells))
        self.assert_bin_coordinates(cells, bounds)
        self.assertTrue(all(10 <= row < 14 and 40 <= column < 60
                            for row, column in terrain.reads))

    def test_whole_world_explicit_bounds_match_legacy_and_keep_bounded_queries(self):
        villages = ((2000, 8000), (8000, 2000), (8000, 8000),
                    (8000, 14000), (14000, 8000), (14000, 8200))
        terrain = PreviewWorld(villages)
        economy = PreviewEconomy(terrain, hubs=((8000, 8000),))
        expected = overview(economy, terrain, (14000, 8000), markers=((14000, 8200),))
        terrain.queries = 0
        actual = overview(economy, terrain, (14000, 8000), markers=((14000, 8200),),
                          bounds=(0, 0, 16000, 16000))
        self.assertEqual(actual, expected)
        self.assertLessEqual(terrain.queries, 80*32*9)
        self.assert_bin_coordinates(actual, (0, 0, 16000, 16000))

    def test_zoomed_subset_queries_depend_on_screen_size_not_world_area(self):
        terrain = PreviewWorld()
        economy = PreviewEconomy(terrain)
        bounds = (4000, 4000, 12000, 12000)
        cells = overview(economy, terrain, None, width=48, height=20, bounds=bounds)
        self.assertLessEqual(terrain.queries, 48*20*9)
        self.assert_bin_coordinates(cells, bounds)
        self.assertTrue(set('CNSEW').intersection(cell[0] for line in cells for cell in line))


if __name__ == '__main__':
    unittest.main()
