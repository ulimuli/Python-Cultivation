"""Numeric intervals and parallel ownership retain the explicit daily ledgers."""
import copy
import os
import unittest
from unittest.mock import patch

import market_gu
import settlement_span
from benchmark_redesign import state_hash
from saves import MARKET_FIELDS
from settlement_workers import available
from world_loading import build_new_game
from world_options import WorldOptions


def world():return build_new_game('Span test',seed=184,options=WorldOptions(30,10,60,60))


def values(market,record):
    return copy.deepcopy(({key:getattr(market,key) for key in MARKET_FIELDS},
                          market.population.to_state(),market.resident_gu.to_state(),record))


@unittest.skipUnless(hasattr(settlement_span._native,'settlement_span'),'Native intervals are not built')
class SettlementSpanTests(unittest.TestCase):
    def setUp(self):
        experimental=patch.dict(os.environ,CULTIVATION_NATIVE_LABOR='1')
        experimental.start();self.addCleanup(experimental.stop)

    def compare(self,hungry=False,starving=False):
        a,b=world(),world();key=next(iter(a.loc_sys.caravans.assignments))
        for g in (a,b):
            tribe=g.loc_sys.caravans._villages[key];m=tribe['market'];gu=m.resident_gu
            r=g.gu.state['markets'][key];r['next_emergence']=r['next_provision']=30
            m.household_next_trade=30
            if starving:m.population.food=0;m.population.farmland=0
            if hungry:
                m.population.household_stones=0;m.household_pantry.clear()
                for band in gu.bands:band.update(dead=False,missed_since=0,next_feed=0)
                gu._ensure_schedules()
            else:m.household_pantry=gu.feeding_need(15)
            r['pantry'].clear()
        tribe=a.loc_sys.caravans._villages[key]
        self.assertTrue(settlement_span.advance(a,key,tribe,12))
        other=b.loc_sys.caravans._villages[key]
        for day in range(1,13):
            other['market'].advance(day*86400);market_gu.advance(b.gu,key,other,day)
        self.assertEqual(values(tribe['market'],a.gu.state['markets'][key]),
                         values(other['market'],b.gu.state['markets'][key]))

    def test_prepaid_owners_and_public_shop_food_match_every_day(self):self.compare()

    def test_large_imported_shop_crosses_the_small_resource_lookup_threshold(self):
        from economy import resource
        a,b=world(),world();key=next(iter(a.loc_sys.caravans.assignments))
        for game in (a,b):
            market=game.loc_sys.caravans.market(key);record=game.gu.state['markets'][key]
            market.household_next_trade=30;market.household_orders.clear()
            market.household_pantry=market.resident_gu.feeding_need(3)
            record['next_emergence']=record['next_provision']=30;record['pantry'].clear()
            for ident in record['stock']:record['stock'][ident]=0
            indexed=market_gu.feeding_entries(game.gu)[0];seen=set()
            for ident,(definition,name) in indexed.items():
                if name in seen:continue
                seen.add(name);market.goods[name]=resource(definition['path'],definition['rank'],definition['rarity'],amount=1_000_000)
                record['stock'][ident]=1;record['feeding_clock'][ident]=0;record['hungry_since'][ident]=None
                if len(seen)==40:break
            self.assertGreater(len(seen),16)
        try:
            tribe=a.loc_sys.caravans._villages[key];other=b.loc_sys.caravans._villages[key]
            self.assertTrue(settlement_span.advance(a,key,tribe,2))
            for day in (1,2):other['market'].advance(day*86400);market_gu.advance(b.gu,key,other,day)
            self.assertEqual(values(tribe['market'],a.gu.state['markets'][key]),values(other['market'],b.gu.state['markets'][key]))
        finally:
            for game in (a,b):game.loc_sys.caravans.settlement_calendar().workers.close()
    def test_hunger_and_gu_deaths_match_every_daily_counter(self):self.compare(hungry=True)
    def test_food_shortages_and_lost_production_match_every_day(self):self.compare(hungry=True,starving=True)

    def test_monthly_savings_cannot_feed_hungry_gu_without_materials(self):
        a,b=world(),world();key=next(iter(a.loc_sys.caravans.assignments))
        for game in (a,b):
            market=game.loc_sys.caravans.market(key);record=game.gu.state['markets'][key]
            market.population.household_stones=1_000_000
            market.household_pantry.clear();market.household_orders.clear()
            for band in market.resident_gu.bands:band.update(dead=False,missed_since=0,next_feed=0)
            market.resident_gu._ensure_schedules()
            record['next_emergence']=record['next_provision']=30;record['pantry'].clear()
        tribe=a.loc_sys.caravans._villages[key]
        self.assertTrue(settlement_span.advance(a,key,tribe,12))
        other=b.loc_sys.caravans._villages[key]
        for day in range(1,13):other['market'].advance(day*86400);market_gu.advance(b.gu,key,other,day)
        self.assertEqual(values(tribe['market'],a.gu.state['markets'][key]),
                         values(other['market'],b.gu.state['markets'][key]))

    def test_unsupported_span_leaves_all_canonical_ledgers_untouched(self):
        g=world();key=next(iter(g.loc_sys.caravans.assignments));tribe=g.loc_sys.caravans._villages[key]
        m=tribe['market'];r=g.gu.state['markets'][key]
        m.population.household_stones=1
        for band in m.resident_gu.bands:band.update(dead=False,missed_since=0,next_feed=0)
        before=values(m,r)
        self.assertFalse(settlement_span.advance(g,key,tribe,12))
        self.assertEqual(before,values(m,r))

    def test_food_for_one_schedule_still_preserves_priority_between_all_owners(self):
        from collections import defaultdict
        g=world();key=next(iter(g.loc_sys.caravans.assignments));tribe=g.loc_sys.caravans._villages[key]
        m=tribe['market'];gu=m.resident_gu;r=g.gu.state['markets'][key]
        m.household_next_trade=30;m.household_orders.clear()
        r['next_emergence']=r['next_provision']=30;r['pantry'].clear()
        for band in gu.bands:band.update(dead=False,missed_since=None,next_feed=1)
        gu._ensure_schedules();groups=defaultdict(list)
        for s in gu._schedules:groups[s.name].append(s)
        name,schedules=next((name,rows) for name,rows in groups.items() if len(rows)>1)
        m.household_pantry=gu.feeding_need(1)
        first=schedules[0];terms=gu.templates[first.template]
        m.household_pantry[name]=((86400-first.next_feed)//(terms['interval_hours']*3600)+1)*first.count*terms['amount']
        self.assertLess(m.household_pantry[name],gu.feeding_need(1)[name])
        before=values(m,r)
        self.assertFalse(settlement_span.advance(g,key,tribe,1))
        self.assertEqual(before,values(m,r))

    def test_empty_stores_recompute_labor_inside_the_native_interval(self):
        a,b=world(),world();key=next(iter(a.loc_sys.caravans.assignments))
        for game in (a,b):
            m=game.loc_sys.caravans.market(key);record=game.gu.state['markets'][key]
            m.household_next_trade=30;m.household_orders.clear()
            m.household_pantry=m.resident_gu.feeding_need(1)
            record['next_emergence']=record['next_provision']=30;record['pantry'].clear()
        tribe=a.loc_sys.caravans._villages[key];other=b.loc_sys.caravans._villages[key]
        market=tribe['market'];steps=0
        self.assertTrue(settlement_span.advance(a,key,tribe,12))
        self.assertEqual(market.last_day,12)
        while True:
            for day in range(other['market'].last_day+1,market.last_day+1):
                other['market'].advance(day*86400);market_gu.advance(b.gu,key,other,day)
            self.assertEqual(values(market,a.gu.state['markets'][key]),
                             values(other['market'],b.gu.state['markets'][key]),market.last_day)
            if market.last_day==12:break
            before=market.last_day
            if not settlement_span.advance(a,key,tribe,12):
                market.advance((before+1)*86400);market_gu.advance(a.gu,key,tribe,before+1)
            self.assertGreater(market.last_day,before)
            steps+=1
        self.assertLess(steps,12)

    def test_custom_payroll_callback_keeps_its_original_transaction_boundaries(self):
        g=world();key=next(iter(g.loc_sys.caravans.assignments));tribe=g.loc_sys.caravans._villages[key]
        market=tribe['market'];record=g.gu.state['markets'][key]
        market.household_next_trade=30;market.household_orders.clear()
        market.household_pantry=market.resident_gu.feeding_need(1)
        record['next_emergence']=record['next_provision']=30;record['pantry'].clear()
        with patch.object(market,'_accrue_payroll',wraps=market._accrue_payroll) as callback:
            self.assertTrue(settlement_span.advance(g,key,tribe,12))
            self.assertLess(market.last_day,12)
            self.assertEqual(callback.call_count,1)

    def test_native_labor_plan_rebuilds_when_actual_assignments_change(self):
        a,b=world(),world();key=next(iter(a.loc_sys.caravans.assignments))
        for game in (a,b):
            m=game.loc_sys.caravans.market(key);record=game.gu.state['markets'][key]
            m.household_next_trade=30;m.household_orders.clear();m.household_pantry=m.resident_gu.feeding_need(29)
            record['next_emergence']=record['next_provision']=30;record['pantry'].clear()
        tribe=a.loc_sys.caravans._villages[key];m=tribe['market']
        serial=next(c.first for c in m.population.cohorts if c.rank==1 and c.job=='Gu farmer')
        try:
            self.assertTrue(settlement_span.advance(a,key,tribe,3));cached=m._native_span_labor
            other=b.loc_sys.caravans._villages[key]
            for day in range(1,4):other['market'].advance(day*86400);market_gu.advance(b.gu,key,other,day)
            with patch.object(a.teams,'_assigned_ids',return_value=frozenset((serial,))),patch.object(b.teams,'_assigned_ids',return_value=frozenset((serial,))):
                self.assertTrue(settlement_span.advance(a,key,tribe,9))
                self.assertIsNot(m._native_span_labor,cached)
                for day in range(4,10):other['market'].advance(day*86400);market_gu.advance(b.gu,key,other,day)
                self.assertEqual(values(m,a.gu.state['markets'][key]),values(other['market'],b.gu.state['markets'][key]))
        finally:
            for game in (a,b):game.loc_sys.caravans.settlement_calendar().workers.close()


class SettlementWorkerTests(unittest.TestCase):
    @unittest.skipUnless(available(),'Requires a free-threaded Python runtime')
    def test_parallel_year_matches_serial_all_villages_and_assets(self):
        a,b=world(),world()
        a.loc_sys.caravans.settlement_calendar().workers.count=1
        b.loc_sys.caravans.settlement_calendar().workers.count=4
        try:
            for day in (1,29,30,65,360):
                for g in (a,b):
                    g.loc_sys.economy_time=day*86400;g.loc_sys.caravans.advance(day)
                self.assertEqual(state_hash(a),state_hash(b),day)
            self.assertGreater(b.loc_sys.caravans.settlement_calendar().workers.batches,0)
        finally:
            for g in (a,b):g.loc_sys.caravans.settlement_calendar().workers.close()

    def test_standard_runtime_cannot_silently_claim_multicore(self):
        if available():self.skipTest('Free-threaded runtime')
        g=world();self.assertEqual(g.loc_sys.caravans.settlement_calendar().workers.count,1)


if __name__=='__main__':unittest.main()
