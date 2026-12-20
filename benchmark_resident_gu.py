"""Benchmark compressed NPC ownership and daily feeding; no timing assertions."""
import json
import time

from economy import DAY, TribeMarket
from naming import clan_identity
from population import VillagePopulation


if __name__ == '__main__':
    for total in (6000,1_000_000,2_000_000_000):
        start = time.perf_counter()
        market = TribeMarket('Wood path',3,'Rare',seed=42)
        market.population = VillagePopulation('benchmark',total,clan_identity(345))
        created = time.perf_counter()
        market.advance(30*DAY)
        elapsed = time.perf_counter()-created
        state = market.resident_gu.to_state()
        size = len(json.dumps(state,separators=(',',':')).encode())
        summary = market.resident_gu.summary()
        print(f'{total:,} residents: setup {created-start:.3f}s; 30 days {elapsed:.3f}s; '
              f'{summary["owned"]:,} living Gu; {summary["ranges"]:,} ranges; ledger {size/1024:.1f} KiB')
