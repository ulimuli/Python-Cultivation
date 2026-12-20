"""Economic scheduling touches due/dependent keys and completes all final state."""
from types import SimpleNamespace
import unittest

from settlement_calendar import SettlementCalendar


class ToyWorld:
    def __init__(self):
        self.day = 0
        self.assignments = dict.fromkeys(('a','b','c'))
        self.markets = {key:SimpleNamespace(last_day=0, public=100, pantry=100,
                                           produced=0, consumed=0, phase=phase,
                                           interval=7, clocks=0)
                        for phase,key in enumerate(self.assignments,1)}
        self.calls = []

    def market(self,key):
        return self.markets[key]

    def next_due(self,key,after):
        market=self.market(key)
        return after+((market.phase-after-1)%market.interval)+1

    def settle(self,key,day):
        market=self.market(key);elapsed=day-market.last_day
        market.public += elapsed*3;market.produced += elapsed*3
        market.pantry -= elapsed*2;market.consumed += elapsed*2
        market.last_day=day;market.clocks=day
        self.calls.append((key,day))
        yield None

    def calendar(self):
        return SettlementCalendar(self,self.settle,self.next_due)


class SettlementCalendarTests(unittest.TestCase):
    def test_only_due_keys_advance_and_no_global_clock_is_faked(self):
        world=ToyWorld();calendar=world.calendar()
        self.assertEqual(calendar.next_event(),1)
        calendar.advance_due(2)
        self.assertEqual(world.calls,[('a',1),('b',2)])
        self.assertEqual(world.market('c').last_day,0)
        self.assertEqual(world.day,0)
        self.assertEqual(calendar.next_event(),3)

    def test_trade_dependencies_catch_up_then_final_sync_conserves_every_asset(self):
        world=ToyWorld();calendar=world.calendar()
        calendar.settle_keys(('b','a','b'),5)
        self.assertEqual(world.market('c').last_day,0)
        self.assertEqual(world.calls,[('a',1),('a',5),('b',2),('b',5)])
        # A real transfer changes only current assets, then invalidates them.
        world.market('a').public -= 11;world.market('b').public += 11
        calendar.invalidate('a');calendar.invalidate('b')
        calendar.sync_all(14)
        self.assertTrue(all(m.last_day==m.clocks==14 for m in world.markets.values()))
        self.assertEqual(sum(m.public for m in world.markets.values()),300+3*14*3)
        self.assertEqual(sum(m.pantry for m in world.markets.values()),300-3*14*2)
        self.assertTrue(all(m.produced==14*3 and m.consumed==14*2 for m in world.markets.values()))
        before=list(world.calls);calendar.sync_all(14)
        self.assertEqual(world.calls,before)

    def test_each_intrinsic_boundary_is_kept_on_a_long_key_catchup(self):
        world=ToyWorld();calendar=world.calendar()
        calendar.settle_keys(('a',),23)
        self.assertEqual(world.calls,[('a',1),('a',8),('a',15),('a',22),('a',23)])
        self.assertEqual(calendar._deadlines['a'],29)
        self.assertEqual(world.market('b').last_day,0)

    def test_invalidations_replace_stale_deadlines_and_bound_the_heap(self):
        world=ToyWorld();calendar=world.calendar()
        for phase in range(1000):
            world.market('a').phase=1+phase%6
            calendar.invalidate('a')
        expected=world.next_due('a',0)
        self.assertLessEqual(len(calendar._queue._heap),2*len(world.assignments)+64)
        calendar.advance_due(7)
        self.assertEqual([day for key,day in world.calls if key=='a'],[expected])

    def test_repeated_transfers_share_one_deadline_recalculation_before_reads(self):
        world=ToyWorld();queries=[]
        def due(key,after):
            queries.append((key,after))
            return world.next_due(key,after)
        calendar=SettlementCalendar(world,world.settle,due)
        queries.clear()
        for phase in range(100):
            world.market('a').phase=1+phase%6
            calendar.invalidate('a')
        calendar.invalidate('a',at_day=2)
        calendar.invalidate('a',at_day=5)
        self.assertEqual(queries,[])
        self.assertEqual(calendar.next_event(),2)
        self.assertEqual(queries,[('a',0)])
        calendar.advance_due(2)
        self.assertIn(('a',2),world.calls)
        self.assertEqual(calendar._dirty,{})

    def test_cached_boundary_is_replaced_after_a_new_assignment(self):
        world=ToyWorld();calendar=world.calendar()
        self.assertEqual(calendar.deadline_for('a',0),1)
        world.market('a').phase=5
        calendar.invalidate('a')
        self.assertEqual(calendar.deadline_for('a',0),5)
        calendar.settle_keys(('a',),2)
        self.assertEqual(calendar.deadline_for('a',2),5)
        calendar.advance_due(5)
        self.assertEqual(world.calls,[('a',2),('b',2),('c',3),('a',5)])

    def test_failed_or_nonprogressing_callback_does_not_lose_its_due_key(self):
        world=ToyWorld();fail=[True]
        def settle(key,day):
            if fail[0]:raise RuntimeError('interrupted ledger')
            yield from world.settle(key,day)
        calendar=SettlementCalendar(world,settle,world.next_due)
        with self.assertRaisesRegex(RuntimeError,'interrupted ledger'):
            calendar.advance_due(1)
        self.assertEqual(calendar.next_event(),1)
        self.assertEqual(world.market('a').last_day,0)
        self.assertEqual(world.day,0)
        fail[0]=False;calendar.advance_due(1)
        self.assertEqual(world.market('a').last_day,1)
        self.assertEqual(calendar.next_event(),2)

        world=ToyWorld();calendar=SettlementCalendar(world,lambda key,day:None,world.next_due)
        with self.assertRaisesRegex(RuntimeError,'did not finish'):
            calendar.advance_due(1)
        self.assertEqual(calendar.next_event(),1)
        self.assertEqual(world.market('a').last_day,0)

    def test_nonadvancing_deadline_is_rejected_instead_of_spinning(self):
        world=ToyWorld()
        with self.assertRaisesRegex(RuntimeError,'did not advance'):
            SettlementCalendar(world,world.settle,lambda key,after:after)

    def test_cancellation_after_atomic_yield_retries_without_double_production(self):
        world=ToyWorld();calendar=world.calendar()
        step=calendar.advance_due_steps(1)
        next(step)
        self.assertEqual(world.market('a').last_day,1)
        step.close()
        self.assertEqual(calendar.next_event(),1)
        calendar.advance_due(1)
        self.assertEqual(world.calls,[('a',1)])
        self.assertEqual(world.market('a').produced,3)
        self.assertEqual(calendar.next_event(),2)

    def test_reschedule_failure_keeps_completed_key_visible_without_repeating_assets(self):
        world=ToyWorld();broken=[True]
        def due(key,after):
            return after if broken[0] and after else world.next_due(key,after)
        calendar=SettlementCalendar(world,world.settle,due)
        for _ in range(2):
            with self.assertRaisesRegex(RuntimeError,'did not advance'):
                calendar.advance_due(1)
            self.assertEqual(calendar.next_event(),1)
            self.assertEqual(world.market('a').last_day,1)
            self.assertEqual(world.market('a').produced,3)
        broken[0]=False;calendar.advance_due(1)
        self.assertEqual(world.calls,[('a',1)])
        self.assertEqual(calendar.next_event(),2)

    def test_dormant_ledger_still_finishes_on_final_sync_and_registration_is_explicit(self):
        world=ToyWorld();calendar=SettlementCalendar(world,world.settle,lambda key,after:None)
        self.assertIsNone(calendar.next_event())
        calendar.sync_all(8)
        self.assertTrue(all(m.last_day==8 for m in world.markets.values()))
        world.assignments['d']=None;world.markets['d']=SimpleNamespace(
            last_day=0,public=100,pantry=100,produced=0,consumed=0,phase=4,interval=7,clocks=0)
        with self.assertRaises(KeyError):calendar.invalidate('d')
        calendar.rebuild();calendar.settle_keys(('d',),8)
        self.assertEqual(world.market('d').last_day,8)

    def test_backward_or_invalid_dates_do_not_change_state(self):
        world=ToyWorld();calendar=world.calendar();calendar.settle_keys(('a',),5)
        before=world.market('a').__dict__.copy()
        with self.assertRaises(ValueError):calendar.settle_keys(('a',),4)
        with self.assertRaises(ValueError):calendar.sync_all(-1)
        with self.assertRaises(ValueError):calendar.advance_due(1.5)
        self.assertEqual(world.market('a').__dict__,before)


if __name__=='__main__':
    unittest.main()
