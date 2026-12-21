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


# Format 22 snapshots verified against daily, batched and reloaded ledgers. These include
# every resident, ownership range, hungry/lost worm, stock and finite wallet.
ORACLES = (
    {0: '4104a44ef5d87ddb1457b79c59b43dbcc5156e403fe7e73da95253741ec6d421',
     1: '2f36af6af4c96a4c96205e92615a8398e44d767fa567f39fee45cfc979af732d',
     9: '086857a572dd5d17cc6da16a870613c2d3fe6272067350fdbbbb332eb541f39a',
     35: 'f17b153f1c99db23f67c40b9f8847048c09866513cd5c7890d326c9f29b18d67',
     380: '6e47a6394e79966154302f2a04851f74e442f5c7e042b0ab82eaac99c2d5c71d'},
    {0: 'ecb38651d29297d7b19427f148501e8d6f66ac8d1a995a2e279a8d378152f6c5',
     1: '06bfbf04fc57361552496b1521b058bcb1f56295dcc3e7b39df6ba6672802be1',
     9: 'ec513f99464fc315a95da240fba1d122808defce801df0d4bdb591e1968d7434',
     35: '5b33198630935b0ddea9e2fea83e49a12561461595721b1cb3aec34e91d2d81e'},
    {0: '4cc66964af2a6e2449ededa2a6c7e09a74c016a905e76767b539301458fa2588',
     1: 'cb85702f35bf1c94e24a45be1a579a84433275d56ce7d65b07723d958b1221da',
     9: '6fe7f61ea5ed238dbbff084e40f2594da549bc14b6973bd183c7204d08a1c0b1',
     35: '75d38b2417edce36c553fa5a3c15ae65384381fbdd9d54a60476277540e660c9'},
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
