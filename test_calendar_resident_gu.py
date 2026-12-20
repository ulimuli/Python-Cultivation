"""Prepaid and emergency resident meals retain exact owner priority and money."""
import copy
import random
import unittest
from unittest.mock import patch

import economy
from currency import money
from test_feeding_quotes import ledger
from test_native_market_flow import world


class PantryCoverageTests(unittest.TestCase):
    def explicit(self, owned, day):
        if day < owned.day:
            return False
        owned.reconcile();owned._ensure_schedules()
        if any(not row.dead and row.missed_since is not None for row in owned._schedules):
            return False
        return all(owned.market.household_pantry.get(name,0)>=count
                   for name,count in owned.feeding_need(day).items())

    def test_coverage_matches_meal_reference_after_supply_ownership_and_template_edits(self):
        market=world();market.household_interval=7;owned=market.resident_gu
        owned.templates=copy.deepcopy(owned.templates)
        market.household_pantry=owned.feeding_need(7)
        # Query order repeatedly crosses both cached monotonic bounds.
        dates=(7,3,12,9,1,18,4,0,30,2,6,15,8)
        def check():
            for day in dates:
                self.assertEqual(owned.pantry_funded_until(day),self.explicit(owned,day),day)
        check()
        name=next(iter(market.household_pantry))
        market.household_pantry[name]//=3;check()
        market.household_pantry=dict(owned.feeding_need(20));check()
        band=owned.bands[0];band['next_feed']+=economy.DAY;check()
        owned.templates[band['template']]['amount']+=1;check()
        owned.templates[band['template']]['interval_hours']+=3;check()
        band['missed_since']=0;check()
        band['dead']=True;band['missed_since']=None;check()
        market.household_pantry.clear();check()

    def test_committed_feeding_recertifies_coverage_from_the_new_clock_and_pantry(self):
        market=world();market.household_interval=7;owned=market.resident_gu
        market.household_pantry=owned.feeding_need(12)
        self.assertTrue(owned.pantry_funded_until(12))
        self.assertTrue(owned.advance_funded(6))
        for day in (6,12,8,15,7,5,20):
            self.assertEqual(owned.pantry_funded_until(day),self.explicit(owned,day),day)


@unittest.skipUnless(hasattr(economy._native,'resident_gu_feed'),'Native meals are not built')
class CalendarResidentGuTests(unittest.TestCase):
    def test_partial_private_pantry_and_retail_match_the_explicit_owner_loop(self):
        fast,reference=world(35000,'Metal path'),world(35000,'Metal path')
        for market in (fast,reference):market.configure_household_market(7)
        rng=random.Random(6842);calls=[];native=economy._native.resident_gu_feed
        def observed(*args):
            value=native(*args);calls.append(value);return value
        for day in range(1,67):
            stocks={name:rng.randrange(10000) for name in fast.goods}
            pantries={name:rng.randrange(20) for name in fast.resident_gu.demand()}
            wallet=rng.choice((0,1.25,17.123456,3000));coins=rng.randrange(10000)
            for market in (fast,reference):
                for name,count in stocks.items():market.goods[name]['amount']=count
                market.household_pantry=pantries.copy();market.population.household_stones=wallet;market.coins=coins
            with patch.object(economy._native,'resident_gu_feed',observed):fast.resident_gu.advance_day(day)
            with patch.object(economy._native,'resident_gu_feed',None):reference.resident_gu.advance_day(day)
            self.assertEqual(ledger(fast),ledger(reference),day)
            self.assertEqual(fast.household_pantry,reference.household_pantry,day)
        self.assertIn(None,calls,'The partial native pantry path was not exercised')

    def test_funded_week_eats_existing_private_stock_without_new_finance(self):
        fast,reference=world(),world()
        for market in (fast,reference):
            market.household_interval=7;market.household_next_trade=8
            market.household_pantry=market.resident_gu.feeding_need(7)
            for entry in market.goods.values():entry['amount']=0
        before=money(fast.coins+fast.population.household_stones)
        self.assertTrue(fast.resident_gu.advance_funded(7))
        for day in range(1,8):reference.resident_gu.advance_day(day)
        self.assertEqual(ledger(fast),ledger(reference))
        self.assertEqual(fast.household_pantry,reference.household_pantry)
        self.assertEqual(money(fast.coins+fast.population.household_stones),before)

    def test_emergency_purchase_is_a_finite_transfer_and_not_a_free_meal(self):
        market=world();market.household_interval=7;market.household_pantry={}
        owned=market.resident_gu;band=owned.primary[0];name=owned.material_name(band)
        market.population.household_stones=1000;market.goods[name]['amount']=20
        wealth=money(market.coins+market.population.household_stones)
        before=market.population.household_stones
        self.assertEqual(owned._purchase(band,10),10)
        self.assertEqual(market.goods[name]['amount'],10)
        self.assertLess(market.population.household_stones,before)
        self.assertEqual(money(market.coins+market.population.household_stones),wealth)


if __name__=='__main__':
    unittest.main()
