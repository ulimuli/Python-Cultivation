"""Exercise thousands of complete economies and billions of represented residents.

Example: python -u benchmark_world_scale.py --settlements 3000 --population-multiplier 100 --days 3
Density is a stress-test setting; ordinary-density games keep the usual clan sizes.
"""
import argparse
from decimal import Decimal
import gc
import hashlib
import json
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace

from world_loading import build_new_game
from world_options import WorldOptions


def stones(game):
    values = [game.loc_sys.primeval_stones]
    for entries in game.loc_sys.tiles_col.values():
        for tribe in entries:
            market = tribe['market']
            values.extend((market.primeval_stones,market.population.household_stones))
            values.extend(r['wallet'] for r in market.population.cultivators.values())
            if market.payroll:values.append(market.payroll['bonus_escrow'])
    for shipment in game.loc_sys.caravans.shipments.values():
        values.extend((shipment['fee'],shipment.get('purse',0)))
    for village in game.teams.villages.values():
        values.extend(task['escrow'] for task in village['tasks'].values())
    return sum((Decimal(str(value)) for value in values),Decimal())


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--settlements',type=int,default=3000)
    parser.add_argument('--population-multiplier',type=int,default=100)
    parser.add_argument('--days',type=int,default=3)
    parser.add_argument('--seed',type=int,default=184)
    parser.add_argument('--save-roundtrip',action='store_true',
                        help='Also verify compact disk save, complete load, and the following day.')
    args = parser.parse_args()
    if args.days < 1: parser.error('days must be positive')
    start = time.perf_counter()
    game = build_new_game('Scale benchmark',seed=args.seed,
        options=WorldOptions(args.settlements,args.population_multiplier))
    markets = [tribe['market'] for entries in game.loc_sys.tiles_col.values() for tribe in entries]
    initial = stones(game)
    print(f'Preparation: {time.perf_counter()-start:.3f}s; {len(markets):,} complete settlements; '
          f'{sum(m.population.total for m in markets):,} living residents; '
          f'{sum(len(m.population.cohorts) for m in markets):,} population ranges; '
          f'{sum(len(m.resident_gu.bands) for m in markets):,} Gu ownership ranges',flush=True)
    for day in range(1,args.days+1):
        start = time.perf_counter()
        game.loc_sys.economy_time = day*86400
        game.loc_sys.caravans.advance(day)
        assert all(m.last_day == m.population.day == m.resident_gu.day == day for m in markets)
        assert all(record['last_day'] == day for record in game.gu.state['markets'].values())
        current = stones(game)
        assert abs(current-initial) < Decimal('.000001'), f'Currency ledger changed by {current-initial}'
        print(f'Day {day}: {time.perf_counter()-start:.3f}s; '
              f'{len(game.loc_sys.caravans.shipments):,} physical caravans; '
              f'{sum(len(v["tasks"]) for v in game.teams.villages.values()):,} active missions; '
              f'stone change {current-initial}',flush=True)
    start = time.perf_counter()
    for _ in range(24): game.loc_sys.caravans.advance(args.days)
    print(f'24 unchanged-day checks: {time.perf_counter()-start:.6f}s',flush=True)
    print('Every settlement, population, resident Gu and shop clock advanced. No economies skipped.',flush=True)
    if args.save_roundtrip:
        from saves import capture, write_save
        from world_loading import build_loaded_game
        def ui(game):
            game.map_mode = SimpleNamespace(get=lambda:'Terrain')
            game.map_goods = SimpleNamespace(get=lambda:'All goods')
            game.output = SimpleNamespace(get=lambda *args:'')
        def digest(state):
            state.pop('saved_at')
            result = hashlib.sha256()
            for part in json.JSONEncoder(sort_keys=True,separators=(',',':')).iterencode(state):
                result.update(part.encode())
            return result.hexdigest()
        ui(game)
        start = time.perf_counter()
        data = capture(game)
        print(f'Snapshot capture: {time.perf_counter()-start:.3f}s',flush=True)
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as directory:
            path = Path(directory)/'scale.json'
            start = time.perf_counter()
            write_save(path,data)
            print(f'Validated atomic save: {time.perf_counter()-start:.3f}s; '
                  f'{path.stat().st_size:,} bytes on disk',flush=True)
            expected = digest(data)
            del data,game,markets
            gc.collect()
            start = time.perf_counter()
            game,display = build_loaded_game(path,ui_only=True)
            print(f'Complete load: {time.perf_counter()-start:.3f}s',flush=True)
            assert set(display) == {'map_mode','map_goods','log'}
            ui(game)
            restored = capture(game)
            assert digest(restored) == expected, 'Loaded world changed its canonical ledger'
            del restored
            gc.collect()
            game.loc_sys.economy_time = (args.days+1)*86400
            game.loc_sys.caravans.advance(args.days+1)
            assert abs(stones(game)-initial) < Decimal('.000001')
            assert all(tribe['market'].last_day == tribe['market'].population.day ==
                       tribe['market'].resident_gu.day == args.days+1
                for entries in game.loc_sys.tiles_col.values() for tribe in entries)
            print('Saved and loaded ledgers match exactly; every settlement continued for another day.',flush=True)


if __name__ == '__main__': run()
