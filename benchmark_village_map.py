"""Headless exact local occupancy timings; this does not measure GUI frame rate."""
import argparse
import json
from time import perf_counter

from naming import clan_identity
from population import VillagePopulation
from village_layout import VillageLayout
from village_life import VillageLife


def measure(count, width=32, height=16):
    start = perf_counter()
    population = VillagePopulation('village-bench', count, clan_identity(7632))
    layout = VillageLayout(population.seed, population.next_id,
        residency=tuple((c.first, c.first+c.count, c.status) for c in population.cohorts))
    life = VillageLife(population, layout)
    initialization_ms = (perf_counter()-start)*1000
    start = perf_counter()
    frozen = life.snapshot()
    snapshot_ms = (perf_counter()-start)*1000
    timings = []
    for seconds in (9*3600, 6*3600+120):
        start = perf_counter()
        result = frozen.query(layout.bounds, seconds, width=width, height=height, limit=width*height)
        elapsed_ms = (perf_counter()-start)*1000
        counted = sum(row['count'] for row in result['occupancy'])
        assert result['visible'] == counted == count
        timings.append(dict(seconds=seconds, query_ms=round(elapsed_ms, 2),
                            visible=result['visible'], counted=counted, bins=len(result['occupancy'])))
    return dict(population=count, cohorts=len(population.cohorts), width=width, height=height,
                initialization_ms=round(initialization_ms, 2), snapshot_ms=round(snapshot_ms, 2),
                queries=timings)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--population', type=int, action='append', help='Repeat for several populations.')
    parser.add_argument('--width', type=int, default=32)
    parser.add_argument('--height', type=int, default=16)
    args = parser.parse_args()
    if args.width < 1 or args.height < 1 or any(n < 1 for n in args.population or ()):
        parser.error('Population and bin dimensions must be positive.')
    print(json.dumps([measure(n, args.width, args.height) for n in args.population or (6000, 2_000_000_000)], indent=2))
