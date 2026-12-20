"""Slow route planning stays due-driven without skipping daily world ledgers."""
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from caravans import CaravanNetwork
from simulation_schedule import DueQueue
from test_mission_hall import hall_game


class CountedRoutes(dict):
    def __init__(self, *args):
        super().__init__(*args)
        self.scans = 0

    def items(self):
        self.scans += 1
        return super().items()

    def values(self):
        self.scans += 1
        return super().values()


def route_network(count=3):
    local = SimpleNamespace(economy_time=0, tiles_col={}, game=SimpleNamespace())
    network = CaravanNetwork(local)
    network.world_active = True
    # Deliberately insert in reverse order: shared-stock dispatches must still
    # use the original sorted route ID order when several are due together.
    network.routes = CountedRoutes((str(i), dict(id=str(i), a='a', b='b', hub='a',
        days=1, next_dispatch=1)) for i in reversed(range(count)))
    return network


class TimeCadenceTests(unittest.TestCase):
    def test_due_route_index_matches_the_original_all_route_world_traversal(self):
        from test_full_world_simulation import advance, complete_world, snapshot

        def original_next_event(network):
            times = [r['next_dispatch'] for r in network.routes.values() if not r.get('retired')]
            times += [s['depart_day'] if s['stage'] == 'Preparing' else s['arrival_day']
                if s['stage'] in ('Traveling', 'Returning') else network.day + 1
                for s in network.shipments.values() if s['stage'] != 'Unloading' or s['quantity']]
            game = network.local.game
            if (event := game.teams.next_event()) is not None:
                times.append(event)
            if network.world_active or game.gu.state['markets']:
                times.append(network.day + 1)
            return min(times, default=None)

        original, indexed = complete_world(), complete_world()
        # Reproduce the previous scanning scheduler while retaining the same
        # ledger settlement functions. Compare every saved field, not timings.
        with patch.object(CaravanNetwork, 'next_event', original_next_event), \
                patch.object(CaravanNetwork, '_due_route_ids',
                    lambda network, day: sorted(network.routes)):
            advance(original, 35)
            expected = snapshot(original)
        advance(indexed, 35)
        self.assertEqual(snapshot(indexed), expected)

    def test_minute_polling_does_not_scan_every_fortnightly_route(self):
        network = route_network(1000)
        self.assertEqual(network.next_event(), 1)
        scans = network.routes.scans
        for _ in range(24 * 60):
            self.assertEqual(network.next_event(), 1)
        self.assertEqual(network.routes.scans, scans)

    def test_only_due_routes_are_visited_in_the_original_dispatch_order(self):
        network = route_network(1000)
        dispatched = []
        with patch.object(network, '_markets_to_steps', return_value=iter(())), \
                patch.object(network, '_dispatch_hub',
                    side_effect=lambda route: dispatched.append((network.day, route['id']))):
            visits = sum(1 for _ in network.advance_steps(35))
        expected = [(day, key) for day in (1, 15, 29) for key in sorted(network.routes)]
        self.assertEqual(dispatched, expected)
        # The old planner yielded once for all 1,000 routes on each of 35 days.
        self.assertEqual(visits, 3000)
        self.assertLessEqual(network.routes.scans, 2)
        self.assertTrue(all(route['next_dispatch'] == 43 for route in network.routes.values()))

    def test_direct_deadline_edits_are_rebuilt_before_a_later_day_advance(self):
        network = route_network()
        for route in network.routes.values():
            route['next_dispatch'] = 10
        self.assertEqual(network.next_route_event(), 10)
        network.routes['2']['next_dispatch'] = 1
        dispatched = []
        with patch.object(network, '_markets_to_steps', return_value=iter(())), \
                patch.object(network, '_dispatch_hub',
                    side_effect=lambda route: dispatched.append((network.day, route['id']))):
            network.advance(1)
        self.assertEqual(dispatched, [(1, '2')])

    def test_closing_between_dispatches_retains_unvisited_due_routes(self):
        network = route_network()
        dispatched = []
        with patch.object(network, '_markets_to_steps', return_value=iter(())), \
                patch.object(network, '_dispatch_hub',
                    side_effect=lambda route: dispatched.append(route['id'])):
            steps = network.advance_steps(1)
            next(steps)
            steps.close()
            self.assertEqual(dispatched, ['0'])
            self.assertEqual(network.next_route_event(), 1)
            network.advance(1)
        self.assertEqual(dispatched, ['0', '1', '2'])

    def test_editor_rescheduling_publishes_an_earlier_non_head_deadline(self):
        network = route_network()
        network.routes['1']['next_dispatch'] = 10
        network.routes['2']['next_dispatch'] = 20
        self.assertEqual(network.next_route_event(), 1)
        network.reschedule_route('2', 0)
        self.assertEqual(network.next_route_event(), 0)
        # Later direct edits and retirement of the head are checked live too.
        network.routes['2']['next_dispatch'] = 30
        self.assertEqual(network.next_route_event(), 1)
        network.routes['0']['retired'] = True
        self.assertEqual(network.next_route_event(), 10)
        network.routes = CountedRoutes({'new': dict(next_dispatch=3)})
        self.assertEqual(network.next_route_event(), 3)
        network.routes.clear()
        self.assertIsNone(network.next_route_event())

    def test_due_queue_discards_stale_deadlines_and_bounds_storage(self):
        queue = DueQueue([('a', 20), ('b', 20)])
        for at in range(10000, 0, -1):
            queue.schedule('a', at)
        self.assertLessEqual(len(queue._heap), 2 * len(queue._due) + 64)
        self.assertEqual(queue.pop(), (1, 'a'))
        queue.discard('b')
        self.assertIsNone(queue.peek())
        queue.reset([('b', 8), ('a', 8)])
        self.assertEqual(queue.pop(), (8, 'a'))
        self.assertEqual(queue.pop(), (8, 'b'))

    def test_hall_does_not_rebuild_notices_before_dispatch_is_due(self):
        game, _, _ = hall_game()
        hall = game.missions.hall
        key = next(iter(game.teams.villages))
        village = game.teams.villages[key]
        village['tasks']['finished'] = dict(offer=dict(kind='watch'), finish_day=0)

        def finish(key, ident, task, day):
            del game.teams.villages[key]['tasks'][ident]

        with patch.object(hall, 'refresh', wraps=hall.refresh) as refresh:
            with patch.object(hall, '_finish', side_effect=finish) as finished:
                hall.tick(0)
                finished.assert_called_once()
                self.assertNotIn('finished', village['tasks'])
            refresh.assert_not_called()
            hall.tick(1)
            self.assertEqual(refresh.call_count, len(game.teams.villages))


if __name__ == '__main__':
    unittest.main()
