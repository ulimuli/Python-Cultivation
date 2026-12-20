"""Compare full NPC ownership feeding using the same kernel on either engine.

Run in a fresh process with --engine-root pointing at a frozen baseline or the
current source. State hashing and setup are excluded from measured day costs.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--engine-root',default=str(Path(__file__).parent))
    parser.add_argument('--villages',type=int,default=30)
    parser.add_argument('--population',type=int,default=240_000_000)
    parser.add_argument('--days',type=int,default=35)
    parser.add_argument('--output',required=True)
    args = parser.parse_args()
    sys.path.insert(0,str(Path(args.engine_root).resolve()))
    from economy import TribeMarket
    from naming import clan_identity
    from population import VillagePopulation
    result = dict(engine=str(Path(args.engine_root).resolve()),arguments=vars(args),cases=[])
    for case in ('funded','empty','scarce'):
        markets = []
        setup = time.perf_counter()
        for index in range(args.villages):
            market = TribeMarket('Light path',2,'Rare',seed=42+index)
            market.population = VillagePopulation('gu-benchmark-'+str(index),args.population,clan_identity(345+index))
            market.imports_caravan_only = True
            markets.append(market)
        setup = time.perf_counter()-setup
        times = []
        for day in range(1,args.days+1):
            for market in markets:
                market.population.household_stones = 10**14 if case == 'funded' else 100000 if case == 'scarce' else 0
                for item in market.goods.values():
                    item['amount'] = 10**14 if case == 'funded' else (day*53)%500 if case == 'scarce' else 0
            began = time.perf_counter()
            for market in markets: market.resident_gu.advance_day(day)
            times.append(time.perf_counter()-began)
        digest = hashlib.sha256()
        for market in markets:
            state = dict(gu=market.resident_gu.to_state(),goods=market.goods,
                         household_stones=market.population.household_stones,stones=market.coins)
            digest.update(json.dumps(state,sort_keys=True,separators=(',',':')).encode())
        row = dict(case=case,setup_seconds=setup,days_seconds=times,total_seconds=sum(times),
                   residents=sum(m.population.total for m in markets),
                   ranges=sum(len(m.resident_gu.bands) for m in markets),sha256=digest.hexdigest())
        result['cases'].append(row)
        Path(args.output).write_text(json.dumps(result,indent=2),encoding='utf-8')
        print(json.dumps(row),flush=True)


if __name__ == '__main__': main()
