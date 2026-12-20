"""Compare frozen and redesigned engines in isolated, sequential processes.

Timing includes the complete world update, never just a native kernel. Canonical
state hashing happens outside timed sections and includes every settlement's
population, ownership, stock, money, carry, missions, teams and trade ledgers.
The worker imports the selected engine, not accidentally the harness directory.

Example:
  python benchmark_redesign.py compare --settlements 3000 --densities 1 100 --repeat 3
Use smaller cases first: --settlements 30 --days 3 --skip-days 7 --densities 1.
"""
from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import math
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import time
import gc


HERE = Path(__file__).resolve().parent
DEFAULT_BASELINE = HERE / 'performance_results' / 'redesign_baseline_engine'


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, indent=2), encoding='utf-8')
    os.replace(temporary, path)


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False,
                      allow_nan=False).encode('utf-8')


def native_source_verification(engine, native):
    """Compare a binary's embedded source stamp with this engine's C++ files.

    Historical binaries without a marker remain readable as historical results.
    A stamped binary cannot certify a speedup for stale or different headers.
    """
    available = native is not None and hasattr(native, '_source_hash')
    if not available:
        source = Path(engine)/'simulation_native.cpp'
        # A new source tree explicitly exporting a stamp must not silently
        # reuse an older, unstamped extension left beside it.
        if native is not None and source.exists() and b'SIMULATION_SOURCE_HASH' in source.read_bytes():
            return dict(available=False, required=True, matches=False)
        return dict(available=False)
    root = Path(engine).resolve()
    paths = [root/'simulation_native.cpp']
    if (root/'native').is_dir():
        paths.extend((root/'native').rglob('*.h'))
    files = {path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
             for path in sorted(paths)}
    computed = hashlib.sha256(encoded(files)).hexdigest()
    claimed = native._source_hash
    return dict(available=True, claimed_sha256=claimed, computed_sha256=computed,
                matches=isinstance(claimed,str) and claimed==computed)


def fingerprint(engine):
    """Record source/content/native binaries; exclude test outputs and caches."""
    root = Path(engine)
    extensions = ('.py', '.json', '.pyd', '.dll', '.cpp', '.c', '.h', '.hpp')
    paths = [path for path in root.iterdir()
             if path.is_file() and path.suffix.lower() in extensions]
    native = root/'native'
    if native.is_dir():
        paths.extend(path for path in native.rglob('*')
                     if path.is_file() and path.suffix.lower() in extensions)
    files = {path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
             for path in sorted(paths)}
    return dict(sha256=hashlib.sha256(encoded(files)).hexdigest(), files=files)


def freeze_engine(source, destination):
    """Capture a verified engine without copying player saves or test outputs.

    A new directory is required. Concurrent edits are rejected by comparing the
    source before/after and every copied file, so measurements can use this copy
    while implementation work continues in the original checkout.
    """
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if source == destination or destination == source/'native' or source/'native' in destination.parents:
        raise ValueError('Choose a new snapshot directory outside engine source files.')
    before = fingerprint(source)
    destination.mkdir(parents=True, exist_ok=False)
    for name in before['files']:
        target = destination/name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source/name, target)
    settings = source/'saves'/'settings.json'
    if settings.exists():
        (destination/'saves').mkdir(exist_ok=True)
        shutil.copy2(settings, destination/'saves'/'settings.json')
    after, copied = fingerprint(source), fingerprint(destination)
    if before != after or before != copied:
        raise ValueError('Engine changed while being copied; this snapshot cannot certify performance.')
    manifest = dict(source=str(source), engine=str(destination), fingerprint=before,
                    source_stable=True, settings_copied=settings.exists())
    write_json(destination.parent/(destination.name+'_freeze.json'), manifest)
    return manifest


