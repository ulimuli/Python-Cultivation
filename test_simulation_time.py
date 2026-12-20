"""The real UI, legacy skips and realtime controls share one ordered clock."""
import gc
from pathlib import Path
from types import SimpleNamespace
import tempfile
import time
import tkinter as tk
import unittest
from unittest.mock import patch,Mock

from saves import capture,validate,read_save
from world_loading import build_new_game
from world_options import WorldOptions


class SharedTimeIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.root=tk.Tk(); self.root.withdraw()
        self.errors=[]
        self.root.report_callback_exception=lambda *args:self.errors.append(args)
        self.directory=tempfile.TemporaryDirectory()
        self.game=build_new_game('River',seed=184,options=WorldOptions(15,1,60,60))
        self.game.save_path=Path(self.directory.name)/'slot.json'
        self.game.window(False,root=self.root,prepared=True)

    def tearDown(self):
        self.game.close_time_jobs(); self.game.close_save_jobs(); self.game.close_map_render()
        self.root.destroy(); self.directory.cleanup()
        self.game=None; self.root=None
        gc.collect()
        self.assertEqual(self.errors,[])

    def until(self,predicate,timeout=12):
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            self.root.update()
            if predicate(): return
            time.sleep(.002)
        self.fail('The shared clock did not reach its expected state.')

    def test_single_clock_owns_legacy_elapsed_calendar_and_manual_advancement(self):
        game=self.game
        engine=game.time_engine
        self.assertIs(engine,game.time_engine)
        self.assertIs(game.clock,engine.calendar)
        self.assertTrue(game.time_controls.paused)
        game.dtime(3661)
        self.assertEqual((engine.now,game.loc_sys.economy_time),(3661,3661))
        for name in ('second','minute','hour','day','month','year'):
            self.assertEqual(getattr(game,name),getattr(engine.calendar,name),name)
            self.assertEqual(getattr(game.loc_sys,name),getattr(engine.calendar,name),name)
        game.loc_sys.economy_time=5000
        self.assertEqual(engine.now,5000)
        self.assertNotIn('economy_time',game.loc_sys.__dict__)

    def test_realtime_is_nonmodal_and_pause_stops_new_ticks(self):
        game=self.game
        self.assertTrue(game.time_controls.resume())
        self.until(lambda:game.time_engine.now>=3)
        self.assertIsNone(self.root.grab_current())
        game.time_controls.pause()
        self.until(lambda:not game.time_busy())
        settled=game.time_engine.now
        deadline=time.monotonic()+.15
        while time.monotonic()<deadline:
            self.root.update(); time.sleep(.002)
        self.assertEqual(game.time_engine.now,settled)
        self.assertTrue(game.time_controls.paused)

    def test_public_legacy_advancement_cannot_start_a_second_world_writer(self):
        game=self.game
        self.assertTrue(game.time_engine.request_advance(60,mode='realtime'))
        with self.assertRaises(RuntimeError): game.dtime(60)
        with self.assertRaises(RuntimeError): list(game.dtime_steps(60))
        game.cancel_time_advance()
        self.until(lambda:not game.time_busy())
        self.assertEqual(game.time_engine.now,0)

    def test_menu_opening_waits_for_a_complete_realtime_world_step(self):
        game=self.game
        game.loc_sys.caravans.settlement_calendar().workers.count=1
        advance=game.loc_sys.caravans.advance_steps
        observed=[]
        def inspect():
            observed.append({t['market'].last_day for entries in game.loc_sys.tiles_col.values() for t in entries})
            game.show_character()
            self.assertFalse(getattr(game,'overlay',None) and game.overlay.winfo_exists())
        def slow(day,**kwargs):
            for index,value in enumerate(advance(day,**kwargs)):
                if day==1 and index==0: self.root.after(0,inspect)
                time.sleep(.002)
                yield value
        with patch.object(game.loc_sys.caravans,'advance_steps',slow):
            self.assertTrue(game.time_engine.request_advance(86400,mode='realtime'))
            self.assertIsNone(self.root.grab_current())
            self.until(lambda:not game.time_busy())
        self.assertEqual(observed,[{0,1}])
        self.assertTrue(game.overlay.winfo_exists())
        self.assertFalse(game.display_settings.pause_on_menus)
        saved=validate(capture(game))
        self.assertEqual(saved['local']['economy_time'],86400)
        self.assertTrue(all(t['market']['last_day']==1 for tile in saved['tribes'] for t in tile['entries']))
        self.assertTrue(game.time_controls.resume())
        self.until(lambda:game.time_engine.now>86400)
        self.assertTrue(game.overlay.winfo_exists())
        game.time_controls.pause()
        self.until(lambda:not game.time_busy())

    def test_realtime_travel_pauses_at_arrival_without_spending_the_remainder(self):
        game=self.game
        local=game.loc_sys
        tribe=local.ensure_collections()[0]
        local.cur_col,local.cur_plc=tribe['name'],'Clan Hall'
        game.loc()
        local.choose_destination('Clan Treasury')
        result=[]
        game.time_engine.request_advance(7200,mode='realtime',on_complete=result.append)
        self.until(lambda:not game.time_busy())
        self.assertEqual(game.time_engine.now,3600)
        self.assertEqual(local.cur_plc,'Clan Treasury')
        self.assertEqual(result[0].stop_reason,'Arrived at destination')
        self.assertTrue(game.time_controls.resume())
        game.time_controls.pause()

    def test_save_during_nonmodal_step_waits_for_all_villages(self):
        game=self.game
        advance=game.loc_sys.caravans.advance_steps
        def slow(day,**kwargs):
            for index,value in enumerate(advance(day,**kwargs)):
                if day==1 and index==0: self.root.after(0,game.save_game)
                time.sleep(.002)
                yield value
        with patch.object(game.loc_sys.caravans,'advance_steps',slow):
            game.time_engine.request_advance(2*86400,mode='realtime')
            self.until(lambda:not game.time_busy())
        data=read_save(game.save_path)
        self.assertEqual(data['local']['economy_time'],86400)
        self.assertTrue(all(t['market']['last_day']==1 for tile in data['tribes'] for t in tile['entries']))
        self.assertTrue(game.time_controls.paused)

    def test_realtime_does_not_cancel_a_slow_crowd_query_on_each_pulse(self):
        engine=self.game.time_engine
        view=SimpleNamespace(_future=object(),refresh=Mock(),_draw_dynamic=Mock())
        with patch.object(self.game.loc_sys,'village_view',view,create=True):
            engine._mode='realtime'
            for _ in range(20): engine.refresh_local_view()
            view.refresh.assert_not_called()
            self.assertEqual(view._draw_dynamic.call_count,20)
            engine.refresh_local_view(force=True)
            view.refresh.assert_called_once()
            engine._mode=None

    def test_realtime_village_refresh_continues_after_its_first_completed_frame(self):
        game = self.game
        game.academy['status'] = 'Legacy'
        game.hours = [2]*24
        game.dtime(6*3600)
        local = game.loc_sys
        tribe = local.ensure_collections()[0]
        local.cur_col,local.cur_plc = tribe['name'],'Clan Hall'
        self.root.deiconify(); self.root.geometry('1080x820')
        game.loc()
        view = local.village_view
        self.until(lambda:view._future is None and view._draw_job is None
                   and view._poll_job is None and not view.canvas._raster_pending)
        first = view._occupancy
        first_clock = view._refresh_token[0]
        local.hide_location_services()
        game.time_controls.set_speed(2)
        self.assertTrue(game.time_controls.resume())
        self.until(lambda:view._refresh_token[0]>first_clock and view._occupancy is not first)
        game.time_controls.pause()
        self.until(lambda:not game.time_busy())
        self.assertGreater(view._refresh_token[0],first_clock)
        self.assertIsNone(view._selected_serial)


if __name__=='__main__': unittest.main()
