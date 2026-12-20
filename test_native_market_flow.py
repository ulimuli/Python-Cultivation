"""The compiled village phase retains full ordered economic ledgers."""
import copy
import random
import unittest
from unittest.mock import patch

import economy
from economy import DAY, TribeMarket
from naming import clan_identity
from population import VillagePopulation, YEAR
from test_feeding_quotes import ledger


def world(total=6000, path='Light path', rank=2, rarity='Rare', regional=True):
    market = TribeMarket(path,rank,rarity,seed=884)
    market.population = VillagePopulation('native-flow',total,clan_identity(321))
    if regional:
        market.imports_caravan_only = True
    return market


@unittest.skipUnless(economy._native is not None and hasattr(economy._native,'market_day'),
                     'Native market phase is not built')
class NativeMarketFlowTests(unittest.TestCase):
    def advance_reference(self, market, day):
        with patch.object(economy._native,'market_day',None), \
             patch.object(economy._native,'market_advance',None,create=True):
            market.advance(day*DAY)

    def test_daily_complete_ledgers_match_through_year_and_shortages(self):
        for path,total in (('Light path',6000),('Food path',2_000_000_000)):
            fast,reference = world(total,path),world(total,path)
            for day in range(1,YEAR+18):
                if day in (4,31,79,171):
                    for market in (fast,reference):
                        market.population.household_stones = 0
                        market.coins = 1
                        for entry in market.goods.values():
                            entry['amount'] //= 100
                fast.advance(day*DAY)
                self.advance_reference(reference,day)
                self.assertEqual(ledger(fast),ledger(reference),(path,day))

    def test_live_stock_food_budget_and_workforce_mutations_match(self):
        fast,reference = world(),world()
        rng = random.Random(7238)
        for day in range(1,67):
            stocks = {name:rng.randrange(10000) for name in fast.goods}
            wallet,coins,farmland = rng.choice((0,1,2.75,123456.123456)),rng.randrange(5000),rng.randrange(12000)
            for market in (fast,reference):
                for name,stock in stocks.items(): market.goods[name]['amount'] = stock
                market.population.household_stones = wallet
                market.coins = coins
                market.population.farmland = farmland
            if day in (9,27,55):
                for market in (fast,reference):
                    cohort = next(c for c in market.population.cohorts if c.job == 'Gu farmer')
                    cohort.job = 'Resource keeper'
            fast.advance(day*DAY)
            self.advance_reference(reference,day)
            self.assertEqual(ledger(fast),ledger(reference),day)

    def test_large_integer_and_value_fallbacks_do_not_partially_apply(self):
        fast,reference = world(2_000_000_000),world(2_000_000_000)
        for market in (fast,reference):
            market.population.household_stones = 10**25
            market.coins = 10**25
            for entry in market.goods.values():
                entry['value'] *= 10**18
        for day in range(1,8):
            fast.advance(day*DAY)
            self.advance_reference(reference,day)
            self.assertEqual(ledger(fast),ledger(reference),day)

    def test_unsupported_legacy_market_has_no_side_effects(self):
        market = world(regional=False)
        before = ledger(market)
        self.assertIs(economy._native.market_day(market,1,market.population.summary(1),0),NotImplemented)
        self.assertEqual(ledger(market),before)

    def test_native_market_callback_actually_handles_regional_phase(self):
        market = world()
        calls = []
        name = 'market_advance' if hasattr(economy._native,'market_advance') else 'market_day'
        original = getattr(economy._native,name)
        def observed(*args):
            result = original(*args)
            calls.append(result)
            return result
        with patch.object(economy._native,name,observed):
            market.advance(DAY)
        self.assertEqual(calls,[None])

    def test_annual_and_multi_day_ingress_falls_back_before_any_change(self):
        if not hasattr(economy._native,'market_advance'):
            self.skipTest('Native ordinary-day ingress is not built')
        for day in (0,2,YEAR,YEAR+9):
            market=world()
            before=ledger(market)
            self.assertIs(economy._native.market_advance(market,day*DAY),NotImplemented)
            self.assertEqual(ledger(market),before)

    def test_workforce_scope_is_cleared_on_native_exception(self):
        if not hasattr(economy._native,'market_advance'):
            self.skipTest('Native ordinary-day ingress is not built')
        market=world()
        with patch.object(market.resident_gu,'advance_day',side_effect=RuntimeError('feeding failure')):
            with self.assertRaisesRegex(RuntimeError,'feeding failure'):
                market.advance(DAY)
        self.assertFalse(market.population._workforce_scope)
        self.assertEqual(market.population._working_context_cache,{})
        self.assertEqual(market.population.day,0)


if __name__ == '__main__':
    unittest.main()
