import copy
import time
import unittest
from types import SimpleNamespace

from world_view import overview
from map_viewport import MapViewport


class ReadOnlyEconomy:
    def __init__(self, villages=(), hubs=()):
        self.geography = SimpleNamespace(settlements=tuple(villages))
        self.hubs = dict.fromkeys(hubs)
        self.recipes = {}
        self.recipe_queries = []

    def specs(self, coord, terrain):
        self.recipe_queries.append(coord)
        return self.recipes.get(coord, ())

    def symbol(self, coord, terrain, mode, group='All goods'):
        terrain = {'6': '0', '7': '3', '8': '5'}.get(terrain, terrain)
        if terrain in 'CNSEW':
            return terrain
        if mode == 'Regions':
            return '~' if terrain == '5' else 'n'
        if mode == 'Production':
            return 'M' if any(spec[0] == group for spec in self.recipes.get(coord, ())) else '.'
        return terrain

    def color(self, coord, terrain, mode, symbol=None):
        return '#b7bfae'


class CountedRow(list):
    def __init__(self, values):
        super().__init__(values)
        self.scans = 0

    def __iter__(self):
        self.scans += 1
        return super().__iter__()


class PreviewLayout:
    def __init__(self, size):
        self.size = size

    def region(self, coord):
        row, col = coord
        x, y = (col+.5)/self.size*2-1, (row+.5)/self.size*2-1
        if abs(x) < .35 and abs(y) < .35:
            return 'central_continent'
        if abs(y) >= abs(x):
            return 'northern_plains' if y < 0 else 'southern_border'
        return 'western_desert' if x < 0 else 'eastern_sea'

    def is_wall(self, coord):
        row, col = coord
        major = self.region(coord)
        return any(0 <= r < self.size and 0 <= c < self.size and self.region((r, c)) != major
                   for r, c in ((row-1, col), (row+1, col), (row, col-1), (row, col+1)))


class PreviewWorld:
    """A giant world that fails if a renderer requests or iterates whole rows."""
    is_chunked = True
    width = height = 16000

    def __init__(self, villages=()):
        self.settlements = tuple(villages)
        self.layout = PreviewLayout(self.width)
        self.queries = 0

    def __getitem__(self, row):
        raise AssertionError('A procedural overview must not request terrain rows.')

    def __iter__(self):
        raise AssertionError('A procedural overview must not iterate the world.')

    def sample_tile(self, row, col):
        self.queries += 1
        coord = (row, col)
        if coord in self.settlements:
            return '2'
        major = self.layout.region(coord)
        if self.layout.is_wall(coord):
            return dict(northern_plains='N', southern_border='S', western_desert='W',
                        eastern_sea='E', central_continent='C')[major]
        return dict(northern_plains='s', southern_border='1', western_desert='d',
                    eastern_sea='o', central_continent='0')[major]


class PreviewEconomy(ReadOnlyEconomy):
    def __init__(self, terrain, hubs=()):
        super().__init__(terrain.settlements, hubs)
        self.geography.layout = terrain.layout

    def symbol(self, coord, terrain, mode, group='All goods'):
        if terrain in 'CNSEW':
            return terrain
        if mode == 'Regions':
            return dict(northern_plains='n', southern_border='s', western_desert='w',
                        eastern_sea='e', central_continent='c')[self.geography.layout.region(coord)]
        return super().symbol(coord, terrain, mode, group)


