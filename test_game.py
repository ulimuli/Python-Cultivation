import contextlib
import io
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from Time import Timming
from Map import Map
from mao_generator import Map_generator
from Inventory_System import Inv_system
from main import Game

class RegressionTests(unittest.TestCase):
    def clock(self, plan=None):
        return Timming(8,100,0,0,0,0,1,1,103,plan or [0]*8+[1]*8+[3]*8)

    def test_midnight_and_year_rollover(self):
        c=self.clock(); c.day=30; c.month=12; c.hour=23; c.minute=59; c.second=59
        c.dtime(1)
        self.assertEqual((c.year,c.month,c.day,c.hour,c.minute,c.second),(104,1,1,0,0,0))

    def test_fractional_travel_days(self):
        c=self.clock(); c.time(120/7)
        self.assertEqual(c.day,18)
        self.assertGreater(c.hour,0)

    def test_time_buttons_have_identical_results(self):
        a=self.clock(); b=self.clock()
        a.time(2)
        for _ in range(48): b.dtime(3600)
        self.assertEqual((a.cue,a.day,a.hour),(b.cue,b.day,b.hour))
        self.assertEqual(a.cue,16)

    def test_plan_edit_copies_and_tasks_finish_once(self):
        c=self.clock(); plan=[1]*24; c.get_time_plan(plan); plan[0]=0
        c.scheduler(None,dict(name='job',duration=2,category=1,priority=1))
        c.dtime(7200)
        self.assertEqual(len(c.completed_activity),1)
        self.assertFalse(c.schedule)
        c.dtime(3600); self.assertFalse(c.completed_activity)

    def test_trade_conserves_goods_and_money(self):
        seller=[dict(item='Bread',amount=3,value=2)]; buyer=[]
        result=Inv_system().count_item(seller,buyer,'Bread',2,10,10)
        self.assertEqual((seller[0]['amount'],buyer[0]['amount'],result[2],result[3]),(1,2,14,6))
        for quantity in (-1,0,5):
            result=Inv_system().count_item(seller,buyer,'Bread',quantity,14,6)
            self.assertEqual((seller[0]['amount'],buyer[0]['amount'],result[2],result[3]),(1,2,14,6))

    def test_generator_dimensions_and_safe_spawn(self):
        for seed in range(10):
            world=Map_generator(13,9,seed=seed).generate()
            self.assertEqual((len(world),len(world[0])),(9,13))
            self.assertEqual(world[4][6],'9')
            self.assertTrue(all(c=='3' for c in world[0]))
        self.assertEqual(Map_generator(9,9,seed=1).generate(),Map_generator(9,9,seed=1).generate())

    def test_map_bounds_and_import_safe(self):
        m=Map(); m.terrain=[list('333'),list('303'),list('333')]; m.player_pos=(1,1)
        self.assertFalse(m.move_player('up'))
        self.assertEqual(m.player_pos,(1,1))
        self.assertEqual(m.display_map(),['333','3*3','333'])
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'map.txt'; m.save_map(path)
            other=Map(); other.load_map(path)
            self.assertEqual(other.player_pos,m.player_pos)

    def test_gui_core_flows(self):
        with contextlib.redirect_stdout(io.StringIO()):
            from map_modes import WorldEconomy
            factory = lambda **kwargs:Map_generator(60,60,cities=5,**kwargs)
            with patch('location.WorldEconomy',side_effect=lambda seed,generation:WorldEconomy(143,6)), \
                    patch('main.Map_generator',side_effect=factory):
                g=Game(); g.window(False); g.root.withdraw()
            errors=[]; g.root.report_callback_exception=lambda *args: errors.append(args)
            try:
                g.root.update()
                old=g.current_map.player_pos
                # Every interior terrain is traversable with its speed penalty.
                r,c=old; g.current_map.terrain[r][c+1]='0'
                elapsed=g.loc_sys.economy_time
                g.travel(1,'right'); self.assertEqual(g.current_map.player_pos,(r,c+1))
                self.assertEqual(g.loc_sys.economy_time-elapsed,12*3600)
                lines=g.map.get('1.0','end-1c').splitlines()
                self.assertEqual(len(lines),60); self.assertTrue(all(len(line)==60 for line in lines))
                self.assertEqual(lines[r][c+1],'*')
                for offset,tile in ((2,'3'),(3,'5')):
                    g.current_map.terrain[r][c+offset]=tile
                    elapsed=g.loc_sys.economy_time
                    g.travel(1,'right')
                    self.assertEqual(g.current_map.player_pos,(r,c+offset))
                    self.assertEqual(g.loc_sys.economy_time-elapsed,24*3600)
                g.inventory(); g.root.update(); g.inv.close_inv()
                g.loc(); g.root.update(); g.loc_sys.create_marketplace(); g.root.update(); g.loc_sys.close_inv()
                g.sects(0); self.assertTrue(g.overlay.winfo_exists()); g.close_overlay()
                g.combat(); g.finish_fight(1)
                g.time_manager(); g.root.update(); g.close_time_manager()
                g.cue=1000; g.realms()
                # Breakthrough is queued when the planner is enabled.
                if g.player_planner.enabled: g.dtime(1)
                self.assertEqual(g.rea,2)
                # Isolate clock advancement from Home tasks on this wilderness tile.
                if g.player_planner.enabled: g.player_planner.state['paused']=True
                before=g.loc_sys.economy_time; g.dtime(86400)
                self.assertEqual(g.loc_sys.economy_time,before+86400)
                # Check the long clock rollover separately: a GUI smoke test
                # should not run 50 years of every village's economic history.
                clock=self.clock(); year=clock.year; clock.dtime(18000*86400)
                self.assertEqual(clock.year,year+50)
                self.assertFalse(errors)
            finally:
                g.root.destroy()

if __name__=='__main__':
    unittest.main()
