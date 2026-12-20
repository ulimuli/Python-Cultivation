"""Real UI regressions for canceled camera jobs and incremental map markers."""
import gc
import time
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from main import Game
from mao_generator import Map_generator
from map_modes import WorldEconomy
from map_rendering import FrameCancelled, LatestMapRenderer
from map_ui_test_support import wait_for_map
from saves import capture


class MapRenderJobTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        factory = lambda **kwargs: Map_generator(settlements=15, **kwargs)
        with patch('location.WorldEconomy', side_effect=lambda seed, generation: WorldEconomy(143, 7)), \
                patch('main.Map_generator', side_effect=factory):
            cls.game = Game(); cls.game.window(False)
        cls.errors = []
        cls.game.root.report_callback_exception = lambda *args: cls.errors.append(args)
        wait_for_map(cls.game)

    @classmethod
    def tearDownClass(cls):
        renderer = cls.game._map_renderer
        cls.game.close_map_render()
        if renderer is not None: renderer.executor.shutdown(wait=True)
        cls.game.root.destroy()
        gc.collect()

    def setUp(self):
        game = self.game
        wait_for_map(game)
        game.map_mode.set('Terrain'); game.map_goods.set('All goods')
        game.selected_tile = None; game.trade_route_coords = ()
        game.map_zoom.reset(); game.show_map_coord((8000, 8000))
        wait_for_map(game)
        self.snapshot = capture(game); self.snapshot.pop('saved_at')

    def tearDown(self):
        wait_for_map(self.game)
        after = capture(self.game); after.pop('saved_at')
        self.assertEqual(after, self.snapshot)
        self.assertFalse(self.errors)

    def pump_until(self, condition, timeout=5):
        deadline = time.monotonic()+timeout
        while time.monotonic() < deadline:
            self.game.root.update()
            if condition(): return
            time.sleep(.005)
        self.fail('UI condition did not occur')

    def test_pending_pan_moves_picture_and_click_coordinates_without_waiting_for_terrain(self):
        game = self.game
        old_view = game._map_display_viewport
        old_cells = game.map_cells
        image = game.map.find_withtag('_terrain')[0]
        old_image_position = game.map.coords(image)
        entered, release = Event(), Event()
        original = LatestMapRenderer._prepare
        def held(renderer, request, cancel, previous):
            entered.set()
            if not release.wait(5): raise RuntimeError('Worker release timed out')
            return original(renderer, request, cancel, previous)
        try:
            with patch.object(LatestMapRenderer, '_prepare', held):
                game.pan_map(3, 0, deferred=True)
                self.assertTrue(game._map_frame_pending)
                self.pump_until(entered.is_set)
                ticked = []
                game.root.after(1, lambda: ticked.append(True))
                self.pump_until(lambda: ticked)
                self.assertIs(game.map_cells, old_cells)
                self.assertNotEqual(game.map_viewport.bounds, old_view.bounds)
                self.assertEqual(game.display_map_viewport().bounds, game.map_viewport.bounds)
                self.assertEqual(game.map._preview_bounds, game.map_viewport.bounds)
                self.assertNotEqual(game.map.coords(image), old_image_position)
                box = game.map.bbox('10.10')
                expected = game.map_viewport.coord_from_index('10.10')
                game.inspect_map_click(SimpleNamespace(x=box[0]+1, y=box[1]+1))
                self.assertEqual(game.selected_tile, expected)
                release.set()
                wait_for_map(game)
                self.assertEqual(game._map_display_viewport.bounds, game.map_viewport.bounds)
        finally:
            release.set()

    def test_only_latest_pan_is_installed_and_close_cancels_callback(self):
        game = self.game
        entered, release = Event(), Event()
        original = LatestMapRenderer._prepare
        def held(renderer, request, cancel, previous):
            entered.set()
            if not release.wait(5): raise RuntimeError('Worker release timed out')
            if cancel.is_set(): raise FrameCancelled()
            return original(renderer, request, cancel, previous)
        try:
            with patch.object(LatestMapRenderer, '_prepare', held), \
                    patch.object(game, 'install_map_frame', wraps=game.install_map_frame) as install:
                game.pan_map(2, 0, deferred=True)
                self.pump_until(entered.is_set)
                game.pan_map(0, 5, deferred=True)
                target = game.map_viewport.bounds
                release.set(); wait_for_map(game)
                self.assertEqual(install.call_count, 1)
                self.assertEqual(install.call_args.args[0].bounds, target)
            game.pan_map(1, 0, deferred=True)
            renderer = game._map_renderer
            game.close_map_render()
            renderer.executor.shutdown(wait=True)
            self.assertIsNone(game._map_render_after)
            self.assertIsNone(game._map_render_future)
            self.assertFalse(game._map_frame_pending)
            game.render_map(center=False)
        finally:
            release.set()

    def test_right_drag_moves_picture_repeatedly_while_terrain_worker_is_held(self):
        game = self.game
        entered, release = Event(), Event()
        original = LatestMapRenderer._prepare
        def held(renderer, request, cancel, previous):
            entered.set()
            if not release.wait(5): raise RuntimeError('Worker release timed out')
            return original(renderer, request, cancel, previous)
        old_origin = game.map_viewport.origin
        image = game.map.find_withtag('_terrain')[0]
        old_picture = game.map.coords(image)
        try:
            with patch.object(LatestMapRenderer,'_prepare',held):
                game.map.event_generate('<ButtonPress-3>',x=300,y=180)
                game.map.event_generate('<B3-Motion>',x=260,y=160)
                self.assertNotEqual(game.map_viewport.origin,old_origin)
                self.assertNotEqual(game.map.coords(image),old_picture)
                self.pump_until(entered.is_set)
                first_origin = game.map_viewport.origin
                first_picture = game.map.coords(image)
                game.map.event_generate('<B3-Motion>',x=200,y=120)
                self.assertNotEqual(game.map_viewport.origin,first_origin)
                self.assertNotEqual(game.map.coords(image),first_picture)
                self.assertEqual(game.map._preview_bounds,game.map_viewport.bounds)
                game.map.event_generate('<ButtonRelease-3>',x=200,y=120)
                self.assertEqual(game.map.cget('cursor'),'')
                release.set(); wait_for_map(game)
        finally:
            release.set()

    def test_world_zoom_returns_to_local_without_stale_bounds_or_marker_copies(self):
        game = self.game
        pointer = game.map.winfo_width()//2,game.map.winfo_height()//2
        game.map_zoom.set_level(-30,pointer,deferred=True)
        wait_for_map(game)
        self.assertEqual(game.map_viewport.bounds,(0,0,16000,16000))
        world_index = game.map.index(f'@{pointer[0]},{pointer[1]}')
        anchor = game.map_viewport.coord_from_index(world_index)
        game.map_zoom.set_level(12,pointer,deferred=True)
        wait_for_map(game)
        self.assertEqual(game.map_viewport.scale,1)
        self.assertEqual(game.map_index(anchor),game.map.index(f'@{pointer[0]},{pointer[1]}'))
        self.assertEqual(game._map_display_viewport.bounds,game.map_viewport.bounds)
        self.assertFalse(game._map_preview_active)
        self.assertIsNone(game.map._preview_bounds)
        self.assertEqual(len(game.map_cells),game.map_viewport.height)
        self.assertEqual(len(game.map_cells[0]),game.map_viewport.width)
        self.assertLessEqual(game.map.get('1.0','end-1c').count('*'),1)

    def test_failed_terrain_job_restores_display_coordinates_and_can_close_safely(self):
        game = self.game
        old_view = game._map_display_viewport
        self.snapshot['log'] += 'Map redraw failed: Drawing failed for test\n'
        with patch.object(LatestMapRenderer,'_prepare',side_effect=RuntimeError('Drawing failed for test')):
            game.pan_map(7,0,deferred=True)
            wait_for_map(game)
        self.assertEqual(game.map_viewport.bounds,old_view.bounds)
        self.assertIsNot(game.map_viewport,game._map_display_viewport)
        self.assertFalse(game._map_preview_active)
        self.assertIsNone(game.map._preview_bounds)
        index = '10.10'
        box = game.map.bbox(index)
        game.inspect_map_click(SimpleNamespace(x=box[0]+1,y=box[1]+1))
        self.assertEqual(game.selected_tile,game.map_cells[9][10][2])
        self.assertIn('Drawing failed for test',game.output.get('1.0','end'))
        game.pan_map(0,5,deferred=True)
        target = game.map_viewport.bounds
        wait_for_map(game)
        self.assertEqual(game._map_display_viewport.bounds,target)
        game.close_map_render()
        self.assertIsNone(game._map_pending_submit)
        game.render_map(center=False)

    def test_async_bitmap_failure_keeps_last_completed_grid_and_restores_camera(self):
        game = self.game
        game.root.geometry('2200x1300')
        game.root.update(); game.fit_map_view(deferred=True); wait_for_map(game)
        self.assertGreater(game.map_viewport.width*game.map_viewport.height,8192)
        old_view,old_cells,old_base = game._map_display_viewport,game.map_cells,game._map_display_base
        self.snapshot['log'] += 'Map redraw failed: Bitmap failed for test\n'
        try:
            with patch('ascii_canvas._prepare_bitmap',side_effect=RuntimeError('Bitmap failed for test')):
                game.pan_map(9,0,deferred=True)
                wait_for_map(game)
            self.assertEqual(game.map_viewport.bounds,old_view.bounds)
            self.assertIsNot(game.map_viewport,game._map_display_viewport)
            self.assertIs(game.map_cells,old_cells)
            self.assertIs(game._map_display_base,old_base)
            self.assertEqual(game.map.cells,old_base)
            self.assertFalse(game.map._raster_pending)
            self.assertFalse(game._map_preview_active)
            self.assertIsNone(game.map._preview_bounds)
            game.pan_map(0,5,deferred=True); wait_for_map(game)
            self.assertEqual(game._map_display_viewport.bounds,game.map_viewport.bounds)
        finally:
            game.root.geometry('1000x760')
            game.root.update(); game.fit_map_view(deferred=True); wait_for_map(game)

    def test_new_pan_cancels_old_async_bitmap_before_it_can_commit(self):
        game = self.game
        game.root.geometry('2200x1300')
        game.root.update(); game.fit_map_view(deferred=True); wait_for_map(game)
        self.assertGreater(game.map_viewport.width*game.map_viewport.height,8192)
        from ascii_canvas import _prepare_bitmap
        entered,release = Event(),Event()
        old_key,old_raster,old_cells = game._map_rendered_key,game.map._raster,game.map_cells
        def held(*args):
            entered.set()
            if not release.wait(5): raise RuntimeError('Bitmap worker release timed out')
            return _prepare_bitmap(*args)
        try:
            with patch('ascii_canvas._prepare_bitmap',held):
                game.pan_map(0,13,deferred=True)
                self.pump_until(entered.is_set)
                self.assertEqual(game._map_rendered_key,old_key)
                self.assertIs(game.map._raster,old_raster)
                self.assertIs(game.map_cells,old_cells)
                self.assertTrue(game._map_frame_pending)
                game.pan_map(4,0,deferred=True)
                target = game.map_viewport.bounds
                self.assertEqual(game.map._preview_bounds,target)
                release.set(); wait_for_map(game)
                self.assertEqual(game._map_display_viewport.bounds,target)
                self.assertEqual(game._map_base_previous[0].bounds,target)
                self.assertFalse(game.map._raster_pending)
                self.assertFalse(game._map_preview_active)
        finally:
            release.set()
            game.root.geometry('1000x760')
            game.root.update(); game.fit_map_view(deferred=True); wait_for_map(game)

    def test_wheel_burst_prepares_one_latest_frame(self):
        game = self.game
        with patch.object(game, 'fit_map_view', wraps=game.fit_map_view) as fit:
            for _ in range(8):
                game.map_zoom.handle(SimpleNamespace(delta=-480, num=None, x=100, y=100))
            self.assertEqual(fit.call_count, 0)
            wait_for_map(game)
            self.assertEqual(fit.call_count, 1)
        self.assertEqual(game.map_viewport.bounds, (0, 0, 16000, 16000))
        self.assertEqual(game.map.get('1.0', 'end-1c').count('*'), 1)

    def test_caravan_updates_keep_static_raster_and_highlights(self):
        game = self.game
        row, col = game.map_viewport.origin
        first, second = (row+10, col+10), (row+10, col+11)
        game.selected_tile = first; game.trade_route_coords = (first, second)
        game.map.tag_configure('trade_route', background='#4d5140')
        with patch.object(game.loc_sys.caravans, 'markers', return_value={first: []}):
            game.render_map(center=False)
            original_raster = game.map._raster.copy()
            with patch('map_text.draw_cells') as redraw, patch('map_text.patch_cells') as delta:
                game.update_caravan_markers()
                redraw.assert_not_called(); delta.assert_not_called()
        with patch.object(game.loc_sys.caravans, 'markers', return_value={second: []}), \
                patch('map_text.draw_cells') as redraw, \
                patch('map_text.patch_cells') as delta:
            game.update_caravan_markers()
            redraw.assert_not_called(); delta.assert_not_called()
            self.assertTrue((game.map._raster == original_raster).all())
            self.assertEqual(game.map.get(game.map_index(second)), '>')
            self.assertIn('selected', game.map.tag_names(game.map_index(first)))
            self.assertIn('trade_route', game.map.tag_names(game.map_index(first)))
            self.assertIn('trade_route', game.map.tag_names(game.map_index(second)))


if __name__ == '__main__':
    unittest.main()
