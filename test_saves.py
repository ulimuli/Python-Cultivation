import copy
import json
from pathlib import Path
import tempfile
import time
import gc
import tkinter as tk
import unittest
from unittest.mock import patch
from main import Game
from start import Starting
from saves import capture, read_save, write_save, validate, SaveError
from economy import DAY, resource, unit_scale, legacy_value
from map_modes import WorldEconomy
from world_loading import build_new_game
from world_options import WorldOptions
from test_worldplay import compact_startup

class SaveTests(unittest.TestCase):
    def test_retired_save_versions_are_rejected_without_conversion(self):
        from saves import SAVE_VERSION
        for version in (*range(1,SAVE_VERSION),True,float(SAVE_VERSION),None):
            with self.subTest(version=version):
                data = {'version':version}
                with self.assertRaisesRegex(SaveError,'Unsupported save format'):
                    validate(data)
                self.assertEqual(data,{'version':version})

    def setUp(self):
        compact_startup(self)
        # Dense-world round trips complement the chunked-world save tests.
        with patch('location.WorldEconomy',side_effect=lambda seed,generation:WorldEconomy(seed,4)):
            self.game=Game(); self.game.window(False); self.game.root.withdraw()
    def tearDown(self):
        self.game.root.destroy()




    def test_loading_a_riverless_world_preserves_people_and_trade_ledgers(self):
        g = self.game
        g.current_map.terrain = [
            ['0' if tile in ('5','8') else tile for tile in row]
            for row in g.current_map.terrain]
        g.loc_sys.world_economy.attach(g.current_map.terrain)
        # Full-world startup already creates routes. Construct valid contracts
        # on the fixture's riverless terrain, rather than changing their costs
        # underneath a persisted journey.
        import math
        for route in g.loc_sys.caravans.routes.values():
            path = g.loc_sys.world_economy.geography.route(tuple(route['start']),tuple(route['end']))
            route['days'] = max(1,math.ceil(path['hours']/12)); route['risk'] = path['risk']
        data = capture(g); untouched = copy.deepcopy(data)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'old-world.json'
            write_save(path,data); before = path.read_bytes()
            other = Game(); other.window(False,snapshot=read_save(path)); other.root.withdraw()
            try:
                restored = capture(other)
                self.assertTrue(any('5' in row for row in restored['terrain']))
                for key in ('player','position','local','tribes','caravans','missions','teams'):
                    self.assertEqual(data[key],restored[key],key)
                for tile in data['tribes']:
                    r,c = tile['coord']
                    self.assertEqual(data['terrain'][r][c],restored['terrain'][r][c])
                self.assertEqual(capture(other)['terrain'],restored['terrain'])
                validate(restored)
            finally:
                other.root.destroy()
            self.assertEqual(path.read_bytes(),before)
        self.assertEqual(data,untouched)

    def test_round_trip_world_markets_plan_and_pending_travel(self):
        g=self.game; g.nm='Test Wanderer'; loc=g.loc_sys
        tribes=loc.ensure_collections(); market=tribes[0]['market']
        loc.cur_col=tribes[0]['name']; loc.ch_col=tribes[0]['name']; loc.ch_plc='Market Place'
        loc.fmw=1; loc.ttt=3600; loc.trv_r_time=1800
        loc.working=True; loc.renting=True; loc.ct=500; loc.ctr=1000
        name=resource(market.specialty)['item']
        loc.user_coins,*_=market.trade(g.user_items,10000,name,2)
        g.hours=[0]*8+[1]*8+[3]*6+[4]*2
        loc.dtp=g.hours
        loc.economy_time=5*DAY; market.advance(loc.economy_time)
        g.map_mode.set('Rarity'); g.map_goods.set('Wood path')
        data=capture(g)
        self.assertEqual(data['travel_version'],2)
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'save.json'; write_save(path,data); loaded=read_save(path)
            other=Game(); other.window(False,snapshot=loaded); other.root.withdraw()
            try:
                again=capture(other)
                for key in ('player','terrain','position','economy_seed','travel_version','local','tribes','map_mode','map_goods'):
                    self.assertEqual(data[key],again[key],key)
                self.assertIs(other.user_items,other.loc_sys.user_items)
                self.assertIs(other.hours,other.loc_sys.dtp)
                coord=(99,99)
                self.assertEqual(loc.world_economy.specs(coord,'0'),other.loc_sys.world_economy.specs(coord,'0'))
                # Both sessions continue identically after loading, including wages and travel.
                g.dtime(2*DAY); other.dtime(2*DAY)
                self.assertEqual(g.cue,other.cue)
                self.assertEqual(g.loc_sys.user_coins,other.loc_sys.user_coins)
                self.assertEqual(g.loc_sys.cur_plc,other.loc_sys.cur_plc)
                self.assertEqual(g.loc_sys.active_market().goods,other.loc_sys.active_market().goods)
            finally: other.root.destroy()


    def test_corrupt_version_position_and_quantities_rejected(self):
        data=capture(self.game)
        for change in (lambda d:d.update(version=999),lambda d:d.update(position=[-1,0]),
                       lambda d:d.update(travel_version=1),
                       lambda d:d['player'].update(hours=[0]),
                       lambda d:d['player']['user_items'][0].update(amount=-5)):
            bad=copy.deepcopy(data); change(bad)
            with self.assertRaises(SaveError): validate(bad)
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'broken.json'; path.write_text('{broken',encoding='utf-8')
            with self.assertRaises(SaveError): read_save(path)


    def test_failed_atomic_replace_keeps_previous_save(self):
        data=capture(self.game)
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'save.json'; write_save(path,data)
            original=path.read_bytes(); data['player']['nm']='Changed'
            with patch('saves.os.replace',side_effect=OSError('test disk failure')):
                with self.assertRaises(OSError): write_save(path,data)
            self.assertEqual(path.read_bytes(),original)
            self.assertEqual(list(Path(directory).glob('*.tmp')),[])

