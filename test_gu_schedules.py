"""Shared feeding clocks preserve individual ownership and shortage order."""
import random
import copy
import json
import unittest
from unittest.mock import patch

from economy import DAY, resource
import test_resident_gu as fixtures


class GuScheduleTests(unittest.TestCase):
    def fragmented(self, count=2000):
        market = fixtures.ResidentEconomyTests().guards(count)
        gu = market.resident_gu
        gu.bands = [dict(gu._band(serial,1,0,'attack','Light path',1,'Common',True),
                         generation=serial%2, next_feed=DAY) for serial in range(count)]
        gu._compact()
        return market

    def test_funded_update_changes_one_clock_without_rebuilding_owner_ranges(self):
        market = self.fragmented()
        gu = market.resident_gu
        name = resource('Light path',1)['item']
        market.goods[name]['amount'] = 100000
        market.population.household_stones = 100000
        ranges = tuple(map(id,gu.bands))
        self.assertEqual(len(gu._schedules),1)
        with patch.object(gu,'_compact',side_effect=AssertionError('Unchanged ownership rebuilt')):
            gu.advance_day(1)
        self.assertEqual(tuple(map(id,gu.bands)),ranges)
        self.assertEqual(gu.to_state()['bands'][999]['next_feed'],2*DAY)
        self.assertEqual(gu.bands[999]['next_feed'],2*DAY)
        self.assertEqual(json.loads(json.dumps(gu.bands[999]))['next_feed'],2*DAY)
        self.assertEqual(dict(zip(gu.bands[999].keys(),gu.bands[999].values()))['next_feed'],2*DAY)
        self.assertEqual(gu.consumed[name],2000)
        canonical = dict(gu.bands[999].items())
        self.assertEqual(copy.copy(gu.bands[999]), canonical)
        self.assertEqual(gu.bands[999] | {}, canonical)
        self.assertEqual({} | gu.bands[999], canonical)

    def test_editing_one_owner_detaches_only_its_clock(self):
        market = self.fragmented(20)
        gu = market.resident_gu
        gu.bands[2]['next_feed'] = 3*DAY
        self.assertEqual(gu.bands[1]['next_feed'],DAY)
        name = resource('Light path',1)['item']
        market.goods[name]['amount'] = 100000
        market.population.household_stones = 100000
        gu.advance_day(1)
        self.assertEqual(gu.bands[2]['next_feed'],3*DAY)
        self.assertEqual(gu.bands[1]['next_feed'],2*DAY)
        self.assertEqual(gu.consumed[name],19)

    def test_empty_stock_hunger_and_death_do_not_rebuild_owner_ranges(self):
        market = self.fragmented()
        gu = market.resident_gu
        with patch.object(gu,'_compact',side_effect=AssertionError('Unchanged ownership rebuilt')):
            for day in range(1,8): gu.advance_day(day)
        self.assertEqual(gu.lost,2000)
        self.assertEqual(gu.summary()['owned'],0)
        self.assertFalse(gu.ready(1500))

    def test_direct_schedule_edit_remains_live_after_a_structural_shortage(self):
        import resident_gu
        for reference in (False,True):
            with self.subTest(reference=reference):
                market = fixtures.ResidentEconomyTests().guards(20)
                gu = market.resident_gu
                name = resource('Light path',1)['item']
                market.goods[name]['amount'] = 2
                if reference:
                    with patch.object(resident_gu,'_native',None):gu.advance_day(1)
                    self.assertFalse(gu._shared_clocks)
                else:gu.advance_day(1)
                first = next(b for b in gu.primary if b['first'] == 0)
                first['next_feed'] = 5*DAY
                market.goods[name]['amount'] = 100000
                market.population.household_stones = 100000
                gu.advance_day(2)
                self.assertEqual(next(b for b in gu.primary if b['first'] == 0)['next_feed'],5*DAY)

    def test_secondary_deaths_refresh_missing_loadouts_after_primary_died(self):
        market = fixtures.ResidentEconomyTests().guards(20)
        gu = market.resident_gu
        gu.bands = [dict(gu._band(0,20,0,'attack','Light path',1,'Common',True),dead=True),
                    gu._band(0,20,1,'defense','Light path',1,'Common',True)]
        gu._compact()
        token = ('Light path',1,'Common')
        self.assertEqual(gu.missing_loadouts()[token],20)
        before = gu.availability_revision
        for day in range(1,16):
            gu.advance_day(day)
        self.assertEqual(gu.availability_revision,before)
        self.assertEqual(gu.missing_loadouts()[token],40)

    def test_random_stock_wallet_and_schedule_changes_match_owner_loop(self):
        fast = self.fragmented(80)
        reference = self.fragmented(80)
        rng = random.Random(18342)
        name = resource('Light path',1)['item']
        for day in range(1,46):
            stock,wealth = rng.randrange(0,120),rng.choice((0,1,10,100000))
            for market in (fast,reference):
                market.goods[name]['amount'] = stock
                market.population.household_stones = wealth
            if day in (5,13,24):
                serial = rng.randrange(len(fast.resident_gu.bands))
                for market in (fast,reference):
                    market.resident_gu.bands[serial]['next_feed'] += DAY
            fast.resident_gu.advance_day(day)
            with patch.object(reference.resident_gu,'_feed_all',return_value=False), \
                    patch.object(reference.resident_gu,'_starve_all',return_value=False):
                reference.resident_gu.advance_day(day)
            self.assertEqual(fast.resident_gu.to_state(),reference.resident_gu.to_state(),day)
            self.assertEqual(fast.goods,reference.goods,day)
            self.assertEqual(fast.population.household_stones,reference.population.household_stones,day)
            self.assertEqual(fast.coins,reference.coins,day)


if __name__ == '__main__': unittest.main()
