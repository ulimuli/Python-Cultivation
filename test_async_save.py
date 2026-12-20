"""Disk validation stays off Tk while authorized writes keep their ordering."""
from pathlib import Path
import gc
import tempfile
import threading
import time
import tkinter as tk
import unittest
from unittest.mock import patch

from mao_generator import Map_generator
from save_jobs import release_finished_ui, shutdown_saves
from saves import read_save, write_save
from start import Starting
from world_loading import build_new_game


class AsyncSaveTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk(); self.root.withdraw()
        self.directory = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.app = Starting(self.root,Path(self.directory.name))
        self.release = threading.Event()
        self.games = []
        self.game = self.new_game('River')
        self.app.game = self.game

    def new_game(self, name):
        factory = lambda **kwargs:Map_generator(60,60,settlements=15,**kwargs)
        with patch('mao_generator.Map_generator',factory):
            game = build_new_game(name,seed=12)
        game.save_path = Path(self.directory.name)/'slot_1.json'
        game.window(False,root=self.root,controller=self.app,prepared=True)
        self.games.append(game)
        return game

    def tearDown(self):
        self.release.set()
        for game in self.games:
            game.close_save_jobs()
            future = getattr(game,'_save_future',None)
            if future is not None:
                try: future.result(timeout=5)
                except Exception: pass
        self.app.cancel_world_loading(shutdown=True)
        shutdown_saves()
        release_finished_ui()
        self.root.destroy()
        self.directory.cleanup()
        self.app = self.game = self.root = None
        self.games.clear()
        gc.collect()

    def await_saved(self, game):
        deadline = time.monotonic()+5
        while getattr(game,'_save_future',None) is not None and time.monotonic()<deadline:
            self.root.update(); time.sleep(.01)
        self.assertIsNone(game._save_future)

    def test_pending_save_keeps_tk_responsive_ignores_duplicates_and_sync_saves_latest(self):
        entered = threading.Event()
        writes = []
        def writer(path, snapshot):
            writes.append((threading.get_ident(),snapshot['player']['cue']))
            entered.set()
            self.release.wait(5)
            write_save(path,snapshot)
        with patch('saves.write_save',writer):
            self.game.cue = 12
            self.assertTrue(self.game.save_game(background=True))
            self.assertTrue(entered.wait(2))
            heartbeat = []
            self.root.after(0,lambda:heartbeat.append(True)); self.root.update()
            self.assertEqual(heartbeat,[True])
            self.assertTrue(self.game.save_game(background=True))
            self.assertEqual(len(writes),1)
            self.game.cue = 73
            timer = threading.Timer(.05,self.release.set); timer.start()
            try:
                self.assertTrue(self.game.save_game())
            finally:
                timer.join()
        self.assertEqual([cue for _, cue in writes],[12,73])
        self.assertTrue(all(thread != threading.get_ident() for thread,_ in writes))
        self.assertEqual(read_save(self.game.save_path)['player']['cue'],73)

    def test_failed_background_write_reports_on_main_thread_and_preserves_previous_file(self):
        self.assertTrue(self.game.save_game())
        original = self.game.save_path.read_bytes()
        dialogs = []
        def fail(*args):
            raise OSError('Test disk failure')
        with patch('saves.write_save',fail), patch('main.messagebox.showerror',
                side_effect=lambda *args,**kwargs:dialogs.append((threading.get_ident(),args))):
            self.game.cue = 73
            self.assertTrue(self.game.save_game(background=True))
            self.await_saved(self.game)
        self.assertEqual(self.game.save_path.read_bytes(),original)
        self.assertEqual(dialogs[0][0],threading.get_ident())
        self.assertIn('Test disk failure',dialogs[0][1][1])
        self.assertEqual(self.game.cue,73)

    def test_main_menu_detaches_callbacks_and_new_session_cannot_be_overwritten_by_old_save(self):
        entered = threading.Event()
        writes = []
        errors = []
        self.root.report_callback_exception=lambda *args:errors.append(args)
        def writer(path,snapshot):
            writes.append(snapshot['player']['cue'])
            if len(writes) == 1:
                entered.set(); self.release.wait(5)
            write_save(path,snapshot)
        with patch('saves.write_save',writer):
            old = self.game
            old.cue = 12
            old.save_game(background=True)
            self.assertTrue(entered.wait(2))
            with patch('start.messagebox.askyesnocancel',return_value=False):
                self.app.main_menu()
            self.assertTrue(old._save_closed)
            self.assertIsNone(old._save_after)
            self.assertIsNone(self.app.game)
            self.app.clear()
            latest = self.new_game('New life')
            self.app.game = latest
            latest.cue = 73
            latest.save_game(background=True)
            self.assertEqual(writes,[12])
            self.release.set()
            self.await_saved(latest)
        self.assertEqual(writes,[12,73])
        self.assertEqual(read_save(latest.save_path)['player']['cue'],73)
        self.assertEqual(read_save(latest.save_path)['player']['nm'],'New life')
        self.assertEqual(errors,[])


if __name__ == '__main__':
    unittest.main()
