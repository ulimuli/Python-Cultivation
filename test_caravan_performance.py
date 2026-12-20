"""Exact cooperative phases and transient indexes preserve live trade assets."""
import copy
from unittest.mock import patch
import unittest

from economy import DAY,resource
import market_gu
from test_hub_trade import world,snapshot
from test_mission_hall import hall_game,funds


class CaravanPerformanceTests(unittest.TestCase):
    def test_cooperative_world_steps_equal_complete_synchronous_days(self):
        first,_,_ = hall_game(); second,_,_ = hall_game()
        before = funds(first)
        first.loc_sys.economy_time = second.loc_sys.economy_time = 12*DAY
        first.loc_sys.caravans.advance(12)
        steps = 0
        for _ in second.loc_sys.caravans.advance_steps(12):
            self.assertEqual(funds(second),before)
            steps += 1
        self.assertGreater(steps,12*len(second.loc_sys.tiles_col))
        self.assertIsNone(second.loc_sys.caravans._read_indexes)
        self.assertEqual(snapshot(first.loc_sys),snapshot(second.loc_sys))
        self.assertEqual(first.teams.to_state(),second.teams.to_state())
        self.assertEqual(first.missions.to_state(),second.missions.to_state())
        self.assertEqual(funds(first),before)
        self.assertEqual(funds(second),before)

    def test_transient_incoming_and_guard_indexes_use_live_local_references(self):
        local = world(); network = local.caravans
        route = next(iter(network.routes.values())); network._dispatch_hub(route)
        real = next(iter(network.shipments.values()))
        name = resource('Wood path')['item']
        for serial in range(1,2001):
            network.shipments[str(serial)] = dict(real,id=str(serial),cargo={name:serial},quantity=serial)
        original = network.shipments
        with network.read_index_scope():
            with patch.object(network,'source_shipments',wraps=network.source_shipments) as source_reads:
                network._available_guard(real['source'],3)
                source_reads.assert_called_once_with(real['source'])
            expected = sum(s['cargo'].get(name,0) for s in original.values())
            self.assertEqual(network.incoming(real['target'],name),expected)
            changed = original['100']; changed['stage'] = 'Returning'; changed['cargo'][name] += 9
            self.assertEqual(network.incoming(real['source'],name),109)
            self.assertEqual(network.incoming(real['target'],name),expected-100)
            appended = dict(real,id='3000',cargo={name:7},quantity=7)
            network._add_shipment(appended)
            self.assertEqual(network.incoming(real['target'],name),expected-100+7)
            network._remove_shipment(appended)
            self.assertEqual(network.incoming(real['target'],name),expected-100)
            with network.read_index_scope():
                self.assertEqual(network.local_routes(real['source']),[r for _,r in sorted(network.routes.items())
                    if real['source'] in (r['a'],r['b']) and not r.get('retired')])
        self.assertIsNone(network._read_indexes)
        # Direct fixture mutations between phases need no invalidation API.
        original['100']['cargo'][name] = 17
        self.assertEqual(network.incoming(real['source'],name),17)

    def test_same_day_calls_skip_completed_markets_but_new_shops_normalize(self):
        local = world(); network = local.caravans
        network.advance(0)
        before = snapshot(local)
        with patch.object(network,'_markets_to_steps',wraps=network._markets_to_steps) as updates:
            network.advance(0)
            updates.assert_not_called()
        self.assertEqual(snapshot(local),before)
        key = next(iter(network.assignments)); tribe = network._villages[key]
        del local.game.gu.state['markets'][key]
        network.advance(0)
        self.assertIn(key,local.game.gu.state['markets'])
        record = local.game.gu.state['markets'][key]
        ident = next(iter(local.game.gu.data['worms']))
        record['stock'][ident] += 23
        stock = record['stock'][ident]
        del record['feeding_clock'][ident]
        market_gu.ensure(local.game.gu,key,tribe,0)
        self.assertEqual(record['stock'][ident],stock)
        self.assertIn(ident,record['feeding_clock'])
        record['stock'] = copy.deepcopy(record['stock'])
        self.assertIs(market_gu.ensure(local.game.gu,key,tribe,0),record)

    def test_catalogue_trade_demands_equal_individual_queries_and_refresh_losses(self):
        local = world(); network = local.game.gu
        market = local.caravans.market(next(iter(local.caravans.assignments)))
        self.assertEqual(market_gu.trade_demands(network,market),
                         {ident:market_gu.demand(network,market,ident) for ident in network.data['worms']})
        for band in market.resident_gu.bands:
            band['dead'] = True
        market.resident_gu._compact()
        self.assertEqual(market_gu.trade_demands(network,market),
                         {ident:market_gu.demand(network,market,ident) for ident in network.data['worms']})

    def test_closing_cooperative_iterator_releases_reference_scope(self):
        local = world(); local.economy_time = DAY
        steps = local.caravans.advance_steps(1)
        next(steps)
        self.assertIsNotNone(local.caravans._read_indexes)
        steps.close()
        self.assertIsNone(local.caravans._read_indexes)


if __name__ == '__main__':
    unittest.main()