def state_hash(game):
    """Bounded-memory canonical persisted ledgers, including all resident ranges.

    No timestamps, cache revisions or UI state are included. Each market is
    independently serialized and released rather than copying the whole world.
    The per-record digests locate a differential failure without retaining GBs.
    """
    local = game.loc_sys
    records = {}
    whole = hashlib.sha256()

    def append(name, value):
        digest = hashlib.sha256(encoded(value)).hexdigest()
        records[name] = digest
        whole.update(encoded([name, digest]))

    from saves import MARKET_FIELDS, PLAYER_FIELDS, LOCAL_FIELDS
    for coord, tribes in sorted(local.tiles_col.items()):
        for index, tribe in enumerate(tribes):
            market = tribe['market']
            population = market.population.to_state()
            population['cohorts'].sort(key=lambda row: row['first'])
            gu = market.resident_gu.to_state()
            gu['bands'].sort(key=lambda row: (row['slot'], row['first']))
            market_values={key:getattr(market,key) for key in MARKET_FIELDS}
            # Calendar fields have no behavior or owned assets in the explicit
            # daily reference model. Keep its canonical form comparable with
            # the frozen engine that predates those optional fields. Any real
            # pantry or non-daily interval is always part of the digest.
            if market_values.get('household_interval',1)==1 and not market_values.get('household_pantry'):
                for key in ('household_interval','household_pantry','household_last_trade','household_next_trade'):
                    market_values.pop(key,None)
            append(f'village:{coord[0]},{coord[1]}:{index}', dict(
                name=tribe['name'], identity=tribe.get('identity'), traits=tribe['Traits'],
                specialty=market.specialty, rank=market.rank, rarity=market.product['rarity'],
                market=market_values,
                population=population, resident_gu=gu))
    append('caravans', local.caravans.to_state())
    append('gu', game.gu.to_state())
    append('teams', game.teams.to_state())
    append('missions', game.missions.to_state())
    append('player', {key: getattr(game, key) for key in PLAYER_FIELDS})
    append('local', {key: getattr(local, key) for key in LOCAL_FIELDS})
    terrain = game.current_map.terrain
    append('terrain', terrain.descriptor() if getattr(terrain, 'is_chunked', False)
           else [''.join(row) for row in terrain])
    append('world', dict(economy_time=local.economy_time,
                         economy_seed=local.world_economy.seed,
                         generation=local.world_economy.generation,
                         travel_version=local.world_economy.travel_version,
                         position=list(game.current_map.player_pos),
                         world_options=getattr(game, 'world_options', None)))
    return dict(sha256=whole.hexdigest(), records=records)


