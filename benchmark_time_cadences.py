"""Count route scheduling work independently of unchanged daily economy costs.

Example: python benchmark_time_cadences.py --routes 1000 --days 35 --polls 1440
Both schedulers must produce identical dispatch dates, route order and ledgers.
"""
import argparse
import json
import time
from types import SimpleNamespace

from caravans import CaravanNetwork


class CountedRoutes(dict):
    scans = 0

    def items(self):
        self.scans += 1
        return super().items()

    def values(self):
        self.scans += 1
        return super().values()


class CountedRoute(dict):
    checks = 0

    def __getitem__(self, key):
        if key == 'next_dispatch':
            type(self).checks += 1
        return super().__getitem__(key)


def measure(route_count, days, polls, *, original):
    local = SimpleNamespace(economy_time=0, tiles_col={}, game=SimpleNamespace())
    network = CaravanNetwork(local)
    network.world_active = True
    network.routes = CountedRoutes((str(i), CountedRoute(id=str(i), a='a', b='b',
        hub='a', days=1, next_dispatch=1)) for i in range(route_count))
    if original:
        # The previous scheduler scanned every route for each boundary and
        # traversed all routes every simulated day before testing its deadline.
        network.next_event = lambda: min([network.day + 1] + [r['next_dispatch']
            for r in network.routes.values() if not r.get('retired')])
        network._due_route_ids = lambda day: [key for key, _ in sorted(network.routes.items())]
        network._sync_route_events = lambda **kwargs: None
        network.reschedule_route = lambda key: None
    # Isolate route scheduling; the daily economy is intentionally unchanged.
    network._markets_to_steps = lambda day: iter(())
    dispatched = []
    network._dispatch_hub = lambda route: dispatched.append((network.day, route['id']))
    CountedRoute.checks = 0
    start = time.perf_counter()
    visits = sum(1 for _ in network.advance_steps(days))
    advancement = dict(route_checks=CountedRoute.checks, route_scans=network.routes.scans,
        route_visits=visits, dispatches=len(dispatched), seconds=round(time.perf_counter()-start, 6))
    CountedRoute.checks = 0
    network.routes.scans = 0
    start = time.perf_counter()
    for _ in range(polls):
        network.next_event()
    polling = dict(route_checks=CountedRoute.checks, route_scans=network.routes.scans,
        seconds=round(time.perf_counter()-start, 6))
    return dict(advance=advancement, polling=polling), (dispatched, network.routes)


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--routes', type=int, default=1000)
    parser.add_argument('--days', type=int, default=35)
    parser.add_argument('--polls', type=int, default=1440)
    args = parser.parse_args()
    if args.routes < 1 or args.days < 1 or args.polls < 0:
        parser.error('routes/days must be positive; polls cannot be negative')
    before, original = measure(args.routes, args.days, args.polls, original=True)
    after, indexed = measure(args.routes, args.days, args.polls, original=False)
    assert indexed == original, 'The indexed scheduler changed dispatches or route state.'
    print(json.dumps(dict(routes=args.routes, days=args.days, polls=args.polls,
        original=before, indexed=after, identical_ledgers=True), indent=2))


if __name__ == '__main__':
    run()
