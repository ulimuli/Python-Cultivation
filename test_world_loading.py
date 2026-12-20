"""Whole-world preparation is independent of Tk and runs off the UI thread."""
from concurrent.futures import CancelledError, ThreadPoolExecutor
import threading
import gc
import tempfile
import time
from pathlib import Path
import tkinter as tk
import unittest
from unittest.mock import Mock, patch

from mao_generator import Map_generator
from world_loading import build_loaded_game, build_new_game
from saves import capture, write_save
from location import Loc_sys
from start import Starting


class HeadlessWorldLoadingTests(unittest.TestCase):
    def test_worker_initializes_every_village_without_any_tk_calls(self):
        factory = lambda **kwargs:Map_generator(60, 60, settlements=15, **kwargs)
        messages = []
        main_thread = threading.get_ident()
        def progress(message):
            messages.append((threading.get_ident(), message))
        with patch('mao_generator.Map_generator', factory), \
                patch('tkinter.Tk', side_effect=AssertionError('Worker created a Tk root')), \
                patch('tkinter.StringVar', side_effect=AssertionError('Worker created a Tk variable')):
            with ThreadPoolExecutor(max_workers=1) as executor:
                game = executor.submit(build_new_game, 'River', seed=12, progress=progress).result(timeout=30)
        self.assertTrue(game._world_prepared)
        self.assertFalse(hasattr(game.loc_sys, '_world_build_checkpoint'))
        self.assertEqual(game.nm, 'River')
        self.assertIsNone(game.loc_sys.label_var)
        self.assertIsNone(game.loc_sys.parent)
        self.assertEqual(game.current_map.get_player_terrain(), '2')
        self.assertEqual(game.loc_sys.place_coord, game.cur_loc)
        self.assertEqual(game.loc_sys.year, game.year)
        self.assertEqual(game.loc_sys.dtp, game.hours)
        geography = game.loc_sys.world_economy.geography
        self.assertEqual(len(geography.settlements), 15)
        self.assertEqual(set(game.loc_sys.tiles_col), set(geography.settlements))
        self.assertTrue(game.loc_sys.caravans.world_active)
        self.assertEqual(len(game.loc_sys.caravans.assignments), 15)
        self.assertEqual(len(game.gu.state['markets']), 15)
        self.assertEqual(len(game.teams.villages), 15)
        self.assertTrue(all(tribe['market'].population.total > 0
                            for tribes in game.loc_sys.tiles_col.values() for tribe in tribes))
        self.assertTrue(all(thread != main_thread for thread, _ in messages))
        self.assertTrue(any('15' in message for _, message in messages))

    def test_cancel_event_stops_bootstrap_between_villages(self):
        factory = lambda **kwargs:Map_generator(60,60,settlements=15,**kwargs)
        cancel = threading.Event()
        original = Loc_sys.ensure_collections
        created = []
        def create(local, coord=None, *args, **kwargs):
            if coord not in local.tiles_col:
                created.append(coord)
                if len(created) == 3:
                    cancel.set()
            return original(local, coord, *args, **kwargs)
        with patch('mao_generator.Map_generator',factory), patch.object(Loc_sys,'ensure_collections',create):
            with ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(build_new_game,'River',seed=12,cancel=cancel)
                with self.assertRaises(CancelledError):
                    future.result(timeout=5)
        self.assertEqual(len(created),3)

    def test_saved_game_is_validated_and_fully_restored_without_tk_on_worker(self):
        factory = lambda **kwargs:Map_generator(60,60,settlements=15,**kwargs)
        with patch('mao_generator.Map_generator',factory):
            game = build_new_game('River',seed=12)
        game.cue = 73
        game.map_mode = Mock(); game.map_mode.get.return_value = 'Terrain'
        game.map_goods = Mock(); game.map_goods.get.return_value = 'All goods'
        game.output = Mock(); game.output.get.return_value = 'Saved life'
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as directory:
            path = Path(directory)/'saved.json'
            write_save(path,capture(game))
            with patch('tkinter.Tk',side_effect=AssertionError('Load worker created Tk')), \
                    patch('tkinter.StringVar',side_effect=AssertionError('Load worker created Tk variable')):
                with ThreadPoolExecutor(max_workers=1) as executor:
                    restored,snapshot = executor.submit(build_loaded_game,path).result(timeout=10)
        self.assertEqual(restored.cue,73)
        self.assertEqual(restored.nm,'River')
        self.assertEqual(snapshot['log'],'Saved life')
        self.assertEqual(set(restored.loc_sys.tiles_col),set(game.loc_sys.tiles_col))
        self.assertEqual(restored.current_map.terrain.descriptor(),game.current_map.terrain.descriptor())
        self.assertEqual(restored.loc_sys.caravans.to_state(),game.loc_sys.caravans.to_state())
        self.assertEqual(len(restored.gu.state['markets']),15)
        self.assertEqual(len(restored.teams.villages),15)
        self.assertFalse(hasattr(restored.loc_sys,'_world_build_checkpoint'))


class AsynchronousTitleTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.directory = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.app = Starting(self.root, Path(self.directory.name))
        self.release = threading.Event()

    def tearDown(self):
        self.release.set()
        self.app.cancel_world_loading(shutdown=True)
        try:
            self.root.destroy()
        except tk.TclError:
            pass
        self.directory.cleanup()
        self.app = self.root = None
        gc.collect()

    def test_loading_keeps_events_responsive_and_attaches_the_result_on_the_main_thread(self):
        logical_game = Mock()
        called = []
        logical_game.window.side_effect = lambda *args, **kwargs:called.append((threading.get_ident(), kwargs))
        def build(*args, **kwargs):
            kwargs['progress']('Building every settlement...')
            self.release.wait(5)
            return logical_game
        with patch('world_loading.build_new_game', build):
            self.app.launch()
            self.assertIsNone(self.app.game)
            heartbeat = []
            self.root.after(0, lambda:heartbeat.append(True))
            self.root.update()
            self.assertEqual(heartbeat, [True])
            self.release.set()
            deadline = time.monotonic()+5
            while self.app.game is None and time.monotonic() < deadline:
                self.root.update()
                time.sleep(.01)
        self.assertIs(self.app.game, logical_game)
        self.assertEqual(len(called), 1)
        self.assertEqual(called[0][0], threading.get_ident())
        self.assertTrue(called[0][1]['prepared'])

    def test_returning_to_menu_discards_a_running_world_without_creating_another_worker(self):
        logical_game = Mock()
        entered = threading.Event()
        def build(*args, **kwargs):
            entered.set()
            self.release.wait(5)
            return logical_game
        with patch('world_loading.build_new_game', build):
            self.app.launch()
            self.assertTrue(entered.wait(2))
            executor = self.app._loading_executor
            future = self.app._loading_future
            self.app.starting_screen()
            self.assertIs(self.app._loading_executor, executor)
            self.assertIsNone(self.app._loading_future)
            self.release.set()
            future.result(timeout=2)
            self.root.update()
        self.assertIsNone(self.app.game)
        logical_game.window.assert_not_called()

    def test_failed_worker_returns_to_menu_and_reports_the_error_on_the_main_thread(self):
        dialogs = []
        def error(*args, **kwargs):
            dialogs.append((threading.get_ident(), args))
        with patch('world_loading.build_new_game', side_effect=ValueError('Test preparation failure')), \
                patch('start.messagebox.showerror', error):
            self.app.launch()
            deadline = time.monotonic()+5
            while not dialogs and time.monotonic() < deadline:
                self.root.update()
                time.sleep(.01)
        self.assertEqual(len(dialogs), 1)
        self.assertEqual(dialogs[0][0], threading.get_ident())
        self.assertIn('Test preparation failure', dialogs[0][1][1])
        self.assertIsNone(self.app.game)
        self.assertIsNone(self.app._loading_future)

    def test_quitting_does_not_wait_for_a_running_headless_worker(self):
        entered = threading.Event()
        logical_game = Mock()
        def build(*args, **kwargs):
            entered.set()
            self.release.wait(5)
            return logical_game
        with patch('world_loading.build_new_game', build):
            self.app.launch()
            self.assertTrue(entered.wait(2))
            future = self.app._loading_future
            started = time.monotonic()
            self.app.quit()
            self.assertLess(time.monotonic()-started, .5)
            self.assertIsNone(self.app._loading_executor)
            self.assertIsNone(self.app._loading_after)
            self.release.set()
            future.result(timeout=2)
        logical_game.window.assert_not_called()

    def test_title_does_not_validate_save_files_and_saved_load_attaches_on_main_thread(self):
        (Path(self.directory.name)/'slot_1.json').write_text('saved placeholder',encoding='utf-8')
        logical_game = Mock()
        snapshot = {'log':'Saved life'}
        called = []
        logical_game.window.side_effect = lambda *args, **kwargs:called.append((threading.get_ident(),kwargs))
        with patch('saves.read_save',side_effect=AssertionError('Title performed synchronous validation')):
            self.app.starting_screen()
        def load(*args, **kwargs):
            self.release.wait(5)
            return logical_game,snapshot
        with patch('world_loading.build_loaded_game',load):
            self.app.load_game()
            self.assertIsNone(self.app.game)
            self.release.set()
            deadline = time.monotonic()+5
            while self.app.game is None and time.monotonic()<deadline:
                self.root.update(); time.sleep(.01)
        self.assertIs(self.app.game,logical_game)
        self.assertEqual(called[0][0],threading.get_ident())
        self.assertIs(called[0][1]['snapshot'],snapshot)
        self.assertTrue(called[0][1]['prepared'])


if __name__ == '__main__':
    unittest.main()
