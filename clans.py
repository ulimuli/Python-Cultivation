"""Persistent personal relationships with local clans and priced clan activities."""
from economy import DAY, resource, unit_scale
from cultivation import rank_of, add_progress

RANKS=('Outsider','Junior clansman','Senior clansman','Elite clansman','Elder')
# lifetime merit, personal relation, cultivation rank
PROMOTIONS={2:(50,15,1),3:(150,35,2),4:(300,60,3)}


def clan_key(coord,name):
    return f'{coord[0]},{coord[1]}:{name}' if coord is not None else 'legacy:'+name


def standing(relation):
    return 'Hostile' if relation<=-25 else 'Wary' if relation<0 else 'Neutral' if relation<25 else 'Friendly' if relation<60 else 'Trusted'


def ensure_clans(game):
    if game.clans is None:
        game.clans={'member':None,'records':{}}
        if game.psc:
            matches=[(coord,t) for coord,tribes in game.loc_sys.tiles_col.items() for t in tribes if t['name']==game.psc]
            matches.sort(key=lambda pair:pair[0]!=game.cur_loc)
            coord=matches[0][0] if matches else None
            key=clan_key(coord,game.psc)
            game.clans['records'][key]=record(game.psc,coord)
            entry=game.clans['records'][key]
            entry.update(relation=max(-100,min(100,int(game.rwsi))),rank=max(1,min(4,int(game.sr))),
                         merit=int(game.rp),contribution=int(game.rp))
            game.clans['member']=key
    for coord,tribes in game.loc_sys.tiles_col.items():
        for tribe in tribes:
            key=clan_key(coord,tribe['name'])
            if key not in game.clans['records']:
                game.clans['records'][key] = record(tribe['name'],coord)
    return game.clans


def record(name,coord):
    return {'name':name,'coord':list(coord) if coord is not None else None,'relation':0,
            'rank':0,'merit':0,'contribution':0,'cooldowns':{},'duties':0,'donations':0,
            'people':{},'office_cooldowns':{}}


def sync_legacy(game):
    state=game.clans; member=state['records'].get(state['member'])
    game.psc=member['name'] if member else None
    game.rwsi=member['relation'] if member else 0
    game.sr=member['rank'] if member else 0
    game.rp=member['merit'] if member else 0
    game.coins=game.loc_sys.user_coins


def buy_multiplier(game,key):
    state=ensure_clans(game); entry=state['records'].get(key)
    if entry is None: return 1.0
    relation=entry['relation']
    if relation<=-25: return 1.2
    if state['member']==key:
        return .9 if relation>=60 else .95 if relation>=25 else 1.0
    return .95 if relation>=60 else 1.0


