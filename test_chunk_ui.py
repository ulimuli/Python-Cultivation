"""Real Tk integration for a bounded camera into continent-sized terrain."""
import unittest
import time
from types import SimpleNamespace
from unittest.mock import patch

from main import Game
from mao_generator import Map_generator
from map_modes import MODES, WorldEconomy
from saves import capture
from map_ui_test_support import wait_for_map


class ChunkUIIntegrationTests(unittest.TestCase):
    def test_camera_layers_inspection_zoom_and_lazy_reload(self):
        factory = lambda **kwargs:Map_generator(settlements=15,**kwargs)
        with patch('location.WorldEconomy',side_effect=lambda seed,generation:WorldEconomy(143,7)), \
                patch('main.Map_generator',side_effect=factory):
            game = Game(); game.window(False)
        clone = None
        errors = []
        game.root.report_callback_exception = lambda *args:errors.append(args)
        try:
            game.root.update()
            game.fit_map_view()
            terrain = game.current_map.terrain
            self.assertTrue(terrain.is_chunked)
            self.assertEqual((terrain.width,terrain.height),(16000,16000))
            self.assertEqual(set(game.loc_sys.tiles_col),set(terrain.settlements))
            lines = game.map.get('1.0','end-1c').splitlines()
            self.assertEqual((len(lines),len(lines[0])),(game.map_viewport.height,game.map_viewport.width))
            self.assertEqual((len(lines[0]),len(lines)),game.map_cell_capacity())
            self.assertEqual(game.map.get(game.map_index(game.cur_loc)), '*')
            position,clock = game.cur_loc,game.loc_sys.economy_time
            far = terrain.settlements[0]
            game.show_map_coord(far); game.root.update()
            index = game.map_index(far)
            box = game.map.bbox(index)
            self.assertIsNotNone(box)
            game.inspect_map_click(SimpleNamespace(x=box[0]+1,y=box[1]+1))
            self.assertEqual(game.selected_tile,far)
            self.assertIn('selected',game.map.tag_names(index))
            self.assertIn(str(far[0]),game.map_details.get('1.0','end'))
            for mode in MODES:
                game.map_mode.set(mode); game.change_map_mode()
                self.assertEqual(game.map_viewport.coord_from_index(index),far)
            before = game.map_viewport.coord_from_index(game.map.index('@50,50'))
            game.map.event_generate('<Control-MouseWheel>',delta=120,x=50,y=50)
            wait_for_map(game)
            self.assertEqual(game.map_zoom.size,13)
            self.assertEqual(game.map_viewport.coord_from_index(game.map.index('@50,50')),before)
            self.assertEqual((game.map_viewport.width,game.map_viewport.height),game.map_cell_capacity())
            game.root.geometry('1450x950')
            deadline = time.monotonic()+.3
            while time.monotonic() < deadline:
                game.root.update(); time.sleep(.01)
            wait_for_map(game)
            self.assertEqual((game.map_viewport.width,game.map_viewport.height),game.map_cell_capacity())
            at_start = game.map_viewport.bounds
            for _ in range(3):
                game.map.event_generate('<Control-MouseWheel>',delta=-480,x=100,y=100)
                game.root.update()
            wait_for_map(game)
            self.assertGreater(game.map_viewport.scale,1)
            top,left,bottom,right = game.map_viewport.bounds
            self.assertGreater((bottom-top)*(right-left),(at_start[2]-at_start[0])*(at_start[3]-at_start[1]))
            self.assertEqual((game.cur_loc,game.loc_sys.economy_time),(position,clock))
            for _ in range(4):
                game.map.event_generate('<Control-MouseWheel>',delta=-480,x=100,y=100)
                game.root.update()
            wait_for_map(game)
            self.assertEqual(game.map_viewport.bounds,(0,0,16000,16000))
            self.assertEqual(game.map.get(game.map_index(position)),'*')
            self.assertEqual(game.map.get('1.0','end-1c').count('*'),1)
            box = game.map.bbox(game.map_index(position))
            self.assertIsNotNone(box)
            game.inspect_map_click(SimpleNamespace(x=box[0]+1,y=box[1]+1))
            self.assertEqual(game.selected_tile,position)
            for mode in MODES:
                game.map_mode.set(mode); game.change_map_mode()
                self.assertEqual(game.map_viewport.bounds,(0,0,16000,16000))
                self.assertEqual(game.map.get(game.map_index(position)),'*')
            game.update_caravan_markers()
            self.assertEqual(game.map.get(game.map_index(position)),'*')
            game.map_zoom.reset(); game.root.update()
            self.assertEqual(game.map_viewport.scale,1)
            game.scroll_map('y','moveto',.1)
            self.assertEqual(game.map_viewport.origin[0],1600)
            game.center_map()
            self.assertIsNotNone(game.map_index(position))
            self.assertEqual((game.cur_loc,game.loc_sys.economy_time),(position,clock))
            game.loc(); game.root.update(); game.loc_sys.loc_map(); game.root.update()
            game.loc_sys.close_inv()
            snapshot = capture(game)
            self.assertIsInstance(snapshot['terrain'],dict)
            clone = Game(); clone.window(False,snapshot=snapshot); clone.root.withdraw()
            self.assertEqual(clone.current_map.terrain.descriptor(),terrain.descriptor())
            self.assertEqual(clone.loc_sys.caravans.to_state(),game.loc_sys.caravans.to_state())
            self.assertLessEqual(len(terrain._chunks),terrain.max_chunks)
            self.assertFalse(errors)
        finally:
            game.root.destroy()
            if clone is not None: clone.root.destroy()