def worker(args):
    engine = Path(args.engine).resolve()
    sys.path.insert(0, str(engine))
    if getattr(args,'daily_settlement',False):
        os.environ['CULTIVATION_DAILY_SETTLEMENT']='1'
    # Import measurement helpers from the chosen engine too, so module resolution
    # is the same in both fresh processes.
    from benchmark_playthrough import machine, memory
    from world_loading import build_new_game
    from world_options import WorldOptions
    from economy import DAY
    import economy
    assert Path(economy.__file__).resolve().parent == engine
    report = dict(format_version=1, engine=str(engine), machine=machine(),
                  options=dict(settlements=args.settlements, density=args.density,
                               world_size=args.world_size, seed=args.seed,
                               days=args.days, skip_days=args.skip_days),
                  measurements=[], checkpoints=[], fingerprint=fingerprint(engine))
    policy = getattr(args,'simulation_policy',None)
    if policy is not None:
        report['options']['simulation_policy']=policy
    game_clock = getattr(args,'game_clock',False)
    if game_clock:
        report['options']['advance_path']='game_clock'
    native = getattr(economy, '_native', None)
    report['backend'] = dict(native_loaded=native is not None,
        native_file=str(Path(native.__file__).resolve()) if native is not None else None,
        native_functions=sorted(name for name in dir(native) if not name.startswith('_'))
                         if native is not None else [],
        python_kernels_forced=os.environ.get('CULTIVATION_PYTHON_KERNELS') == '1',
        daily_settlement_forced=os.environ.get('CULTIVATION_DAILY_SETTLEMENT') == '1',
        source_verification=native_source_verification(engine,native))
    write_json(args.output, report)

    def measure(name, action):
        collections=[];collect_start=None
        def collected(phase,info):
            nonlocal collect_start
            if phase=='start':collect_start=time.perf_counter()
            elif collect_start is not None:
                collections.append(dict(generation=info['generation'],collected=info['collected'],
                    wall_ms=(time.perf_counter()-collect_start)*1000));collect_start=None
        gc.callbacks.append(collected)
        began = time.perf_counter()
        cpu = time.process_time()
        try:result = action()
        finally:gc.callbacks.remove(collected)
        row = dict(operation=name, wall_ms=(time.perf_counter()-began)*1000,
                   cpu_ms=(time.process_time()-cpu)*1000, memory=memory(),
                   garbage_collection=dict(count=len(collections),wall_ms=sum(r['wall_ms'] for r in collections),
                                           collected=sum(r['collected'] for r in collections)))
        report['measurements'].append(row)
        write_json(args.output, report)
        print(json.dumps(row), flush=True)
        return result

    try:
        source_check = report['backend']['source_verification']
        if (source_check['available'] or source_check.get('required')) and not source_check['matches']:
            raise RuntimeError('Loaded native extension does not match these C++ sources; rebuild before benchmarking.')
        world_args=dict(seed=args.seed,options=WorldOptions(args.settlements,args.density,args.world_size,args.world_size))
        if policy is not None:
            if 'simulation_policy' in inspect.signature(build_new_game).parameters:
                world_args['simulation_policy']=policy
            elif policy!='daily':
                raise ValueError('The chosen engine does not support this simulation policy.')
        game = measure('prepare_world', lambda: build_new_game('Redesign benchmark',**world_args))
        markets = [tribe['market'] for tribes in game.loc_sys.tiles_col.values() for tribe in tribes]
        network = game.loc_sys.caravans
        assert network.world_active, 'The benchmark requires complete world simulation'
        assert set(game.loc_sys.world_economy.geography.settlements) <= set(game.loc_sys.tiles_col), \
            'Some generated settlements were not initialized'
        assert set(game.gu.state['markets']) == set(network.assignments), \
            'Some settlement Gu shops were not initialized'
        assert set(game.teams.villages) == set(network.assignments), \
            'Some settlement mission/group ledgers were not initialized'
        report['world'] = dict(settlements=len(markets),
            residents=sum(m.population.total for m in markets),
            cohorts=sum(len(m.population.cohorts) for m in markets),
            gu_bands=sum(len(m.resident_gu.bands) for m in markets),
            routes=len(network.routes), hubs=len(network.hubs))
        print('WORLD ' + json.dumps(report['world']), flush=True)

        if game_clock:
            # Exercise the real coordinator without a display or tutorial stop.
            # Both compared engines receive the same resting player schedule.
            from unittest.mock import Mock
            game.refresh_stats=Mock()
            game.update_caravan_markers=Mock()
            game.output=Mock()
            game._simulation_failed=game._time_active=False
            game.academy['status']='Legacy'
            game.hours=[2]*24

        def checkpoint():
            started = time.perf_counter()
            assert all(m.last_day == m.population.day == m.resident_gu.day == network.day
                       for m in markets), 'A settlement clock was skipped'
            assert all(record['last_day'] == network.day
                       for record in game.gu.state['markets'].values()), 'A Gu shop clock was skipped'
            row = dict(day=network.day, state=state_hash(game),
                       hashing_ms=(time.perf_counter()-started)*1000)
            report['checkpoints'].append(row)
            write_json(args.output, report)
            print(f"CHECKPOINT day={row['day']} sha256={row['state']['sha256']}", flush=True)

        def advance(days):
            target = network.day + days
            if game_clock:
                game.dtime(days*DAY,stop_for_contract=False,stop_for_gu=False)
                assert game.time_engine.now==target*DAY, 'The game clock stopped before the target'
                assert network.day==target, 'The world stopped before the game clock'
            else:
                game.loc_sys.economy_time = target * DAY
                network.advance(target)

        checkpoint()
        for day in range(1, args.days+1):
            measure(f'world_day_{day}', lambda: advance(1))
            checkpoint()
        if args.skip_days:
            measure(f'world_skip_{args.skip_days}_days', lambda: advance(args.skip_days))
            checkpoint()
        report['final'] = dict(day=network.day,
            caravans=len(network.shipments),
            active_missions=sum(len(v['tasks']) for v in game.teams.villages.values()),
            memory=memory())
        calendar=getattr(network,'_settlement_calendar',None)
        workers=getattr(calendar,'workers',None)
        report['execution']=dict(gil_enabled=getattr(sys,'_is_gil_enabled',lambda:True)(),
            native_labor_enabled=os.environ.get('CULTIVATION_NATIVE_LABOR')=='1',
            worker_count=getattr(workers,'count',1),parallel_batches=getattr(workers,'batches',0),
            parallel_settlements=getattr(workers,'settlements',0),
            parallel_trade_stops=getattr(network,'_parallel_trade_stops',0),
            span_transactions=sum(getattr(m,'_span_transactions',0) for m in markets),
            span_days=sum(getattr(m,'_span_days',0) for m in markets))
        report['year_target']=year_target(report['options'],report['world'],report['measurements'])
        report['fingerprint_after'] = fingerprint(engine)
        assert report['fingerprint'] == report['fingerprint_after'], 'Engine changed during benchmark'
        report['completed'] = True
    except BaseException as error:
        report['error'] = repr(error)
        write_json(args.output, report)
        raise
    write_json(args.output, report)


