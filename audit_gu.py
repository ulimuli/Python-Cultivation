"""Write the effective catalogue as CSV, including all legal upgrade ranks."""
import csv
import sys
from gu_catalogue import catalogue
from economy import resource
from stat_registry import profile, describe, affinity


def records(patterns=False):
    data = catalogue()
    for ident,spec in data['patterns' if patterns else 'worms'].items():
        recipes = [key for key,r in data['recipes'].items() if r['output']==ident]
        for rank in range(spec['rank'],6):
            p = profile(ident,rank)
            slot = spec['slot']
            if (slot=='attack') != (p.role=='Attack') or p.role=='Defense' and slot!='defense':
                raise ValueError(f'{ident} has an inconsistent slot')
            if not (p.modifiers or p.capacity_bonus or p.linked_pct or p.activation=='outside'):
                raise ValueError(f'{ident} lacks an effect')
            from gu_food import diet
            meal = diet(spec,rank)
            scale = 4**(rank-spec['rank'])
            yield dict(id=ident,name=spec['name'],rank=rank,base=spec['rank'],path=affinity(ident),
                 rarity=spec['rarity'],slot=slot,role=p.role,effect=describe(ident,rank),
                 essence=spec['use']['essence'],food=resource(spec['path'],rank)['item'],
                 units=meal['amount'],hours=meal['interval_hours'],grace=meal['grace_hours'],
                 refinement_progress=spec['refinement']['progress'],refinement_essence=spec['refinement']['essence'],
                 base_price=spec['market']['price']*5**(rank-1) if patterns else spec['market']['price'] if scale==1 else '',
                 upgrade_stones=spec['upgrade']['stones']*scale if rank<5 else '',
                 recipes='|'.join(recipes) if scale==1 else '',private_npc_purchase=not patterns and scale==1 and p.role in ('Attack','Defense'))


if __name__=='__main__':
    rows=list(records('--patterns' in sys.argv))
    writer=csv.DictWriter(sys.stdout,fieldnames=rows[0].keys())
    writer.writeheader()
    writer.writerows(rows)
