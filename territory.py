"""One seeded resource per world coordinate. Only developed land needs save space."""
from collections import defaultdict
from functools import lru_cache

from economy import resource
from naming import stable_number
from resource_registry import SITES, WEIGHTS

# Common monthly output at the developed rank, plus lower grades.
OUTPUT = (0,120,72,48,30,20)
DEVELOP = (0,60,240,1200,6000,30000)
DIRECTIONS = ((1,0),(0,1),(-1,0),(0,-1))


def code(point):
    return f'{point[0]},{point[1]}'


def parse(token):
    return tuple(map(int,token.split(',')))


def home(key):
    return parse(key.partition(':')[0])


def neighbors(point):
    r,c=point
    for dr,dc in DIRECTIONS:
        yield r+dr,c+dc


@lru_cache(maxsize=65536)
def potential(seed,point):
    roll=stable_number(f'land/{seed}/{point}')%10000
    return 1+(roll<3900)+(roll<1450)+(roll<400)+(roll<60)


@lru_cache(maxsize=65536)
def terrain_path(seed,point,tile):
    from random import Random
    weights=list(WEIGHTS)
    preferred={'1':0,'3':2,'5':6,'o':6,'s':11,'d':8,'a':0}.get(tile)
    if preferred is not None:weights[preferred]*=4
    rng=Random(f'land-type/{seed}/{point}')
    return rng.choices(SITES,weights)[0][1]


def inside(geo,point):
    r,c=point
    return 0<r<geo.height-1 and 0<c<geo.width-1


def point_info(game,point):
    economy=game.loc_sys.world_economy
    geo=economy.geography
    if not geo or not inside(geo,point):return None
    villages=game.loc_sys.tiles_col.get(point)
    if villages:
        tribe=villages[0]
        from clans import clan_key
        return dict(owner=clan_key(point,tribe['name']),path=tribe['market'].specialty,
                    level=3,cap=3,settled=True)
    row=game.wild['land'].get(code(point),{})
    return dict(owner=row.get('owner'),level=row.get('level',0),settled=False,
                cap=potential(economy.seed,point),path=terrain_path(economy.seed,point,str(geo.tile(point))))


def eligible(game,key,point):
    info=point_info(game,point)
    if not info or info['settled']:return 'Settlement land is already developed.'
    if info['owner'] and info['owner']!=key:return 'Another clan holds this tile.'
    if info['level']>=info['cap']:return 'Natural rank ceiling reached.'
    land=game.wild['land']
    if not info['owner'] and not any(p==home(key) or land.get(code(p),{}).get('owner')==key
                                     for p in neighbors(point)):
        return 'Claim a bordering tile first.'
    return ''


def invest(game,key,point,*,sponsor=False):
    world=game.wild
    if key not in world['districts']:return 'Join a clan first.'
    if sponsor:
        from field_combat import active
        if key!=(game.clans or {}).get('member'):return 'Only sponsor your own clan.'
        if world['dead'] or active(game) or game.loc_sys.ttt:return 'Finish your journey or encounter first.'
        if game.academy['status'] in ('Student','Ceremony'):return 'Graduate before sponsoring expansion.'
    reason=eligible(game,key,point)
    if reason:return reason
    info=point_info(game,point)
    level=info['level']+1
    price=DEVELOP[level]
    wallet=game.loc_sys if sponsor else game.loc_sys.caravans.market(key)
    if wallet.primeval_stones<price:return f'Requires {price:,} stones.'
    wallet.primeval_stones-=price
    world['land'][code(point)]=dict(owner=key,level=level)
    if sponsor:sync_exports(game)
    text=f"{'Claimed' if level==1 else 'Developed'} {point} · {info['path']} · Rank {level}/{info['cap']}."
    d=world['districts'][key]
    d['report']=(d['report']+[text])[-6:]
    return text


def borders(game,key,owned):
    geo=game.loc_sys.world_economy.geography
    return {p for source in [home(key),*owned] for p in neighbors(source)
            if inside(geo,p) and not game.loc_sys.tiles_col.get(p) and code(p) not in game.wild['land']}


def harvest(market,path,level,month):
    """Only material stock is created. Merchants and residents still pay for it."""
    for rank in range(1,level+1):
        for rarity,n,period in (('Common',OUTPUT[rank],1),('Uncommon',3,3),('Rare',1,12)):
            if month%period:continue
            item=resource(path,rank,rarity)
            entry=market.goods.setdefault(item['item'],item)
            entry['amount']=min(market.capacity,entry['amount']+n)