def year_target(options,world,measurements):
    elapsed=sum(row['wall_ms'] for row in measurements if row['operation']!='prepare_world')
    coverage=world['settlements']>=3000 and world['residents']>=1_000_000_000
    days=options['days']+options['skip_days'];full_year=days==360
    return dict(maximum_wall_ms=10000,measured_wall_ms=elapsed,simulated_days=days,
        full_year=full_year,required_world_coverage=coverage,
        target_met=full_year and coverage and math.isfinite(elapsed) and 0<elapsed<10000,
        startup_and_hashing_excluded=True,complete_final_settlement_included=True)


def first_difference(left, right):
    if left['options'] != right['options']:
        return dict(reason='different_benchmark_options', baseline=left['options'],
                    redesigned=right['options'])
    if left.get('world') != right.get('world'):
        return dict(reason='different_initial_world', baseline=left.get('world'),
                    redesigned=right.get('world'))
    if len(left['checkpoints']) != len(right['checkpoints']):
        return dict(reason='checkpoint_count')
    for label, result in (('baseline', left), ('redesigned', right)):
        options = result['options']
        days, skip = options['days'], options['skip_days']
        expected_days = list(range(days+1))+([days+skip] if skip else [])
        actual_days = [row['day'] for row in result['checkpoints']]
        if actual_days != expected_days:
            return dict(reason='checkpoint_day', engine=label, expected=expected_days,
                        actual=actual_days)
        if any(not row.get('state', {}).get('sha256') or
               not row.get('state', {}).get('records') for row in result['checkpoints']):
            return dict(reason='missing_canonical_state', engine=label)
        expected_operations = ['prepare_world']+['world_day_'+str(day) for day in range(1, days+1)]
        if skip:
            expected_operations.append(f'world_skip_{skip}_days')
        operations = [row['operation'] for row in result['measurements']]
        if operations != expected_operations:
            return dict(reason='measurement_schedule', engine=label,
                        expected=expected_operations, actual=operations)
        if any(type(row['wall_ms']) not in (float, int) or
               not math.isfinite(row['wall_ms']) or row['wall_ms'] <= 0
               for row in result['measurements']):
            return dict(reason='invalid_timing', engine=label)
        if not result.get('fingerprint') or result.get('fingerprint') != result.get('fingerprint_after'):
            return dict(reason='changed_or_missing_engine_provenance', engine=label)
        native_proof = result.get('backend',{}).get('source_verification',{})
        if native_proof.get('required') and not native_proof.get('available'):
            return dict(reason='missing_native_source_stamp', engine=label)
        if native_proof.get('available') and (native_proof.get('matches') is not True or
                not native_proof.get('claimed_sha256') or
                native_proof.get('claimed_sha256') != native_proof.get('computed_sha256')):
            return dict(reason='native_source_mismatch', engine=label)
    for a, b in zip(left['checkpoints'], right['checkpoints']):
        if a['day'] != b['day']:
            return dict(reason='checkpoint_day', baseline=a['day'], redesigned=b['day'])
        if a['state']['sha256'] != b['state']['sha256']:
            keys = set(a['state']['records']) | set(b['state']['records'])
            changed = [key for key in sorted(keys)
                       if a['state']['records'].get(key) != b['state']['records'].get(key)]
            return dict(reason='state_mismatch', day=a['day'], records=changed[:30],
                        total_changed_records=len(changed))
    return None


