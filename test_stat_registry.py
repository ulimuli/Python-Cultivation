import copy
import unittest
from types import SimpleNamespace
import stat_registry as reg
from gu import GuNetwork


def master():
    game = SimpleNamespace(loc_sys=SimpleNamespace(economy_time=0), rea=1, cue=0,
                           character=None, aperture={'awakened':True,'essence':60})
    game.gu = GuNetwork(game)
    return game


class Stats(unittest.TestCase):
    def setUp(self):
        self.game = master()
        self.ids = [self.game.gu.acquire(k,True) for k in ('moonlight','little_light','jade_skin')]

    def test_definitions(self):
        self.assertEqual(set(reg.BASE),set(reg.LIMITS))
        self.assertFalse(set(reg.MASTER)&set(reg.DERIVED))
        self.assertEqual(set(reg.preview(self.game)['stats']),set(reg.MASTER)|set(reg.DERIVED))
        for key,row in reg.catalogue()['worms'].items():
            for rank in range(row['rank'],6):
                self.assertIsInstance(reg.profile(key,rank),reg.Profile)
        for key in ('armor','penetration','breakthrough','gu_attack','physical_defense'):
            with self.assertRaises(ValueError):
                reg.Profile('Defense','maintain',7,modifiers=((key,5),))

    def test_budget(self):
        before = copy.deepcopy(self.game.gu.state)
        out = reg.preview(self.game,self.ids,distance=8,target=dict(defense=70,evasion=5))
        s = out['stats']
        self.assertEqual((s['attack'],s['defense'],s['hit'],s['damage']),(115.2,70,80,25))
        self.assertEqual((s['load'],s['capacity'],s['upfront'],s['per_round'],s['endurance']),(19,20,8,22,2))
        self.assertEqual(self.game.gu.state,before)
        self.assertEqual(self.game.aperture['essence'],60)
        self.assertEqual(out,reg.preview(self.game,reversed(self.ids),distance=8,target=dict(defense=70,evasion=5)))

    def test_distance(self):
        self.game.gu.state['strength']=100
        self.assertAlmostEqual(reg.preview(self.game,self.ids)['stats']['attack'],185.2)
        out = reg.preview(self.game,self.ids,distance=11,conditions=[('bonus','attack',40)])
        self.assertEqual(out['stats']['attack'],0)
        self.assertEqual(out['strike'],0)
        self.assertEqual(len(out['inactive']),2)
        self.assertEqual(reg.preview(self.game,[self.ids[1]])['stats']['attack'],70)

    def test_limits(self):
        more=self.game.gu.acquire('flowing_step',True)
        duplicate=self.game.gu.acquire('moonlight',True)
        for ids in (self.ids+[more], [self.ids[0],duplicate],[self.ids[0]]*2):
            with self.assertRaises(ValueError):
                reg.preview(self.game,ids)
        for key in ('white_boar','black_boar','liquor_worm','four_flavours'):
            self.assertEqual(reg.profile(key).activation,'outside')
        with self.assertRaises(ValueError):
            reg.preview(self.game,[self.game.gu.acquire('white_boar',True)])
        with self.assertRaises(ValueError):
            reg.profile('moonlight',6)
        self.game.rea=20
        self.assertEqual(reg.preview(self.game,self.ids+[more])['stats']['capacity'],260)

    def test_unavailable(self):
        for uid in [self.game.gu.acquire('moonlight'),self.game.gu.acquire('white_jade',True)]:
            with self.assertRaises(ValueError):
                reg.preview(self.game,[uid])
        self.game.gu.state['worms'][self.ids[0]]['next_feed']=0
        with self.assertRaises(ValueError):
            reg.preview(self.game,self.ids)

    def test_rounding(self):
        self.assertIsNone(reg.full_rounds(0,0,0,0,1))
        self.assertEqual(reg.full_rounds(60,8,2,20,1),2)
        self.assertEqual(reg.full_rounds(10,0,0,10,.5),3)
        self.assertEqual(reg.full_rounds(20,0,0,10,1.5),1)
        self.assertEqual(reg.full_rounds(5,8,2,0,1),0)

    def test_context(self):
        s = reg.preview(self.game,conditions=[('mist','accuracy',-30),('cloak','concealment',10)])['stats']
        enemy = reg.preview(self.game)['stats']
        self.assertEqual(reg.contact(s,enemy),'ambush')
        self.assertEqual(reg.contact(enemy,s),'surprised')
        self.assertEqual(reg.contact(s,s),'hidden')
        self.assertEqual(reg.contact(enemy,enemy),'normal')
        self.assertEqual(reg.matchup(s,enemy)['hit'],50)
        self.assertEqual(reg.matchup(s,dict(evasion=90,defense=20)),dict(hit=5,damage=2))