def contest(world,key,owned,by_owner):
    """Only take a bordering outpost if the losing clan retains a route home."""
    land=world['land']
    d=world['districts'][key]
    from wilderness import fighting
    month=world['month']
    rivals={p for src in [home(key),*owned] for p in neighbors(src)
            if code(p) in land and land[code(p)]['owner'] in world['districts'] and land[code(p)]['owner']!=key}
    if not rivals:return False
    point=max(rivals,key=lambda p:(land[code(p)]['level'],p))
    current=land[code(point)]
    enemy=current['owner']
    other=world['districts'][enemy]
    if other['war']:return False
    visited={home(enemy)}
    queue=[home(enemy)]
    while queue:
        for p in neighbors(queue.pop()):
            if p!=point and p not in visited and land.get(code(p),{}).get('owner')==enemy:
                visited.add(p)
                queue.append(p)
    if len(visited)!=len(by_owner[enemy]):return False
    force=fighting(d['captain'],month)
    if not force:return False
    defense=fighting(other['captain'],month)+other['council'][0]+current['level']
    if current.get('guard_until',-1)>=month:defense+=15
    d['war']=other['war']=3
    if force+d['council'][1]+stable_number(f'{key}/{point}/{month}')%21>defense+9:
        current['owner']=key
        by_owner[enemy].remove(point)
        owned.append(point)
        result=f'Captured {point} from {enemy.split(":",1)[-1]}.'
        other['report']=(other['report']+[f'Lost {point} to {key.split(":",1)[-1]}.'])[-6:]
    else:result=f'Attack on {point} repelled.'
    d['report']=(d['report']+[result])[-6:]
    return True


def sync_exports(game):
    """Derived from ownership after a turn or load. Never duplicate market stock."""
    land=game.wild['land']
    markets=game.loc_sys.caravans
    for key in game.wild['districts']:
        markets.market(key).outpost_paths=set()
    for token,row in land.items():
        if row['owner'] not in game.wild['districts']:continue
        markets.market(row['owner']).outpost_paths.add(point_info(game,parse(token))['path'])


def month_step(game):
    world=game.wild
    land=world['land']
    month=world['month']
    from holdings import distribute,personal
    if 'foraged' in world:world['foraged'].clear()
    by_owner=defaultdict(list)
    for token,row in sorted(land.items()):
        point=parse(token)
        key=row['owner']
        if personal(key):
            distribute(game,point,row,month)
            continue
        by_owner[key].append(point)
        d=world['districts'][key]
        market=game.loc_sys.caravans.market(key)
        if not (d['tide'] or market.population.unfed):
            distribute(game,point,row,month,market)
    # Spread decisions across months. Observe a treasury reserve and invest only
    # after this month's harvest. March outward from the existing border.
    for key in sorted(world['districts']):
        d=world['districts'][key]
        if (d['seed']+month)%6 or d['tide'] or d['war']:continue
        market=game.loc_sys.caravans.market(key)
        if market.population.unfed or market.primeval_stones<600:continue
        owned=by_owner[key]
        options=[]
        expansion=d['council'][1]>=d['council'][0]
        from world_rules import scale
        aggression=scale(world,'conflict')
        raid=expansion or aggression>1
        if aggression<1 and (d['seed']+month)//6%2:raid=False
        if raid and contest(world,key,owned,by_owner):continue
        limit=4+max(0,d['council'][1])
        if expansion:
            frontier=borders(game,key,owned)
            if len(owned)<limit:options.extend(frontier)
            else:
                # An exceptional site just across the border warrants an extra guard post.
                options.extend(p for p in frontier if potential(game.loc_sys.world_economy.seed,p)==5)
        options.extend(owned)
        seed=game.loc_sys.world_economy.seed
        if not options:continue
        demand=market.demand(30)
        shortage={name for name,n in demand.items() if market.goods.get(name,{}).get('amount',0)<n}
        def value(p):
            level=land.get(code(p),{}).get('level',0)
            cap=potential(seed,p)
            # A final R5 development can draw on a quarter of the treasury.
            # Ordinary purchases retain the conservative ten percent cap.
            fraction=.25 if level==4 and cap==5 else .1
            if level>=cap or DEVELOP[level+1]>market.primeval_stones*fraction:return -1
            path=point_info(game,p)['path']
            need=any(resource(path,r)['item'] in shortage for r in range(1,cap+1))
            distance=sum(abs(a-b) for a,b in zip(p,home(key)))
            risk=max(0,distance-1)*(2 if d['pressure']>20 else 1)
            return cap*10+level+18*need-risk
        if options:
            best=max(options,key=lambda p:(value(p),p))
            if value(best)>0:invest(game,key,best)
    sync_exports(game)


def validate(world,keys,seed,height,width):
    land=world['land']
    assert isinstance(land,dict)
    homes={home(k) for k in keys}
    remaining=set()
    for token,row in land.items():
        assert isinstance(token,str) and len(token)<=20
        p=parse(token)
        assert len(p)==2 and code(p)==token and p not in homes
        assert 0<p[0]<height-1 and 0<p[1]<width-1
        assert type(row['level']) is int
        assert 1<=row['level']<=potential(seed,p)
        from holdings import personal,validate_store
        if personal(row['owner']):
            validate_store(row['store'])
        else:
            assert row['owner'] in keys
            remaining.add(p)
    from holdings import validate_store
    for district in world['districts'].values():
        validate_store(district.get('store',{}))
        for name in ('shares','remainders'):
            assert all(type(v) is int and 0<=v<=100 for v in district.get(name,{}).values())
        assert type(district.get('allocation',0)) is int and 0<=district.get('allocation',0)<=100
    frontier=[(home(k),k) for k in keys]
    while frontier:
        p,k=frontier.pop()
        for other in neighbors(p):
            if other in remaining and land[code(other)]['owner']==k:
                remaining.remove(other)
                frontier.append((other,k))
    assert not remaining
