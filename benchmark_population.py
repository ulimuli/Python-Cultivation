"""Reproducible population scaling benchmark: python benchmark_population.py.

These are stress-test aggregates, not proposed billion-person village sizes.
No timing assertions: report actual measurements on the machine running this.
"""
import json
import time
import tracemalloc

from economy import DAY, TribeMarket
from naming import clan_identity
from population import VillagePopulation, YEAR


def benchmark(total):
    tracemalloc.start()
    start = time.perf_counter()
    market = TribeMarket('Wood path', 3, 'Rare', seed=42)
    market.population = VillagePopulation('benchmark', total, clan_identity(345))
    created = time.perf_counter()
    rows = market.population.page(total-50)
    viewed = time.perf_counter()
    market.advance(50*YEAR*DAY)
    advanced = time.perf_counter()
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    payload = len(json.dumps(market.population.to_state(), separators=(',', ':')).encode())
    print(f'{total:,} initial residents: create {(created-start)*1000:.2f} ms; '
          f'last page {len(rows)} people in {(viewed-created)*1000:.2f} ms; '
          f'50 years {(advanced-viewed)*1000:.2f} ms; '
          f'{len(market.population.cohorts)} cohorts; '
          f'population JSON {payload/1024:.1f} KiB; peak {peak/1024/1024:.2f} MiB')


if __name__ == '__main__':
    for total in (6_000, 1_000_000, 2_000_000_000):
        benchmark(total)
