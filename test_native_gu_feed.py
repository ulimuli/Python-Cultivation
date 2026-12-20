"""Partial resident feeding preserves every owner's ordered finite purchase."""
import copy
import gc
import random
import unittest
import weakref
from unittest.mock import patch

import economy
from test_feeding_quotes import digest
from test_native_market_flow import world


@unittest.skipUnless(economy._native is not None and hasattr(economy._native, 'resident_gu_feed'),
                     'Native partial feeding is not built')
class NativeGuFeedTests(unittest.TestCase):
    def reference(self, market, day):
        with patch.object(economy._native, 'resident_gu_feed', None), \
             patch.object(economy._native, 'market_packet', None):
            market.resident_gu.advance_day(day)

    def prepare(self, market, seed):
        rng = random.Random(seed)
        market.population.household_stones = rng.randrange(1, 500000) / 1000
        market.coins = rng.randrange(1, 500000) / 1000
        for name, entry in market.goods.items():
            entry['amount'] = rng.randrange(1, 11)

    def test_partial_day_applies_and_matches_all_range_and_money_values(self):
        for total in (6000, 35000, 2_000_000_000):
            for seed in range(7):
                fast, reference = world(total), world(total)
                for market in (fast, reference):
                    self.prepare(market, seed)
                self.assertIsNone(economy._native.resident_gu_feed(fast.resident_gu, 1))
                self.reference(reference, 1)
                self.assertEqual(digest(fast), digest(reference), (total, seed))

    def test_monthly_overflow_and_extension_fallbacks_do_not_change_assets(self):
        market = world()
        self.prepare(market, 716)
        for day in (30, 60, 360, 10**30+1):
            before = digest(market)
            self.assertIs(economy._native.resident_gu_feed(market.resident_gu, day), NotImplemented)
            self.assertEqual(digest(market), before)
        for owner, name in ((market, 'purchase_for_households'),
                            (market.resident_gu, '_purchase'),
                            (market.resident_gu, '_compact')):
            before = digest(market)
            with patch.object(owner, name, side_effect=RuntimeError('extension')) as callback:
                self.assertIs(economy._native.resident_gu_feed(market.resident_gu, 1), NotImplemented)
                callback.assert_not_called()
            self.assertEqual(digest(market), before)
        market.population.household_stones = 10**30
        before = digest(market)
        self.assertIs(economy._native.resident_gu_feed(market.resident_gu, 1), NotImplemented)
        self.assertEqual(digest(market), before)

    def test_small_imports_and_hunger_deaths_through_the_full_year(self):
        for path, total in (('Light path', 6000), ('Metal path', 35000),
                            ('Water path', 2_000_000_000)):
            fast, reference = world(total, path), world(total, path)
            rng = random.Random(98128)
            for day in range(1, 401):
                stocks = {name: rng.randrange(100) for name in fast.goods}
                coins, wallet = rng.randrange(100000) / 1000, rng.randrange(500000) / 1000
                for market in (fast, reference):
                    market.coins, market.population.household_stones = coins, wallet
                    for name, count in stocks.items():
                        market.goods[name]['amount'] = count
                fast.advance(day * economy.DAY)
                with patch.object(economy._native, 'resident_gu_feed', None):
                    reference.advance(day * economy.DAY)
                self.assertEqual(digest(fast), digest(reference), (path, day))

    def test_repeated_partial_intervals_keep_live_indexes_and_edit_tracking(self):
        fast, reference = world(), world()
        for day in range(1, 40):
            for market in (fast, reference):
                self.prepare(market, 912 + day)
            fast.resident_gu.advance_day(day)
            self.reference(reference, day)
            self.assertEqual(digest(fast), digest(reference), day)
            for minimum in (1, 2, 3):
                self.assertEqual(fast.resident_gu.active_jobs(minimum),
                                 reference.resident_gu.active_jobs(minimum), (day, minimum))
            self.assertEqual(fast.resident_gu.demand(30), reference.resident_gu.demand(30))
            self.assertEqual(fast.resident_gu.missing_loadouts(), reference.resident_gu.missing_loadouts())
            if day in (2, 11):
                for market in (fast, reference):
                    band = market.resident_gu.bands[0]
                    band['next_feed'] = max(0, band['next_feed'] - economy.DAY)

    def test_cached_ranges_detect_templates_and_band_list_edits(self):
        fast, reference = world(), world()
        for market in (fast, reference):
            market.resident_gu.templates = copy.deepcopy(market.resident_gu.templates)
        for day in range(1, 18):
            for market in (fast, reference):
                self.prepare(market, 12 + day)
                gu = market.resident_gu
                if day in (3, 7):
                    gu.templates['attack']['amount'] += 1
                if day in (5, 9):
                    gu.bands = list(reversed(gu.bands))
                if day == 11:
                    gu.bands[0] = type(gu.bands[0])(dict(gu.bands[0]), gu)
            fast.resident_gu.advance_day(day)
            self.reference(reference, day)
            self.assertEqual(digest(fast), digest(reference), day)

    def test_native_cache_does_not_hide_owner_cycles_from_garbage_collector(self):
        market = world()
        self.prepare(market, 1181)
        market.resident_gu.advance_day(1)
        self.assertIsNotNone(getattr(market.resident_gu, '_native_partial_cache', None))
        refs = tuple(weakref.ref(value) for value in (market, market.population, market.resident_gu))
        del market
        gc.collect()
        self.assertTrue(all(reference() is None for reference in refs))

    def test_clock_only_partial_packets_keep_schedules_and_live_edits_exact(self):
        fast,reference=world(),world()
        for market in (fast,reference):
            gu=market.resident_gu
            gu.templates=copy.deepcopy(gu.templates)
            for template in gu.templates.values():
                template['interval_hours']=24
                template['grace_hours']=10000
        for day in range(1,17):
            for market in (fast,reference):
                market.population.household_stones=5000
                market.coins=1500
                for entry in market.goods.values():entry['amount']=100
                if day==8:
                    market.resident_gu.primary[0]['next_feed']+=economy.DAY
            fast.resident_gu.advance_day(day)
            self.reference(reference,day)
            self.assertEqual(digest(fast),digest(reference),day)
            self.assertEqual(fast.resident_gu.demand(30),reference.resident_gu.demand(30),day)
            self.assertEqual(fast.resident_gu.missing_loadouts(),reference.resident_gu.missing_loadouts(),day)
            for minimum in (1,2,3):
                self.assertEqual(fast.resident_gu.active_jobs(minimum),
                                 reference.resident_gu.active_jobs(minimum),(day,minimum))


if __name__ == '__main__':
    unittest.main()
