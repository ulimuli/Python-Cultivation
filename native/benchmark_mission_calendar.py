"""NPC-only cadence diagnostic, not a complete-world performance claim.

Daily and weekly planning deliberately produce different mission workloads.
The weekly queue is additionally compared with a full-village scan using the
same weekly rules and complete persisted ledger checkpoints.
"""
import argparse
import gc
from pathlib import Path
import statistics
import sys
import time
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--settlements',type=int,default=100)
    parser.add_argument('--days',type=int,default=84)
    parser.add_argument('--output',default='performance_results/weekly_mission_component_100.json')
    args=parser.parse_args()
    from benchmark_redesign import fingerprint,state_hash,write_json
    from economy import DAY
    import mission_hall
    from world_loading import build_new_game
    from world_options import WorldOptions
    report=dict(component='NPC mission councils and exact active work/report events',
                scope='Markets, resident Gu and caravans are not advanced in this isolated timing.',
                options=vars(args),fingerprint=fingerprint(ROOT),runs=[])
    for mode in ('daily','weekly_scan','weekly_queue'):
        mission_hall.local_journey.cache_clear();mission_hall._journey_layout.cache_clear()
        game=build_new_game('Mission calendar benchmark',seed=184,
            options=WorldOptions(args.settlements,100,64000,64000))
        game.simulation_policy='daily' if mode=='daily' else 'calendar'
        game.teams.configure_planning()
        teams=game.teams;hall=game.missions.hall;network=game.loc_sys.caravans
        def selected(day):
            if mode=='weekly_scan':
                return sorted(key for key,village in teams.villages.items() if village['next_dispatch']<=day)
            return original(day)
        original=teams.due_planning_keys
        run=dict(mode=mode,timings_ms=[],checkpoints=[],residents=sum(
            network.market(key).population.total for key in network.assignments))
        report['runs'].append(run)
        with patch.object(teams,'due_planning_keys',selected):
            for day in range(1,args.days+1):
                network.day=day;game.loc_sys.economy_time=day*DAY
                before=time.perf_counter();hall.tick(day)
                run['timings_ms'].append((time.perf_counter()-before)*1000)
                if day in (1,7,28,args.days):
                    run['checkpoints'].append(dict(day=day,state=state_hash(game)))
        run['total_ms']=sum(run['timings_ms'])
        run['median_day_ms']=statistics.median(run['timings_ms'])
        run['completed']=sum(village['completed'] for village in teams.villages.values())
        run['active']=sum(len(village['tasks']) for village in teams.villages.values())
        print(mode,run['total_ms'],run['median_day_ms'],run['completed'],flush=True)
        write_json(args.output,report)
        del original,selected,game,teams,hall,network
        gc.collect()
    daily,scan,queue=report['runs']
    report['weekly_exact_checkpoints']=scan['checkpoints']==queue['checkpoints']
    report['cadence_speedup']=daily['total_ms']/queue['total_ms']
    report['queue_speedup_same_rules']=scan['total_ms']/queue['total_ms']
    report['fingerprint_after']=fingerprint(ROOT)
    report['source_stable']=report['fingerprint']==report['fingerprint_after']
    report['completed']=True
    write_json(args.output,report)
    if not report['weekly_exact_checkpoints']:raise AssertionError('Weekly queue and scan state differ')
    print('Same-rule weekly states match. Cadence ratio:',report['cadence_speedup'],flush=True)


if __name__=='__main__':
    main()
