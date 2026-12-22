"""Reproducible progression and land checks. Use python benchmark_update2.py."""
from types import SimpleNamespace
from collections import Counter
from aperture import advance
from cultivation import realm,sync,breakthrough
from economy import DAY
from gu import GuNetwork
from world_loading import build_new_game
from world_options import WorldOptions
import wilderness
import territory


def cultivation_trial(aptitude,stones,hours=8):
    g=SimpleNamespace(rea=1,cr=100,bls=100,cue=0,
        character=dict(aptitude=aptitude),aperture=dict(awakened=True,essence=aptitude,reserves={}),
        loc_sys=SimpleNamespace(economy_time=0,primeval_stones=stones))
    g.gu=GuNetwork(g)
    sync(g)
    plan=[0]*hours+[2]*(24-hours)
    ages={1:15}
    for month in range(1,3601):
        advance(g,30*DAY,plan)
        g.loc_sys.economy_time+=30*DAY
        if g.cue<g.acr:continue
        reason=breakthrough(g)
        if reason:break
        row=realm(g.rea)
        if row.stage==0:ages[row.rank]=round(15+month/12,1)
        if g.rea==20:break
    return dict(aptitude=aptitude,stones=stones,ages=ages,stage=g.rea,age=round(15+month/12,1))


def territory_trial(seed,years=10):
    g=build_new_game('Regional trial',seed=seed,options=WorldOptions(5,1,64,64))
    loc=g.loc_sys
    for month in range(1,years*12+1):
        loc.economy_time=month*30*DAY
        loc.caravans.advance(month*30)
        wilderness.advance(g,month)
        g.gu.tick()
        territory.validate(g.wild,set(g.wild['districts']),seed,64,64)
    return dict(seed=seed,years=years,levels=dict(Counter(r['level'] for r in g.wild['land'].values())),
                clans=len(set(r['owner'] for r in g.wild['land'].values())))


if __name__=='__main__':
    for aptitude in (25,35,45,55,65,75,85,95):
        for stones in (30,2000):print(cultivation_trial(aptitude,stones),flush=True)
    for seed in range(143,146):print(territory_trial(seed),flush=True)