def perform(game,key,action):
    from field_combat import active
    if active(game): return 'Finish or retreat from the encounter before clan business.'
    from academy import restricted
    if restricted(game) and action != 'diplomacy':
        return 'Complete the academy course before adult clan service or elder training.'
    state=ensure_clans(game)
    if key not in state['records']: return 'Select a clan.'
    entry=state['records'][key]; loc=game.loc_sys; now=loc.economy_time
    member=state['member']==key
    if action=='leave':
        if not member: return 'You are not a member of this clan.'
        district=(getattr(game,'wild',None) or {}).get('districts',{}).get(key,{})
        district.pop('steward',None)
        district.pop('allocation',None)
        district.pop('shares',None)
        entry['relation']=max(-100,entry['relation']-20)
        entry['contribution']=0; entry['rank']=0; entry['former_member']=True; state['member']=None
        sync_legacy(game)
        return 'You left the clan: -20 relations; unspent contribution forfeited.'
    if entry['coord']!=list(game.cur_loc) or loc.cur_col!=entry['name'] or loc.ttt>0:
        return 'Travel to this clan through Location before taking this action.'
    if action=='join':
        if state['member'] is not None: return 'Leave your current clan before applying to another.'
        if entry['relation']<0: return 'The clan distrusts you. Improve relations before applying.'
        native = bool(game.character and game.character['home_clan'] == entry['name'])
        if not native and not entry.get('former_member'):
            host = loc.active_market().population.officeholder('Clan head')
            if host is None:
                return 'Outsider admission needs a living Clan head to sponsor it.'
            if entry['relation'] < 25 or entry['people'].get(host['id'], 0) < 10:
                return 'Outsider admission needs 25 clan relations and 10 personal relations with the Clan head. Bloodline members already belong; newcomers need sponsorship.'
        state['member']=key; entry['rank']=1; sync_legacy(game)
        return 'Accepted as a junior clansman.'
    if action not in ('duty','donate','diplomacy','promote','training'): return 'Unknown clan action.'
    if action in ('duty','promote','training') and not member: return 'This benefit is for clan members.'
    if action=='promote':
        if entry['rank']>=4: return 'You already hold the highest available clan rank.'
        merit,relation,rank=PROMOTIONS[entry['rank']+1]
        if entry['merit']<merit or entry['relation']<relation or rank_of(game.rea)<rank:
            return f'Promotion needs {merit} lifetime merit, {relation} relations, and cultivation Rank {rank}.'
        entry['rank']+=1; sync_legacy(game)
        return f'Promoted to {RANKS[entry["rank"]]}.'
    if now<entry['cooldowns'].get(action,0):
        hours=(entry['cooldowns'][action]-now)/3600
        return f'This action is available again in {hours:.1f} game hours.'
    market=loc.active_market()
    if market is None: return 'No local clan treasury is available.'
    trainer = None
    if action == 'training':
        if hasattr(game,'gu') and now < game.gu.state['strain_until']:
            return 'Recover from vital Gu backlash before elder training.'
        if loc.cur_plc != 'Clan Academy':
            return 'Visit the Clan Academy for elder training.'
        trainer = market.population.officeholder('Academy elder')
        if trainer is None:
            return 'The Academy elder office is vacant; training is unavailable.'
        if entry['people'].get(trainer['id'], 0) <= -25:
            return 'The Academy elder refuses training while personal relations are hostile.'
    seconds=0
    if action=='duty':
        if market.coins<6: return 'The clan treasury cannot pay for a duty yet.'
        market.coins-=6; loc.user_coins+=6
        entry['relation']=min(100,entry['relation']+3)
        entry['merit']+=8; entry['contribution']+=8; entry['duties']+=1
        seconds=6*3600
        message='Duty completed: +6 primeval stones, +8 contribution/merit, +3 relations; 6 hours passed.'
    elif action=='donate':
        name=resource(market.specialty)['item']
        item=next((i for i in game.user_items if i['item']==name),None)
        quantity = 10*unit_scale(market.specialty)
        if item is None or item['amount'] < quantity: return f'Donation needs {quantity:,} units of {name}.'
        # Donated materials are consumed by clan projects, not resold by the merchant.
        item['amount'] -= quantity; entry['relation']=min(100,entry['relation']+3); entry['donations']+=1
        if member: entry['contribution']+=5; entry['merit']+=5
        message=f'Donated {quantity:,} material units to clan projects: +3 relations'+ (' and +5 contribution/merit.' if member else '.')
    elif action=='diplomacy':
        if loc.user_coins<10: return 'A goodwill visit costs 10 primeval stones.'
        loc.user_coins-=10; market.coins+=10
        entry['relation']=min(100,entry['relation']+4); seconds=4*3600
        message='Goodwill visit: -10 primeval stones, +4 relations; 4 hours passed.'
    else:
        if entry['rank']<2 or entry['relation']<15: return 'Training needs senior membership and at least 15 relations.'
        if game.cue >= game.acr:
            return 'Your current aperture wall is fully nurtured. Resolve the breakthrough or aptitude bottleneck before buying more training.'
        if game.aperture['essence'] <= 0:
            return 'Recover primeval essence before guided wall training.'
        trusted = entry['people'].get(trainer['id'], 0) >= 25
        cost = 16 if trusted else 20
        if entry['contribution']<cost or loc.user_coins<10: return f'Training costs {cost} contribution and 10 primeval stones.'
        entry['contribution']-=cost; loc.user_coins-=10; market.coins+=10
        gain=add_progress(game, min((50 if trusted else 40)*rank_of(game.rea),game.aperture['essence']*2))
        game.aperture['essence'] -= gain/2; seconds=8*3600
        message=f'Elder training: +{gain} aperture progress; -{cost} contribution, -10 primeval stones; 8 hours passed.'
    entry['cooldowns'][action]=now+DAY
    sync_legacy(game)
    if seconds:
        from clan_offices import occupied_time
        occupied_time(game,seconds)
    game.refresh_stats()
    return message
