"""Common food, downward portions and exact-rank refinement inputs."""
from economy import resource, RARITIES

UPGRADES = {2:(10,3,1),3:(20,5,1),4:(40,10,2),5:(80,20,3)}
MEALS = {1:(12,1),2:(24,1),3:(72,2),4:(168,3),5:(360,5)}


def diet(spec,rank):
    # Preserve authored schedules for unmodified named Gu.
    if 'pattern' not in spec and rank==spec['rank']:return spec['feeding']
    hours,units=MEALS[rank]
    return dict(spec['feeding'],interval_hours=hours,amount=units)


def requirements(path,rank):
    return [(resource(path,rank,tier),n) for tier,n in zip(RARITIES,UPGRADES[rank])]


def stock(items):
    counts={}
    for item in items:
        if item.get('rarity')=='Common' and 1<=item.get('rank',0)<=5:
            name=item['item']
            counts[name]=counts.get(name,0)+item['amount']
    return counts


def allocate(counts,portions,path,rank,amount,higher=True):
    """Simulate a meal. Return inventory debits and new portions without side effects."""
    left=portions.copy()
    debits={}
    for source in range(rank,6 if higher else rank+1):
        name=resource(path,source)['item']
        ratio=5**(source-rank)
        needed=(amount+ratio-1)//ratio
        prepared=min(needed,left.get(name,0))
        if prepared:
            left[name]-=prepared
            if not left[name]:del left[name]
        units=min(needed-prepared,counts.get(name,0))
        if units:debits[name]=units
        amount-=(prepared+units)*ratio
        if amount<=0:
            # Split one grade at a time. Never combine low grades back up.
            spare=-amount
            for grade in range(rank,source):
                spare,n=divmod(spare,5)
                if n:
                    item=resource(path,grade)['item']
                    left[item]=left.get(item,0)+n
            return debits,left,0
    return debits,left,amount


def feed_inventory(gu,material,amount):
    state=gu.state
    debits,left,missing=allocate(stock(gu.game.user_items),state['portions'],
        material['category'],material['rank'],amount,state['higher_food'])
    if missing:return missing
    for name,n in debits.items():
        gu.consume_resource(dict(item=name),n)
    state['portions']=left
    return 0


def buy_meals(spec,needed,buy):
    """Buy the lowest available grade. NPC reserves store only edible portions."""
    total=0
    for rank in range(spec['rank'],6):
        if total>=needed:break
        ratio=5**(rank-spec['rank'])
        total+=ratio*buy(resource(spec['path'],rank),(needed-total+ratio-1)//ratio)
    return total
