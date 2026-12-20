"""Exact pre-optimization ledgers and live inputs for cached feeding curves."""
import copy
import hashlib
import json
import unittest
from unittest.mock import patch

from economy import DAY, TribeMarket, resource
from naming import clan_identity
from population import VillagePopulation
from resident_gu import ResidentGu


# Captured before changing the feeding/quote implementation. These include
# every resident, ownership range, hungry/lost worm, stock and finite wallet.
ORACLES = (
    {0: '8dcda030209f10b6d6df6cbfa5f772b1870de028f4ee81392fb5c2a0ad3a5d70',
     1: 'a7ead133ed22c879ed2d124fdd77a90701f6405c48bb8ccf5af943ef6ddd460a',
     9: '7ebb16ab0906d2e653f992760c1fca372498f138af193d3b2b7b2c8555bbb29e',
     35: 'f99f666b3c9b714a502de0406c933bf3b2e32487f7883f775006d2312f438a2c',
     380: '535cda34c052820b3e30f616c2e5252062a9497c439b9e9fd07d14f01585eceb'},
    {0: '554db4b1db5e75e9f2a655e3417ce682f6bdc4bb3d0332d0a5abb25e12a3d377',
     1: 'd725d96cb7f8b22bac243cd2a46cc7bab9d073bf4144cc36b608b1b653aaa360',
     9: '28e8ef000bb67a186ae4e1e8bf9582eb128ef087f8bd3983cf50c40f3e95f423',
     35: 'dea58889505075d01be43f516c6cac86255872bf524bf88aa00a2e4a1f8b74a2'},
    {0: 'e5dae1c87f94c0251a5ea3e60c306d359a1f1265ad348361a1b663d83f1e98c5',
     1: '957641ce7fecc1fda625d9788b7b617c857c21b8976491d4a609c0227d9d955e',
     9: '3032964b1e3528a66d36bec22d4662e47ede94236ed993d300b41438d89a6f90',
     35: '9fd87ef993e063e3c79295d71a53fedb149e61a3a1a730267e4b95a3995ce7d2'},
)