class LargeWorldOverviewTests(unittest.TestCase):
    def test_regions_show_villages_cities_caravans_and_player(self):
        terrain = [['0'] * 40 for _ in range(40)]
        villages = [(5, 5), (10, 10), (20, 20), (30, 30)]
        for r, c in villages:
            terrain[r][c] = '2'
        terrain[16][16] = 'N'
        economy = ReadOnlyEconomy(villages, hubs=((10, 10),))
        cells = overview(economy, terrain, (30, 30), markers=((20, 20),), width=20, height=20)
        by_coord = {cell[2]: cell for line in cells for cell in line}
        self.assertEqual(by_coord[(5, 5)][:2], ('V', '#d6b76d'))
        self.assertEqual(by_coord[(10, 10)][0], '@')
        self.assertEqual(by_coord[(20, 20)][0], '>')
        self.assertEqual(by_coord[(30, 30)][0], '*')
        self.assertEqual(by_coord[(16, 16)][0], 'N')
        self.assertIn('n', {cell[0] for line in cells for cell in line})
        self.assertFalse(economy.recipe_queries)

    def test_terrain_keeps_rivers_and_oases_at_overview_scale(self):
        terrain = [['0'] * 12 for _ in range(12)]
        # Each display cell covers 4 x 4 tiles. A two-tile-wide river and
        # a single small oasis remain visible without erasing forest patches.
        for r in range(4):
            terrain[r][1:3] = ['5', '5']
        terrain[5][5] = 'a'
        for r in range(8, 12):
            terrain[r][8:12] = ['1'] * 4
        cells = overview(ReadOnlyEconomy(), terrain, None, mode='Terrain', width=3, height=3)
        self.assertEqual(cells[0][0][0], '5')
        self.assertEqual(cells[1][1][:1], ('a',))
        self.assertEqual(cells[1][1][2], (5, 5))
        self.assertEqual(cells[2][2][0], '1')

    def test_goods_filter_prefers_matching_village_in_shared_cell(self):
        terrain = [['0'] * 12 for _ in range(12)]
        villages = ((1, 1), (2, 2))
        for r, c in villages:
            terrain[r][c] = '2'
        economy = ReadOnlyEconomy(villages)
        economy.recipes = {(1, 1): (('Wood path', 1, 'Common'),),
                           (2, 2): (('Metal path', 1, 'Common'),)}
        cells = overview(economy, terrain, None, mode='Production', group='Metal path', width=3, height=3)
        self.assertEqual(cells[0][0][0], 'M')
        self.assertEqual(cells[0][0][2], (2, 2))
        self.assertEqual(economy.recipe_queries, list(villages))

    def test_uneven_bins_keep_exact_feature_coordinates(self):
        terrain = [['0'] * 7 for _ in range(5)]
        cells = overview(ReadOnlyEconomy(), terrain, (2, 3), width=3, height=2,
                         markers=((-1, 0), (99, 99)))
        self.assertEqual(cells[1][1][0], '*')
        self.assertEqual(cells[1][1][2], (2, 3))
        self.assertEqual(sum(cell[0] == '*' for line in cells for cell in line), 1)

    def test_large_world_is_scanned_once_and_keeps_hundreds_of_villages(self):
        terrain = [CountedRow(['0'] * 600) for _ in range(600)]
        villages = tuple((r, c) for r in range(20, 600, 30) for c in range(20, 581, 40))
        for r, c in villages:
            terrain[r][c] = '2'
        economy = ReadOnlyEconomy(villages)
        before = copy.deepcopy(economy.hubs)
        started = time.perf_counter()
        cells = overview(economy, terrain, None)
        self.assertTrue(all(row.scans == 1 for row in terrain))
        self.assertEqual(sum(cell[0] == 'V' for line in cells for cell in line), len(villages))
        self.assertEqual(economy.hubs, before)
        self.assertFalse(economy.recipe_queries)
        # Generous enough for slow CI; the single-scan assertion protects the
        # performance improvement independently of wall-clock speed.
        self.assertLess(time.perf_counter() - started, 3)

    def test_earth_scale_preview_has_bounded_queries_and_real_feature_coordinates(self):
        villages = ((2000, 8000), (8000, 2000), (8000, 8000),
                    (8000, 14000), (14000, 8000), (14000, 8200))
        terrain = PreviewWorld(villages)
        economy = PreviewEconomy(terrain, hubs=((8000, 8000),))
        cells = overview(economy, terrain, (14000, 8000), markers=((14000, 8200),))
        glyphs = {cell[0] for line in cells for cell in line}
        self.assertTrue(set('nsewcCNSEWV@>*') <= glyphs)
        by_coord = {cell[2]: cell[0] for line in cells for cell in line}
        self.assertEqual(by_coord[(2000, 8000)], 'V')
        self.assertEqual(by_coord[(8000, 2000)], 'V')
        self.assertEqual(by_coord[(8000, 8000)], '@')
        self.assertEqual(by_coord[(14000, 8000)], '*')
        self.assertEqual(by_coord[(14000, 8200)], '>')
        self.assertLessEqual(terrain.queries, 80*32*9)


class MapViewportTests(unittest.TestCase):
    def test_coarse_cells_and_uneven_world_edges_use_the_same_bins(self):
        camera = MapViewport(101,79,width=20,height=12,scale=8)
        self.assertEqual(camera.bounds,(0,0,79,101))
        for row in range(camera.height):
            for col in range(camera.width):
                coord = camera.world_coord(row,col)
                self.assertEqual(camera.text_index(coord),f'{row+1}.{col}')
        self.assertEqual(camera.text_index((78,100)),'12.19')
        camera.resize(10,8,anchor=(78,100),scale=2)
        self.assertEqual(camera.bounds,(63,81,79,101))
        self.assertEqual(camera.text_index((78,100)),'8.9')

    def test_center_pan_and_indices_use_absolute_world_coordinates(self):
        camera = MapViewport(16000, 16000)
        camera.center((12000, 11000))
        self.assertEqual(camera.origin, (11950, 10920))
        self.assertEqual(camera.text_index((12000, 11000)), '51.80')
        self.assertEqual(camera.coord_from_index('51.80'), (12000, 11000))
        self.assertIsNone(camera.text_index((20, 20)))
        self.assertIsNone(camera.coord_from_index('101.0'))
        self.assertIsNone(camera.coord_from_index('1.160'))
        camera.pan(-50000, -50000)
        self.assertEqual(camera.origin, (0, 0))
        camera.pan(50000, 50000)
        self.assertEqual(camera.bounds, (15900, 15840, 16000, 16000))

    def test_moving_player_only_pans_near_edge(self):
        camera = MapViewport(16000, 16000)
        camera.center((8000, 8000))
        original = camera.origin
        camera.ensure_visible((8001, 8001))
        self.assertEqual(camera.origin, original)
        camera.ensure_visible((8050, 8090))
        self.assertTrue(camera.contains((8050, 8090)))
        self.assertNotEqual(camera.origin, original)

    def test_window_reads_only_the_selected_rectangle(self):
        class Row:
            def __init__(self, world, row):
                self.world, self.row = world, row

            def __getitem__(self, cols):
                self.world.reads.append((self.row, cols.start, cols.stop))
                return '0' * (cols.stop-cols.start)

        class World:
            def __init__(self):
                self.reads = []

            def __getitem__(self, row):
                return Row(self, row)

        terrain = World()
        camera = MapViewport(16000, 16000, width=160, height=100)
        camera.center((8000, 8000))
        rows = camera.rows(terrain)
        self.assertEqual(len(rows), 100)
        self.assertTrue(all(len(row) == 160 for row in rows))
        self.assertEqual(len(terrain.reads), 100)
        self.assertTrue(all(start == 7920 and stop == 8080
                            for _, start, stop in terrain.reads))

    def test_small_old_map_clamps_camera_to_entire_world(self):
        camera = MapViewport(60, 40)
        camera.center((30, 30))
        self.assertEqual(camera.bounds, (0, 0, 40, 60))
        self.assertEqual(camera.coord_from_index('40.59'), (39, 59))


if __name__ == '__main__':
    unittest.main()
