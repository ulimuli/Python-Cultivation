"""Profile complete world days without truncating the expensive call tree.

This is an investigation tool, not the whole-world 30x acceptance benchmark.
Profiling and state hashing are explicitly separate from unprofiled wall time.
"""
from __future__ import annotations

import argparse
import cProfile
from datetime import datetime, timezone
from pathlib import Path
import pstats
import sys
import time

from benchmark_redesign import fingerprint, write_json


def profile(args):
    engine = Path(args.engine).resolve()
    sys.path.insert(0, str(engine))
    from benchmark_playthrough import machine, memory
    from world_loading import build_new_game
    from world_options import WorldOptions
    import economy
    assert Path(economy.__file__).resolve().parent == engine
    destination = Path(args.output)
    native = getattr(economy, '_native', None)
    report = dict(format_version=1, machine=machine(), engine=str(engine),
                  options=vars(args), fingerprint=fingerprint(engine),
                  started_utc=datetime.now(timezone.utc).isoformat(),
                  native=bool(native),
                  native_file=str(Path(native.__file__).resolve()) if native else None,
                  native_functions=sorted(name for name in dir(native) if not name.startswith('_'))
                                   if native else [],
                  measurements=[], profiles=[])
    write_json(destination, report)

    def measured(name, call):
        began, cpu = time.perf_counter(), time.process_time()
        result = call()
        row = dict(operation=name, wall_ms=(time.perf_counter()-began)*1000,
                   cpu_ms=(time.process_time()-cpu)*1000, memory=memory())
        report['measurements'].append(row)
        write_json(destination, report)
        print(row, flush=True)
        return result

    game = measured('prepare_world', lambda: build_new_game('Profile benchmark',
        seed=args.seed, options=WorldOptions(args.settlements, args.density,
                                            args.world_size, args.world_size)))
    markets = [tribe['market'] for tribes in game.loc_sys.tiles_col.values() for tribe in tribes]
    network = game.loc_sys.caravans
    report['world'] = dict(settlements=len(markets), residents=sum(m.population.total for m in markets),
        cohorts=sum(len(m.population.cohorts) for m in markets),
        gu_bands=sum(len(m.resident_gu.bands) for m in markets), routes=len(network.routes))

    def advance():
        day = network.day+1
        game.loc_sys.economy_time = day*economy.DAY
        network.advance(day)
        assert all(m.last_day == m.population.day == m.resident_gu.day == day for m in markets)
        assert all(record['last_day'] == day for record in game.gu.state['markets'].values())

    def instrumented(name):
        profiler = cProfile.Profile()
        began = time.perf_counter()
        profiler.runcall(advance)
        elapsed = (time.perf_counter()-began)*1000
        path = destination.with_name(destination.stem+'_'+name+'.prof')
        profiler.dump_stats(path)
        rows = []
        for (file, line, function), (primitive, calls, own, cumulative, callers) in pstats.Stats(profiler).stats.items():
            rows.append(dict(file=file, line=line, function=function,
                primitive=primitive, calls=calls, own_ms=own*1000, cumulative_ms=cumulative*1000,
                callers=[dict(file=key[0], line=key[1], function=key[2], statistics=list(value))
                         for key, value in callers.items()]))
        rows.sort(key=lambda row: -row['cumulative_ms'])
        report['profiles'].append(dict(operation=name, day=network.day, elapsed_ms=elapsed,
                                      raw_profile=str(path.resolve()), functions=rows))
        write_json(destination, report)
        print(name, elapsed, 'ms; top cumulative:', flush=True)
        for row in rows[:28]:
            print(f" {Path(row['file']).name}:{row['line']} {row['function']} "
                  f"calls={row['calls']} own={row['own_ms']:.3f} cumulative={row['cumulative_ms']:.3f}", flush=True)

    if args.cold:
        instrumented('cold_day')
    while network.day < args.warm_days:
        measured('world_day_'+str(network.day+1), advance)
    instrumented('warm_day')
    report['fingerprint_after'] = fingerprint(engine)
    report['source_stable'] = report['fingerprint'] == report['fingerprint_after']
    report['final'] = dict(day=network.day, memory=memory(),
                          caravans=len(network.shipments),
                          active_missions=sum(len(v['tasks']) for v in game.teams.villages.values()))
    report['completed'] = True
    write_json(destination, report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--engine', default=str(Path(__file__).resolve().parent))
    parser.add_argument('--settlements', type=int, default=100)
    parser.add_argument('--density', type=int, default=100)
    parser.add_argument('--world-size', type=int, default=64000)
    parser.add_argument('--seed', type=int, default=184)
    parser.add_argument('--warm-days', type=int, default=10)
    parser.add_argument('--cold', action='store_true')
    parser.add_argument('--output', default='performance_results/simulation_profile.json')
    profile(parser.parse_args())


if __name__ == '__main__':
    main()
