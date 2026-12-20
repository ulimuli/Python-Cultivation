"""The whole-world letter map fills its panel after resizing and zooming."""
import gc
import time
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk
from threading import Event, current_thread, main_thread
from concurrent.futures import ThreadPoolExecutor
import unittest
import weakref
from unittest.mock import patch

from main import Game
from mao_generator import Map_generator
from map_modes import WorldEconomy
from saves import capture


class WorldOverviewUIIntegrationTests(unittest.TestCase):
    def widgets(self, widget):
        for child in widget.winfo_children():
            yield child
            yield from self.widgets(child)

    def pump(self, root, seconds=.2):
        end = time.monotonic()+seconds
        while time.monotonic() < end:
            root.update()
            time.sleep(.01)
        root.update()
        deadline = time.monotonic()+15
        while any(getattr(widget,'_world_overview_pending',False)
                  for widget in self.widgets(root)):
            if time.monotonic() >= deadline:
                self.fail('The background world overview did not finish.')
            root.update(); time.sleep(.01)
        root.update()

    def make_game(self):
        gc.collect()
        factory = lambda **kwargs:Map_generator(settlements=15,**kwargs)
        with patch('location.WorldEconomy',side_effect=lambda seed,generation:WorldEconomy(143,7)), \
                patch('main.Map_generator',side_effect=factory):
            game = Game(); game.window(False)
        game.root.geometry('900x720'); game.root.deiconify()
        self.pump(game.root)
        return game

    def overview_text(self, game):
        return next(widget for widget in self.widgets(game.overlay)
                    if hasattr(widget,'_world_overview_cells'))

    def close_game(self, game, text=None):
        renderers = []
        main_renderer = game._map_renderer
        if main_renderer is not None: renderers.append(main_renderer)
        if text is None:
            text = next((widget for widget in self.widgets(game.root)
                         if hasattr(widget,'_world_overview_renderer')),None)
        if text is not None:
            close = getattr(text,'_world_overview_close',None)
            if close is not None: close()
            renderer = text._world_overview_renderer
            if renderer is not None: renderers.append(renderer)
        game.close_map_render()
        for renderer in renderers:
            renderer.close()
            renderer.executor.shutdown(wait=True,cancel_futures=True)
        game.root.destroy()
        gc.collect()

    def assert_fills_panel(self, text):
        zoom = text._map_zoom_controller
        border = int(text.cget('borderwidth'))+int(text.cget('highlightthickness'))
        width = text.winfo_width()-2*(border+int(text.cget('padx')))
        height = text.winfo_height()-2*(border+int(text.cget('pady')))
        expected = (width//zoom.font.measure('M'),height//zoom.font.metrics('linespace'))
        lines = text.get('1.0','end-1c').splitlines()
        self.assertEqual((len(lines[0]),len(lines)),expected)
        self.assertTrue(all(len(line) == expected[0] for line in lines))
        last = f'{len(lines)}.{len(lines[0])-1}'
        self.assertIsNotNone(text.bbox(last))
        self.assertGreaterEqual(len(lines[0])*zoom.font.measure('M'),width-zoom.font.measure('M'))
        self.assertGreaterEqual(len(lines)*zoom.font.metrics('linespace'),height-zoom.font.metrics('linespace'))
        cells = text._world_overview_cells
        for y,line in enumerate(cells):
            for x,(_,_,(row,column)) in enumerate(line):
                self.assertTrue(y*16000//len(cells) <= row < (y+1)*16000//len(cells))
                self.assertTrue(x*16000//len(line) <= column < (x+1)*16000//len(line))
        return expected

    def test_overview_fills_resizes_zooms_and_focuses_exact_world_coordinate(self):
        gc.collect()
        factory = lambda **kwargs:Map_generator(settlements=15,**kwargs)
        with patch('location.WorldEconomy',side_effect=lambda seed,generation:WorldEconomy(143,7)), \
                patch('main.Map_generator',side_effect=factory):
            game = Game(); game.window(False)
        errors = []
        game.root.report_callback_exception = lambda *args:errors.append(args)
        try:
            game.root.geometry('900x720'); game.root.deiconify()
            self.pump(game.root)
            baseline = capture(game); baseline.pop('saved_at')
            position,clock = game.cur_loc,game.loc_sys.economy_time
            game.show_world_overview(); self.pump(game.root)
            text = self.overview_text(game)
            initial = self.assert_fills_panel(text)
            glyphs = {cell[0] for line in text._world_overview_cells for cell in line}
            self.assertTrue(set('nsewcCNSEW*') <= glyphs)
            self.assertEqual(text._map_zoom_controller.size,12)

            game.root.geometry('1440x960'); self.pump(game.root)
            expanded = self.assert_fills_panel(text)
            self.assertGreater(expanded[0],initial[0])
            self.assertGreater(expanded[1],initial[1])

            text.event_generate('<Control-MouseWheel>',delta=-360,x=100,y=100)
            self.pump(game.root)
            zoomed = self.assert_fills_panel(text)
            self.assertEqual(text._map_zoom_controller.size,9)
            self.assertGreater(zoomed[0],expanded[0])
            self.assertGreater(zoomed[1],expanded[1])

            picker = next(widget for widget in self.widgets(game.overlay) if isinstance(widget,ttk.Combobox))
            picker.set('Terrain'); picker.event_generate('<<ComboboxSelected>>')
            self.pump(game.root)
            self.assert_fills_panel(text)
            fit = next(widget for widget in self.widgets(game.overlay)
                       if isinstance(widget,ttk.Button) and widget.cget('text') == 'Fit world')
            fit.invoke(); self.pump(game.root)
            self.assertEqual(text._map_zoom_controller.size,12)
            self.assertEqual(self.assert_fills_panel(text)[0],expanded[0])

            cells = text._world_overview_cells
            target = cells[-2][-2][2]
            box = text.bbox(f'{len(cells)-1}.{len(cells[0])-2}')
            self.assertIsNotNone(box)
            # Closing on click must also cancel an outstanding resize redraw.
            text.event_generate('<Configure>')
            text.event_generate('<Button-1>',x=box[0]+1,y=box[1]+1)
            self.pump(game.root)
            self.assertEqual(game.selected_tile,target)
            self.assertTrue(game.map_viewport.contains(target))
            self.assertEqual((game.cur_loc,game.loc_sys.economy_time),(position,clock))
            after = capture(game); after.pop('saved_at')
            self.assertEqual(after,baseline)
            self.assertLessEqual(len(game.current_map.terrain._chunks),game.current_map.terrain.max_chunks)
            self.assertFalse(errors)
        finally:
            self.close_game(game,text)

    def test_worker_keeps_old_map_clickable_and_closing_cancels_its_timers(self):
        from map_rendering import fast_render_frame
        game = self.make_game()
        started,release = Event(),Event()
        def paused_frame(economy,terrain,request,previous=None,checkpoint=None,**kwargs):
            if request.mode == 'Production' and request.bounds == (0,0,16000,16000):
                started.set()
                while not release.wait(.01):
                    if checkpoint: checkpoint()
            return fast_render_frame(economy,terrain,request,previous,checkpoint,**kwargs)
        try:
            baseline = capture(game); baseline.pop('saved_at')
            errors = []
            game.root.report_callback_exception = lambda *args:errors.append(args)
            game.show_world_overview(); self.pump(game.root)
            text = self.overview_text(game)
            old_raster = text._raster
            old_key = text._world_overview_rendered_key
            cells = text._world_overview_cells
            target = cells[-2][-2][2]
            box = text.bbox(f'{len(cells)-1}.{len(cells[0])-2}')
            picker = next(widget for widget in self.widgets(game.overlay) if isinstance(widget,ttk.Combobox))
            with patch('map_rendering.fast_render_frame',paused_frame):
                before = time.perf_counter()
                picker.set('Production'); picker.event_generate('<<ComboboxSelected>>')
                self.assertLess(time.perf_counter()-before,.5)
                deadline = time.monotonic()+4
                while not started.is_set() and time.monotonic() < deadline:
                    game.root.update(); time.sleep(.01)
                self.assertTrue(started.is_set())
                beats = []
                def heartbeat():
                    beats.append(time.monotonic())
                    if text.winfo_exists(): game.root.after(10,heartbeat)
                game.root.after(10,heartbeat)
                end = time.monotonic()+.12
                while time.monotonic() < end:
                    game.root.update(); time.sleep(.005)
                self.assertGreaterEqual(len(beats),3)
                self.assertTrue(text._world_overview_pending)
                self.assertEqual(text._world_overview_rendered_key,old_key)
                self.assertIs(text._raster,old_raster)
                self.assertIs(text._world_overview_cells,cells)
                self.assertEqual(text.get('1.0','end-1c').count('*'),1)
                self.assertEqual([cell[2] for cell in text._markers.values() if cell[0] == '*'],[game.cur_loc])
                preview = text._world_overview_preview_request
                clicked_row,clicked_column = map(int,text.index(
                    f'@{box[0]+1},{box[1]+1}').split('.'))
                renderer = text._world_overview_renderer
                text.event_generate('<Button-1>',x=box[0]+1,y=box[1]+1)
                self.pump(game.root)
                selected_row,selected_column = game.selected_tile
                if (preview.width,preview.height) == (len(cells[0]),len(cells)):
                    self.assertEqual(game.selected_tile,target)
                else:
                    self.assertTrue((clicked_row-1)*16000//preview.height <= selected_row
                                    < clicked_row*16000//preview.height)
                    self.assertTrue(clicked_column*16000//preview.width <= selected_column
                                    < (clicked_column+1)*16000//preview.width)
                self.assertTrue(game.map_viewport.contains(game.selected_tile))
                self.assertTrue(renderer.cancel_event.is_set())
                self.assertIsNone(text._world_overview_future)
                self.assertFalse(text._world_overview_pending)
            after = capture(game); after.pop('saved_at')
            self.assertEqual(after,baseline)
            self.assertFalse(errors)
        finally:
            release.set()
            self.close_game(game,text)

    def test_latest_mode_and_wheel_burst_install_one_final_frame(self):
        game = self.make_game()
        try:
            baseline = capture(game); baseline.pop('saved_at')
            game.show_world_overview(); self.pump(game.root)
            text = self.overview_text(game)
            renderer = text._world_overview_renderer
            picker = next(widget for widget in self.widgets(game.overlay) if isinstance(widget,ttk.Combobox))
            with patch.object(renderer,'submit',wraps=renderer.submit) as submit:
                picker.set('Production'); picker.event_generate('<<ComboboxSelected>>')
                picker.set('Terrain'); picker.event_generate('<<ComboboxSelected>>')
                self.pump(game.root)
                self.assertEqual(submit.call_count,1)
                self.assertEqual(text._world_overview_latest_request.mode,'Terrain')
                self.assertEqual(text._world_overview_rendered_key,text._world_overview_latest_request.key)
            with patch.object(renderer,'submit',wraps=renderer.submit) as submit:
                for _ in range(5):
                    text.event_generate('<Control-MouseWheel>',delta=-120,x=100,y=100)
                self.pump(game.root)
                self.assertEqual(text._map_zoom_controller.size,7)
                self.assertEqual(submit.call_count,1)
                self.assertEqual(text._world_overview_rendered_key,text._world_overview_latest_request.key)
                self.assert_fills_panel(text)
            after = capture(game); after.pop('saved_at')
            self.assertEqual(after,baseline)
        finally:
            self.close_game(game,text)

    def test_closed_overview_fonts_are_released_before_worker_gc(self):
        from map_rendering import fast_render_frame
        from map_ui_test_support import wait_for_map
        game = self.make_game()
        game.root.geometry('2200x1300')
        game.root.update(); game.fit_map_view(deferred=True); wait_for_map(game)
        errors = []
        game.root.report_callback_exception = lambda *args:errors.append(args)
        gc.collect()
        enabled = gc.isenabled()
        gc.disable()
        off_ui_fonts,off_ui_variables = [],[]
        original_font_del,original_variable_del = tkfont.Font.__del__,tk.Variable.__del__
        def watched_font(font):
            if current_thread() is main_thread(): original_font_del(font)
            else: off_ui_fonts.append(font)
        def watched_variable(variable):
            if current_thread() is main_thread(): original_variable_del(variable)
            else: off_ui_variables.append(variable)
        def close_overview(hold_request):
            game.show_world_overview(); self.pump(game.root)
            text = self.overview_text(game)
            self.assertGreater(sum(map(len,text._world_overview_cells)),8192)
            widget_ref,font_ref = weakref.ref(text),weakref.ref(text._map_zoom_controller.font)
            renderer = text._world_overview_renderer
            bitmap_worker = text._async_worker
            self.assertIsNotNone(bitmap_worker)
            started,release = Event(),Event()
            poll_schedules = []
            original_after = text.after
            def observed_after(delay,callback=None,*args):
                if getattr(callback,'__name__',None) == 'poll': poll_schedules.append(delay)
                return original_after(delay,callback,*args)
            def held_frame(economy,terrain,request,previous=None,checkpoint=None,**kwargs):
                if hold_request and request.mode == 'Production':
                    started.set()
                    if not release.wait(5): raise RuntimeError('Overview worker release timed out')
                return fast_render_frame(economy,terrain,request,previous,checkpoint,**kwargs)
            try:
                with patch('map_rendering.fast_render_frame',new=held_frame), \
                        patch.object(text,'after',new=observed_after):
                    if hold_request:
                        picker = next(widget for widget in self.widgets(game.overlay)
                                      if isinstance(widget,ttk.Combobox))
                        picker.set('Production'); picker.event_generate('<<ComboboxSelected>>')
                        deadline = time.monotonic()+4
                        while not started.is_set() and time.monotonic() < deadline:
                            game.root.update(); time.sleep(.005)
                        self.assertTrue(started.is_set())
                        # Exercise the outer poll's reschedule path repeatedly.
                        deadline = time.monotonic()+.06
                        while time.monotonic() < deadline:
                            game.root.update(); time.sleep(.005)
                        self.assertTrue(text._world_overview_pending)
                        self.assertGreaterEqual(len(poll_schedules),3)
                    game.close_overlay()
                    release.set()
                    renderer.executor.shutdown(wait=True,cancel_futures=True)
                    if bitmap_worker is not None:
                        bitmap_worker.shutdown(wait=True,cancel_futures=False)
                    if text._closed_future is not None:
                        text._closed_future.result(timeout=5)
            finally:
                release.set()
            return widget_ref,font_ref
        try:
            with ThreadPoolExecutor(max_workers=1,thread_name_prefix='embedded-overview-gc') as worker, \
                    patch.object(tkfont.Font,'__del__',new=watched_font), \
                    patch.object(tk.Variable,'__del__',new=watched_variable), \
                    patch('save_jobs.retain_ui_until_saved',new=lambda *_:None):
                for hold_request in (False,True):
                    with self.subTest(held_canceled_request=hold_request):
                        widget_ref,font_ref = close_overview(hold_request)
                        worker.submit(gc.collect).result(timeout=5)
                        self.assertEqual(off_ui_fonts,[],
                                         'A closed embedded overview font survived in a callback cycle.')
                        self.assertEqual(off_ui_variables,[],
                                         'A closed embedded overview variable survived in a callback cycle.')
                        self.assertIsNone(widget_ref())
                        self.assertIsNone(font_ref())
                self.assertFalse(errors)
        finally:
            for font in off_ui_fonts: original_font_del(font)
            off_ui_fonts.clear()
            for variable in off_ui_variables: original_variable_del(variable)
            off_ui_variables.clear()
            if enabled: gc.enable()
            self.close_game(game)


if __name__ == '__main__':
    unittest.main()
