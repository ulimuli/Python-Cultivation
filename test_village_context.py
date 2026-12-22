"""Local scenery shares the existing world, resident and funded-job ledgers."""
import copy
from types import SimpleNamespace
import time
import unittest
from unittest.mock import patch

from clans import clan_key
from main import Game
from mao_generator import Map_generator
from map_modes import WorldEconomy
from saves import capture, validate
class VillageIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        factory = lambda **kwargs: Map_generator(settlements=15, **kwargs)
        with patch('location.WorldEconomy',side_effect=lambda seed,generation:WorldEconomy(143,7)), \
                patch('main.Map_generator',side_effect=factory):
            cls.game = Game(); cls.game.window(False)
        cls.errors = []
        cls.game.root.report_callback_exception = lambda *args: cls.errors.append(args)
        cls.game.root.geometry('1200x900')
        cls.local = cls.game.loc_sys
        cls.tribe = cls.local.ensure_collections()[0]
        cls.local.cur_col = cls.tribe['name']
        cls.local.cur_plc = 'Clan Hall'

    @classmethod
    def tearDownClass(cls):
        cls.local.close_inv()
        cls.game.close_map_render()
        cls.game.root.destroy()

    def pump(self, timeout=12):
        end = time.monotonic()+timeout
        while time.monotonic()<end:
            self.game.root.update()
            view = self.local.village_view
            if view._ground is not None:
                return
            time.sleep(.005)
        self.fail('The embedded village map did not settle.')

    def setUp(self):
        self.local.ttt = self.local.trv_r_time = 0
        self.local.cur_col,self.local.cur_plc = self.tribe['name'],'Clan Hall'
        self.game.loc(); self.pump()

    def tearDown(self):
        self.assertEqual(self.errors,[])

    def test_local_map_inspection_and_camera_do_not_change_world_or_economy(self):
        before = capture(self.game); before.pop('saved_at')
        scene = self.local.village_scene(self.tribe)
        self.assertEqual(scene.layout.seed,self.local.village_scene(self.tribe).layout.seed)
        view = self.local.village_view
        view.fit(); self.pump()
        view.pan(3,4); self.pump()
        view.select_resident(0); self.pump()
        after = capture(self.game); after.pop('saved_at')
        self.assertEqual(before,after)
        self.assertEqual(scene.life.population.total,self.tribe['market'].population.total)

    def test_search_register_by_name(self):
        self.game.show_population(self.tribe)
        self.game.root.update()
        browser=self.game.resident_browser
        wanted=browser.order.page(0,1)[0]
        def children(widget):
            for child in widget.winfo_children():
                yield child
                yield from children(child)
        find=next(w for w in children(self.game.overlay) if w.winfo_class()=='TButton' and w.cget('text')=='Find')
        entry=next(w for w in find.master.winfo_children() if w.winfo_class()=='TEntry')
        entry.insert(0,wanted['name'])
        find.invoke()
        self.assertEqual(browser.tree.focus(),str(wanted['serial']))

    def test_registry_locate_opens_the_same_real_resident_on_the_map(self):
        before = self.game.cur_loc,self.local.economy_time
        self.game.show_population(self.tribe); self.game.root.update()
        serial = str(self.tribe['market'].population.cohorts[0].first)
        self.game.resident_tree.focus(serial)
        self.game.resident_tree.selection_set(serial)
        self.game.resident_browser.selected()
        def descendants(widget):
            for child in widget.winfo_children():
                yield child
                yield from descendants(child)
        locate = next(w for w in descendants(self.game.root)
                      if w.winfo_class()=='TButton' and w.cget('text')=='View duty')
        self.assertNotIn('disabled',locate.state())
        locate.invoke(); self.pump()
        self.assertEqual(self.local.acf.cget('text'),self.tribe['market'].population.resident(int(serial))['name'])
        self.assertEqual((self.game.cur_loc,self.local.economy_time),before)
        self.assertEqual(self.local.village_view.canvas.winfo_toplevel(),self.game.root)

    def test_mission_board_map_button_uses_the_actual_selected_contract_id(self):
        self.game.show_missions(); self.game.root.update()
        ident=self.game.mission_tree.get_children()[0]
        self.game.mission_tree.focus(ident)
        self.game.mission_tree.selection_set(ident)
        with patch.object(self.local,'show_mission_on_map',create=True) as show:
            self.game.mission_map_button.invoke(); self.game.root.update()
            show.assert_called_once_with(ident)

    def test_resident_activity_has_no_physical_home_or_walking_state(self):
        scene = self.local.village_scene(self.tribe)
        serial = scene.life.population.cohorts[0].first
        person = scene.life.resident_state(serial, self.local.economy_time)
        self.assertIn('activity',person)
        self.assertNotIn('coord',person)
        self.assertNotIn('walking',person)
