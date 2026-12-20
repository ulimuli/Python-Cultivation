"""Exact whole-world replay for typed tasks versus Python mission transitions.

This diagnostic is not the original-engine 30x acceptance benchmark. Other
economy, trade and demographic kernels stay identical in both fresh worlds.
"""
from pathlib import Path
import argparse
import gc
import sys
import time
from types import SimpleNamespace
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--settlements',type=int,default=20)
    parser.add_argument('--days',type=int,default=400)
    parser.add_argument('--output',default='performance_results/persistent_tasks_replay_400.json')
    args=parser.parse_args()
    import mission_hall
    import economy
    from benchmark_redesign import state_hash,write_json,fingerprint
    from world_loading import build_new_game
    from world_options import WorldOptions
    native=mission_hall._native
    assert hasattr(native,'task_info')
    disabled={'mission_claim','mission_dispatch','mission_work','mission_finish','task_offer_ids'}
    reference=SimpleNamespace(**{name:getattr(native,name) for name in dir(native)
                                 if not name.startswith('_') and name not in disabled})
    report=dict(component='persistent mission records and complete simulation replay',
                options=vars(args),fingerprint=fingerprint(ROOT),runs=[])
    for label,kernels in (('python_mission_transitions',reference),('persistent_native_tasks',native)):
        with patch.object(mission_hall,'_native',kernels):
            game=build_new_game('Persistent task benchmark',seed=184,
                options=WorldOptions(args.settlements,100,64000,64000))
            network=game.loc_sys.caravans
            run=dict(engine=label,checkpoints=[],timings_ms=[],packed_tasks=[])
            report['runs'].append(run)
            run['checkpoints'].append(dict(day=0,state=state_hash(game)))
            for day in range(1,args.days+1):
                game.loc_sys.economy_time=day*economy.DAY
                before=time.perf_counter();network.advance(day)
                run['timings_ms'].append((time.perf_counter()-before)*1000)
                if day in {1,2,3,10,35,239,args.days}:
                    run['checkpoints'].append(dict(day=day,state=state_hash(game)))
                    tasks=[task for village in game.teams.villages.values() for task in village['tasks'].values()]
                    packed=sum(bool(info and info['packed']) for task in tasks
                               for info in [native.task_info(task)])
                    run['packed_tasks'].append(dict(day=day,total=len(tasks),packed=packed))
                    print(label,day,len(tasks),packed,flush=True)
                    write_json(args.output,report)
            del game,network
        gc.collect()
    report['exact_checkpoints']=report['runs'][0]['checkpoints']==report['runs'][1]['checkpoints']
    report['fingerprint_after']=fingerprint(ROOT)
    report['source_stable']=report['fingerprint']==report['fingerprint_after']
    report['completed']=True
    write_json(args.output,report)
    if not report['exact_checkpoints']:
        left,right=report['runs']
        for a,b in zip(left['checkpoints'],right['checkpoints']):
            if a!=b:
                changed=[key for key,value in a['state']['records'].items()
                         if b['state']['records'].get(key)!=value]
                raise AssertionError((a['day'],changed))
    print('Every complete canonical checkpoint matches.',flush=True)


if __name__=='__main__':
    main()
