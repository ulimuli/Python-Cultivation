"""Real embedded planner, draft editing and persistent character orders."""
import gc
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock
from tkinter import ttk
from copy import deepcopy
from types import SimpleNamespace

from world_loading import build_new_game
from world_options import WorldOptions
from saves import capture,validate


class DailyPlanTests(unittest.TestCase):
    def setUp(self):
        self.game=build_new_game('Planner UI',seed=184,options=WorldOptions(15,1,60,60))
        self.game.window(False,prepared=True)
        self.root=self.game.root;self.root.geometry('1280x900');self.root.update()
        self.errors=[];self.root.report_callback_exception=lambda *a:self.errors.append(a)
        self.game.time_manager();self.root.update()
        self.view=self.game.daily_plan_view

    def tearDown(self):
        self.game.close_time_jobs();self.game.close_save_jobs();self.game.close_map_render()
        self.root.destroy();self.game=self.root=None;gc.collect()
        self.assertEqual(self.errors,[])

    def test_quarter_hour_draft_editing_reuses_canvas_and_does_not_advance_time(self):
        v=self.view;g=self.game;items=v.canvas.find_all();before=g.time_engine.now
        original=deepcopy(g.daily_schedule['slots'])
        v.start.set('12:15');v.end.set('12:45');v.activity.set('Rest / free time');v.destination.set('Home');v.assign()
        self.assertEqual(g.daily_schedule['slots'],original)
        self.assertEqual(v.slots[49:51],[dict(kind='rest',place='Home')]*2)
        self.assertTrue(v.apply())
        self.assertEqual(v.canvas.find_all(),items);self.assertEqual(g.time_engine.now,before)

    def test_invalid_plan_stays_open_and_apply_is_explicit(self):
        v=self.view;original=deepcopy(self.game.daily_schedule['slots'])
        v.start.set('00:00');v.end.set('24:00');v.activity.set('Work');v.destination.set('Workplace');v.assign()
        self.assertFalse(v.apply());self.assertIn('sleep',v.notice.cget('text'))
        self.assertEqual(self.game.daily_schedule['slots'],original)
        self.game.close_overlay();self.assertFalse(self.game.overlay.winfo_exists())

    def test_regular_navigation_slot_and_no_mini_map(self):
        labels=[b.cget('text') for b in self.game.shell.nav_buttons]
        self.assertEqual(labels[labels.index('Journal')+1],'Schedule')
        self.assertEqual(len(self.view._rects),96)
        self.assertIs(self.view.winfo_toplevel(),self.root)
        self.assertIs(self.game.overlay.master,self.game.shell.stage)
        self.assertGreaterEqual(self.game.shell.stage.winfo_width()-self.game.overlay.winfo_width()-12,248)

    def test_orders_survive_save_validation_and_cancelled_polls(self):
        g=self.game;v=self.view
        g.plan_action('visit',place='Clan Academy');v.refresh()
        self.assertEqual(len(v.order_tree.get_children()),1)
        snapshot=capture(g);validate(snapshot)
        self.assertEqual(snapshot['player']['daily_schedule'],g.daily_schedule)
        g.close_overlay();self.root.update()
        self.assertTrue(v._closed);self.assertIsNone(v._job)

    def test_resize_hit_targets_stay_inside_timeline(self):
        v=self.view
        for width in (800,1280):
            self.root.geometry(f'{width}x900');self.root.update()
            x0,y0,x1,y1=v.canvas.coords(v._rects[53])
            v.select_time(SimpleNamespace(x=(x0+x1)/2))
            chosen=v._blocks[int(v.tree.selection()[0])]
            self.assertLessEqual(chosen['start'],53);self.assertGreater(chosen['end'],53)

    def test_saved_refinement_resumes_without_restarting_or_double_reward(self):
        from saves import write_save
        from world_loading import build_loaded_game
        g=self.game;local=g.loc_sys;tribe=local.ensure_collections()[0]
        local.cur_col=tribe['name'];local.cur_plc='Home'
        uid=g.gu.acquire(next(k for k,v in g.gu.data['worms'].items() if v['rank']==1))
        g.plan_action('refine',{'uid':uid});g.dtime(1800)
        self.assertEqual(g.gu.state['worms'][uid]['refinement'],0)
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'planned.json';write_save(path,capture(g))
            other,_=build_loaded_game(path)
        other.output=Mock();other.refresh_stats=Mock();other.update_caravan_markers=Mock()
        self.assertEqual(other.daily_schedule,g.daily_schedule)
        other.dtime(1800);g.dtime(1800)
        self.assertEqual(other.daily_schedule,g.daily_schedule)
        self.assertEqual(other.gu.state['worms'][uid],g.gu.state['worms'][uid])
        self.assertEqual(other.time_engine.now,3600)


if __name__=='__main__':unittest.main()
