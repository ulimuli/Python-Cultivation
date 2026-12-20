"""Regression coverage for screen-filling, scalable letter map cameras."""
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from main import Game
from mao_generator import Map_generator
from map_modes import WorldEconomy
from map_ui_test_support import wait_for_map


class LargePanelCameraTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        factory = lambda **kwargs: Map_generator(settlements=15, **kwargs)
        with patch('location.WorldEconomy',
                   side_effect=lambda seed, generation: WorldEconomy(143, 7)), \
                patch('main.Map_generator', side_effect=factory):
            cls.game = Game()
            cls.game.window(False)
        cls.errors = []
        cls.game.root.report_callback_exception = lambda *args: cls.errors.append(args)
        cls.game.root.update()
        wait_for_map(cls.game)

    @classmethod
    def tearDownClass(cls):
        cls.game.root.destroy()

    def setUp(self):
        self.game.map_mode.set('Terrain')
        self.game.map_goods.set('All goods')
        self.game.selected_tile = None
        self.game.trade_route_coords = ()
        self.game.root.geometry('1400x900+0+0')
        self.game.root.update()
        self.game.map_zoom.reset()
        self.game.fit_map_view()
        self.game.center_map()
        self.game.root.update()
        wait_for_map(self.game)
        self.position = self.game.cur_loc
        self.clock = self.game.loc_sys.economy_time

    def tearDown(self):
        self.assertEqual(self.game.cur_loc, self.position)
        self.assertEqual(self.game.loc_sys.economy_time, self.clock)
        self.assertFalse(self.errors)

    def assert_panel_filled(self):
        game = self.game
        columns, rows = game.map_cell_capacity()
        lines = game.map.get('1.0', 'end-1c').splitlines()
        self.assertEqual((len(lines), len(lines[0])), (rows, columns))
        self.assertTrue(all(len(line) == columns for line in lines))
        self.assertEqual((game.map_viewport.width, game.map_viewport.height),
                         (columns, rows))
        border = (int(game.map.cget('borderwidth')) +
                  int(game.map.cget('highlightthickness')))
        usable_width = game.map.winfo_width() - 2*(border + int(game.map.cget('padx')))
        usable_height = game.map.winfo_height() - 2*(border + int(game.map.cget('pady')))
        glyph_width = game.map_zoom.font.measure('M')
        glyph_height = game.map_zoom.font.metrics('linespace')
        self.assertGreaterEqual(columns*glyph_width, usable_width)
        self.assertLess(columns*glyph_width, usable_width + glyph_width)
        self.assertGreaterEqual(rows*glyph_height, usable_height)
        self.assertLess(rows*glyph_height, usable_height + glyph_height)
        return columns, rows

    def test_four_k_panel_is_filled_at_normal_and_minimum_letter_size(self):
        game = self.game
        original = (game.map_viewport.width, game.map_viewport.height)
        game.root.geometry('3836x2109+0+0')
        game.root.update()
        started = time.perf_counter()
        game.fit_map_view()
        game.root.update()
        dimensions = self.assert_panel_filled()
        self.assertGreater(dimensions[0], original[0])
        self.assertGreater(dimensions[1], original[1])
        normal_seconds = time.perf_counter() - started
        started = time.perf_counter()
        game.map_zoom.set_level(6)
        game.root.update()
        small_dimensions = self.assert_panel_filled()
        self.assertGreater(small_dimensions[0], dimensions[0])
        self.assertGreater(small_dimensions[1], dimensions[1])
        print(f'4K camera: widget={game.map.winfo_width()}x{game.map.winfo_height()}, '
              f'font12={dimensions} {normal_seconds:.3f}s, '
              f'font6={small_dimensions} {time.perf_counter()-started:.3f}s', flush=True)
        self.assertLessEqual(len(game.current_map.terrain._chunks),
                             game.current_map.terrain.max_chunks)

    def test_zoom_pointer_world_bin_remains_under_pointer(self):
        game = self.game
        game.show_map_coord((8000, 8000))
        pointer = (320, 180)
        for level in (13, 12, 8, 6, 5, 4, 3, 4, 6, 12):
            index = game.map.index(f'@{pointer[0]},{pointer[1]}')
            before = game.map_viewport.coord_from_index(index)
            self.assertIsNotNone(before)
            game.map_zoom.set_level(level, pointer)
            game.root.update()
            after_index = game.map.index(f'@{pointer[0]},{pointer[1]}')
            self.assertEqual(game.map_index(before), after_index)
            coord = game.map_viewport.coord_from_index(after_index)
            self.assertEqual(game.map_index(coord), after_index)
            self.assert_panel_filled()

    def test_whole_world_and_shared_markers_keep_player_and_inspection(self):
        game = self.game
        for _ in range(8):
            game.map_zoom.handle(SimpleNamespace(delta=-480, num=None, x=320, y=180))
        wait_for_map(game)
        self.assertEqual(game.map_viewport.bounds, (0, 0, 16000, 16000))
        self.assert_panel_filled()
        index = game.map_index(game.cur_loc)
        player_bin = game.map_viewport.coord_from_index(index)
        # A caravan in the same coarse cell must never replace the player.
        with patch.object(game.loc_sys.caravans, 'markers',
                          return_value={game.cur_loc: [], player_bin: []}):
            game.update_caravan_markers()
            self.assertEqual(game.map.get(index), '*')
            self.assertEqual(game.map.get('1.0', 'end-1c').count('*'), 1)
            box = game.map.bbox(index)
            self.assertIsNotNone(box)
            game.inspect_map_click(SimpleNamespace(x=box[0]+1, y=box[1]+1))
            self.assertEqual(game.selected_tile, game.cur_loc)
            self.assertIn('selected', game.map.tag_names(index))
        game.update_caravan_markers()
        self.assertEqual(game.map.get(index), '*')
        self.assertEqual(game.map_viewport.text_index(
            game.map_viewport.coord_from_index(index)), index)

    def test_local_caravan_refresh_preserves_route_highlight(self):
        game = self.game
        row, col = game.map_viewport.origin
        coord = (row+10, col+10)
        game.trade_route_coords = (coord,)
        game.map.tag_configure('trade_route', background='#4d5140')
        with patch.object(game.loc_sys.caravans, 'markers', return_value={}):
            game.render_map(center=False)
        index = game.map_index(coord)
        self.assertIn('trade_route', game.map.tag_names(index))
        with patch.object(game.loc_sys.caravans, 'markers', return_value={coord: []}):
            game.update_caravan_markers()
            self.assertEqual(game.map.get(index), '>')
            self.assertIn('trade_route', game.map.tag_names(index))


if __name__ == '__main__':
    unittest.main()
