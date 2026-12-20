"""Legacy flat terrain can replace a world displayed by the native renderer."""
import tkinter as tk
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from ascii_canvas import MapCanvas
from main import Game
from map_modes import WorldEconomy
from map_viewport import MapViewport


class FlatCanvasMapTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.game = game = object.__new__(Game)
        game.root = self.root
        game.map = MapCanvas(self.root, width=320, height=160)
        game.map_viewport = MapViewport(512, 512)
        game.map_cells = None
        game._map_rendered_key = None
        game._map_install_revision = 0
        game.layer_cache = {}
        game.selected_tile = (1, 2)
        game.trade_route_coords = ((1, 1), (1, 2))
        game.map_mode = tk.StringVar(self.root, value='Terrain')
        game.map_goods = tk.StringVar(self.root, value='All goods')
        terrain = [list('3333333'), list('3200523'), list('3333333')]
        game.current_map = SimpleNamespace(terrain=terrain, player_pos=(1, 1))
        economy = WorldEconomy(712, 3)
        economy.attach(terrain)
        game.loc_sys = SimpleNamespace(world_economy=economy)
        self.markers = {(1, 3): ('convoy',)}
        game.map_caravan_markers = lambda: self.markers
        # Canvas has no Text insertion API. Catch accidental calls explicitly.
        game.map.insert = Mock(side_effect=AssertionError('Used Text insertion on native canvas'))

    def tearDown(self):
        self.game.close_map_render()
        self.game.map.close()
        self.root.destroy()

    def test_flat_terrain_replaces_chunked_view_without_text_insertion(self):
        game = self.game
        game.render_map()
        self.assertIsNone(game.map_viewport)
        self.assertEqual(game.map.get('2.1'), '*')
        self.assertEqual(game.map.get('2.3'), '>')
        self.assertEqual(game.map.get('2.2'), game.layer_symbol(1, 2))
        self.assertTrue(game.map.tag_ranges('selected'))
        self.assertTrue(game.map.tag_ranges('trade_route'))
        game.map.insert.assert_not_called()

    def test_player_and_caravan_movement_reuses_native_ground_and_restores_old_cells(self):
        game = self.game
        game.render_map()
        raster = game.map._raster
        game.current_map.player_pos = (1, 2)
        self.markers.clear()
        self.markers[1, 4] = ('convoy',)
        game.render_map(old=(1, 1), center=False)
        game.update_caravan_markers()
        self.assertIs(game.map._raster, raster)
        self.assertEqual(game.map.get('2.1'), game.layer_symbol(1, 1))
        self.assertEqual(game.map.get('2.3'), game.layer_symbol(1, 3))
        self.assertEqual(game.map.get('2.2'), '*')
        self.assertEqual(game.map.get('2.4'), '>')
        self.assertEqual(game.caravan_tiles, {(1, 4)})
        game.map.insert.assert_not_called()


if __name__ == '__main__':
    unittest.main()
