import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from economy import resource,DAY
from world_loading import build_new_game,build_loaded_game
from world_options import WorldOptions
from saves import capture,validate,write_save
import holdings,territory,world_rules,supply_orders,monthly_report


class Release(unittest.TestCase):
    def setUp(self):
        from test_early_game import EarlyGameTests
        t=EarlyGameTests()
        t.setUp()
        self.addCleanup(t.tearDown)
        self.g=g=t.g
        self.key=t.key
        self.market=t.tribe['market']
        self.point=next(iter(territory.borders(g,t.key,[])))
        self.token=territory.code(self.point)

    def test_fog_start_reveals_only_local_ground(self):
        from character import make_character,APPEARANCE
        profile=make_character('Sky',15,'Woman',{k:v[0] for k,v in APPEARANCE.items()},'Mortal family',aptitude=44)
        profile['world_rules']=dict(visibility='Fog',death='Permanent',beasts='Low',cache='High',conflict='Low')
        other=build_new_game('Sky',character=profile,seed=143,options=WorldOptions(15,1,64,64))
        self.assertEqual(len(other.wild['seen']),25)
        self.assertNotIn('world_rules',other.character)
        self.assertEqual(other.wild['rules'],profile['world_rules'])
        first=next(iter(other.wild['districts']))
        for ident,pack in other.wild['districts'][first]['packs'].items():
            self.assertEqual(pack['count'],self.g.wild['districts'][first]['packs'][ident]['count']//2)

    def test_nearby_rank_five_does_not_require_player_funding(self):
        g=build_new_game('Regional trial',seed=143,options=WorldOptions(5,1,64,64))
        key,point=next((k,p) for k in g.wild['districts'] for p in territory.borders(g,k,[])
                       if territory.potential(143,p)==5)
        district=g.wild['districts'][key]
        district.update(council=[1,4],war=0,tide=False)
        market=g.loc_sys.caravans.market(key)
        market.primeval_stones=180000
        for i in range(5):
            g.wild['month']=6-district['seed']%6+i*6
            territory.month_step(g)
        self.assertEqual(territory.point_info(g,point)['level'],5)
        self.assertEqual(market.primeval_stones,180000-sum(territory.DEVELOP))

    def test_orders_respect_budget_and_do_not_spend_while_travelling(self):
        g=self.g
        g.loc_sys.primeval_stones=105
        uid=g.gu.acquire('pattern_wood_moon',True)
        item=resource('Wood path',1,amount=800)
        self.market.goods[item['item']]=item
        g.gu.state['reserve']=dict(days=30,limit=20,floor=100)
        self.assertGreater(supply_orders.restock(g.gu),0)
        self.assertGreaterEqual(g.loc_sys.primeval_stones,100)
        self.assertEqual(supply_orders.restock(g.gu),0)
        g.loc_sys.ttt=10
        self.assertEqual(supply_orders.restock(g.gu,True),0)
        g.loc_sys.ttt=0
        self.assertEqual(800-item['amount'],g.gu.resource_count(item))
        validate(capture(g))

    def test_private_and_group_claims(self):
        g=self.g
        g.cur_loc=self.point
        g.loc_sys.primeval_stones=1000
        g.clans['member']=None
        self.assertIn('developed',holdings.claim(g,self.point,'Independent'))
        g.wild['month']=1
        territory.month_step(g)
        self.assertIn('Collected',holdings.collect(g,self.point))
        self.assertEqual(holdings.collect(g,self.point),'No harvest ready.')
        g.teams.player=dict(clan=self.key,members=[1,2,3,4])
        other=next(p for p in territory.borders(g,self.key,[]) if p!=self.point)
        g.cur_loc=other
        with patch.object(g.teams,'ready',return_value=(True,'')):
            self.assertIn('developed',holdings.claim(g,other,'Group'))
            g.wild['month']=2
            territory.month_step(g)
            g.teams.player['members']=[1,2,3,9]
            self.assertNotIn('Collected',holdings.collect(g,other))
        territory.validate(g.wild,set(g.wild['districts']),143,64,64)

    def test_council_and_warehouse_conservation(self):
        g=self.g
        self.market.primeval_stones=1000
        territory.invest(g,self.key,self.point)
        d=g.wild['districts'][self.key]
        self.assertNotIn('steward',d)
        record=holdings.member(g,self.key)
        record.update(rank=4,merit=550,relation=90,contribution=1000)
        g.rea=13
        holdings.lead(g,self.key)
        self.assertTrue(d['steward'])
        d['allocation']=25
        row=g.wild['land'][self.token]
        path=territory.point_info(g,self.point)['path']
        item=resource(path,1)
        name=item['item']
        self.market.goods[name]=item
        holdings.distribute(g,self.point,row,1,self.market)
        self.assertEqual(item['amount'],30)
        self.assertEqual(d['store'][name]['amount'],90)
        self.assertIn('Collected',holdings.withdraw(g,self.key,name,5))
        self.assertEqual(d['store'][name]['amount'],85)
        self.assertEqual(record['merit'],550)
        holdings.release(g,self.key,name,10)
        self.assertEqual(item['amount'],40)
        self.assertEqual(d['store'][name]['amount'],75)
        import territory_ui
        territory_ui.stores(g,self.key)
        g.root.update()

    def test_fog_reports_and_save(self):
        g=self.g
        far=(1,1)
        frame=[[('5','#fff',far)]]
        for mode in world_rules.VISIBILITY:
            g.wild['rules']=dict(death='Permanent',visibility=mode)
            world_rules.visit(g)
            self.assertTrue(world_rules.known(g,g.cur_loc))
            self.assertEqual(world_rules.mask(g,frame,'Terrain')==frame,mode!='Fog')
            self.assertEqual(world_rules.mask(g,frame,'Land ceiling')==frame,mode=='Open')
        monthly_report.record(g)
        monthly_report.show(g)
        g.root.update()
        import territory_ui
        territory_ui.stores(g,self.key)
        g.root.update()
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'rules.json'
            write_save(path,validate(capture(g)))
            loaded,_=build_loaded_game(path)
            self.assertEqual(loaded.wild['rules'],g.wild['rules'])
            self.assertEqual(loaded.wild['reports'],g.wild['reports'])

    def test_reserve_orders_after_harvest(self):
        from benchmark_food_year import supported
        for seed in range(143,146):
            row=supported(seed,5,False,True)
            self.assertTrue(row['alive'])
            self.assertEqual(row['meals'],24)

    def test_travel_survey_and_gather(self):
        g=self.g
        g.academy['status']='Graduate'
        g.wild['rules']=dict(visibility='Fog')
        import territory_ui
        territory_ui.panel(g,self.point)
        g.root.update()
        g.close_overlay()
        self.assertIn('Planned',world_rules.journey(g,self.point))
        g.dtime(DAY)
        self.assertEqual(g.cur_loc,self.point)
        self.assertTrue(world_rules.known(g,self.point))
        self.assertIn('Surveyed',holdings.work(g,self.point,'Scout'))
        self.assertIn('Gathered',holdings.work(g,self.point,'Gather'))
        self.assertIn('already',holdings.work(g,self.point,'Gather'))

    def test_death_modes_and_no_double_gather(self):
        from mortal_life import succeed
        g=self.g
        g.cur_loc=self.point
        self.assertIn('Gathered',holdings.collect(g,self.point))
        self.assertIn('already',holdings.collect(g,self.point))
        g.wild['dead']=True
        for mode in ('Permanent','Reload only'):
            g.wild['rules']=dict(death=mode)
            with self.assertRaises(ValueError):succeed(g,self.key)
