import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from economy import resource,DAY
from test_stat_registry import master
from gu_food import feed_inventory,requirements
from opening_story import food_reserves
from world_loading import build_new_game,build_loaded_game
from world_options import WorldOptions
import territory as land


class Food(unittest.TestCase):
    def setUp(self):
        self.game=g=master()
        g.user_items=[]
        g.academy={}
        g.refresh_stats=Mock()
        self.gu=g.gu
        self.food=resource('Fire path',1)

    def test_downward_only_and_automatic_meals(self):
        g=self.game
        g.user_items=[resource('Fire path',2,amount=1),resource('Fire path',1,'Rare',amount=5)]
        u=self.gu.acquire('pattern_fire_moon',True)
        self.gu.state['auto_buy']=False
        self.gu.state['higher_food']=False
        g.loc_sys.economy_time=DAY//2
        self.gu.tick()
        self.assertFalse(self.gu.healthy(u))
        self.gu.state['higher_food']=True
        self.gu.tick()
        self.assertTrue(self.gu.healthy(u))
        self.assertEqual(self.gu.state['portions'][self.food['item']],4)
        self.assertEqual(g.user_items[0]['amount'],0)
        for i in range(2,7):
            g.loc_sys.economy_time=i*DAY//2
            self.gu.tick()
            self.assertEqual(self.gu.healthy(u),i<=5)
        self.assertEqual(g.user_items[1]['amount'],5)
        self.assertFalse(self.gu.state['portions'])

    def test_split_cannot_be_used_as_refinement_or_combined_up(self):
        self.game.user_items=[resource('Fire path',5,amount=1)]
        self.assertEqual(feed_inventory(self.gu,self.food,1),0)
        for rank in range(1,5):
            self.assertEqual(self.gu.state['portions'][resource('Fire path',rank)['item']],4)
        self.assertEqual(feed_inventory(self.gu,resource('Fire path',5),1),1)
        self.assertFalse(self.gu.consume_resource(self.food,1))
        self.assertEqual(feed_inventory(self.gu,self.food,625),1)
        self.assertEqual(feed_inventory(self.gu,self.food,624),0)
        self.assertFalse(self.gu.state['portions'])

    def test_forecast_does_not_double_count(self):
        self.game.user_items=[resource('Fire path',2,amount=1)]
        self.gu.acquire('pattern_fire_moon')
        uid=self.gu.acquire('pattern_fire_jade')
        self.gu.state['worms'][uid].update(rank=2,next_feed=DAY)
        low,high=sorted(food_reserves(self.game,1),key=lambda r:r['name'])
        self.assertEqual((low['missing'],high['missing']),(0,1))
        self.assertFalse(self.gu.state['portions'])
        self.assertEqual(self.game.user_items[0]['amount'],1)
        self.assertEqual([n for _,n in requirements('Fire path',5)],[80,20,3])


