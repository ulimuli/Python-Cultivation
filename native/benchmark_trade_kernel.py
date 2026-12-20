"""Paired, identical-runtime diagnostic for the caravan native price batch.

This does not certify whole-world speed against the original engine. It changes
only the new trade helpers and atomic labor memo; the other simulation kernels
are identical, and every persisted world record is hashed outside timings.
"""
from pathlib import Path
import argparse
import cProfile
from contextlib import nullcontext
import gc
import json
import pstats
import sys
import time
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(Path(__file__).resolve().parent))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--settlements',type=int,default=100)
    parser.add_argument('--density',type=int,default=100)
    parser.add_argument('--days',type=int,default=100)
    parser.add_argument('--output',default='performance_results/trade_kernel_paired_100.json')
    args=parser.parse_args()
    import _trade_probe as probe
    import economy
    import hub_trade
    from benchmark_redesign import fingerprint,state_hash,write_json
    from world_loading import build_new_game
    from world_options import WorldOptions
    report=dict(component='native caravan pricing and atomic harvest scope',
        options=vars(args),fingerprint=fingerprint(ROOT),runs=[])
    output=Path(args.output)
    for enabled in (False,True):
        began=time.perf_counter()
        game=build_new_game('Trade kernel paired benchmark',seed=184,
            options=WorldOptions(args.settlements,args.density,64000,64000))
        network=game.loc_sys.caravans
        markets=[tribe['market'] for tribes in game.loc_sys.tiles_col.values() for tribe in tribes]
        run=dict(enabled=enabled,prepare_ms=(time.perf_counter()-began)*1000,
            measurements=[],profiles=[],checkpoints=[],world=dict(settlements=len(markets),
            residents=sum(m.population.total for m in markets)))
        report['runs'].append(run)
        def checkpoint():
            run['checkpoints'].append(dict(day=network.day,state=state_hash(game)))
            write_json(output,report)
        checkpoint()
        with patch.object(economy._native,'trade_exports',probe.trade_exports if enabled else None,create=True), \
             patch.object(economy._native,'trade_profitable',probe.trade_profitable if enabled else None,create=True), \
             patch.object(hub_trade,'_trade_workers',hub_trade._trade_workers if enabled else lambda market:nullcontext()):
            for day in range(1,args.days+1):
                game.loc_sys.economy_time=day*economy.DAY
                profiler=cProfile.Profile() if day in (1,11) else None
                before=time.perf_counter()
                if profiler: profiler.runcall(network.advance,day)
                else: network.advance(day)
                elapsed=(time.perf_counter()-before)*1000
                run['measurements'].append(dict(day=day,wall_ms=elapsed,profiled=profiler is not None))
                assert all(m.last_day==m.population.day==m.resident_gu.day==day for m in markets)
                if profiler:
                    rows=[]
                    for (file,line,function),(primitive,calls,own,cumulative,callers) in pstats.Stats(profiler).stats.items():
                        if file.endswith('hub_trade.py') or 'trade_' in function:
                            rows.append(dict(file=file,line=line,function=function,calls=calls,
                                own_ms=own*1000,cumulative_ms=cumulative*1000))
                    run['profiles'].append(dict(day=day,functions=rows))
                if day in (1,2,3,10,30,args.days): checkpoint()
        write_json(output,report)
        print(json.dumps(dict(enabled=enabled,world=run['world'],measurements=run['measurements'][:11])),flush=True)
        del markets,network,game
        gc.collect()
    left,right=report['runs']
    report['exact_checkpoints']=left['checkpoints']==right['checkpoints']
    report['fingerprint_after']=fingerprint(ROOT)
    report['source_stable']=report['fingerprint']==report['fingerprint_after']
    report['completed']=True
    write_json(output,report)
    print(json.dumps(dict(exact_checkpoints=report['exact_checkpoints'],source_stable=report['source_stable'])),flush=True)
    if not report['exact_checkpoints']: raise SystemExit('Trade world states differ')


if __name__=='__main__': main()
