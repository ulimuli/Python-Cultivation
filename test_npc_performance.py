"""Memoized NPC aggregates retain live assets and assignment consequences."""
from collections import Counter
from types import SimpleNamespace
import unittest

from economy import DAY, resource
from gu import GuNetwork
import market_gu
import test_resident_gu


class NPCAggregateTests(unittest.TestCase):
    def test_summary_keeps_current_food_wallet_and_worker_assignments(self):
        market = test_resident_gu.ResidentEconomyTests().market()
        population = market.population
        before = population.summary()
        assigned = Counter()
        population.assigned_workers = lambda day,rank=0,fed=False: assigned.copy()
        population.food = 0
        population.household_stones = 123
        assigned['Farmer'] = before['working_jobs']['Farmer']
        after = population.summary()
        self.assertEqual(after['food'],0)
        self.assertEqual(after['household_stones'],123)
        self.assertEqual(after['working_jobs']['Farmer'],0)
        self.assertLess(after['harvest'],before['harvest'])
        self.assertEqual(after['jobs'],before['jobs'])
        after['jobs'].clear()
        self.assertEqual(population.summary()['jobs'],before['jobs'])

    def test_gu_demand_and_workers_refresh_after_feeding_hunger_and_replacement(self):
        market = test_resident_gu.ResidentEconomyTests().guards(20)
        resident = market.resident_gu
        before = resident.active_jobs()
        before.clear()
        self.assertEqual(resident.active_jobs()['Gu guard'],20)
        resident.demand(7)
        resident.advance_day(1)
        self.assertEqual(resident.active_jobs().get('Gu guard',0),0)
        name = resource('Light path',1)['item']
        market.goods[name]['amount'] = 15
        resident.advance_day(2)
        self.assertEqual(resident.active_jobs()['Gu guard'],15)
        self.assertFalse(resident.ready(15))
        demand = resident.demand(7)
        demand.clear()
        self.assertTrue(resident.demand(7))

    def test_gu_trade_demand_counts_real_ranks_and_missing_loadouts(self):
        market = test_resident_gu.ResidentEconomyTests().guards(250)
        network = GuNetwork(SimpleNamespace(loc_sys=SimpleNamespace(economy_time=0)))
        ident = 'local_light_1'
        self.assertEqual(market_gu.demand(network,market,ident),2)
        for day in range(1,8):
            market.resident_gu.advance_day(day)
        self.assertGreaterEqual(market_gu.demand(network,market,ident),250)

    def test_indexed_resident_gu_matches_range_ownership_at_boundaries(self):
        market = test_resident_gu.ResidentEconomyTests().market(2_000_000_000)
        resident = market.resident_gu
        for band in resident.bands[::17]:
            for serial in (band['first'],band['first']+band['count']-1):
                expected = [b['slot'] for b in resident.bands
                            if b['first'] <= serial < b['first']+b['count'] and not b['dead']]
                self.assertEqual([w['slot'] for w in resident.resident(serial)],expected)


if __name__ == '__main__':
    unittest.main()
