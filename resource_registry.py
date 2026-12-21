"""Stable material codes and renewable mortal deposits. Weights are game tuning."""
from random import Random
from economy import GROUPS, RARITIES

SITES = (('Bamboo grove','Wood path'), ('Spirit spring',None), ('Iron vein','Metal path'),
         ('Poison marsh','Poison path'), ('Blood pool','Blood path'), ('Thunderwood','Lightning path'),
         ('River bed','Water path'), ('Beast nest','Strength path'), ('Ember vent','Fire path'),
         ('Clay terrace','Earth path'), ('Gale pass','Wind path'), ('Frost cavern','Ice and snow path'),
         ('Spirit hollow','Soul path'), ('Echo chamber','Sound path'), ('Sun cliff','Light path'),
         ('Shadow grotto','Dark path'), ('Fermentation pool','Food path'))
WEIGHTS = (100,0,90,25,6,20,100,65,56,95,45,20,6,14,30,30,0.2)
MATERIALS = {(path,rank,rarity): f'M{i:02}{rank}{j}'
             for i,(_,path) in enumerate(SITES) if path
             for rank in range(1,6) for j,rarity in enumerate(RARITIES)}
assert {path for path,_,_ in MATERIALS} == set(GROUPS)


def deposits(seed,owner,region):
    rng = Random(f'deposits/{seed}')
    sites = [dict(kind=1,rank=1,rarity='Common',stock=18,owner=owner)]
    weights = list(WEIGHTS)
    weights[11] = 90 if region == 'northern_plains' else 2
    if region == 'western_desert':
        weights[0],weights[6],weights[8] = 5,8,105
    if region == 'eastern_sea':
        weights[6] = 220
    for _ in range(3):
        kind = rng.choices(range(len(SITES)),weights)[0]
        weights[kind] = 0
        rank = rng.choices((1,2,3,4,5),(610,245,105,34,6))[0]
        rarity = rng.choices(RARITIES,(80,17,3))[0]
        site = dict(kind=kind,rank=rank,rarity=rarity,owner=owner)
        site['stock'] = min(18,capacity(site))
        sites.append(site)
    return sites


def capacity(site):
    return (30,15,6)[RARITIES.index(site['rarity'])]


def renewal(site):
    interval = (1,3,12)[RARITIES.index(site['rarity'])]
    if SITES[site['kind']][1] == 'Food path':
        interval *= 4
    return max(1,7-site['rank']-2*RARITIES.index(site['rarity'])),interval


def material(site):
    return MATERIALS.get((SITES[site['kind']][1],site['rank'],site['rarity']),'Spring')