def compare_results(args):
    """Compare pre-existing fresh-process outputs without rerunning the engines."""
    old, new = (json.loads(Path(path).read_text(encoding='utf-8')) for path in
                (args.baseline_result, args.redesigned_result))
    if not old.get('completed') or not new.get('completed'):
        raise ValueError('Both benchmark workers must have completed successfully.')
    mismatch = first_difference(old, new)
    new_operations = {row['operation']: row for row in new['measurements']}
    speedups = []
    for before in old['measurements']:
        after = new_operations.get(before['operation'])
        if after is None or any(type(row.get('wall_ms')) not in (float, int) or
                not math.isfinite(row['wall_ms']) or row['wall_ms'] <= 0
                for row in (before, after)):
            continue
        ratio = before['wall_ms']/after['wall_ms']
        speedups.append(dict(operation=before['operation'], baseline_ms=before['wall_ms'],
                             redesigned_ms=after['wall_ms'], speedup=ratio,
                             target_met=ratio >= args.target))
    time_rows = [row for row in speedups if row['operation'] != 'prepare_world']
    result = dict(format_version=1, target_speedup=args.target, repeat=1,
                  baseline_result=str(Path(args.baseline_result).resolve()),
                  redesigned_result=str(Path(args.redesigned_result).resolve()),
                  options=old['options'], baseline_world=old['world'],
                  redesigned_world=new['world'], states_match=mismatch is None,
                  first_difference=mismatch, speedups=speedups,
                  all_time_targets_met=mismatch is None and all(row['target_met']
                      for row in time_rows) and bool(time_rows),
                  overall_time_speedup=sum(row['baseline_ms'] for row in time_rows)/
                      sum(row['redesigned_ms'] for row in time_rows) if time_rows else None,
                  worst_operation_speedup=min((row['speedup'] for row in time_rows), default=None),
                  note='Single fresh-process sample per engine, not a repeated-trial median.',
                  completed=True)
    write_json(args.output, result)
    for row in speedups:
        print(f"{row['operation']}: {row['baseline_ms']:.1f} -> "
              f"{row['redesigned_ms']:.1f} ms ({row['speedup']:.2f}x)", flush=True)
    print(json.dumps(dict(states_match=result['states_match'],
                          first_difference=mismatch,
                          all_time_targets_met=result['all_time_targets_met'])), flush=True)