class Territory(unittest.TestCase):
    def setUp(self):
        self.game=g=build_new_game('Hill',seed=184,options=WorldOptions(15,1,64,64))
        self.key=next(iter(g.wild['districts']))
        self.market=g.loc_sys.caravans.market(self.key)
        self.market.primeval_stones=100000
        self.point=next(p for p in sorted(land.borders(g,self.key,[]))
                        if g.loc_sys.world_economy.geography.tile(p) not in 'CNSEW5')

    def test_cap_ownership_connectivity_and_budget(self):
        g=self.game
        key=self.key
        point=self.point
        info=land.point_info(g,point)
        self.assertFalse(g.wild['land'])
        for level in range(1,info['cap']+1):
            land.invest(g,key,point)
            self.assertEqual(land.point_info(g,point)['level'],level)
        self.assertIn('ceiling',land.invest(g,key,point))
        self.assertEqual(self.market.primeval_stones,100000-sum(land.DEVELOP[:info['cap']+1]))
        self.assertIn('Another clan',land.invest(g,list(g.wild['districts'])[1],point))
        self.assertIn('Settlement',land.invest(g,key,land.home(key)))
        self.assertIn('bordering',land.invest(g,key,(1,1)))
        land.validate(g.wild,set(g.wild['districts']),184,64,64)
        g.wild['land'][land.code(point)]['level']+=1
        with self.assertRaises(AssertionError):land.validate(g.wild,set(g.wild['districts']),184,64,64)

    def test_claimed_harvest_and_world_filter(self):
        g=self.game
        info=land.point_info(g,self.point)
        economy=g.loc_sys.world_economy
        tile=economy.geography.tile(self.point)
        self.assertEqual(economy.symbol(self.point,tile,'Land ceiling',info['path']),str(info['cap']))
        name=resource(info['path'],1)['item']
        self.market.goods[name]=resource(info['path'],1)
        land.invest(g,self.key,self.point)
        g.wild['month']=1
        land.month_step(g)
        self.assertEqual(self.market.goods[name]['amount'],land.OUTPUT[1])
        self.assertIn(info['path'],self.market.outpost_paths)
        g.wild['districts'][self.key]['tide']=True
        g.wild['month']=2
        land.month_step(g)
        self.assertEqual(self.market.goods[name]['amount'],land.OUTPUT[1])

    def test_rare_and_high_outputs(self):
        for month in range(1,13):land.harvest(self.market,'Wisdom path',5,month)
        for rarity,n in zip(('Common','Uncommon','Rare'),(240,12,1)):
            name=resource('Wisdom path',5,rarity)['item']
            self.assertEqual(self.market.goods[name]['amount'],n)


class OutpostTrade(unittest.TestCase):
    def test_harvest_day_purchases_cover_a_rank_five_year(self):
        from benchmark_food_year import supported
        result=supported(143,5)
        self.assertTrue(result['alive'])
        self.assertEqual((result['day'],result['meals']),(360,24))

    def test_rank_five_cargo_reaches_hub(self):
        from test_hub_trade import world
        net=world().caravans
        route=next(iter(net.routes.values()))
        home=route['hub']
        target=route['b'] if route['a']==home else route['a']
        village,hub=net.market(target),net.market(home)
        village.outpost_paths={'Wisdom path'}
        item=resource('Wisdom path',5,amount=500)
        name=item['item']
        village.goods[name]=item
        net._dispatch_hub(route)
        ship=next(iter(net.shipments.values()))
        net._trade_stop(ship)
        bought=ship['cargo'][name]
        self.assertGreater(bought,0)
        self.assertEqual(village.goods[name]['amount'],500-bought)
        net._homecoming(ship)
        self.assertEqual(hub.goods[name]['amount'],bought)


class Save(unittest.TestCase):
    def test_roundtrip(self):
        from test_early_game import EarlyGameTests
        from saves import capture,validate,write_save
        import territory_ui
        t=EarlyGameTests()
        t.setUp()
        try:
            g=t.g
            point=next(iter(land.borders(g,t.key,[])))
            land.invest(g,t.key,point)
            self.assertIn(land.code(point),g.wild['land'])
            g.user_items.append(resource('Fire path',2,amount=1))
            self.assertEqual(feed_inventory(g.gu,resource('Fire path',1),1),0)
            territory_ui.panel(g,point)
            g.root.update()
            g.show_gu()
            g.gu_tabs.select(5)
            g.root.update()
            data=capture(g)
            validate(data)
            with tempfile.TemporaryDirectory() as tmp:
                path=Path(tmp)/'land.json'
                write_save(path,data)
                loaded,_=build_loaded_game(path)
                self.assertEqual(loaded.wild['land'],g.wild['land'])
                self.assertEqual(loaded.gu.state['portions'],g.gu.state['portions'])
                self.assertIn(land.point_info(g,point)['path'],loaded.loc_sys.caravans.market(t.key).outpost_paths)
        finally:t.tearDown()