def market_case(index):
    path,rank,rarity,count,scarce = (
        ('Light path',2,'Rare',6000,False),
        ('Metal path',3,'Common',35000,True),
        ('Water path',1,'Common',2_000_000_000,False),
    )[index]
    market = TribeMarket(path,rank,rarity,seed=42+index)
    market.population = VillagePopulation('feeding-oracle-'+str(index),count,clan_identity(345+index))
    market.imports_caravan_only = True
    if scarce:
        for entry in market.goods.values():
            entry['amount'] = max(0,entry['amount']//200)
        market.coins = 25
        market.population.household_stones = 1
    return market


def ledger(market):
    return dict(population=market.population.to_state(),gu=market.resident_gu.to_state(),
                goods=copy.deepcopy(market.goods),coins=market.coins,last_day=market.last_day,
                production_progress=copy.deepcopy(market.production_progress),
                gu_progress=copy.deepcopy(market.gu_progress))


def digest(market):
    return hashlib.sha256(json.dumps(ledger(market),sort_keys=True,separators=(',',':')).encode()).hexdigest()


def saved_continuation(market, index):
    saved = ledger(market)
    restored = market_case(index)
    restored.goods = saved['goods']
    population = VillagePopulation.from_state(saved['population'],market.population.identity)
    restored.bind_population(population,state=saved['gu'],seed_stock=False)
    restored.coins = saved['coins']
    restored.last_day = saved['last_day']
    restored.production_progress = saved['production_progress']
    restored.gu_progress = saved['gu_progress']
    return restored


class FeedingQuoteTests(unittest.TestCase):
    def test_daily_batched_and_saved_ledgers_match_before_optimization(self):
        for index,expected in enumerate(ORACLES):
            daily,batched = market_case(index),market_case(index)
            restored = None
            for day,old_digest in expected.items():
                with self.subTest(case=index,day=day):
                    while daily.population.day < day:
                        daily.advance((daily.population.day+1)*DAY)
                    batched.advance(day*DAY)
                    self.assertEqual(digest(daily),old_digest)
                    self.assertEqual(digest(batched),old_digest)
                    if restored is not None:
                        restored.advance(day*DAY)
                        self.assertEqual(digest(restored),old_digest)
                    if day == 9:
                        restored = saved_continuation(daily,index)
                        self.assertEqual(digest(restored),old_digest)

    def test_feeding_reuses_curves_but_keeps_live_stock_wallet_and_priority(self):
        fast,ordinary = market_case(0),market_case(0)
        fast.population.household_stones = ordinary.population.household_stones = 100000
        old_purchase = ResidentGu._purchase
        def unscoped(owner, band, requested, feeding_quotes=None):
            return old_purchase(owner,band,requested)
        with patch.object(fast,'_dynamic_quote_terms',wraps=fast._dynamic_quote_terms) as curves:
            fast.resident_gu.advance_day(1)
        with patch.object(ordinary.resident_gu,'_feed_all',return_value=False), \
                patch.object(ResidentGu,'_purchase',unscoped):
            ordinary.resident_gu.advance_day(1)
        self.assertEqual(ledger(fast),ledger(ordinary))
        self.assertGreater(sum(fast.resident_gu.consumed.values()),0)
        self.assertLess(curves.call_count,20)

    def test_funded_feeding_settles_by_material_without_changing_owner_ranges(self):
        fast,reference = market_case(0),market_case(0)
        for market in (fast,reference):
            market.population.household_stones = 100000
            for entry in market.goods.values():
                entry['amount'] = 100000
        resident = fast.resident_gu
        expected = resident.feeding_due(1)
        with patch.object(fast,'purchase_for_households',wraps=fast.purchase_for_households) as purchases:
            resident.advance_day(1)
        with patch.object(reference.resident_gu,'_feed_all',return_value=False):
            reference.resident_gu.advance_day(1)
        self.assertEqual(ledger(fast),ledger(reference))
        self.assertEqual(purchases.call_count,len(expected))

    def test_demand_profiles_reuse_schedules_and_return_independent_results(self):
        market = market_case(0)
        resident = market.resident_gu
        early = resident.demand(3)
        with patch.object(resident,'material_name',side_effect=AssertionError('Schedules already indexed')):
            later = resident.demand(17)
            for horizon in range(18,90):
                resident.demand(horizon)
        self.assertTrue(all(later.get(name,0) >= count for name,count in early.items()))
        later.clear()
        self.assertTrue(resident.demand(17))
        self.assertLessEqual(len(resident._demand_cache),64)
        resident.advance_day(1)
        self.assertIsNone(resident._demand_profiles)

    def test_availability_changes_for_hunger_but_not_only_feeding_clock(self):
        from test_resident_gu import ResidentEconomyTests
        market = ResidentEconomyTests().guards(20)
        resident = market.resident_gu
        name = resource('Light path',1)['item']
        market.goods[name]['amount'] = 100
        market.population.household_stones = 100000
        before = resident.availability_revision
        resident.advance_day(1)
        self.assertEqual(resident.availability_revision,before)
        market.goods[name]['amount'] = 0
        resident.advance_day(2)
        self.assertGreater(resident.availability_revision,before)
        self.assertEqual(resident.active_jobs().get('Gu guard',0),0)
        market.goods[name]['amount'] = 10
        resident.advance_day(3)
        self.assertEqual(resident.active_jobs()['Gu guard'],10)

    def test_target_caches_keep_stock_wallet_capacity_and_food_changes_live(self):
        market = market_case(0)
        normal = resource('Wood path')['item']
        target = market.price_target(normal)
        before = market.price(normal,True)
        market.goods[normal]['amount'] = 0
        self.assertEqual(market.price_target(normal),target)
        self.assertGreaterEqual(market.price(normal,True),before)
        food = resource('Food path')['item']
        before = market.price_target(food)
        market.population.food = 0
        self.assertGreater(market.price_target(food),before)
        plain = TribeMarket('Wood path',seed=0)
        before = plain.price_target(normal)
        plain.market_city = True
        self.assertGreater(plain.price_target(normal),before)
        plain.storage_capacity = 25
        self.assertEqual(plain.price_target(normal),25)


if __name__ == '__main__':
    unittest.main()
