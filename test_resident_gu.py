import copy
import json
import unittest

from currency import money
from economy import DAY, TribeMarket, resource, floor_sum
from naming import clan_identity
from population import Cohort, VillagePopulation, YEAR
from teams import Roster


class ResidentEconomyTests(unittest.TestCase):
    def market(self, count=6000):
        m = TribeMarket('Light path', 2, 'Rare', seed=42)
        m.population = VillagePopulation('unit-test',count,clan_identity(345))
        return m

    def guards(self, count=3):
        m = self.market()
        p = m.population
        p.cohorts = [Cohort(0,count,-20*YEAR,'Clansman','Gu guard',1)]
        p.named = {}; p.next_id = count; p._index()
        m.bind_population(p,seed_stock=False)
        for entry in m.goods.values():
            entry['amount'] = 0
        m.resident_gu.templates = copy.deepcopy(m.resident_gu.templates)
        m.resident_gu.templates['attack']['interval_hours'] = 24
        for b in m.resident_gu.bands:
            if b['slot'] == 0: b['next_feed'] = DAY
        p.household_stones = 100
        return m

    def test_every_master_owns_stable_gu_and_mortals_have_none(self):
        m = self.market()
        for c in m.population.cohorts:
            p = m.population.resident(c.first)
            self.assertEqual(bool(p['gu']),bool(c.rank))
            for worm in p['gu']:
                self.assertLessEqual(worm['rank'],c.rank)
                self.assertEqual(worm['amount'],1)
                self.assertIn(f'Rank {worm["rank"]} {worm["rarity"]}',worm['food'])
            self.assertEqual(p,m.population.resident(c.first))
        before = m.population.resident(0)['gu']
        m.bind_population(VillagePopulation.from_state(m.population.to_state(),m.population.identity),
                          state=json.loads(json.dumps(m.resident_gu.to_state())),seed_stock=False)
        self.assertEqual(before,m.population.resident(0)['gu'])

    def test_two_individual_units_feed_exactly_two_guards(self):
        m = self.guards()
        name = resource('Light path',1)['item']
        m.goods[name]['amount'] = 2
        wealth = money(m.coins+m.population.household_stones)
        m.resident_gu.advance_day(1)
        self.assertEqual(m.goods[name]['amount'],0)
        self.assertEqual(m.resident_gu.consumed[name],2)
        self.assertTrue(m.resident_gu.ready(0))
        self.assertTrue(m.resident_gu.ready(1))
        self.assertFalse(m.resident_gu.ready(2))
        self.assertEqual(m.resident_gu.ready_serial(0,3,{0,1}),None)
        self.assertEqual(m.resident_gu.summary()['hungry'],1)
        self.assertEqual(money(m.coins+m.population.household_stones),wealth)

    def test_hunger_recovery_starvation_and_paid_replacement(self):
        m = self.guards()
        name = resource('Light path',1)['item']
        m.resident_gu.advance_day(1)
        self.assertFalse(m.resident_gu.ready(0))
        m.goods[name]['amount'] = 6
        m.resident_gu.advance_day(2)
        self.assertTrue(m.resident_gu.ready(0))
        self.assertTrue(m.resident_gu.ready(2))
        for day in range(3,8):
            m.resident_gu.advance_day(day)
        self.assertFalse(m.resident_gu.ready(0))
        self.assertGreater(m.resident_gu.lost,0)
        self.assertTrue(all(b['dead'] for b in m.resident_gu.primary))
        self.assertEqual(m.resident_gu.demand(7).get(name,0),6)
        # Inspecting residents and reconciling jobs never creates a replacement.
        before = m.resident_gu.to_state()
        m.population.resident(0); m.resident_gu.reconcile()
        self.assertEqual(before,m.resident_gu.to_state())
        m.goods[name]['amount'] = 10
        from types import SimpleNamespace
        from gu import GuNetwork
        from market_gu import ensure
        gu = GuNetwork(SimpleNamespace(loc_sys=SimpleNamespace(economy_time=0)))
        record = ensure(gu,'test',{'market':m},7)
        record['stock']['local_light_1'] = 2
        m.population.household_stones = 1000
        wealth = money(m.coins+m.population.household_stones)
        for day in range(8,31):
            m.resident_gu.advance_day(day)
        self.assertGreater(m.resident_gu.replacements,0)
        self.assertTrue(m.resident_gu.ready(0))
        self.assertLess(m.goods[name]['amount'],10)  # Existing defense Gu still eat.
        self.assertEqual(record['stock']['local_light_1'],0)
        self.assertEqual(money(m.coins+m.population.household_stones),wealth)

    def test_rank_and_rarity_changes_resource_demand(self):
        m = self.market()
        needed = m.resident_gu.demand(14)
        self.assertGreater(needed[resource('Light path',1)['item']],0)
        self.assertGreater(needed[resource('Light path',2)['item']],0)
        self.assertGreater(needed[resource('Light path',2,'Rare')['item']],0)
        c = next(c for c in m.population.cohorts if c.job == 'Gu guard' and c.rank == 1)
        before = m.population.resident(c.first)['gu']
        m.population.change_resident(c.first,job='Resource keeper',rank=2)
        self.assertEqual(before,m.population.resident(c.first)['gu'])
        self.assertGreater(m.demand(14)[resource('Wood path')['item']],0)

    def test_daily_and_batched_economy_match_across_year_and_save(self):
        a, b = self.market(), self.market()
        wealth = money(a.coins+a.population.household_stones)
        a.advance(380*DAY)
        for day in range(1,381):
            b.advance(day*DAY)
            if day == 181:
                b.bind_population(VillagePopulation.from_state(b.population.to_state(),b.population.identity),
                                  state=json.loads(json.dumps(b.resident_gu.to_state())),seed_stock=False)
        self.assertEqual(a.population.to_state(),b.population.to_state())
        self.assertEqual(a.resident_gu.to_state(),b.resident_gu.to_state())
        self.assertEqual(a.goods,b.goods)
        self.assertEqual(a.coins,b.coins)
        self.assertEqual(money(a.coins+a.population.household_stones),wealth)

    def test_hungry_working_gu_reduce_harvest_and_output(self):
        m = self.market()
        before = m.population.summary()
        for entry in m.goods.values():
            entry['amount'] = 0
        m.resident_gu.advance_day(1)
        after = m.population.summary()
        self.assertLess(after['harvest'],before['harvest'])
        self.assertLess(after['normal_output'],before['normal_output'])

    def test_billions_have_real_ownership_without_per_resident_objects(self):
        m = self.market(2_000_000_000)
        masters = sum(n for rank,n in m.population.summary()['ranks'].items() if rank)
        self.assertGreater(m.resident_gu.summary()['owned'],masters)
        self.assertLess(len(m.resident_gu.bands),2000)
        m.advance(30*DAY)
        self.assertLess(len(json.dumps(m.resident_gu.to_state())),400000)
        self.assertLess(len(m.resident_gu.bands),2000)
        self.assertEqual(m.population.total,2_000_000_000)

    def test_corrupt_duplicate_owners_and_missing_residents_are_rejected(self):
        m = self.market()
        state = m.resident_gu.to_state()
        for edit in (lambda s:s['bands'].append(copy.deepcopy(s['bands'][0])),
                     lambda s:s['bands'][0].update(count=-1),
                     lambda s:s.update(day=-1),
                     lambda s:s['bands'][0].update(template='missing'),
                     lambda s:s['bands'][0].update(first=m.population.next_id)):
            bad = copy.deepcopy(state); edit(bad)
            with self.assertRaises(ValueError):
                m.bind_population(m.population,state=bad,seed_stock=False)

    def test_hungry_groups_do_not_muster_and_partial_ranges_keep_fed_guards(self):
        m = self.guards(20)
        name = resource('Light path',1)['item']
        m.resident_gu.advance_day(1)
        self.assertEqual(Roster(m.population,'Gu').total,0)
        m.goods[name]['amount'] = 15
        m.resident_gu.advance_day(2)
        roster = Roster(m.population,'Gu')
        self.assertEqual(roster.total,3)
        self.assertEqual(len(roster.page(0,3)),3)
        self.assertTrue(all(len(g['members']) == 5 for g in roster.page(0,3)))

    def test_price_sum_matches_individual_quotes_and_handles_billion_unit_trade(self):
        m = self.market(2_000_000_000)
        name = resource('Light path')['item']
        for buying in (True,False):
            expected = sum(round(m.price(name,buying,m.goods[name]['amount']+(-i if buying else i),.93)*1000000)
                           for i in range(500))
            self.assertEqual(m.quote(name,500,buying,.93),expected)
        m.goods[name]['amount'] = 1_000_000_000
        stock = m.goods[name]['amount']; wallet = 10**9
        before = money(wallet+m.coins)
        inventory = []
        cash,count,_,_ = m.trade(inventory,wallet,name,None)
        self.assertEqual(count,stock)
        self.assertEqual(inventory[0]['amount'],stock)
        self.assertEqual(m.goods[name]['amount'],0)
        self.assertEqual(money(cash+m.coins),before)
        for slope in (-9,0,7):
            self.assertEqual(floor_sum(37,11,slope,15),sum((slope*i+15)//11 for i in range(37)))


if __name__ == '__main__':
    unittest.main()
