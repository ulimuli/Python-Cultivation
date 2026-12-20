"""Household market days move finite money and food into owned provisions."""
import copy
import unittest
from unittest.mock import patch

import economy
from currency import money
from economy import DAY
from test_native_market_flow import world
from test_feeding_quotes import ledger


def complete(market):
    return dict(ledger(market),household_interval=market.household_interval,
                household_pantry=dict(market.household_pantry),household_last_trade=market.household_last_trade,
                household_next_trade=market.household_next_trade)


class WeeklyHouseholdTests(unittest.TestCase):
    def test_opening_provisions_are_purchased_without_creating_money_or_food(self):
        market=world()
        market.population.seed='pantry-calendar'
        gu_before=market.resident_gu.to_state()
        wealth=money(market.coins+market.population.household_stones)
        stocks={name:entry['amount'] for name,entry in market.goods.items()}
        market.configure_household_market(7)
        self.assertEqual(money(market.coins+market.population.household_stones),wealth)
        self.assertEqual(market.resident_gu.to_state(),gu_before)
        self.assertTrue(any(market.household_pantry.values()))
        for name,old in stocks.items():
            self.assertEqual(market.goods[name]['amount']+market.household_pantry.get(name,0),old,name)
        self.assertTrue(1<=market.household_next_trade<=7)
        self.assertEqual(market.household_last_trade,0)

    def test_staggered_market_only_settles_once_at_its_due_date(self):
        market=world();market.configure_household_market(7)
        due=market.household_next_trade
        before=copy.deepcopy((market.goods,market.household_pantry,market.coins,
                              market.population.household_stones))
        self.assertFalse(market._household_market(due-1))
        self.assertEqual((market.goods,market.household_pantry,market.coins,
                          market.population.household_stones),before)
        wealth=money(market.coins+market.population.household_stones)
        self.assertTrue(market._household_market(due))
        self.assertEqual(market.household_next_trade,due+7)
        self.assertEqual(market.household_last_trade,due)
        self.assertEqual(money(market.coins+market.population.household_stones),wealth)
        self.assertFalse(market._household_market(due))

    def test_dead_gu_never_create_pantry_meals(self):
        market=world()
        market.household_next_trade=8
        for band in market.resident_gu.bands:
            band['dead']=True;band['missed_since']=None
        market.resident_gu._compact()
        self.assertTrue(market.resident_gu.demand(7))
        self.assertEqual(market.pantry_need(1),{})

    def test_bootstrap_honors_the_policy_already_selected_by_world(self):
        from simulation_policy import configure_market
        market=world();configure_market(market,'daily')
        market.configure_households()
        self.assertEqual(market.household_interval,1)
        self.assertEqual(market.household_pantry,{})
        market.population.seed='pantry-calendar'
        configure_market(market,'calendar');market.configure_households()
        self.assertEqual(market.household_interval,7)
        self.assertTrue(market.household_pantry)

    def test_monthly_cadence_is_allowed_but_never_changes_meal_clocks(self):
        market=world();clocks=market.resident_gu.to_state()
        market.configure_household_market(30)
        self.assertTrue(1<=market.household_next_trade<=30)
        self.assertEqual(market.resident_gu.to_state(),clocks)


@unittest.skipUnless(hasattr(economy._native,'market_quiet'),'Weekly native packets are not built')
class WeeklyNativeMarketTests(unittest.TestCase):
    def pair(self,total=6000,path='Light path'):
        fast,reference=world(total,path),world(total,path)
        for market in (fast,reference):
            market.population.seed='pantry-calendar'
            market.configure_household_market(7)
        return fast,reference

    def reference(self,market,day):
        with patch.object(economy._native,'market_advance',None),patch.object(economy._native,'market_day',None):
            market.advance(day*DAY)

    def test_funded_quiet_interval_matches_every_daily_ledger(self):
        fast,reference=self.pair(2_000_000_000)
        self.assertGreater(fast.household_next_trade,4)
        self.assertTrue(fast.advance_quiet(4))
        for day in range(1,5):self.reference(reference,day)
        self.assertEqual(complete(fast),complete(reference))

    def test_market_dates_shortages_imports_and_year_boundaries_match_reference(self):
        for path,total in (('Light path',6000),('Food path',2_000_000_000)):
            fast,reference=self.pair(total,path)
            for day in range(1,378):
                if day in (4,32,79,171):
                    for market in (fast,reference):
                        market.population.household_stones=0;market.coins=1
                        for entry in market.goods.values():entry['amount']//=100
                        for name in market.household_pantry:market.household_pantry[name]//=100
                fast.advance(day*DAY);self.reference(reference,day)
                self.assertEqual(complete(fast),complete(reference),(path,day))

    def test_unsupported_quiet_intervals_do_not_partially_apply(self):
        for mode in ('market','month','food','pantry','assignments'):
            market,_=self.pair(path='Food path' if mode=='food' else 'Light path')
            target=market.household_next_trade if mode=='market' else 30 if mode=='month' else 4
            if mode=='pantry':market.household_pantry.clear()
            if mode=='assignments':market.population.assigned_workers=lambda *args:{}
            before=complete(market)
            self.assertFalse(market.advance_quiet(target),mode)
            self.assertEqual(complete(market),before,mode)


if __name__=='__main__':
    unittest.main()
