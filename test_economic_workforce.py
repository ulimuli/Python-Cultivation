"""Cached labor inputs retain real assignments and monthly supply requests."""
import copy
import unittest
from unittest.mock import patch

from world_loading import build_new_game
from world_options import WorldOptions
from simulation_schedule import DAY


class EconomicWorkforceTests(unittest.TestCase):
    def setUp(self):
        self.g=build_new_game('Labor test',seed=184,options=WorldOptions(30,10,64,64))
        self.n=self.g.loc_sys.caravans;self.key=next(iter(self.n.assignments));self.market=self.n.market(self.key)

    def tearDown(self):self.n.settlement_calendar().workers.close()

    def check(self,day):
        actual=self.g.teams.economic_workforce(self.key,day)
        expected=tuple(self.market.population.working_jobs(day,rank,fed) for rank,fed in
                       ((0,False),(1,True),(2,True),(3,True)))
        self.assertEqual(actual,expected)
        return actual

    def test_unchanged_labor_reuses_private_inputs_across_days(self):
        before=self.check(1);after=self.check(2)
        self.assertIs(before,after)

    def test_mission_occupancy_gu_deaths_and_cohort_edits_invalidate_inputs(self):
        before=self.check(1);pop=self.market.population
        cohort=next(c for c in pop.cohorts if c.rank and c.job=='Resource keeper')
        with patch.object(self.g.teams,'_assigned_ids',return_value=frozenset((cohort.first,))):
            pop._assigned_worker_counts=pop._assigned_ids_context=None
            active=self.check(2);self.assertIsNot(before,active)
            band=next(b for b in self.market.resident_gu.primary if b['first']<=cohort.first<b['first']+b['count'])
            band['dead']=True
            pop._assigned_worker_counts=pop._assigned_ids_context=None
            dead=self.check(3);self.assertIsNot(active,dead)
            cohort.job='Gu farmer'
            pop._assigned_worker_counts=pop._assigned_ids_context=None
            edited=self.check(4);self.assertIsNot(dead,edited)

    def test_custom_assignment_callback_keeps_reference_queries(self):
        self.market.population.assigned_workers=lambda *args:{'Farmer':7}
        self.assertIsNone(self.g.teams.economic_workforce(self.key,2))

    def test_payroll_reuses_net_only_while_actual_workers_and_gu_are_unchanged(self):
        import payroll
        pop=self.market.population;gu=self.market.resident_gu
        c=next(c for c in pop.cohorts if c.status=='Clansman' and c.rank and payroll.rate(c.rank,c.job) and gu.ready(c.first))
        with patch.object(self.g.teams,'_assigned_ids',return_value=frozenset((c.first,))):
            first=payroll.workforce(self.market,1);cached=self.market._payroll_net
            with patch('payroll.bisect_right',side_effect=AssertionError('Recounted unchanged worker')):
                self.assertEqual(payroll.workforce(self.market,2),first)
            self.assertIs(self.market._payroll_net,cached)
        with patch.object(self.g.teams,'_assigned_ids',return_value=frozenset()):
            returned=payroll.workforce(self.market,3)
            self.assertEqual(returned,(first[0]+payroll.rate(c.rank,c.job),first[1]+1))
        # A scenario extension may return different readiness on every query.
        # It must continue receiving calls even when the worker IDs are stable.
        with patch.object(self.g.teams,'_assigned_ids',return_value=frozenset((c.first,))),patch.object(gu,'ready',side_effect=(True,False)) as ready:
            a=payroll.workforce(self.market,4);b=payroll.workforce(self.market,5)
            self.assertEqual(b,(a[0]+payroll.rate(c.rank,c.job),a[1]+1))
            self.assertEqual(ready.call_count,2)

    def test_regional_requests_do_not_read_or_advance_child_economies(self):
        hub=next(k for k,h in self.n.hubs.items() if len(h['villages'])>1)
        child=next(k for k in self.n.hubs[hub]['villages'] if k!=hub);market=self.n.market(child)
        before=copy.deepcopy(market.monthly_prices['import_requests']);day=market.last_day
        with patch.object(market,'demand',side_effect=AssertionError('Live regional read')):
            self.n._desired(hub,30)
        self.assertEqual(market.monthly_prices['import_requests'],before)
        self.assertEqual(market.last_day,day)
        self.assertEqual(self.n.trade_settlement_dependencies((hub,)),{hub})
        self.assertIn(child,self.n.trade_dependencies((hub,)))

    def test_real_caravan_delivery_reduces_the_published_request(self):
        from economy import resource
        name=resource('Food path')['item'];route=next(iter(self.n.routes.values()))
        market=self.n.market(route['b']);market.coins=1_000_000
        market.monthly_prices['import_requests'][name]=7
        market.goods[name]['amount']=0
        shipment=dict(route=route['id'],cargo={name:5},purse=0,sold=0)
        money=market.coins+shipment['purse'];stock=market.goods[name]['amount']+shipment['cargo'][name]
        self.assertEqual(self.n._sell_resource(shipment,market,name,5),5)
        self.assertEqual(market.monthly_prices['import_requests'][name],2)
        self.assertEqual(market.coins+shipment['purse'],money)
        self.assertEqual(market.goods[name]['amount']+shipment['cargo'][name],stock)

    def test_standing_crews_return_for_the_next_monthly_council(self):
        self.g.loc_sys.economy_time=DAY;self.n.advance(1)
        tasks=[task for v in self.g.teams.villages.values() for task in v['tasks'].values()
               if task['offer']['kind'] in ('watch','patrol','repair','discovery')]
        self.assertTrue(tasks)
        for task in tasks:
            self.assertEqual(task['finish_day'],30)
            self.assertLessEqual(task['return_at'],30*DAY)
            self.assertGreaterEqual(task['return_at'],30*DAY-3600)

    def test_intraday_npc_report_retains_its_last_occupied_harvest(self):
        import market_gu
        from test_settlement_spans import values
        other=build_new_game('Labor test',seed=184,options=WorldOptions(30,10,64,64))
        try:
            for game in (self.g,other):
                n=game.loc_sys.caravans;tribe=n._villages[self.key];m=tribe['market']
                m.household_pantry=m.resident_gu.feeding_need(15)
                for day in range(1,6):m.advance(day*DAY);market_gu.advance(game.gu,self.key,tribe,day)
                serial=next(c.first for c in m.population.cohorts if c.job=='Resource keeper' and c.rank)
                game.teams.villages[self.key]['history'].append(dict(local_mission_version=1,
                    start_at=0,return_at=5*DAY+12*3600,members=[serial]))
                n.settlement_calendar().invalidate(self.key)
                self.assertEqual(game.teams.next_worker_event(self.key,5),7)
                self.assertIsNone(game.teams.next_worker_event(self.key,6))
            self.n.settle_dependencies((self.key,),day=10)
            tribe=other.loc_sys.caravans._villages[self.key]
            for day in range(6,11):tribe['market'].advance(day*DAY);market_gu.advance(other.gu,self.key,tribe,day)
            self.assertEqual(values(self.market,self.g.gu.state['markets'][self.key]),
                             values(tribe['market'],other.gu.state['markets'][self.key]))
        finally:other.loc_sys.caravans.settlement_calendar().workers.close()


if __name__=='__main__':unittest.main()
