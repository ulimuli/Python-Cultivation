"""Time controls yield to Tk and save only after a whole simulation step."""
import gc
from pathlib import Path
import tempfile
import time
import tkinter as tk
import unittest
from unittest.mock import patch

from save_jobs import release_finished_ui, shutdown_saves
from saves import capture, read_save, validate
from start import Starting
from test_full_world_simulation import snapshot
from world_loading import build_new_game
from world_options import WorldOptions

DAY = 86400


class CooperativeTimeTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk(); self.root.withdraw()
        self.errors = []
        self.root.report_callback_exception = lambda *args:self.errors.append(args)
        self.games = []
        self.directory = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)

    def game(self):
        game = build_new_game('River',seed=184,options=WorldOptions(15,1,60,60))
        game.save_path = Path(self.directory.name)/'slot_1.json'
        game.window(False,root=self.root,prepared=True)
        self.games.append(game)
        return game

    def await_idle(self, game):
        deadline = time.monotonic()+15
        while game.time_busy() and time.monotonic() < deadline:
            self.root.update(); time.sleep(.001)
        self.assertFalse(game.time_busy())
        self.assertEqual(self.errors,[])

    def tearDown(self):
        for game in self.games:
            game.close_time_jobs(); game.close_save_jobs(); game.close_map_render()
        shutdown_saves(); release_finished_ui()
        self.root.destroy()
        self.directory.cleanup()
        self.games.clear(); self.root = None
        gc.collect()

    def test_cooperative_and_synchronous_daily_results_match(self):
        direct = self.game()
        direct.dtime(DAY); direct.dtime(DAY)
        expected = snapshot(direct)
        for widget in self.root.winfo_children(): widget.destroy()
        queued = self.game()
        beats = []
        self.root.after(0,lambda:beats.append(True))
        self.assertTrue(queued.request_time(2*DAY))
        self.await_idle(queued)
        self.assertEqual(snapshot(queued),expected)
        self.assertEqual(beats,[True])
        self.assertIsNone(self.root.grab_current())

    def test_stop_and_save_during_a_partial_day_finish_that_day_first(self):
        game = self.game()
        # This test injects a save between individual settlement commits.
        # Parallel batches intentionally publish all their owners together.
        game.loc_sys.caravans.settlement_calendar().workers.count=1
        advance = game.loc_sys.caravans.advance_steps
        partial_days = []
        beats = []
        def request_save():
            partial_days.append({tribe['market'].last_day
                for entries in game.loc_sys.tiles_col.values() for tribe in entries})
            game.save_game()
            beats.append(True)
        def slow_steps(day,**kwargs):
            for index,item in enumerate(advance(day,**kwargs)):
                if day == 1 and index == 0: self.root.after(0,request_save)
                time.sleep(.004)
                yield item
        with patch.object(game.loc_sys.caravans,'advance_steps',slow_steps):
            game.request_time(20*DAY)
            self.await_idle(game)
        self.assertEqual(beats,[True])
        self.assertEqual(partial_days,[{0,1}])
        self.assertEqual(game.loc_sys.economy_time,DAY)
        saved = read_save(game.save_path)
        self.assertEqual(saved['caravans']['day'],1)
        for tile in saved['tribes']:
            for tribe in tile['entries']:
                self.assertEqual(tribe['market']['last_day'],1)
                self.assertEqual(tribe['population']['day'],1)
                self.assertEqual(tribe['market']['resident_gu']['day'],1)
        self.assertEqual(saved['tribes'],validate(capture(game))['tribes'])
        self.assertFalse(game.loc_sys.caravans._read_indexes)

    def test_stop_before_first_step_leaves_the_world_unchanged(self):
        game = self.game()
        before = snapshot(game)
        game.request_time(20*DAY); game.cancel_time_advance()
        self.await_idle(game)
        self.assertEqual(snapshot(game),before)

    def test_queued_save_runs_before_menu_and_old_callbacks_do_not_reopen_widgets(self):
        game = self.game()
        app = Starting(self.root,Path(self.directory.name))
        app.game = game; game.controller = app
        bindings = list(game._ui_bindings.values())
        advance = game.loc_sys.caravans.advance_steps
        completed = []
        def leave_then_save():
            app.main_menu()
            game.save_game()
            app.main_menu()
        def slow_steps(day,**kwargs):
            for index,item in enumerate(advance(day,**kwargs)):
                if day == 1 and index == 0: self.root.after(0,leave_then_save)
                time.sleep(.004)
                yield item
        with patch.object(game.loc_sys.caravans,'advance_steps',slow_steps), \
                patch('start.messagebox.askyesnocancel',return_value=False):
            game.request_time(20*DAY,on_complete=lambda:completed.append(True))
            self.await_idle(game)
        self.assertIsNone(app.game)
        self.assertEqual(game._ui_bindings,{})
        for binding in bindings: self.assertFalse(self.root.tk.call('info','commands',binding))
        self.assertEqual(completed,[])
        self.assertEqual(read_save(game.save_path)['caravans']['day'],1)

    def test_failed_partial_step_blocks_saves_until_returning_to_menu(self):
        game = self.game()
        self.assertTrue(game.save_game())
        previous = game.save_path.read_bytes()
        app = Starting(self.root,Path(self.directory.name))
        app.game = game; game.controller = app
        advance = game.loc_sys.caravans.advance_steps
        def fail_after_one_operation(day,**kwargs):
            steps = advance(day,**kwargs)
            try:
                yield next(steps)
                raise RuntimeError('Injected market failure')
            finally:
                steps.close()
        with patch.object(game.loc_sys.caravans,'advance_steps',fail_after_one_operation):
            game.request_time(DAY)
            deadline = time.monotonic()+5
            while not game._simulation_failed and time.monotonic() < deadline:
                self.root.update(); time.sleep(.001)
        self.assertTrue(game._simulation_failed)
        self.assertTrue(game.time_busy())
        self.assertFalse(game.save_game())
        self.assertFalse(game.request_time(DAY))
        self.assertEqual(game.save_path.read_bytes(),previous)
        self.assertIs(self.root.grab_current(),game._simulation_banner)
        self.assertIsNone(game.loc_sys.caravans._read_indexes)
        self.assertEqual(len(self.errors),1)
        self.assertIsInstance(self.errors[0][1],RuntimeError)
        self.errors.clear()
        with patch('start.messagebox.askyesnocancel') as dialog:
            app.main_menu()
        dialog.assert_not_called()
        self.assertIsNone(app.game)


class WorldCreatorLayoutTests(unittest.TestCase):
    def test_world_controls_and_begin_button_fit_the_minimum_window(self):
        root = tk.Tk()
        directory = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        try:
            app = Starting(root,Path(directory.name))
            root.geometry('760x680')
            app.character_creator(); root.update()
            def descendants(widget):
                for child in widget.winfo_children():
                    yield child
                    yield from descendants(child)
            button = next(w for w in descendants(root)
                          if w.winfo_class() == 'TButton' and w.cget('text') == 'Begin life')
            bottom = button.winfo_rooty()-root.winfo_rooty()+button.winfo_height()
            self.assertLessEqual(bottom,root.winfo_height())
            self.assertGreater(button.winfo_height(),5)
            self.assertEqual(app.settings.world.settlements,3000)
        finally:
            root.destroy(); gc.collect()
            directory.cleanup()


if __name__ == '__main__': unittest.main()
