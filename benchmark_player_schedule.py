"""Measure event-planner overhead against the same home-only cultivation day."""
import argparse
import gc
import json
from pathlib import Path
from time import perf_counter
from unittest.mock import Mock

from benchmark_redesign import state_hash
from world_loading import build_new_game
from world_options import WorldOptions


def measure(settlements,density,days,enabled):
    g=build_new_game('Planner benchmark',seed=184,options=WorldOptions(settlements,density,16000,16000))
    local=g.loc_sys;tribe=local.ensure_collections()[0]
    local.cur_col=tribe['name'];local.cur_plc='Home';local.place='Home'
    g.output=Mock();g.refresh_stats=Mock();g.update_caravan_markers=Mock()
    g.player_planner.enable('Cultivation day')
    g.daily_schedule['enabled']=enabled
    residents=sum(local.caravans.market(k).population.total for k in local.caravans.assignments)
    started=perf_counter();g.dtime(days*86400);seconds=perf_counter()-started
    state=state_hash(g)
    # Tutorial completion counters and the planner itself are intentionally new.
    # Every economy/population/Gu/group/mission/terrain record must still match.
    records={k:v for k,v in state['records'].items() if k!='player'}
    player=dict(cue=g.cue,essence=g.aperture['essence'],date=[g.year,g.month,g.day,g.hour,g.minute,g.second])
    result=dict(planner=enabled,seconds=seconds,residents=residents,records=records,player=player)
    del g;gc.collect()
    return result


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--settlements',type=int,default=3000)
    parser.add_argument('--density',type=int,default=100)
    parser.add_argument('--days',type=int,default=7)
    parser.add_argument('--output',default='performance_results/player_schedule.json')
    args=parser.parse_args();runs=[]
    for enabled in (False,True):
        row=measure(args.settlements,args.density,args.days,enabled);runs.append(row)
        print(json.dumps({k:v for k,v in row.items() if k!='records'}),flush=True)
    a,b=runs;equal=a['records']==b['records'] and a['player']==b['player']
    differing=[k for k in a['records'] if a['records'][k]!=b['records'].get(k)]
    result=dict(settlements=args.settlements,density=args.density,days=args.days,
                same_world_and_cultivation=equal,differing_records=differing,
                overhead_percent=(b['seconds']/a['seconds']-1)*100,
                runs=[{k:v for k,v in r.items() if k!='records'} for r in runs])
    Path(args.output).write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result),flush=True)
    if not equal:raise SystemExit('World or cultivation results differ.')


if __name__=='__main__':main()
