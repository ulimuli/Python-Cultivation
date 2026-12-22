import unittest
from unittest.mock import Mock
from types import SimpleNamespace
from test_stat_registry import master
from economy import resource,GROUPS
from gu_catalogue import PATTERNS,catalogue
from stat_registry import STYLES,profile,affinity,round_terms
from missions import personal_reward,posting_groups
from opening_story import food_reserves


class Foundations(unittest.TestCase):
    def setUp(self):
        self.game=g=master()
        g.refresh_stats=Mock()
        g.user_items=[]
        self.gu=g.gu

    def test_patterns_cover_every_rank_and_style_without_market_entries(self):
        data=catalogue()
        self.assertEqual(set(STYLES),set(PATTERNS))
        self.assertEqual(len(data['patterns']),len(GROUPS)*len(STYLES))
        self.assertFalse(data['patterns'].keys() & data['worms'].keys())
        self.assertEqual({affinity(i) for i in data['patterns']},set(GROUPS)|{'Wisdom path'})
        for ident in data['patterns']:
            for rank in range(1,6):
                self.assertTrue(profile(ident,rank).role)

    def test_all_pattern_costs_food_and_linked_attacks(self):
        from benchmark_mortal_combat import fighter
        from stat_registry import preview
        for rank in range(1,6):
            game=fighter(4*rank-3,'none')
            gu=game.gu
            for ident in gu.data['patterns']:
                uid=gu.acquire(ident,True)
                gu.state['worms'][uid]['rank']=rank
                p=profile(ident,rank)
                self.assertTrue(gu.usable(uid))
                self.assertEqual(gu.food_resource(gu.spec(uid))['rank'],rank)
                self.assertEqual(gu.essence_cost(gu.spec(uid)),10)
                if p.activation=='outside':continue
                ids=[uid]
                if p.activation=='linked':
                    attack=gu.acquire(ident.removesuffix('link')+'moon',True)
                    gu.state['worms'][attack]['rank']=rank
                    ids.append(attack)
                self.assertFalse(preview(game,ids)['inactive'])

    def test_commission_pays_once_and_still_requires_refining(self):
        g=self.game
        market=SimpleNamespace(primeval_stones=0)
        self.gu.here=lambda:('home',dict(market=market))
        g.loc_sys.cur_plc='Clan Academy'
        g.loc_sys.primeval_stones=62500
        g.user_items=[resource('Fire path',5,amount=1)]
        ident='pattern_fire_moon'
        self.assertIn('Reach',self.gu.commission(ident,5))
        self.assertEqual(g.user_items[0]['amount'],1)
        g.rea=17
        self.assertIn('Rank 5 Fire Attack Gu',self.gu.commission(ident,5))
        uid=next(iter(self.gu.state['worms']))
        self.assertFalse(self.gu.usable(uid))
        self.assertEqual(self.gu.spec(uid)['rank'],5)
        self.assertEqual(g.user_items[0]['amount'],0)
        self.assertEqual((market.primeval_stones,g.loc_sys.primeval_stones),(62500,0))
        self.assertIn('need',self.gu.commission(ident,5))
        self.assertEqual(len(self.gu.state['worms']),1)

    def test_shared_food(self):
        for _ in range(2):self.gu.acquire('moonlight')
        self.game.user_items=[resource('Light path',1,amount=3)]
        row,=food_reserves(self.game)
        self.assertEqual((row['users'],row['target'],row['missing'],row['days']),(2,28,25,1))

    def test_opening_cost_and_windup(self):
        uid=self.gu.acquire('sand_needle',True)
        self.gu.equip(uid)
        for value in (2,9,10):
            self.game.aperture['essence']=value
            report,cost,message=self.gu.readiness()
            self.assertEqual(cost,10)
            count,progress,paid=round_terms(report,0,True)
            self.assertEqual((count,paid),(0,0))
            self.assertEqual(round_terms(report,progress,False)[2],10)
            self.assertEqual(self.gu.activate_combat()[0],value==10)
            self.assertEqual('Ready' in message,value==10)

    def test_rewards_and_distinct_routes(self):
        g=self.game
        g.teams=SimpleNamespace(player=dict(clan='home',members=[1,2,3,4]))
        g.clans=dict(member='home')
        a=dict(id='a',reward=10,merit=10,clan='home',route=1)
        self.assertEqual(personal_reward(g,a),(2,2,5))
        g.teams.player=None
        self.assertEqual(personal_reward(g,a),(10,10,1))
        grouped=posting_groups([a,dict(a,id='b'),dict(a,id='c',route=2)])
        self.assertEqual(list(map(len,grouped)),[2,1])
