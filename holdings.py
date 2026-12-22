"""Field claims, finite harvests and clan stores."""
from economy import resource
from cultivation import rank_of
from territory import point_info,code,DEVELOP,OUTPUT,parse
from wilderness import add_item
from naming import stable_number


def party_id(game):
    party=game.teams.player
    if not party or len(party['members'])!=4:return None
    return 'Group:'+str(party['clan'])+'|'+','.join(map(str,sorted(party['members'])))


def personal(owner):
    return owner=='Independent' or owner.startswith('Group:')


def claim(game,p,kind):
    info=point_info(game,p)
    if not info or info['settled']:return 'Select wilderness.'
    if tuple(game.cur_loc)!=p:return 'Travel to this tile to establish or develop a holding.'
    if kind=='Independent':
        if game.clans and game.clans.get('member'):return 'Only independent masters can claim personal land.'
        owner=kind
    else:
        owner=party_id(game)
        if not owner or not game.teams.ready(game.teams.player['clan'])[0]:return 'Bring a ready group of five.'
    if info['owner'] and info['owner']!=owner:return 'Someone else owns this land.'
    level=info['level']+1
    if level>info['cap']:return 'Natural ceiling reached.'
    if level>rank_of(game.rea):return 'Reach this cultivation rank before developing the land.'
    if game.loc_sys.primeval_stones<DEVELOP[level]:return f'Need {DEVELOP[level]:,} stones.'
    game.loc_sys.primeval_stones-=DEVELOP[level]
    row=game.wild['land'].setdefault(code(p),dict(owner=owner,store={}))
    row['level']=level
    return f'{kind} holding developed to Rank {level}. Collect supplies here after harvest.'


def yields(path,level,month,amount=1):
    for rank in range(1,level+1):
        for rarity,n,period in (('Common',OUTPUT[rank],1),('Uncommon',3,3),('Rare',1,12)):
            if not month%period:yield resource(path,rank,rarity),max(1,int(n*amount))


def deposit(store,item,n):
    if n:
        row=store.setdefault(item['item'],dict(item,amount=0))
        row['amount']+=n


def distribute(game,p,row,month,market=None):
    info=point_info(game,p)
    from world_rules import scale
    amount=scale(game.wild,'yield')
    if market is None:
        for item,n in yields(info['path'],row['level'],month,amount):deposit(row['store'],item,n)
        return
    d=game.wild['districts'][row['owner']]
    # NPC councils release surplus when local supply is thin.
    for item,n in yields(info['path'],row['level'],month,amount):
        entry=market.goods.setdefault(item['item'],item)
        rate=d.get('shares',{}).get(item['item'],d.get('allocation',100 if entry['amount']<n else 75))
        # Carry fractions so a 50% share of a yearly Rare unit sells every other year.
        carry=d.setdefault('remainders',{})
        sell,carry[item['item']]=divmod(n*rate+carry.get(item['item'],0),100)
        sell=min(max(0,market.capacity-entry['amount']),sell)
        entry['amount']+=sell
        deposit(d.setdefault('store',{}),item,n-sell)


def collect(game,p):
    info=point_info(game,p)
    if not info or info['settled']:return 'Choose a wilderness tile.'
    if tuple(game.cur_loc)!=p:return 'Travel to the tile first.'
    owner=info['owner']
    if owner:
        if owner not in ('Independent',party_id(game)):return 'Request clan goods at the storehouse.'
        if owner!='Independent' and not game.teams.ready(game.teams.player['clan'])[0]:return 'Bring your original group.'
        store=game.wild['land'][code(p)]['store']
        if not store:return 'No harvest ready.'
        n=0
        for item in store.values():
            n+=item['amount']
            add_item(game,item['category'],item['amount'],item['rank'],item['rarity'])
        store.clear()
        return f'Collected {n} units from the holding.'
    token=code(p)
    world=game.wild
    if world.setdefault('foraged',{}).get(token)==world['month']:return 'Gathered already. Wait for next month.'
    rank=min(rank_of(game.rea),info['cap'])
    if rank<1:return 'Awaken your aperture first.'
    world['foraged'][token]=world['month']
    seed=stable_number(f"{game.loc_sys.world_economy.seed}/{token}/{world['month']}")
    n=max(1,7-rank)
    add_item(game,info['path'],n,rank)
    rare='Rare' if seed%100==0 else 'Uncommon' if seed%8==0 else None
    if rare:add_item(game,info['path'],1,rank,rare)
    return f'Gathered {n} Rank {rank} Common {info["path"]} units.'+(f' Also found one {rare} unit.' if rare else '')


def member(game,key):
    if key and (game.clans or {}).get('member')==key:return game.clans['records'][key]


