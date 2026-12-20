"""Integration checks for services, wilderness, and funded parties."""
from types import SimpleNamespace
import unittest

import test_village_location_integration as integration
from village_missions import parse_place
from frontier import party_position


class FrontierTests(unittest.TestCase):
    setUp = integration.LocalMissionJourneyTests.setUp
    tearDown = integration.LocalMissionJourneyTests.tearDown
    pump = integration.LocalMissionJourneyTests.pump
    close_game = staticmethod(integration.LocalMissionJourneyTests.close_game)

    def test_guard_duty_reports_live_route_risk(self):
        view = self.local.village_view
        view.mode.set('Guard duty')
        view._draw_dynamic()
        routes = [e for e in view.entries if e[1]=='route']
        self.assertTrue(routes)
        label,kind,ident = routes[0]
        network = self.local.caravans
        self.assertIn(f'{network.danger(network.routes[ident])}% risk',label)
        view.inspect(kind,ident)
        self.assertEqual(self.local.acf.cget('text'),'Road security')

    def test_select_trail_and_return(self):
        view = self.local.village_view
        x,y = view.screen((-244,153))
        view.click(SimpleNamespace(x=x,y=y))
        self.assertEqual(view.selected,(-244,153))
        view.go()
        self.assertGreater(self.local.ttt,0)
        self.game.dtime(self.local.trv_r_time)
        self.assertEqual(parse_place(self.local.cur_plc).coord,(-244,153))
        self.local.return_to_mission_hall()
        self.assertGreater(self.local.ttt,0)
        self.game.dtime(self.local.trv_r_time)
        self.assertEqual(self.local.cur_plc,'Mission Board')

    def test_resize_zoom_and_services(self):
        view = self.local.village_view
        for size in ('1024x768','1440x900'):
            self.game.root.geometry(size)
            self.pump()
            self.assertGreater(view.width,280)
            self.assertGreater(view.height,150)
            self.assertEqual(len(view.buttons),10)
            view.zoom(1)
            view.pan(10,20)
            view.fit()
            self.assertEqual(view.focus,(0,0))
            self.assertEqual(view.scale,1)
        for button in view.buttons.values():
            self.assertTrue(button.winfo_ismapped())
        view.buttons['Guard Barracks'].invoke()
        self.assertEqual(self.local.cur_plc,'Guard Barracks')
        self.assertEqual(self.local.ttt,0)

    def test_patrol_leaves_circles_and_comes_home(self):
        hall = self.game.missions.hall
        offer = next(o for o in hall.available(self.key) if o['kind']=='patrol' and o['rank']==1)
        group = self.game.teams._choose(self.key,'Gu')
        self.assertTrue(hall._claim(self.key,offer,group,0))
        task = next(t for t in self.game.teams.villages[self.key]['tasks'].values()
                    if t['offer']['id']==offer['id'])
        view = self.local.village_view
        def at(t):
            return party_position(view.layout,task,t,self.local.caravans)
        self.assertEqual(at(0),(0,0))
        self.assertNotEqual(at(task['work_start']),at(task['work_start']+900))
        self.assertEqual(at(task['return_at']),(0,0))
        self.game.dtime(task['work_start'])
        view.refresh()
        self.assertTrue(any(offer['id'] in p[4] for p in view.pins if p[3]=='sites'))




