"""Ordinary Gu Masters, keyed by their existing village serials.

Untouched residents have reproducible starting traits and a practice schedule.
An actual assignment or training review materializes a personal ledger. Reading
the browser never spends money, changes rank or allocates persistent records.
"""
from bisect import bisect_right
from copy import deepcopy
from math import isfinite
from random import Random

from aperture import advance
from cultivation import GRADE_WEIGHTS, STAGES, barrier, breakthrough, cost, grade, natural_limit, pressure, rank_of, realm
from currency import money
from economy import resource
from naming import stable_number
from roaming_masters import master, PLANS
from simulation_schedule import DAY
from stat_registry import preview
import resident_market as trade

MOTIVES = ('Wealth','Survival','Advancement')
HOURS = dict(zip(MOTIVES,(2,4,6)))


def initial(pop,person):
    serial,rank = person['serial'],person['rank']
    rng = Random(f'{pop.seed}/resident/{serial}')
    pool = range((20,20,50,60,80)[rank-1],100)
    aptitude = rng.choices(pool,weights=[GRADE_WEIGHTS[4-x//20] for x in pool])[0]
    ceiling,stage = natural_limit(aptitude)
    born = pop.cohorts[bisect_right(pop._starts,serial)-1].born
    start = max(0,born+15*360)
    stage = rng.randrange(stage+1 if ceiling==rank else 4) if born < -15*360 else 0
    return dict(serial=serial,aptitude=aptitude,level=4*(rank-1)+1+stage,motive=rng.choice(MOTIVES),
                sea=dict(awakened=True,essence=float(aptitude),reserves={}),cue=0,
                at=start*DAY,hurt=0,completed=0,failed=0,earned=0,merit=0,spent=0,
                role='Reserve',cargo=[],sales=0,return_at=0,wallet=0,rations=0,private='',
                feed=0,next_meal=0,refined=0,trip=0,home_at=0,retired=False)


def practice(row,now, *, resting=False):
    """No training while injured, on assignment, or during a food shortage."""
    trade.feed(row,now)
    start = row['at']
    g = master(dict(row,stones=0),0)
    g.loc_sys.economy_time = now
    if start >= now:
        return g
    rest = now if resting else min(now,max(start,row['hurt'],row['home_at'],row['refined']))
    if rest > start:
        advance(g,rest-start,[2]*24)
    if now > rest:
        advance(g,now-rest,PLANS[HOURS[row['motive']]],(rest%DAY)/3600)
    row.update(at=now,cue=g.cue)
    return g


def get(pop,person,*,save):
    key = str(person['serial'])
    row = pop.cultivators.get(key)
    if row is None:
        row = initial(pop,person)
        if save:
            pop.cultivators[key] = row
    return row if save else deepcopy(row)


def equip(g,person,row):
    # Project actual equipped resident template slots onto the common combat
    # profiles. This temporary view creates no transferrable shop inventory.
    for gu in person['gu']:
        if gu['hungry'] or gu['rank']>rank_of(g.rea):
            continue
        slot = gu['slot']
        if slot==0:
            if gu['template']!='attack':
                continue
            path = gu['path'].removesuffix(' path').lower().replace(' ','_')
            suffix = '' if gu['rarity']=='Common' else '_'+gu['rarity'].lower()
            ident = f"local_{path}_{gu['rank']}{suffix}"
        else:
            ident = 'jade_skin' if slot==1 else 'flowing_step'
        uid = g.gu.acquire(ident,True)
        g.gu.state['worms'][uid]['rank'] = gu['rank']
        g.gu.state['loadout'][('attack','defense','support')[slot]] = uid
    if row['private'] and row['next_meal']>g.loc_sys.economy_time>=row['refined']:
        ident = row['private']
        slot = g.gu.data['worms'][ident]['slot']
        old = g.gu.state['loadout'][slot]
        uid = g.gu.acquire(ident,True)
        g.gu.state['loadout'][slot] = uid
        if uid not in g.gu.ready_group():
            g.gu.state['loadout'][slot] = old
    return preview(g,g.gu.ready_group())


def describe(pop,person,now):
    row = get(pop,person,save=False)
    g = practice(row,now,resting=bool(pop.unfed))
    reserved = sum(order['quantity']*order['price'] for order in
                   (pop.gu.market.household_orders or {}).values())/1_000_000 if getattr(pop,'gu',None) else 0
    g.loc_sys.primeval_stones = row["wallet"]+max(0,pop.household_stones-reserved)
    stats = equip(g,person,row)['stats']
    stage = realm(g.rea)
    if row['retired']:
        goal = 'Retired from field duty'
    elif row['home_at']>now:
        goal = 'Travelling to market city' if row['trip'] else 'Returning from market city'
    elif row['return_at']>now:
        goal = 'Bringing loot home'
    elif row['hurt']>now:
        goal = f"Recover for {(row['hurt']-now)/3600:.0f} h"
    elif pop.unfed:
        goal = 'Find provisions'
    elif not any(w['slot']==0 and not w['hungry'] for w in person['gu']):
        goal = 'Restore primary Gu'
    elif g.rea==20:
        goal = 'Mortal peak'
    elif g.cue>=g.acr:
        goal = barrier(g) or 'Attempt breakthrough'
    else:
        goal = f"Practice {HOURS[row['motive']]} h/day"
    return (f"{STAGES[stage.stage]} · {stage.essence} · {grade(row['aptitude'])} {row['aptitude']}% · "
            f"Wall {g.cue:.1f}/{g.acr} · Essence {g.gu.energy():.1f} usable\n"
            f"Attack {stats['attack']:g} · Defense {stats['defense']:g} · Control {stats['load']}/{stats['capacity']} · "
            f"{row['motive']} · {goal}\n"
            f"{row['role']} · {row['completed']} completed, {row['failed']} failed · Merit {row['merit']} · "
            f"Earned {row['earned']:g} stones · Sold {row['sales']:g} · Breakthroughs spent {row['spent']:g}\n"
            f"Wallet {row['wallet']:g} · Road rations {row['rations']} · Loot {sum(i['amount'] for i in row['cargo'])} · "
            f"Personal Gu {g.gu.data['worms'].get(row['private'],{}).get('name','none')} · Feed {row['feed']}")


def report(market,members,success,reward,merit,at,role_map,start,*,bonus=False):
    pop = market.population
    if not members:
        return
    share,remainder = divmod(int(reward*1_000_000),len(members))
    for index,serial in enumerate(members):
        p = pop.simulation_resident(serial)
        if not p or not p['rank']:
            continue
        row = get(pop,p,save=True)
        practice(row,start,resting=bool(pop.unfed))
        practice(row,at,resting=True)
        row['return_at'] = 0
        row['role'] = role_map.get(str(serial),'Member')
        row['completed' if success else 'failed'] += 1
        if success:
            row['merit'] += merit
            wage = (share+(index<remainder))/1_000_000
            if bonus and market.payroll is not None:
                paid = min(wage,market.payroll['bonus_escrow'])
                market.payroll['bonus_escrow'] = money(market.payroll['bonus_escrow']-paid)
                row['wallet'] = money(row['wallet']+paid)
            else:
                paid = trade.transfer(pop,row,wage)
            row['earned'] = money(row['earned']+paid)
        sell(market,row)


def sell(market,row):
    for item in row['cargo']:
        wallet,n,total,_ = market.trade(row['cargo'],row['wallet'],
                                        item['item'],item['amount'],False)
        if n:
            row['wallet'] = wallet
            row['sales'] = money(row['sales']+total)
    row['cargo'] = [item for item in row['cargo'] if item['amount']]


def patrol(game,task):
    """Resolve a district patrol once, at the work site, before its report."""
    from animals import ANIMALS
    from wilderness import reduce_pack
    key = task['offer']['clan']
    district = game.wild['districts'][key]
    pop = game.loc_sys.caravans.market(key).population
    ident = district['bounty']
    if not ident or not district['packs'][ident]['count']:
        return True
    pack = district['packs'][ident]
    beast = ANIMALS[ident]
    now = task['work_end']
    party = []
    for serial in task['members']:
        person = pop.resident(serial)
        if not person or not person['rank'] or not pop.gu.ready(serial):
            continue
        row = get(pop,person,save=True)
        if row['hurt']>now:
            continue
        practice(row,task['start_at'],resting=bool(pop.unfed))
        g = practice(row,now,resting=True)
        plan = equip(g,person,row)
        stats = plan['stats']
        if not g.gu.spend(stats['upfront']+plan['upkeep']+plan['strike']):
            stats = preview(g)['stats']
        party.append((row,stats))
    if len(party)<3:
        return False
    from stat_registry import matchup
    enemy = dict(attack=beast.power*pack['rank']**2,accuracy=90,defense=beast.hp if beast.trait=='armored' else 0,evasion=5)
    damage = sum(matchup(s,enemy)['damage'] for _,s in party)
    roll = stable_number(f"{task['group']}/{now}/{ident}")
    target,stats = party[roll%len(party)]
    incoming = matchup(enemy,stats)
    if incoming['damage']>=12 and (roll//10)%100<incoming['hit']:
        target['hurt'] = now+min(72,incoming['damage'])*3600
        pop.recovery[target['serial']] = target['hurt']
        game.teams._workforce_generation += 1
    if damage < beast.hp*pack['rank']:
        return False
    count = reduce_pack(pack,min(len(party),damage//max(1,beast.hp*pack['rank'])))
    for row,_ in party[:count]:
        row['return_at'] = task['return_at']
        for path,quantity in beast.drops(1):
            item = resource(path,amount=quantity)
            existing = next((x for x in row['cargo'] if x['item']==item['item']),None)
            if existing is None:
                row['cargo'].append(item)
            else:
                existing['amount'] += quantity
    return True



def apply_ranks(pop,changes):
    """Split only the affected serials, rebuilding the population index once."""
    if not changes:
        return
    from population import Cohort
    ids = sorted(changes)
    rows = []
    pos = 0
    for c in pop.cohorts:
        end = c.first+c.count
        if pos==len(ids) or ids[pos]>=end:
            rows.append(c)
            continue
        cursor = c.first
        while pos<len(ids) and ids[pos]<end:
            serial = ids[pos]
            if serial<cursor:
                raise ValueError('Unknown resident promotion')
            if cursor<serial:
                rows.append(Cohort(cursor,serial-cursor,c.born,c.status,c.job,c.rank))
            rows.append(Cohort(serial,1,c.born,c.status,c.job,changes[serial]))
            cursor = serial+1
            pos += 1
        if cursor<end:
            rows.append(Cohort(cursor,end-cursor,c.born,c.status,c.job,c.rank))
        rows[-1].mortality = c.mortality
    if pos!=len(ids):
        raise ValueError('Promotion outside the village')
    pop.cohorts = rows
    pop._index()


def reconcile(pop):
    # The demographic sweep may promote whole ranges. Named careers must pass
    # their own wall and cannot also receive the statistical age promotion.
    changes = {}
    for key,row in list(pop.cultivators.items()):
        person = pop.simulation_resident(int(key))
        if not person or not person['rank']:
            pop.household_stones = money(pop.household_stones+row['wallet'])
            del pop.cultivators[key]
            pop.recovery.pop(int(key),None)
        elif person['rank']!=rank_of(row['level']):
            changes[int(key)] = rank_of(row['level'])
    apply_ranks(pop,changes)


def review_village(game,key,month):
    """Quarterly reviews spread over three months plus a rotating local pupil."""
    market = game.loc_sys.caravans.market(key)
    pop = market.population
    if not pop.total:
        return
    now = month*30*DAY
    trade.gather(market)
    pop.recovery = {i:t for i,t in pop.recovery.items() if t>now-DAY}
    village = game.teams.villages.get(key,{})
    from teams import task_member_ids
    away = set(task_member_ids(village.get('tasks',{})))
    away.update(s['leader'] for s in game.loc_sys.caravans.source_shipments(key))
    mission = game.missions.active
    if mission and mission.get('clan')==key:
        away.update(mission.get('team',()))
    # Sample actual IDs by weight without enumerating the entire settlement.
    roll = stable_number(f'{pop.seed}/pupil/{month}')
    for i in range(8):
        offset = (roll+i*104729)%pop.total
        index = bisect_right(pop._ends,offset)
        c = pop.cohorts[index]
        if c.rank:
            serial = c.first+offset-(pop._ends[index-1] if index else 0)
            get(pop,pop.simulation_resident(serial),save=True)
            break
    from resident_market import visit
    from clan_offices import BY_ROLE
    if game.teams.player and game.teams.player['clan']==key:
        away.update(game.teams.player['members'])
    network = game.loc_sys.caravans
    changes = {}
    shop = game.gu.state['markets'].get(key)
    stocked = {i:None for i,n in shop['stock'].items() if n} if shop and pop.cultivators else {}
    for k,row in pop.cultivators.items():
        serial = int(k)
        if serial in away or row['at']>now:
            continue
        trade.feed(row,now)
        if row['hurt']>now or row['home_at']>now or row['return_at']:
            continue
        person = pop.simulation_resident(serial)
        if not person:
            continue
        student = person['job']=='Academy student'
        free = not student and person['job'] not in BY_ROLE
        if free and person['age']>=80 and row['motive']=='Survival':
            row['retired'] = True
        if row['cargo']:
            sell(market,row)
        if free and row['cargo'] and not row['wallet'] and row['rations']<10:
            # Front road supplies only from household savings above signed orders.
            trade.transfer(pop,row,market.quote(trade.RATION,10-row['rations'],True)/1e6)
        if row['wallet'] and row['rations']<10:
            row['rations'] += trade.buy(row,market,trade.RATION,10-row['rations'])
        old = row['private']
        if old or (stocked and not student and row['rations']==10 and row['wallet']>=1):
            g = practice(row,now,resting=bool(pop.unfed))
            visit(row,market,shop,g,now,student,stocked)
            if old and old!=row['private']:
                stocked[old] = None
        if (free and not row['retired'] and row['rations']>=10 and row['refined']<=now
                and (row['cargo'] or row['private'] and not row['feed'] or
                     not row['private'] and row['wallet']>=100 and (serial+1)%3==month%3)
                and network.assignments.get(key,key)!=key):
            row.update(trip=now+7*DAY,home_at=now+10*DAY,rations=row['rations']-10)
        until = max(row['home_at'],row['refined'],10**15 if row['retired'] else 0)
        if until>now and pop.recovery.get(serial,0)!=until:
            pop.recovery[serial] = until
            game.teams._workforce_generation += 1
    # Favour earned merit, then a stable personal ID when funds are scarce.
    due = [(int(k),row) for k,row in pop.cultivators.items() if int(k)%3==month%3]
    for serial,row in sorted(due,key=lambda pair:(-pair[1]['merit'],pair[0])):
        if serial in away or row['at']>now or row['home_at']>now or row['refined']>now:
            continue
        g = practice(row,now,resting=bool(pop.unfed))
        if row['cargo'] and not row['return_at']:
            sell(market,row)
        if g.cue<g.acr or g.rea==20 or row['hurt']>now or pop.unfed:
            continue
        energy,price = pressure(g.rea)
        if price:
            # A household cannot divert funds already committed to provisions.
            reserved = sum(order['quantity']*order['price'] for order in
                           (market.household_orders or {}).values())/1_000_000
            g.loc_sys.primeval_stones = row["wallet"]+max(0,pop.household_stones-reserved)
        if breakthrough(g) is not None:
            continue
        row.update(cue=g.cue,level=g.rea)
        if price:
            row['spent'] += price
            own = min(row['wallet'],price)
            row['wallet'] = money(row['wallet']-own)
            pop.household_stones = money(pop.household_stones-(price-own))
            changes[serial] = rank_of(g.rea)
    apply_ranks(pop,changes)
    if changes:
        market.resident_gu.reconcile()


def restore(pop,rows):
    if type(rows) is not dict or len(rows)>pop.total:
        raise ValueError('Invalid resident careers')
    for key,row in rows.items():
        assert isinstance(key,str) and str(int(key))==key and type(row) is dict
        person = pop.simulation_resident(int(key))
        assert type(row['serial']) is int and row['serial']==int(key)
        assert person and person['rank'] and person['rank']==rank_of(row['level'])
        assert type(row['level']) is int and type(row['aptitude']) is int and 20<=row['aptitude']<=99
        assert row['motive'] in MOTIVES and isinstance(row['role'],str)
        for field in ('at','hurt','completed','failed','merit','spent','return_at'):
            assert type(row[field]) is int and row[field]>=0
        for field in ('cue','earned','sales','wallet'):
            assert type(row[field]) in (int,float) and isfinite(row[field]) and row[field]>=0
        for field in ('rations','feed','next_meal','refined','trip','home_at'):
            assert type(row[field]) is int and row[field]>=0
        assert type(row['retired']) is bool and row['trip']<=row['home_at']
        assert row['rations']<=10
        assert row['private'] in trade.catalogue()['worms'] if row['private'] else row['private']=='' and not row['feed']
        assert row['cue']<=cost(row['level'])+1e-8
        sea = row['sea']
        assert sea['awakened'] is True and sea['essence']>=0
        assert sea['reserves'].keys() <= {realm(i).id for i in range(1,row['level'])}
        assert all(v>=0 for v in sea['reserves'].values())
        assert sea['essence']+sum(sea['reserves'].values()) <= row['aptitude']+1e-8
        assert isinstance(row['cargo'],list) and len(row['cargo'])<=16
        for item in row['cargo']:
            assert type(item['amount']) is int and item['amount']>0
            assert item==resource(item['category'],amount=item['amount'])
    pop.cultivators = deepcopy(rows)
    pop.recovery = {}
    for i,row in rows.items():
        until = max(row['hurt'],row['home_at'],row['refined'],10**15 if row['retired'] else 0)
        if until and until>pop.day*DAY-DAY:
            pop.recovery[int(i)] = until


def challenge(game,tribe,serial):
    from clans import clan_key
    from clan_offices import occupied_time
    from field_combat import active, health, state
    from roaming_masters import duel
    loc = game.loc_sys
    if loc.ttt or not any(t is tribe for t in loc.tiles_col.get(game.cur_loc,())):
        return 'Visit this settlement first.'
    if active(game) or game.missions.active or not game.aperture['awakened'] or health(game)<=35:
        return 'Finish your assignment, awaken and recover above 35 HP before sparring.'
    pop = tribe['market'].population
    person = pop.resident(serial)
    key = clan_key(game.cur_loc,tribe['name'])
    if not person or not person['rank'] or serial in game.teams.busy_ids(key):
        return 'This resident is unavailable, away or recovering.'
    if not pop.gu.ready(serial):
        return 'This resident needs a fed primary Gu first.'
    now = int(loc.economy_time)
    row = get(pop,person,save=True)
    rival = practice(row,now,resting=bool(pop.unfed))
    equip(rival,person,row)
    hp,turns = duel(game,rival,100,f"{person['id']}/{now}")
    (state(game) or game.wild).update(hp=hp[0],hp_at=now)
    row['hurt'] = now+max(1,(100-hp[1])//5)*3600
    pop.recovery[serial] = row['hurt']
    game.teams._workforce_generation += 1
    occupied_time(game,3600)
    game.refresh_stats()
    return f"Spar · {turns} rounds · You {hp[0]} HP · {person['name']} {hp[1]} HP"


def sell_to_convoy(market,home,shipment,now):
    """Offer unsold resident drops to the visiting merchant at local bid prices."""
    pop = market.population
    room = shipment['capacity']-sum(shipment['cargo'].values())
    for key in sorted(pop.cultivators,key=int):
        if room<=0 or shipment['purse']<=0:
            return
        row = pop.cultivators[key]
        if not row['cargo'] or row['hurt']>now or row['home_at']>now or row['return_at']:
            continue
        for item in row['cargo']:
            name = item['item']
            if name not in home.goods or name not in market.goods:
                continue
            bid = round(market.price(name,False)*1_000_000)
            if bid<=0 or home.price(name,False)*1_000_000<=bid:
                continue
            n = min(room,item['amount'],round(shipment['purse']*1_000_000)//bid)
            if n<=0:
                continue
            price = money(n*bid/1_000_000)
            item['amount'] -= n
            room -= n
            shipment['cargo'][name] = shipment['cargo'].get(name,0)+n
            shipment['purse'] = money(shipment['purse']-price)
            shipment['purchase_cost'] = money(shipment['purchase_cost']+price)
            shipment['bought'] += n
            row['sales'] = money(row['sales']+price)
            row['wallet'] = money(row['wallet']+price)
        row['cargo'] = [item for item in row['cargo'] if item['amount']]
