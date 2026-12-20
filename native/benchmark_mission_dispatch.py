"""Matched component timings; this does not certify whole-world speedups."""
import argparse
import hashlib
import json
from pathlib import Path
import statistics
import sys
import time
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import mission_hall
import teams
from economy import DAY
from world_loading import build_new_game
from world_options import WorldOptions


def run(args):
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    import _roster_probe as native
    reference=SimpleNamespace(**{name:getattr(native,name) for name in dir(native)
                                 if not name.startswith('_') and name not in ('mission_dispatch','mission_refresh')})
    report={'component':'NPC mission dispatch and exact work/report events',
            'settlements':args.settlements,'days':args.days,'results':[]}
    for label,kernels in (('previous_native_claim_watch',reference),('batched_native_dispatch_refresh',native)):
        with patch.object(teams,'_native',native),patch.object(mission_hall,'_native',kernels):
            game=build_new_game('Mission component benchmark',seed=184,
                options=WorldOptions(args.settlements,100,64000,64000))
            # Build both worlds through the same real economy days first.
            for day in (1,2,3):
                game.loc_sys.economy_time=day*DAY
                game.loc_sys.caravans.advance(day)
            measurements=[]
            for day in range(4,4+args.days):
                game.loc_sys.economy_time=day*DAY; game.loc_sys.caravans.day=day
                began=time.perf_counter()
                game.missions.hall.tick(day)
                measurements.append((time.perf_counter()-began)*1000)
            state=dict(teams=game.teams.to_state(),hall=game.missions.hall.to_state(),
                network=game.loc_sys.caravans.to_state(),gu=game.gu.to_state(),
                markets={key:dict(goods=m.goods,purse=m.primeval_stones,people=m.population.to_state())
                    for key in game.loc_sys.caravans.assignments for m in [game.loc_sys.caravans.market(key)]})
            digest=hashlib.sha256(json.dumps(state,sort_keys=True,separators=(',',':')).encode()).hexdigest()
            row=dict(engine=label,median_ms=statistics.median(measurements),mean_ms=statistics.mean(measurements),
                     minimum_ms=min(measurements),maximum_ms=max(measurements),measurements_ms=measurements,
                     canonical_sha256=digest)
            report['results'].append(row)
            print(label,row['median_ms'],row['mean_ms'],digest,flush=True)
    report['canonical_match']=len({row['canonical_sha256'] for row in report['results']})==1
    report['median_speedup']=report['results'][0]['median_ms']/report['results'][1]['median_ms']
    Path(args.output).write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    if not report['canonical_match']: raise AssertionError('Mission state diverged')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--settlements',type=int,default=100)
    parser.add_argument('--days',type=int,default=30)
    parser.add_argument('--output',default='performance_results/native_mission_dispatch_component.json')
    run(parser.parse_args())