def compare(args):
    output = Path(args.output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    summary = dict(format_version=1, target_speedup=args.target, runs=[], comparisons=[],
                   note='Wall times include complete world updates. Hashing is separate. '
                        'Runs are sequential fresh processes; other desktop applications may affect timings.')
    write_json(output, summary)
    for density in args.densities:
        grouped = {'baseline': [], 'redesigned': []}
        for trial in range(1, args.repeat+1):
            # Alternate order to reduce systematic cache/thermal ordering bias.
            order = ('baseline', 'redesigned') if trial % 2 else ('redesigned', 'baseline')
            paths = {}
            for label in order:
                engine = args.baseline if label == 'baseline' else args.redesigned
                run_path = output.with_name(f'{output.stem}_{density}_{trial}_{label}.json')
                log_path = run_path.with_suffix('.log')
                command = [sys.executable, '-u', str(Path(__file__).resolve()), 'worker',
                    '--engine', str(Path(engine).resolve()), '--density', str(density),
                    '--settlements', str(args.settlements), '--world-size', str(args.world_size),
                    '--seed', str(args.seed), '--days', str(args.days),
                    '--skip-days', str(args.skip_days), '--output', str(run_path)]
                if getattr(args,'simulation_policy',None) is not None:
                    command.extend(('--simulation-policy',args.simulation_policy))
                if label=='baseline' and getattr(args,'baseline_daily_settlement',False):
                    command.append('--daily-settlement')
                if getattr(args,'game_clock',False):
                    command.append('--game-clock')
                print(f'RUN density={density} trial={trial} engine={label}', flush=True)
                with log_path.open('w', encoding='utf-8') as log:
                    process = subprocess.run(command, cwd=Path(engine).resolve(), stdout=log,
                                             stderr=subprocess.STDOUT, check=False)
                paths[label] = run_path
                summary['runs'].append(dict(density=density, trial=trial, engine=label,
                    result=str(run_path), log=str(log_path), returncode=process.returncode))
                write_json(output, summary)
                if process.returncode:
                    raise RuntimeError(f'Benchmark failed; inspect {log_path}')
                grouped[label].append(json.loads(run_path.read_text(encoding='utf-8')))
            old, new = (json.loads(paths[key].read_text(encoding='utf-8'))
                        for key in ('baseline', 'redesigned'))
            mismatch = first_difference(old, new)
            summary['comparisons'].append(dict(density=density, trial=trial,
                                              states_match=mismatch is None, first_difference=mismatch))
            write_json(output, summary)
        operations = [row['operation'] for row in grouped['baseline'][0]['measurements']]
        for operation in operations:
            samples = {label: [next(row['wall_ms'] for row in run['measurements']
                                   if row['operation'] == operation) for run in runs]
                       for label, runs in grouped.items()}
            old, new = (statistics.median(samples[key]) for key in ('baseline', 'redesigned'))
            ratio = old/new
            summary.setdefault('speedups', []).append(dict(density=density, operation=operation,
                baseline_samples_ms=samples['baseline'], redesigned_samples_ms=samples['redesigned'],
                baseline_median_ms=old, redesigned_median_ms=new, speedup=ratio,
                target_met=ratio >= args.target))
            print(f'density={density} {operation}: {old:.1f} -> {new:.1f} ms ({ratio:.2f}x)', flush=True)
        write_json(output, summary)
    summary['all_states_match'] = all(row['states_match'] for row in summary['comparisons'])
    # Startup is reported but is not a time-advancement target.
    summary['all_time_targets_met'] = summary['all_states_match'] and all(
        row['target_met'] for row in summary['speedups'] if row['operation'] != 'prepare_world') and bool(
        [row for row in summary['speedups'] if row['operation'] != 'prepare_world'])
    summary['completed'] = True
    write_json(output, summary)
    print(json.dumps(dict(all_states_match=summary['all_states_match'],
                          all_time_targets_met=summary['all_time_targets_met'])), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='mode', required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument('--settlements', type=int, default=3000)
    common.add_argument('--world-size', type=int, default=64000)
    common.add_argument('--seed', type=int, default=184)
    common.add_argument('--days', type=int, default=3)
    common.add_argument('--skip-days', type=int, default=7)
    common.add_argument('--simulation-policy',choices=('daily','calendar','monthly'),default=None)
    common.add_argument('--game-clock',action='store_true',
                        help='Advance the real game coordinator with a resting player; no UI rendering.')
    child = sub.add_parser('worker', parents=[common])
    child.add_argument('--engine', required=True)
    child.add_argument('--density', type=int, default=1)
    child.add_argument('--output', required=True)
    child.add_argument('--daily-settlement',action='store_true')
    parent = sub.add_parser('compare', parents=[common])
    parent.add_argument('--baseline', default=str(DEFAULT_BASELINE))
    parent.add_argument('--redesigned', default=str(HERE))
    parent.add_argument('--densities', nargs='+', type=int, default=[1, 100])
    parent.add_argument('--repeat', type=int, default=3)
    parent.add_argument('--baseline-daily-settlement',action='store_true',
                        help='Daily-poll reference for the same selected policy; use the same engine path.')
    parent.add_argument('--target', type=float, default=30)
    parent.add_argument('--output', default=str(HERE/'performance_results'/'redesign_comparison.json'))
    existing = sub.add_parser('report')
    existing.add_argument('--baseline-result', required=True)
    existing.add_argument('--redesigned-result', required=True)
    existing.add_argument('--target', type=float, default=30)
    existing.add_argument('--output', default=str(HERE/'performance_results'/'redesign_comparison.json'))
    frozen = sub.add_parser('freeze')
    frozen.add_argument('--engine', default=str(HERE))
    frozen.add_argument('--output', required=True)
    args = parser.parse_args()
    if args.mode in ('worker', 'compare') and (args.settlements < 1 or args.days < 1 or args.skip_days < 0):
        parser.error('Use positive settlements/days and non-negative skip days.')
    if args.mode == 'compare' and args.repeat < 1:
        parser.error('--repeat must be positive')
    if args.mode in ('compare', 'report') and (not math.isfinite(args.target) or args.target <= 0):
        parser.error('--target must be finite and positive')
    if args.mode == 'freeze':
        manifest = freeze_engine(args.engine,args.output)
        print(json.dumps(dict(engine=manifest['engine'],source_stable=True,
                              sha256=manifest['fingerprint']['sha256'])))
    else:
        dict(worker=worker, compare=compare, report=compare_results)[args.mode](args)


if __name__ == '__main__':
    main()
