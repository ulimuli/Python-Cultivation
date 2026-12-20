"""The actual game clock uses one complete-world barrier per time action."""
import os
from contextlib import contextmanager
import unittest
from unittest.mock import Mock, patch

from benchmark_redesign import state_hash
from economy import DAY
from world_loading import build_new_game
from world_options import WorldOptions


def world(options=None):
    game = build_new_game('Clock',seed=184,options=options or WorldOptions(20,1,64000,64000))
    game.refresh_stats = Mock()
    game.update_caravan_markers = Mock()
    game.output = Mock()
    game._simulation_failed = game._time_active = False
    game.academy['status'] = 'Legacy'
    game.hours = [2]*24
    return game


class CalendarTimeTests(unittest.TestCase):
    def test_dense_world_year_keeps_individual_gu_priority_and_earned_pay(self):
        fast,reference=(world(WorldOptions(30,100,64000,64000)) for _ in range(2))
        try:
            for day in (1,360):
                fast.dtime(day*DAY-fast.time_engine.now,stop_for_gu=False,stop_for_contract=False)
                with patch.dict(os.environ,CULTIVATION_DAILY_SETTLEMENT='1'):
                    reference.dtime(day*DAY-reference.time_engine.now,stop_for_gu=False,stop_for_contract=False)
                self.assertEqual(state_hash(fast),state_hash(reference),day)
                self.assert_synchronized(fast)
        finally:
            for game in (fast,reference):game.loc_sys.caravans.settlement_calendar().workers.close()

    def assert_synchronized(self, game):
        day = game.time_engine.now//DAY
        network = game.loc_sys.caravans
        self.assertEqual(network.day,day)
        for key in network.assignments:
            market = network.market(key)
            self.assertEqual((market.last_day,market.population.day,market.resident_gu.day),(day,day,day))
        self.assertTrue(all(shop['last_day']==day for shop in game.gu.state['markets'].values()))

    def test_real_time_skip_batches_villages_and_matches_daily_reference(self):
        fast,reference = world(),world()
        network = fast.loc_sys.caravans
        builds = []
        scope = network.read_index_scope
        @contextmanager
        def indexed():
            if network._read_indexes is None:
                builds.append(fast.time_engine.now//DAY)
            with scope():
                yield
        with patch.object(network,'finish_settlements_steps',wraps=network.finish_settlements_steps) as barrier, \
                patch.object(network,'read_index_scope',indexed), \
                patch.object(fast.missions.hall,'advance_local_steps',wraps=fast.missions.hall.advance_local_steps) as local_events:
            for day in (7,35):
                fast.dtime(day*DAY-fast.time_engine.now)
                with patch.dict(os.environ,{'CULTIVATION_DAILY_SETTLEMENT':'1'}):
                    reference.dtime(day*DAY-reference.time_engine.now)
                self.assertEqual(state_hash(fast)['sha256'],state_hash(reference)['sha256'])
                self.assert_synchronized(fast)
            self.assertEqual(barrier.call_count,2)
            # Many sub-day mission events must not rebuild the world's route
            # and shipment indexes. Each committed day needs one outer build.
            self.assertGreater(local_events.call_count,35)
            self.assertEqual(builds,list(range(1,36)))
        self.assertEqual(fast.time_engine._world_sync_depth,0)

    def test_nested_request_chunks_share_one_barrier_and_pause_synchronizes(self):
        game = world()
        engine = game.time_engine
        network = game.loc_sys.caravans
        def request_steps():
            yield from engine.advance_steps(DAY)
            yield from engine.advance_steps(DAY)
            # A user pause ends the request here, before its intended last day.
            return
        with patch.object(network,'finish_settlements_steps',wraps=network.finish_settlements_steps) as barrier:
            list(engine._settled_steps(request_steps()))
            self.assertEqual(barrier.call_count,1)
        self.assertEqual(engine.now,2*DAY)
        self.assert_synchronized(game)

    def test_personal_gu_trading_and_hourly_wages_match_daily_reference(self):
        fast,reference = world(),world()
        for game in (fast,reference):
            local = game.loc_sys
            tribe = local.tiles_col[local.place_coord][0]
            local.cur_col,local.cur_plc = tribe['name'],'Workplace'
            local.working = True
            local.primeval_stones = 10000
            game.hours = [1]*24
            local.dtp = game.hours
            definition = next(ident for ident,spec in game.gu.data['worms'].items()
                              if spec['rank']==1 and spec['path']==tribe['market'].specialty
                              and spec['rarity']=='Common')
            game.gu.acquire(definition,refined=True)
        fast.dtime(10*DAY,stop_for_gu=False)
        with patch.dict(os.environ,{'CULTIVATION_DAILY_SETTLEMENT':'1'}):
            reference.dtime(10*DAY,stop_for_gu=False)
        self.assertEqual(state_hash(fast)['sha256'],state_hash(reference)['sha256'])
        self.assertEqual(fast.loc_sys.primeval_stones,reference.loc_sys.primeval_stones)
        self.assert_synchronized(fast)

    def test_failed_or_closed_generator_releases_deferral_without_yielding_in_close(self):
        game = world()
        engine = game.time_engine
        def failed():
            yield None
            raise ValueError('deliberate failure')
        iterator = engine._settled_steps(failed())
        next(iterator)
        iterator.close()
        self.assertEqual(engine._world_sync_depth,0)
        with self.assertRaisesRegex(ValueError,'deliberate failure'):
            list(engine._settled_steps(failed()))
        self.assertEqual(engine._world_sync_depth,0)

    def test_location_reads_settle_market_and_shop_at_committed_network_time(self):
        game = world()
        local = game.loc_sys
        network = local.caravans
        # A cooperative chunk publishes its intended elapsed clock before each
        # network event has committed. Opening a location cannot jump ahead.
        local.economy_time = 7*DAY
        tribes = local.ensure_collections()
        self.assertTrue(all(tribe['market'].last_day==0 for tribe in tribes))
        list(network.advance_steps(7,sync_all=False))
        local.ensure_collections()
        from clans import clan_key
        for tribe in tribes:
            key = clan_key(local.place_coord,tribe['name'])
            self.assertEqual(tribe['market'].last_day,7)
            self.assertEqual(game.gu.state['markets'][key]['last_day'],7)
        list(network.finish_settlements_steps())
        self.assert_synchronized(game)

    def test_player_labor_changes_refresh_an_already_built_calendar(self):
        for returned in (False,True):
            with self.subTest(returned=returned):
                fast,reference = world(),world()
                calendar = fast.loc_sys.caravans.settlement_calendar()
                key = next(key for key,due in calendar._deadlines.items() if due>=3)
                for game in (fast,reference):
                    market = game.loc_sys.caravans.market(key)
                    serial = next(cohort.first for cohort in market.population.cohorts
                                  if cohort.job=='Resource keeper' and cohort.rank==1)
                    if returned:
                        game.missions.history.append(dict(local_mission_version=1,clan=key,
                                                          members=[serial],start_at=0,return_at=3600))
                    else:
                        game.missions.active = dict(id='manual-watch',clan=key,member=False,accepted=0,deadline=20*DAY,
                                                    team=[serial],kind='watch')
                # This cached boundary predates the player's new assignment or
                # report. The next economic labor decision is now tomorrow.
                self.assertGreater(calendar.deadline_for(key,0),1)
                self.assertEqual(fast.loc_sys.caravans._settlement_next_event(key,0),1)
                observed = []
                next_due = fast.loc_sys.caravans._settlement_next_event
                def refreshed(changed,after):
                    value = next_due(changed,after)
                    if changed==key and after==0:
                        observed.append(value)
                    return value
                with patch.object(fast.loc_sys.caravans,'_settlement_next_event',refreshed):
                    # The calendar captured its original callback, so observe
                    # that callback rather than rebuilding the cached index.
                    calendar._next_due = refreshed
                    fast.dtime(2*DAY)
                with patch.dict(os.environ,{'CULTIVATION_DAILY_SETTLEMENT':'1'}):
                    reference.dtime(2*DAY)
                self.assertIn(1,observed)
                self.assertEqual(state_hash(fast)['sha256'],state_hash(reference)['sha256'])
                self.assert_synchronized(fast)


if __name__=='__main__':
    unittest.main()
