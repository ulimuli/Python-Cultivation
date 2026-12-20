"""Exercise the title-screen route that players actually use to begin a life."""
import gc
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
import tempfile
import time
import tkinter as tk
import traceback
import unittest
from unittest.mock import patch

from app_settings import AppSettings
from map_ui_test_support import wait_for_map
from start import Starting
from world_options import WorldOptions


def descendants(parent):
    for child in parent.winfo_children():
        yield child
        yield from descendants(child)


class NewSessionStartupTests(unittest.TestCase):
    def setUp(self):
        gc.collect()
        self.root = tk.Tk()
        self.errors = []
        self.root.report_callback_exception = lambda *args: self.errors.append(
            ''.join(traceback.format_exception(*args)))
        self.directory = tempfile.TemporaryDirectory()
        self.app = Starting(self.root, Path(self.directory.name))
        # Retain the real huge-world generation, headless loader and bootstrap.
        # Fewer settlements keep this end-to-end regression quick to run.
        self.app.settings = AppSettings(
            world=WorldOptions(width=64000, height=64000, settlements=15),
            seed=12,
        )

    def tearDown(self):
        self.app.clear()
        self.app.cancel_world_loading(shutdown=True)
        self.root.update()
        self.root.destroy()
        self.directory.cleanup()
        self.app = self.root = None
        gc.collect()
        self.assertEqual(self.errors, [])

    def click_button(self, parent, text):
        button = next(widget for widget in descendants(parent)
                      if widget.winfo_class() == 'TButton'
                      and widget.cget('text') == text)
        self.assertNotIn('disabled', button.state(), text)
        button.invoke()
        self.root.update()
        self.assertEqual(self.errors, [])

    def until(self, predicate, timeout=20):
        end = time.monotonic()+timeout
        while time.monotonic() < end:
            self.root.update()
            self.assertEqual(self.errors, [])
            if predicate():
                return
            time.sleep(.005)
        self.fail('The new-game screen did not finish its pending work.')

    def wait_for_village(self, view):
        self.until(lambda: view.canvas.winfo_ismapped() and view._ground is not None)
        self.assertGreater(len(view.canvas.find_all()), 10)

    def test_new_game_starts_the_ceremony_and_both_real_maps_remain_usable(self):
        self.app.starting_screen()
        self.click_button(self.root, 'New Game')
        self.app.creator_origin.set('Mortal family')
        self.app.creator_aptitude.set('A grade')
        self.click_button(self.root, 'Begin life')
        self.until(lambda: self.app.game is not None
                   and getattr(self.app.game, 'overlay', None) is not None)
        game = self.app.game
        self.assertTrue(game._world_prepared)
        self.assertEqual((game.current_map.terrain.width, game.current_map.terrain.height),
                         (64000, 64000))
        self.assertEqual(len(game.loc_sys.tiles_col), 15)
        self.assertEqual(game.academy['status'], 'Ceremony')
        self.assertEqual(game.academy['ceremony'], 0)
        self.assertFalse(game.aperture['awakened'])
        self.assertTrue(game.overlay.winfo_ismapped())

        self.click_button(game.overlay, 'Pursue cultivation')
        for text in ('Enter the cavern', 'Cross the river',
                     'Walk among the flowers', 'Awaken your aperture'):
            self.click_button(game.overlay, text)
        self.assertEqual(game.academy['status'], 'Student')
        self.assertTrue(game.aperture['awakened'])
        self.assertEqual(game.aperture['essence'], game.character['aptitude'])

        self.click_button(game.overlay, 'Close [Esc]')
        wait_for_map(game)
        self.assertIsNotNone(game.map._raster)
        self.assertTrue(game.map.winfo_ismapped())
        self.assertGreater(game.map.cache_stats['visible_tiles'], 0)
        self.assertTrue(game.map_cells)
        old_bounds = game.map_viewport.bounds
        game.pan_map(0,40,deferred=True)
        wait_for_map(game)
        self.assertNotEqual(game.map_viewport.bounds, old_bounds)
        old_level = game.map_zoom.level
        self.click_button(game.shell.map_actions, '−')
        wait_for_map(game)
        self.assertLess(game.map_zoom.level, old_level)
        self.assertGreater(game.map.cache_stats['visible_tiles'], 0)

        self.click_button(self.root, 'Whole world')
        self.until(lambda: any(getattr(widget, '_world_overview_cells', None)
                              and not getattr(widget, '_world_overview_pending', False)
                              for widget in descendants(game.overlay)))
        overview = next(widget for widget in descendants(game.overlay)
                        if hasattr(widget, '_world_overview_cells'))
        self.until(lambda: overview._raster is not None
                   and not overview._raster_pending)
        self.assertGreater(overview.cache_stats['visible_tiles'], 0)
        self.click_button(game.overlay, 'Close [Esc]')

        position = game.cur_loc
        self.click_button(self.root, 'Location')
        local = game.loc_sys
        view = local.village_view
        self.wait_for_village(view)
        self.assertEqual(view.life.population.total,
                         local.active_tribe()['market'].population.total)
        self.assertEqual(view.canvas.winfo_toplevel(), self.root)
        self.assertFalse(local.activity_host.winfo_ismapped())
        self.assertEqual(len(view.buttons),10)
        before = local.economy_time
        view.buttons['Clan Academy'].invoke()
        self.root.update()
        self.assertEqual(local.cur_plc, 'Clan Academy')
        self.assertEqual(local.ttt,0)
        self.assertEqual(local.economy_time,before)
        self.assertEqual(game.cur_loc,position)
        self.assertTrue(local.activity_host.winfo_ismapped())
        self.click_button(local.canvas, 'Back to map')
        self.click_button(local.canvas, 'Services')
        self.click_button(local.canvas, 'Academy lessons')
        self.assertEqual(game.academy['lesson'], 0)
        self.click_button(game.overlay, 'Aperture')
        self.assertTrue(game.academy['inspected'])
        self.click_button(game.overlay, 'Close [Esc]')
        game.shell.menu.invoke('Academy')
        self.click_button(game.overlay, 'Meet the instructor and record your inspection')
        self.until(lambda:not game.time_busy())
        self.assertEqual(game.academy['lesson'], 1)
        self.assertEqual(self.errors, [])

    def test_missing_renderer_dependencies_preserve_creator_and_saved_load_screen(self):
        from runtime_dependencies import RendererUnavailable
        message = 'NumPy is unavailable. Run python setup_game.py, then try again.'
        self.app.starting_screen()
        self.click_button(self.root, 'New Game')
        self.app.name.set('Preserved name')
        self.app.creator_origin.set('Mortal family')
        creator = tuple(self.root.winfo_children())
        with patch('runtime_dependencies.ensure_renderer',
                   side_effect=RendererUnavailable(message)), \
                patch('world_loading.build_new_game') as build_new, \
                patch('world_loading.build_loaded_game') as build_saved, \
                patch('start.messagebox.showerror') as dialog:
            self.click_button(self.root, 'Begin life')
            self.assertEqual(tuple(self.root.winfo_children()), creator)
            self.assertEqual(self.app.name.get(), 'Preserved name')
            self.assertEqual(self.app.creator_origin.get(), 'Mortal family')
            self.assertIsNone(self.app.game)
            self.assertIsNone(self.app._loading_future)
            dialog.assert_called_once_with('Map renderer unavailable', message,
                                           parent=self.root)
            build_new.assert_not_called()
            build_saved.assert_not_called()

        self.click_button(self.root, 'Back')
        sentinel = Path(self.directory.name)/'slot_1.json'
        sentinel.write_text('Existing saved life', encoding='utf-8')
        title = tuple(self.root.winfo_children())
        with patch('runtime_dependencies.ensure_renderer',
                   side_effect=RendererUnavailable(message)), \
                patch('world_loading.build_loaded_game') as build_saved, \
                patch('start.messagebox.showerror') as dialog:
            self.click_button(self.root, 'Load Game')
            self.assertEqual(tuple(self.root.winfo_children()), title)
            self.assertIsNone(self.app.game)
            self.assertIsNone(self.app._loading_future)
            self.assertEqual(sentinel.read_text(encoding='utf-8'), 'Existing saved life')
            dialog.assert_called_once()
            build_saved.assert_not_called()

    def test_renderer_constructor_failure_recovers_to_title_and_can_retry_new_game(self):
        self.app.starting_screen()
        self.click_button(self.root, 'New Game')
        sentinel = Path(self.directory.name)/'slot_3.json'
        sentinel.write_text('Existing saved life', encoding='utf-8')
        errors = StringIO()
        dialogs = []
        with patch('ascii_canvas.MapCanvas', side_effect=RuntimeError('Broken map constructor')), \
                patch('start.messagebox.showerror', side_effect=lambda *args, **kw: dialogs.append(args)), \
                redirect_stderr(errors):
            self.click_button(self.root, 'Begin life')
            self.until(lambda: bool(dialogs))
        self.assertIsNone(self.app.game)
        self.assertIsNone(self.app._loading_future)
        self.assertEqual(dialogs[0][0], 'Cannot open game')
        self.assertIn('Broken map constructor', dialogs[0][1])
        self.assertIn('Broken map constructor', errors.getvalue())
        self.assertEqual(sentinel.read_text(encoding='utf-8'), 'Existing saved life')
        self.assertTrue(any(widget.winfo_class() == 'TButton'
                            and widget.cget('text') == 'New Game'
                            for widget in descendants(self.root)))

        self.click_button(self.root, 'New Game')
        self.click_button(self.root, 'Begin life')
        self.until(lambda: self.app.game is not None
                   and getattr(self.app.game, 'overlay', None) is not None)
        self.assertEqual(self.app.game.academy['status'], 'Ceremony')
        self.assertTrue(self.app.game.overlay.winfo_ismapped())
        wait_for_map(self.app.game)
        self.assertIsNotNone(self.app.game.map._raster)


if __name__ == '__main__':
    unittest.main()
