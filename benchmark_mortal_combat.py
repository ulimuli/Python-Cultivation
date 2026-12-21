"""Seeded, nonlethal contests using real loadouts and the game's duel resolver."""
from collections import Counter
from roaming_masters import master, duel
from stat_registry import matchup, preview
from animals import ANIMALS


def fighter(level,kit='full',energy=90):
    g=master(dict(stones=0,level=level,aptitude=90,cue=0,
                  sea=dict(awakened=True,essence=energy,reserves={})),0)
    rank=(level-1)//4+1
    for slot,ident in [('attack','moonlight'),('defense','jade_skin')]:
        if kit=='none' or kit=='attack' and slot=='defense':
            continue
        uid=g.gu.acquire(ident,True)
        g.gu.state['worms'][uid]['rank']=1 if kit=='old' else rank
        g.gu.state['loadout'][slot]=uid
    return g


def contests(samples=250):
    cases = {'equal':((1,),(1,)), 'stage':((2,),(1,)), 'rank':((5,),(1,)),
             'two ranks':((9,),(1,)), 'high equal':((17,),(17,)),
             'high gap':((17,),(13,)), 'exhaustion':((5,'full',0),(1,)),
             'old Gu':((9,'old'),(9,)), 'unarmored':((1,'attack'),(1,))}
    for name,(left,right) in cases.items():
        results=Counter()
        for seed in range(samples):
            (a,b),_=duel(fighter(*left),fighter(*right),100,seed)
            results['win' if a>b else 'loss' if a<b else 'draw']+=1
        yield name,dict(results)


def patrols():
    for rank in range(1,6):
        g=fighter(4*rank-3)
        stats=preview(g,g.gu.ready_group())['stats']
        for size in (1,3,5):
            beaten=0
            for beast in ANIMALS.values():
                target=dict(defense=beast.hp if beast.trait=='armored' else 0,evasion=5)
                beaten+=size*matchup(stats,target)['damage']>=beast.hp*rank
            yield rank,size,beaten,len(ANIMALS)


if __name__=='__main__':
    for name,results in contests():
        print(name,results)
    print('Rank, patrol size, beast thresholds met, total',list(patrols()))
