import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from cultivation import realm, REALMS, cost, activation_cost, breakthrough, sync
from test_stat_registry import master
from aperture import advance, residual_volume
from mortal_life import age, lifetime_end, succeed, nearby, YEAR, opportunity, claim
from resource_registry import deposits, MATERIALS
from test_simulation_time import SharedTimeIntegrationTests as _Fixture

class MortalRules(unittest.TestCase):
    def game(self):
        g = master()
        g.character = dict(aptitude=97,aptitude_choice='A grade')
        g.loc_sys.primeval_stones = 2000
        g.cr = g.bls = 100
        sync(g)
        return g

    def test_quality(self):
        self.assertEqual(len({r.essence for r in REALMS}),20)
        for i in range(1,20):
            ratio = 3 if i%4 == 0 else 2
            self.assertEqual(realm(i+1).quality,realm(i).quality*ratio)
            self.assertAlmostEqual(activation_cost(i,1,10),activation_cost(i+1,1,10)*ratio)
        self.assertEqual(realm(17).quality,331776)

    def test_twenty_stages(self):
        g = self.game()
        for level in range(1,20):
            advance(g,YEAR*80,[0]*24)
            self.assertEqual(g.cue,cost(level))
            self.assertIsNone(breakthrough(g))
            self.assertEqual(g.rea,level+1)
        self.assertEqual(g.loc_sys.primeval_stones,440)
        self.assertIsNotNone(breakthrough(g))

    def test_carry_and_spend(self):
        g = self.game()
        g.gu.state.update(enriched=5,enriched_level=2)
        g.cue = g.acr
        breakthrough(g)
        self.assertEqual(g.aperture['essence'],5)
        self.assertEqual(residual_volume(g),60)
        self.assertEqual(g.gu.energy(),35)
        self.assertFalse(g.gu.spend(36))
        self.assertTrue(g.gu.spend(11))
        self.assertEqual(residual_volume(g),38)
        advance(g,86400,[0]*24)
        self.assertEqual(residual_volume(g),0)
        self.assertLessEqual(g.aperture['essence'],97)

    def test_registries(self):
        self.assertEqual(len(set(MATERIALS.values())),255)
        spring,site=deposits('a','Wood path',5)
        self.assertEqual((spring['kind'],site['kind'],site['rank']),(1,0,3))
        profile = dict(age_at_start=15,aptitude=39)
        for kind in ('life','aptitude'):
            district = next(dict(seed=i,secret=1) for i in range(50000) if opportunity(dict(seed=i))[0]==kind)
            claim(profile,district,kind)
            claim(profile,district,kind)
        self.assertEqual(lifetime_end(profile),185*YEAR)
        self.assertEqual(profile['aptitude'],44)

class Continuation(unittest.TestCase):
    setUp = _Fixture.setUp
    tearDown = _Fixture.tearDown

    def test_market_trip(self):
        from roaming_masters import collect, depart, visits, load
        from economy import resource
        from wilderness import fighting
        g = self.game
        n = g.loc_sys.caravans
        key = next(k for k,h in n.assignments.items() if k!=h and n.market(k).specialty!='Metal path')
        home,hub = n.market(key),n.market(n.assignments[key])
        a = g.wild['districts'][key]['captain']
        a.update(stones=500,rations=0,food=0,gu='moonlight',power=100)
        collect(a,'Metal path',10)
        collect(a,home.specialty,10)
        for path,rank in [('Light path',1),('Food path',0)]:
            entry = resource(path,rank)
            home.goods[entry['item']]['amount']=1000
        g.wild['month']=1
        depart(a)
        before = home.primeval_stones+hub.primeval_stones+a['stones']
        visits(g,31)
        self.assertEqual(a['trip'],'Village road')
        self.assertEqual(fighting(a,1),0)
        self.assertEqual(load(a),20)
        visits(g,32)
        self.assertEqual(a['trip'],'Village')
        self.assertEqual(a['rations'],60)
        self.assertGreater(a['food'],0)
        self.assertEqual(load(a),10)
        self.assertEqual(a['cargo'][0]['category'],'Metal path')
        visits(g,34)
        self.assertEqual(a['trip'],'City road')
        visits(g,37)
        self.assertEqual(a['trip'],'Returning')
        self.assertEqual(load(a),0)
        visits(g,40)
        self.assertEqual(a['trip'],'Field')
        self.assertGreater(fighting(a,1),0)
        self.assertAlmostEqual(before,home.primeval_stones+hub.primeval_stones+a['stones'])
        saved = a.copy()
        visits(g,40)
        self.assertEqual(saved,a)

    def test_district_turn_and_save(self):
        from saves import capture, validate
        from wild_actions import order
        g = self.game
        key = nearby(g)[0]
        rival = g.wild['districts'][key]['outsider']
        before = g.loc_sys.primeval_stones+rival['stones']
        result = order(g,key,'contest')
        self.assertIn('rounds',result)
        self.assertAlmostEqual(g.loc_sys.primeval_stones+rival['stones'],before)
        g.dtime(32*86400)
        self.assertEqual(g.wild['month'],1)
        from saves import write_save
        from world_loading import build_loaded_game
        from roaming_masters import visits
        with TemporaryDirectory() as directory:
            path = Path(directory)/'trip.json'
            write_save(path,validate(capture(g)))
            loaded,_ = build_loaded_game(path)
            self.assertEqual(loaded.wild,g.wild)
            visits(g,40)
            visits(loaded,40)
            self.assertEqual(loaded.wild,g.wild)

    def test_life_boundary(self):
        g = self.game
        key = nearby(g)[0]
        g.wild['dead'] = True
        succeed(g,key)
        g.character.update(entry_age=99,lifespan_spent=1)
        start = g.loc_sys.economy_time
        g.dtime(3600)
        self.assertTrue(g.wild['dead'])
        self.assertEqual(g.loc_sys.economy_time,start)
        self.root.update()

    def test_continue_and_reload(self):
        from saves import capture, validate, write_save
        from world_loading import build_loaded_game
        g = self.game
        g.dtime(3600)
        for slot in ('captain',None):
            now = g.loc_sys.economy_time
            key = nearby(g)[0]
            g.wild['dead'] = True
            g.show_character()
            g.close_overlay()
            succeed(g,key,slot)
            self.assertEqual(g.loc_sys.economy_time,now)
            self.assertFalse(g.wild['dead'])
            self.assertEqual(age(g.character,now),g.character['entry_age'])
            self.assertEqual(g.rea,g.wild['districts'][key]['captain']['level'] if slot else 1)
            g.dtime(3600)
            self.assertGreater(g.loc_sys.economy_time,now)
            data = validate(capture(g))
            with TemporaryDirectory() as directory:
                path = Path(directory)/'roundtrip.json'
                write_save(path,data)
                loaded,_ = build_loaded_game(path)
                self.assertEqual(loaded.wild,g.wild)
                self.assertEqual(loaded.aperture,g.aperture)

del _Fixture