def lead(game,key):
    record=member(game,key)
    if not record or record['rank']<4 or record['relation']<75 or record['merit']<500 or rank_of(game.rea)<4:
        return 'Council mandate requires Elder, Rank 4, 500 lifetime merit and 75 relations.'
    d=game.wild['districts'][key]
    # One ballot per council faction. Seniority and reputation earn support.
    support=record['relation']+record['merit']//25+rank_of(game.rea)*4
    votes=sum(support>=95+min(25,n) for n in d['council'])
    if votes<2:return 'The council is divided. Increase your merit or clan relations.'
    d['steward']=True
    d.setdefault('allocation',75)
    return 'The council granted you control of harvest distribution.'


def withdraw(game,key,name,n):
    record=member(game,key)
    here=game.gu.here()
    if not record or not here or here[0]!=key:return 'Visit your home clan to collect supplies.'
    item=game.wild['districts'][key].get('store',{}).get(name)
    if not item or n<1 or n>item['amount']:return 'Insufficient stock.'
    price=n*max(1,round(item['value']))
    if record['contribution']<price:return f'Need {price} contribution.'
    record['contribution']-=price
    item['amount']-=n
    add_item(game,item['category'],n,item['rank'],item['rarity'])
    return f'Collected {n} units for {price} contribution.'


def validate_store(store):
    assert isinstance(store,dict)
    for name,row in store.items():
        assert name==row['item'] and type(row['amount']) is int and row['amount']>=0
        assert row==resource(row['category'],row['rank'],row['rarity'],row['amount'])


def work(game,p,action):
    from clan_offices import occupied_time
    from field_combat import active,health
    from academy import restricted
    from wilderness import log
    world=game.wild
    if world['dead'] or active(game) or game.loc_sys.ttt or game.missions.active:return 'Finish your current journey or assignment first.'
    if restricted(game) or not game.aperture['awakened']:return 'Graduate before undertaking field work.'
    if tuple(game.cur_loc)!=p:return f'Travel to {p} first.'
    if health(game)<30:return 'Recover to 30 health first.'
    info=point_info(game,p)
    if not info or info['settled']:return 'Select a wilderness tile.'
    key=(game.clans or {}).get('member')
    token=code(p)
    if action=='Scout':
        if token in world.get('scouted',[]):return 'Already surveyed.'
        world.setdefault('scouted',[]).append(token)
        result=f"Surveyed {p} · {info['path']} · ceiling {info['cap']}."
        from territory import neighbors,home
        seed=stable_number(f"cache/{game.loc_sys.world_economy.seed}/{token}")
        from world_rules import scale
        if seed%int(20/scale(world,'cache'))==0 and not info['owner']:
            # A tile can only be surveyed once, including across succession.
            rank=min(info['cap'],rank_of(game.rea))
            tier='Rare' if seed%200==0 else 'Uncommon'
            add_item(game,info['path'],1,rank,tier)
            result+=f' Found a sealed cache with one R{rank} {tier} material.'
        if key and any(q==home(key) or world['land'].get(code(q),{}).get('owner')==key for q in neighbors(p)):
            member(game,key)['contribution']+=1
            result+=' Border survey earned 1 contribution.'
    elif action=='Guard':
        if not key or info['owner']!=key:return 'Choose one of your clan outposts.'
        d=world['districts'][key]
        row=world['land'][token]
        if row.get('guard_until',-1)>=world['month']:return 'Already guarded.'
        if not (d['pressure'] or d['war'] or d['tide']):return 'No threat reported.'
        if not game.teams.ready(key)[0]:return 'Bring a ready group.'
        treasury=game.loc_sys.caravans.market(key)
        wage=5*info['level']
        if treasury.primeval_stones<wage:return 'The clan cannot fund this assignment.'
        row['guard_until']=world['month']+1
        d['pressure']=max(0,d['pressure']-10)
        treasury.primeval_stones-=wage
        game.loc_sys.primeval_stones+=wage
        member(game,key)['contribution']+=3
        result=f'Outpost reinforced through next month. Earned {wage} stones and 3 contribution.'
    elif action=='Gather':
        result=collect(game,p)
        if not result.startswith(('Gathered ','Collected ')) or result.startswith('Gathered already'):return result
    else:
        result=claim(game,p,action)
        if 'holding developed' not in result:return result
    occupied_time(game,3600*{'Scout':2,'Gather':4,'Guard':8}.get(action,12),trading=False)
    log(game,result)
    return result


def release(game,key,name,n):
    if not member(game,key):return 'Join the clan first.'
    d=game.wild['districts'][key]
    item=d.get('store',{}).get(name)
    if not d.get('steward') or not item or n<1:return 'Choose stored materials under your mandate.'
    market=game.loc_sys.caravans.market(key)
    target=market.goods.setdefault(name,dict(item,amount=0))
    n=min(n,item['amount'],max(0,market.capacity-target['amount']))
    if not n:return 'No stock or market space.'
    item['amount']-=n
    target['amount']+=n
    return f'Released {n} units to the clan market.'
