"""Real game round trips share the existing mission, save and population ledgers."""
import gc
import copy
import time
import unittest
from test_mission_hall import resident_funds
from unittest.mock import patch

from clans import clan_key, ensure_clans
from main import Game
from mao_generator import Map_generator
from map_modes import WorldEconomy
from saves import capture, validate, SaveError
from village_missions import mission_sites, parse_place, resolve_site


class LocalMissionJourneyTests(unittest.TestCase):
    def setUp(self):
        factory = lambda **kwargs:Map_generator(settlements=15,**kwargs)
        with patch('location.WorldEconomy',side_effect=lambda seed,generation:WorldEconomy(143,7)), \
                patch('main.Map_generator',side_effect=factory):
            self.game = Game(); self.game.window(False)
        self.errors = []
        self.game.root.report_callback_exception = lambda *args:self.errors.append(args)
        self.game.root.geometry('1200x900')
        self.local = self.game.loc_sys
        self.tribe = self.local.ensure_collections()[0]
        self.key = clan_key(self.local.place_coord,self.tribe['name'])
        self.local.cur_col,self.local.cur_plc = self.tribe['name'],'Mission Board'
        self.game.academy['status'] = 'Legacy'
        ensure_clans(self.game)['member'] = self.key
        self.game.clans['records'][self.key]['rank'] = 1
        self.game.hours = [2]*24
        self.game.loc(); self.pump()

    @staticmethod
    def close_game(game):
        if hasattr(game.loc_sys,'village_view'): game.loc_sys.village_view.close()
        game.close_time_jobs(); game.close_map_render(); game.close_save_jobs()
        game.root.destroy()

    def tearDown(self):
        self.close_game(self.game)
        gc.collect()
        self.assertEqual(self.errors,[])

    def pump(self,game=None):
        game = game or self.game
        view = game.loc_sys.village_view
        end = time.monotonic()+12
        while time.monotonic()<end:
            game.root.update()
            if view._ground is not None:
                return view
            time.sleep(.005)
        self.fail('Local mission frame did not settle.')

    def offer(self,kind='watch'):
        layout = self.local.village_scene(self.tribe).layout
        origin = layout.landmark('Mission Board').entrance
        return next(offer for offer in self.game.missions.board()
                    if offer['kind']==kind and resolve_site(self.local,self.tribe,layout,offer['id']).coord!=origin
                    and offer['rank']<=1)

    def test_hall_site_return_report_and_save_pay_only_once(self):
        game,local = self.game,self.local
        offer = self.offer()
        world = game.cur_loc,game.current_map.player_pos
        money = local.primeval_stones
        treasury = self.tribe['market'].coins
        local._local_mission_action(offer['id'],'accept')
        self.assertEqual(game.missions.active['id'],offer['id'])
        self.assertEqual(self.tribe['market'].coins,treasury-offer['reward'])
        self.assertIn('travel',game.missions.complete().casefold())
        local.choose_mission_destination(offer['id'])
        self.assertGreater(local.ttt,0)
        first = local.village_player_position(local.village_view.layout,self.tribe)
        game.dtime(min(60,local.trv_r_time//2)); self.pump()
        self.assertNotEqual(first,local.village_player_position(local.village_view.layout,self.tribe))
        saved = validate(capture(game))
        self.assertIsNotNone(parse_place(saved['local']['ch_plc']))
        for field,value in (('work_done','yes'),('local_site',[0,0]),('work_done',True)):
            damaged = copy.deepcopy(saved)
            damaged['missions']['active'][field] = value
            with self.assertRaises(SaveError): validate(damaged)
        other = Game(); other.window(False,snapshot=saved); other.root.withdraw()
        try:
            self.assertEqual(other.loc_sys.trv_r_time,local.trv_r_time)
            self.assertEqual(other.missions.active,game.missions.active)
        finally:
            self.close_game(other)
        game.dtime(local.trv_r_time,stop_for_contract=False); self.pump()
        self.assertIsNotNone(parse_place(local.cur_plc))
        site = resolve_site(local,self.tribe,local.village_view.layout,offer['id'])
        self.assertEqual(local.village_player_position(local.village_view.layout,self.tribe),site.coord)
        local.carry_out_local_mission(offer['id']); self.pump()
        self.assertTrue(game.missions.active['work_done'])
        self.assertEqual(local.primeval_stones,money)
        before = local.economy_time
        game.missions.complete()
        self.assertEqual(local.economy_time,before)
        game.missions.report()
        self.assertIsNotNone(game.missions.active)
        completed = validate(capture(game))
        self.assertTrue(completed['missions']['active']['work_done'])
        local.return_to_mission_hall()
        self.assertEqual(local.ch_plc,'Mission Board')
        game.dtime(local.trv_r_time); self.pump()
        self.assertEqual(local.cur_plc,'Mission Board')
        self.assertTrue(local._services_visible)
        local.carry_out_local_mission(offer['id']); self.pump()
        self.assertIsNone(game.missions.active)
        self.assertEqual(local.primeval_stones,money+offer['reward'])
        game.missions.report()
        self.assertEqual(local.primeval_stones,money+offer['reward'])
        self.assertEqual(world,(game.cur_loc,game.current_map.player_pos))

    def test_expiring_notice_during_walk_keeps_the_real_saved_destination(self):
        game,local = self.game,self.local
        offer = self.offer('patrol')
        self.assertIn('accepted',game.missions.accept(offer['id']).casefold())
        local.choose_mission_destination(offer['id'])
        target = parse_place(local.ch_plc)
        self.assertIsNotNone(target)
        game.missions.active['deadline'] = local.economy_time+1
        game.dtime(local.trv_r_time,stop_for_contract=False); self.pump()
        self.assertIsNone(game.missions.active)
        self.assertEqual(parse_place(local.cur_plc).coord,target.coord)
        self.assertEqual(local.village_player_position(local.village_view.layout,self.tribe),target.coord)
        self.assertIn('Former mission site',next(w.get('1.0','end') for w in self._descendants(local.acf)
                                               if w.winfo_class()=='Text'))
        saved = validate(capture(game))
        self.assertEqual(parse_place(saved['local']['cur_plc']).coord,target.coord)

    def test_fit_contains_every_real_local_mission_site(self):
        local = self.local
        self.game.missions.board()
        local.village_view.refresh(); local.village_view.fit(); self.pump()
        view = local.village_view
        top,left,bottom,right = view.layout.bounds
        for site in mission_sites(local,self.tribe,view.layout):
            if site.coord is not None:
                self.assertTrue(top<=site.coord[0]<bottom)
                self.assertTrue(left<=site.coord[1]<right)
                area = view.layout.surroundings_bounds
                self.assertTrue(area[0]<=site.coord[0]<area[2] and area[1]<=site.coord[1]<area[3])
        self.assertTrue([p for p in view.pins if p[3]=='sites'])
        before = capture(self.game); before.pop('saved_at')
        local.map_missions.set(False); view._draw_dynamic()
        self.assertFalse([p for p in view.pins if p[3]=='sites'])
        local.map_missions.set(True); view._draw_dynamic()
        after = capture(self.game); after.pop('saved_at')
        self.assertEqual(before,after)

    def test_real_npc_group_walks_works_returns_and_reports_at_exact_clock_time(self):
        game,local = self.game,self.local
        offer = self.offer('watch')
        group = game.teams._choose(self.key,'Gu')
        hall = game.missions.hall
        self.assertTrue(hall._claim(self.key,offer,group,0))
        tasks = game.teams.villages[self.key]['tasks']
        task_id,task = next((ident,task) for ident,task in tasks.items() if task['offer']['id']==offer['id'])
        household = resident_funds(self.tribe['market'].population)
        from frontier import party_position
        def position():
            return party_position(scene.layout,task,local.economy_time,local.caravans)
        scene = local.village_scene(self.tribe)
        origin = scene.layout.landmark('Mission Board').entrance
        target = resolve_site(local,self.tribe,scene.layout,offer['id']).coord
        self.assertEqual(position(),origin)
        game.dtime(max(1,task['work_start']//2)); self.pump()
        scene = local.village_scene(self.tribe)
        self.assertNotIn(position(),(origin,target))
        game.dtime(task['work_start']-local.economy_time); self.pump()
        scene = local.village_scene(self.tribe)
        self.assertEqual(position(),target)
        game.dtime(task['work_end']-local.economy_time); self.pump()
        self.assertTrue(task['work_done'])
        self.assertEqual(resident_funds(self.tribe['market'].population),household)
        returning = validate(capture(game))
        self.assertTrue(returning['teams']['villages'][self.key]['tasks'][task_id]['work_done'])
        game.dtime(task['return_at']-local.economy_time-1); self.pump()
        self.assertIn(task_id,tasks)
        self.assertEqual(resident_funds(self.tribe['market'].population),household)
        game.dtime(1); self.pump()
        self.assertNotIn(task_id,tasks)
        self.assertEqual(resident_funds(self.tribe['market'].population),household+offer['reward'])
        hall.advance_local(local.economy_time)
        self.assertEqual(resident_funds(self.tribe['market'].population),household+offer['reward'])

    def test_day_skip_and_hour_steps_preserve_the_same_full_world_mission_ledgers(self):
        game,local = self.game,self.local
        offer = self.offer('watch')
        group = game.teams._choose(self.key,'Gu')
        self.assertTrue(game.missions.hall._claim(self.key,offer,group,0))
        initial = validate(capture(game))
        other = Game(); other.window(False,snapshot=initial); other.root.withdraw()
        try:
            game.dtime(86400,stop_for_contract=False,stop_for_gu=False)
            for _ in range(24): other.dtime(3600,stop_for_contract=False,stop_for_gu=False)
            batched,hourly = validate(capture(game)),validate(capture(other))
            for field in ('teams','missions','caravans','tribes','local','player','position'):
                self.assertEqual(batched[field],hourly[field],field)
        finally:
            self.close_game(other)

    @staticmethod
    def _descendants(widget):
        for child in widget.winfo_children():
            yield child
            yield from LocalMissionJourneyTests._descendants(child)


if __name__=='__main__':
    unittest.main()
