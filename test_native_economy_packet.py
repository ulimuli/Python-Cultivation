"""Typed village packets retain the reference ledgers before every fallback."""
import math
import random
import unittest
from unittest.mock import patch

import economy
from currency import money
from test_feeding_quotes import digest
from test_native_market_flow import world


@unittest.skipUnless(economy._native is not None and hasattr(economy._native, 'market_packet'),
                     'Typed native economy is not built')
class NativeEconomyPacketTests(unittest.TestCase):
    def test_clock_properties_and_custom_setters_keep_their_python_behavior(self):
        from resident_gu import _Schedule
        for mode in ('property','setter'):
            with self.subTest(mode=mode):
                fast,reference=world(),world();calls=[]
                descriptor=_Schedule.next_feed
                def read(clock):
                    calls.append('read');return descriptor.__get__(clock,_Schedule)
                def write(clock,value):
                    calls.append('write');descriptor.__set__(clock,value)
                def assign(clock,name,value):
                    calls.append(name);object.__setattr__(clock,name,value)
                custom=(patch.object(_Schedule,'next_feed',property(read,write)) if mode=='property' else
                        patch.object(_Schedule,'__setattr__',assign))
                with custom:
                    self.assertIsNone(economy._native.market_advance(fast,economy.DAY))
                    self.reference(reference,1)
                    self.assertEqual(digest(fast),digest(reference))
                    self.assertTrue(calls)

    def reference(self, market, day):
        with patch.object(economy._native, 'market_advance', None), \
             patch.object(economy._native, 'market_day', None):
            market.advance(day * economy.DAY)

    def test_hundred_thousand_currency_rounding_values_and_types(self):
        rng = random.Random(42887)
        for index in range(100_000):
            value = math.ldexp(rng.random()*2-1, rng.randrange(-20, 52))
            actual, expected = economy._native.packet_money(value), money(value)
            self.assertEqual(actual, expected, (index, value))
            self.assertIs(type(actual), type(expected), (index, value))
        for value in (1.0000005, 1.2345675, 0.0000005, 0.9999995,
                      -1.0000005, -1.2345675, -0.0000005, -0.9999995):
            self.assertEqual(economy._native.packet_money(value), money(value))

    def test_currency_fast_path_around_ambiguous_decimal_halves(self):
        rng = random.Random(82918)
        for _ in range(10000):
            midpoint = rng.randrange(1 << rng.randrange(0, 52))/1_000_000 + 0.0000005
            for sign in (-1, 1):
                value = midpoint * sign
                for sample in (value, math.nextafter(value, -math.inf),
                               math.nextafter(value, math.inf)):
                    self.assertEqual(economy._native.packet_money(sample), money(sample), sample)

    def test_complete_json_ledgers_match_after_year_birthdays_and_death(self):
        for path, total in (('Light path', 6000), ('Food path', 2_000_000_000)):
            fast, reference = world(total, path), world(total, path)
            for day in range(1, 401):
                if day in (9, 27, 55, 171):
                    for market in (fast, reference):
                        market.coins = 3.123456
                        market.population.household_stones = 0.999999
                        for entry in market.goods.values():
                            entry['amount'] //= 100
                fast.advance(day * economy.DAY)
                self.reference(reference, day)
                self.assertEqual(digest(fast), digest(reference), (path, day))

    def test_funded_and_empty_packets_are_applied(self):
        for funded in (True, False):
            fast, reference = world(), world()
            for market in (fast, reference):
                market.coins = 900_000 if funded else 0
                market.population.household_stones = 900_000 if funded else 0
                for entry in market.goods.values():
                    entry['amount'] = market.capacity if funded else 0
            residents = fast.population.summary(1)
            self.assertIsNone(economy._native.market_packet(fast, fast.population, residents, 1))
            self.reference(reference, 1)
            self.assertEqual(digest(fast), digest(reference), funded)

    def test_partial_shortages_and_monthly_replacement_fall_back_atomically(self):
        for day in (1, 30):
            market = world()
            for entry in market.goods.values():
                entry['amount'] = 1
            market.population.household_stones = 1
            market.coins = 1
            before = digest(market)
            residents = market.population.summary(day)
            self.assertIs(economy._native.market_packet(market, market.population, residents, day),
                          NotImplemented)
            self.assertEqual(digest(market), before)

    def test_overridden_callbacks_fall_back_without_mutation(self):
        market = world()
        for owner, name in ((market, 'household_demand'),
                            (market, 'expected_household_cost'),
                            (market, 'purchase_for_households'),
                            (market.resident_gu, 'advance_day'),
                            (market.resident_gu, 'feeding_due')):
            before = digest(market)
            with patch.object(owner, name, side_effect=RuntimeError('custom callback')) as callback:
                self.assertIs(economy._native.market_packet(market, market.population,
                    market.population.summary(1), 1), NotImplemented)
                callback.assert_not_called()
            self.assertEqual(digest(market), before, name)

    def test_raw_float_and_integer_treasury_boundaries_match(self):
        rng = random.Random(9173)
        fast, reference = world(), world()
        for day in range(1, 99):
            coins = money(rng.random() * 70000)
            wallet = money(rng.random() * 50000)
            stocks = {name: rng.randrange(fast.capacity) for name in fast.goods}
            for market in (fast, reference):
                market.coins, market.population.household_stones = coins, wallet
                for name, amount in stocks.items():
                    market.goods[name]['amount'] = amount
            fast.advance(day * economy.DAY)
            self.reference(reference, day)
            self.assertEqual(digest(fast), digest(reference), day)

    def test_assigned_worker_callbacks_retain_query_order_and_live_counts(self):
        fast, reference = world(), world()
        calls = {True: [], False: []}
        for enabled, market in ((True, fast), (False, reference)):
            def assigned(day, minimum_rank, fed_only, *, enabled=enabled):
                calls[enabled].append((day, minimum_rank, fed_only))
                return {'Resource keeper': 1 + day % 3, 'Farmer': minimum_rank,
                        'Gu farmer': 1 if fed_only else 2}
            market.population.assigned_workers = assigned
        for day in range(1, 18):
            fast.advance(day * economy.DAY)
            self.reference(reference, day)
            self.assertEqual(digest(fast), digest(reference), day)
            self.assertEqual(calls[True], calls[False], day)

    def test_custom_workforce_ingress_falls_back_atomically(self):
        market = world()
        original = market.population.working_jobs
        with patch.object(market.population, 'working_jobs', wraps=original) as callback:
            before = digest(market)
            self.assertIs(economy._native.market_advance(market, economy.DAY), NotImplemented)
            callback.assert_not_called()
            self.assertEqual(digest(market), before)


if __name__ == '__main__':
    unittest.main()