class StartScreenTests(unittest.TestCase):
    def test_new_save_menu_load_and_cancel_exit(self):
        root=tk.Tk(); root.withdraw()
        with tempfile.TemporaryDirectory() as directory, patch('start.messagebox.showerror') as errors:
            app=Starting(root,Path(directory)); app.starting_screen(); root.update()
            def small_world(*args, **kwargs):
                kwargs['options'] = WorldOptions(15,1,60,60)
                # This checks menu/save flow, not random tiny-world geography.
                kwargs['seed'] = 184
                return build_new_game(*args,**kwargs)
            def await_game():
                deadline=time.monotonic()+15
                while app.game is None and time.monotonic()<deadline:
                    root.update(); time.sleep(.01)
                self.assertIsNotNone(app.game,errors.call_args_list)
            loader_patch=patch('world_loading.build_new_game',small_world)
            loader_patch.start()
            try:
                self.assertIsNone(app.game)
                app.slot.set(2); app.name.set('River'); app.new_game(); app.begin_character(); root.update()
                await_game()
                self.assertTrue(app.game.nm.endswith(' River'))
                from academy import ceremony
                for _ in range(4): ceremony(app.game)
                app.game.cue=73
                self.assertTrue(app.game.save_game())
                self.assertTrue((Path(directory)/'slot_2.json').exists())
                self.assertFalse((Path(directory)/'slot_1.json').exists())
                with patch('start.messagebox.askyesnocancel',return_value=None):
                    app.main_menu(); self.assertIsNotNone(app.game)
                with patch('start.messagebox.askyesnocancel',return_value=False): app.main_menu()
                self.assertIsNone(app.game)
                app.load_game(); root.update()
                await_game()
                self.assertEqual(app.game.cue,73)
                self.assertTrue(app.game.nm.endswith(' River'))
                with patch('start.messagebox.askyesnocancel',return_value=True), patch.object(app.game,'save_game',return_value=False):
                    app.main_menu(); self.assertIsNotNone(app.game)
                with patch('start.messagebox.askyesno',return_value=True):
                    app.new_game(); app.begin_character()
                await_game()
                self.assertEqual(app.game.cue,0)
                # A fresh game doesn't overwrite the existing slot until explicitly saved.
                self.assertEqual(read_save(Path(directory)/'slot_2.json')['player']['cue'],73)
                errors.assert_not_called()
            finally:
                loader_patch.stop()
                app.cancel_world_loading(shutdown=True)
                root.destroy()
                app=None
                gc.collect()

if __name__=='__main__': unittest.main()
