"""Real Tk contracts for raster letters, live overlays and instant previews."""
import time
import tkinter as tk
import tkinter.font as tkfont
import unittest
import gc
import weakref
from concurrent.futures import ThreadPoolExecutor
from threading import Event, current_thread, main_thread
from unittest.mock import patch

from PIL import ImageTk

from ascii_canvas import MapCanvas
from map_zoom import attach_zoom


class MapCanvasTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.geometry('700x400+20+20')
        self.root.report_callback_exception = self.record_error
        self.errors = []
        self.map = MapCanvas(self.root, font=('Courier New', 12), padx=3, pady=4)
        self.map.pack(fill='both', expand=True)
        self.root.update()
        self.cells = [[(letter, '#88aa55', (row+100, column+200))
                       for column, letter in enumerate('0123456789')]
                      for row in range(4)]
        self.map.render_cells(self.cells)
        self.root.update()

    def record_error(self, *args):
        self.errors.append(args)

    def tearDown(self):
        self.root.destroy()
        self.assertFalse(self.errors)

    def test_letters_coordinates_color_and_font_metrics_match_grid(self):
        self.assertEqual(self.map.get('1.0', 'end-1c'), '\n'.join(['0123456789']*4))
        self.assertEqual(self.map.index('end'), '5.0')
        self.assertEqual(self.map.index('end-2c'), '4.9')
        self.assertEqual(self.map.get('2.4'), '4')
        self.assertEqual(self.map.tag_cget(self.map.tag_names('2.4')[0], 'foreground'), '#88aa55')
        x, y, width, height = self.map.bbox('3.5')
        self.assertEqual(self.map.index(f'@{x+1},{y+1}'), '3.5')
        self.assertEqual((x, y), (3+5*width, 4+2*height))
        self.assertEqual(self.map.cget('state'), 'disabled')
        self.assertEqual(len(self.map.find_all()), 1)

    def test_patches_are_atomic_and_only_rebuild_affected_tile(self):
        before = self.map.get('1.0', 'end-1c')
        with self.assertRaises(ValueError):
            self.map.patch_cells([(0, 1, ('*', '#ffff00', (0, 0))),
                                  (99, 0, ('x', '#ffffff', (0, 0)))])
        self.assertEqual(self.map.get('1.0', 'end-1c'), before)
        self.assertEqual(self.map.patch_cells([(0, 0, self.cells[0][0])]), 0)
        self.assertEqual(self.map.patch_cells([(0, 1, ('*', '#ffff00', (0, 0))),
                                               (0, 1, ('>', '#ff00ff', (0, 0)))]), 1)
        self.assertEqual(self.map.get('1.0', '1.3'), '0>2')
        self.assertEqual(self.map.tag_names('1.1'), ('map_color_#ff00ff',))
        self.assertEqual(len(self.map.find_withtag('_terrain')), 1)

    def test_live_markers_do_not_change_terrain_and_keep_highlights(self):
        self.map.tag_configure('selected', background='#334455', underline=True)
        self.map.tag_add('selected', '2.3', '2.4')
        original_bitmap = self.map._raster.copy()
        self.map.set_markers({(1, 3): ('*', '#ffdf75', (101, 203)),
                              (2, 5): ('>', '#ff9ce3', (102, 205))})
        self.root.update()
        self.assertEqual(self.map.get('2.3'), '*')
        self.assertEqual(self.map.get('3.5'), '>')
        self.assertEqual(self.map.get('1.0', 'end-1c').count('*'), 1)
        self.assertIn('selected', self.map.tag_names('2.3'))
        self.assertTrue((original_bitmap == self.map._raster).all())
        self.assertEqual(self.map.cells[1][3][0], '3')
        self.map.set_markers({})
        self.root.update()
        self.assertEqual(self.map.get('2.3'), '3')
        self.assertFalse(self.map.find_withtag('_markers'))

    def test_preview_pan_moves_existing_images_and_zoom_uses_completed_raster(self):
        item = self.map.find_withtag('_terrain')[0]
        original = self.map.coords(item)
        shape = self.map._raster.shape
        self.map.preview((100, 200, 104, 210), (101, 202, 105, 212), width=10, height=4)
        self.assertEqual(self.map.coords(item),
                         [original[0]-2*self.map.cell_width, original[1]-self.map.cell_height])
        self.assertIsNone(self.map._preview_item)
        self.map.preview((101, 202, 105, 212), (100, 200, 108, 220), width=10, height=4)
        self.assertIsNotNone(self.map._preview_item)
        self.assertEqual(self.map._raster.shape, shape)
        self.assertEqual(self.map.itemcget(item, 'state'), 'hidden')
        self.assertEqual(self.map._frame_bounds, (100, 200, 104, 210))
        self.map.render_cells(self.cells)
        self.root.update()
        self.assertIsNone(self.map._preview_item)
        self.assertEqual(self.map.itemcget(item, 'state'), 'normal')

    def test_cache_and_callbacks_are_bounded_and_cleaned_on_destroy(self):
        self.map.CACHE_TILES = 2
        self.map.CACHE_BYTES = 100000
        for letter in 'abcdefgh':
            self.map.patch_cells([(0, 0, (letter, '#ffffff', (100, 200)))])
        self.assertLessEqual(self.map.cache_stats['tiles'], 2)
        self.assertLessEqual(self.map.cache_stats['bytes'], 100000)
        self.map.tag_configure('selected', background='#123456')
        self.map.tag_add('selected', '1.0', '1.1')
        self.assertIsNotNone(self.map._overlay_job)
        self.map.destroy()
        self.root.update()
        self.assertTrue(self.map._closed)
        self.assertIsNone(self.map._overlay_job)
        self.assertIsNone(self.map._raster)

    def test_font_roundtrip_cannot_reuse_tiles_with_reassigned_glyph_ids(self):
        original_key = self.map._tiles[0, 0][3]
        self.map.configure(font=('Courier New', 10))
        self.map.preview((100, 200, 104, 210), (100, 200, 104, 210), width=10, height=4)
        self.map.configure(font=('Courier New', 12))
        changed = [[('abcdefghij'[column], '#ff1111', cell[2])
                    for column, cell in enumerate(row)] for row in self.cells]
        self.map.render_cells(changed)
        self.assertNotEqual(self.map._tiles[0, 0][3], original_key)
        self.assertEqual(self.map.get('1.0', '1.10'), 'abcdefghij')

    def test_preview_keeps_highlights_and_logical_cells_at_new_camera_positions(self):
        self.map.preview((100, 200, 104, 210), (101, 202, 105, 212), width=10, height=4)
        self.assertEqual(self.map.get('1.0'), '2')
        self.assertEqual(self.map.get('1.8'), ' ')
        self.map.set_markers({(3, 9): ('*', '#ffdf75', (104, 211))})
        self.map.tag_configure('selected', background='#334455', underline=True)
        self.map.tag_add('selected', '4.9', '4.10')
        self.map.flush_overlays()
        self.assertEqual(self.map.get('4.9'), '*')
        self.assertTrue(self.map.find_withtag('_highlight'))

    def test_large_grid_pan_preview_reuses_tiles_without_raster_assembly(self):
        cells = [[('0351'[column % 4], '#75a768', (row, column))
                  for column in range(640)] for row in range(220)]
        started = time.perf_counter()
        self.map.render_cells(cells)
        cold = time.perf_counter()-started
        items = self.map.find_withtag('_terrain')
        raster = self.map._raster
        started = time.perf_counter()
        self.map.preview((0, 0, 220, 640), (3, 5, 223, 645), width=640, height=220)
        pan = time.perf_counter()-started
        self.assertIs(self.map._raster, raster)
        self.assertEqual(self.map.find_withtag('_terrain'), items)
        self.assertLess(pan, .15)
        self.assertLess(len(items), 100)
        print(f'Bitmap letters: {len(cells)*len(cells[0]):,} cells; '
              f'cold={cold:.3f}s, pan preview={pan:.4f}s, tiles={len(items)}', flush=True)

    def pump_until(self, condition, timeout=5):
        deadline = time.monotonic()+timeout
        while not condition():
            self.root.update()
            if time.monotonic() > deadline:
                self.fail('Raster did not finish')
            time.sleep(.001)

    def test_async_raster_keeps_completed_content_until_coherent_swap(self):
        entered, release = Event(), Event()
        from ascii_canvas import _prepare_bitmap
        original = self.map.get('1.0', 'end-1c')
        changed = [[('X', '#ffaa55', cell[2]) for cell in row] for row in self.cells]
        def held(*args):
            entered.set()
            release.wait(5)
            return _prepare_bitmap(*args)
        completed = []
        try:
            with patch('ascii_canvas._prepare_bitmap', held):
                self.map.render_cells_async(changed, on_done=lambda: completed.append(True))
                self.pump_until(entered.is_set)
                self.assertTrue(self.map._raster_pending)
                self.assertEqual(self.map.get('1.0', 'end-1c'), original)
                release.set()
                self.pump_until(lambda: completed)
                self.assertFalse(self.map._raster_pending)
                self.assertEqual(self.map.get('1.0', 'end-1c'), '\n'.join(['X'*10]*4))
        finally:
            release.set()

    def test_preview_cancels_stale_async_swap_and_worker_errors_are_reported(self):
        changed = [[('X', '#ffaa55', cell[2]) for cell in row] for row in self.cells]
        completed = []
        future = self.map.render_cells_async(changed, on_done=lambda: completed.append(True))
        self.map.preview((100, 200, 104, 210), (101, 200, 105, 210), width=10, height=4)
        future.cancel()
        drain = self.map.cancel_raster(drain=True)
        self.pump_until(drain.done)
        self.assertFalse(completed)
        self.assertFalse(self.map._raster_pending)
        errors = []
        invalid = [[('\n', '#ffaa55', (0, 0))]]
        self.map.render_cells_async(invalid, on_error=errors.append)
        self.pump_until(lambda: errors)
        self.assertIsInstance(errors[0], ValueError)
        self.assertFalse(self.map._raster_pending)

    def test_font_change_without_camera_cancellation_reports_a_terminal_error(self):
        entered, release = Event(), Event()
        from ascii_canvas import _prepare_bitmap
        def held(*args):
            entered.set()
            release.wait(5)
            return _prepare_bitmap(*args)
        errors = []
        try:
            with patch('ascii_canvas._prepare_bitmap', held):
                self.map.render_cells_async(self.cells, on_error=errors.append)
                self.pump_until(entered.is_set)
                self.map.configure(font=('Courier New', 10))
                release.set()
                self.pump_until(lambda: errors)
                self.assertIsInstance(errors[0], RuntimeError)
                self.assertFalse(self.map._raster_pending)
        finally:
            release.set()

    def test_large_async_raster_slices_uploads_and_crops_zoom_preview(self):
        self.map.configure(font=('Courier New', 6))
        cells = [[('0351'[column % 4], '#75a768', (row, column))
                  for column in range(800)] for row in range(220)]
        ticks, completed = [], []
        ticking = True
        tick_job = None
        def tick():
            nonlocal tick_job
            ticks.append(time.perf_counter())
            if ticking:
                tick_job = self.root.after(5, tick)
        tick()
        self.map.render_cells_async(cells, on_done=lambda: completed.append(True))
        self.pump_until(lambda: completed)
        ticking = False
        self.root.after_cancel(tick_job)
        gaps = [b-a for a, b in zip(ticks, ticks[1:])]
        started = time.perf_counter()
        self.map.preview((0, 0, 220, 800), (0, 0, 440, 1600), width=800, height=220)
        preview = time.perf_counter()-started
        self.assertEqual(self.map._preview_photo.width(), 400*self.map.cell_width)
        self.assertEqual(self.map._preview_photo.height(), 110*self.map.cell_height)
        self.assertTrue(gaps)
        self.assertLess(max(gaps), .1)
        started = time.perf_counter()
        self.map.preview((0, 0, 440, 1600), (0, 0, 110, 400), width=800, height=220)
        zoom_in = time.perf_counter()-started
        self.assertTrue(self.map._preview_pending)
        self.assertFalse(self.map._preview_painted)
        self.pump_until(lambda: self.map._preview_painted)
        preview_painted = time.perf_counter()-started
        self.pump_until(lambda: not self.map._preview_pending)
        self.assertTrue(self.map._projection_tiles)
        print(f'Async bitmap 4K: max heartbeat gap={max(gaps):.4f}s, '
              f'zoom out={preview:.4f}s, zoom in={zoom_in:.4f}s, '
              f'first accurate zoom tile={preview_painted:.4f}s', flush=True)

    def test_projection_cancellation_drains_both_workers_before_releasing_ui(self):
        from ascii_canvas import _prepare_projection
        self.map.PREVIEW_PIXELS = 1
        entered, release = Event(), Event()
        def held(*args):
            entered.set()
            release.wait(5)
            return _prepare_projection(*args)
        try:
            with patch('ascii_canvas._prepare_projection', held):
                self.map.preview((100, 200, 104, 210), (100, 200, 102, 205), width=10, height=4)
                self.pump_until(entered.is_set)
                drain = self.map.cancel_raster(drain=True)
                self.root.update()
                self.assertFalse(drain.done())
                release.set()
                self.pump_until(drain.done)
                self.assertFalse(self.map._preview_pending)
                self.assertIsNone(self.map._projection_poll_job)
                self.assertFalse(self.map._projection_uploads)
        finally:
            release.set()

    def test_completed_raster_cancels_older_projection_before_it_can_paint(self):
        from ascii_canvas import _prepare_projection
        self.map.PREVIEW_PIXELS = 1
        entered, release = Event(), Event()
        def held(*args):
            entered.set()
            release.wait(5)
            return _prepare_projection(*args)
        changed = [[('X', '#ffaa55', cell[2]) for cell in row] for row in self.cells]
        completed = []
        try:
            with patch('ascii_canvas._prepare_projection', held):
                self.map.preview((100, 200, 104, 210), (100, 200, 102, 205), width=10, height=4)
                self.pump_until(entered.is_set)
                self.map.render_cells_async(changed, on_done=lambda: completed.append(True))
                self.pump_until(lambda: completed)
                self.assertFalse(self.map._preview_pending)
                self.assertIsNone(self.map._projection_poll_job)
                self.assertEqual(self.map.get('1.0'), 'X')
                release.set()
                drain = self.map.cancel_raster(drain=True)
                self.pump_until(drain.done)
                self.assertFalse(self.map.find_withtag('_projection'))
                self.assertEqual(self.map.get('1.0'), 'X')
        finally:
            release.set()

    def test_retired_upload_images_are_finalized_on_ui_before_worker_gc(self):
        # Automatic GC can hide a callback cycle by collecting it on the UI
        # thread first. Collect deliberately on a worker after cache eviction,
        # and keep any incorrectly finalized image alive for safe UI cleanup.
        gc.collect()
        enabled = gc.isenabled()
        gc.disable()
        finalized_on_ui, finalized_off_ui = [], []
        original = ImageTk.PhotoImage.__del__
        def watched(image):
            if current_thread() is main_thread():
                finalized_on_ui.append(id(image))
                original(image)
            else:
                finalized_off_ui.append(image)
        try:
            with patch.object(ImageTk.PhotoImage, '__del__', watched):
                self.map.CACHE_TILES = 1
                self.map.CACHE_BYTES = 1
                self.map.PREVIEW_PIXELS = 1
                for letter in 'abcd':
                    cells = [[(letter, '#ffaa55', (row, column))
                              for column in range(20)] for row in range(10)]
                    self.map.render_cells_async(cells)
                    self.pump_until(lambda: not self.map._raster_pending)
                    self.map.preview((0, 0, 10, 20), (0, 0, 5, 10), width=20, height=10)
                    self.pump_until(lambda: not self.map._preview_pending)
                self.map.render_cells(self.cells)
                drain = self.map.cancel_raster(drain=True)
                self.pump_until(drain.done)
                with ThreadPoolExecutor(max_workers=1, thread_name_prefix='map-test-gc') as worker:
                    worker.submit(gc.collect).result(timeout=5)
                self.assertTrue(finalized_on_ui)
                self.assertEqual(finalized_off_ui, [],
                                 'Retired map photos survived only through an unreachable callback cycle.')
        finally:
            for image in finalized_off_ui:
                original(image)
            finalized_off_ui.clear()
            if enabled:
                gc.enable()
            gc.collect()

    def test_closed_overview_font_is_not_left_for_worker_gc(self):
        original = tkfont.Font.__del__
        off_ui = []
        def watched(font):
            if current_thread() is main_thread():
                original(font)
            else:
                off_ui.append(font)
        def completed_and_canceled_overview():
            widget = MapCanvas(self.root)
            zoom = attach_zoom(widget)
            widget.PREVIEW_PIXELS = 1
            cells = [[('0', '#75a768', (row, column)) for column in range(20)] for row in range(10)]
            widget.render_cells_async(cells)
            self.pump_until(lambda: not widget._raster_pending)
            widget.preview((0, 0, 10, 20), (0, 0, 5, 10), width=20, height=10)
            self.pump_until(lambda: not widget._preview_pending)
            widget.render_cells_async(cells)
            widget.preview((0, 0, 5, 10), (0, 0, 10, 20), width=20, height=10)
            widget_ref, font_ref = weakref.ref(widget), weakref.ref(zoom.font)
            widget.destroy()
            # The overview's close handler removes its zoom controller too.
            widget._map_zoom_controller = None
            zoom.callback = None
            self.pump_until(widget._closed_future.done)
            return widget_ref, font_ref
        try:
            with ThreadPoolExecutor(max_workers=1, thread_name_prefix='overview-test-gc') as worker, \
                    patch.object(tkfont.Font, '__del__', watched), \
                    patch('save_jobs.retain_ui_until_saved', new=lambda *_: None):
                gc.collect()
                widget_ref, font_ref = completed_and_canceled_overview()
                worker.submit(gc.collect).result(timeout=5)
                self.assertEqual(off_ui, [], 'An obsolete overview font was finalized by a map worker.')
                self.assertIsNone(widget_ref())
                self.assertIsNone(font_ref())
        finally:
            for font in off_ui:
                original(font)
            off_ui.clear()
            gc.collect()


if __name__ == '__main__':
    unittest.main()
