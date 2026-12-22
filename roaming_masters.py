"""Persistent district actors. Batch uneventful practice and food purchases monthly."""
from types import SimpleNamespace
from random import Random
from aperture import advance
from cultivation import realm, rank_of, cost, breakthrough, natural_limit, GRADE_WEIGHTS
from economy import DAY
from gu import GuNetwork
from gu_catalogue import catalogue
from naming import stable_number
from stat_registry import preview, profile

MONTH = DAY*30
PLANS = {hours: [0]*hours+[2]*(24-hours) for hours in (2,4,6)}


def initialize(actor,seed):
    rank = actor['rank']
    rng = Random(f'talent/{seed}')
    minimum = (20,20,50,60,80)[rank-1]
    pool = range(minimum,100)
    aptitude = rng.choices(pool,weights=[GRADE_WEIGHTS[4-x//20] for x in pool])[0]
    ceiling,stage = natural_limit(aptitude)
    level = 4*(rank-1)+1+rng.randrange(stage+1 if ceiling==rank else 4)
    actor.update(level=level,aptitude=aptitude,cue=0,stones=20*5**(rank-1),
                 age=(17,25,38,57,72)[rank-1]+seed%12,years_gained=0,
                 sea=dict(awakened=True,essence=float(aptitude),reserves={}),
                 cargo=[],rations=60,trip='Field',departure=None,travel_days=0,bounty=0,refining=0,
                 food=90,feed_hours=0,starved=False,hungry=False,hp=100,power=0,goal='Cultivate')
    return actor


def master(actor,month):
    loc = SimpleNamespace(economy_time=month*MONTH,primeval_stones=actor['stones'])
    game = SimpleNamespace(character=dict(aptitude=actor['aptitude']),loc_sys=loc,
                           rea=actor['level'],bls=100,cr=100,cue=actor['cue'],
                           acr=cost(actor['level']),aperture=actor['sea'])
    game.gu = GuNetwork(game)
    return game


def maintain(actor,game):
    if actor['starved']:
        return
    spec = catalogue()['worms'][actor['gu']]
    feeding = spec['feeding']
    meals,actor['feed_hours'] = divmod(actor['feed_hours']+720,feeding['interval_hours'])
    need = meals*feeding['amount']
    missed = max(0,need-actor['food'])
    actor['food'] = max(0,actor['food']-need)
    actor['hungry'] = bool(missed)
    if missed:
        actor['starved'] = (missed-1)*feeding['interval_hours']+actor['feed_hours'] >= feeding['grace_hours']
        return
    equip(actor,game)


def equip(actor,game):
    spec = catalogue()['worms'][actor['gu']]
    if not actor['hungry'] and not actor['starved'] and profile(actor['gu']).activation != 'outside':
        uid = game.gu.acquire(actor['gu'],True)
        game.gu.state['loadout'][spec['slot']] = uid


def replace(actor,game,market,shop):
    # The month's training time pays for subduing the replacement's will.
    from monthly_prices import gu_price
    from math import ceil
    if not shop or game.loc_sys.primeval_stones < 1:
        return 0
    candidates = []
    for ident,count in shop['stock'].items():
        if not count or shop['hungry_since'][ident] is not None:
            continue
        spec = game.gu.data['worms'][ident]
        if spec['rank'] > actor['rank'] or profile(ident).role != 'Attack':
            continue
        food = game.gu.food_resource(spec)['item']
        meals = ceil(720/spec['feeding']['interval_hours'])
        if market.goods.get(food,{}).get('amount',0) < meals:
            continue
        price = ceil(gu_price(market,ident,spec))
        hours = ceil(100/spec['refinement']['progress'])
        energy = hours*game.gu.essence_cost(spec,spec['refinement']['essence'])
        if game.loc_sys.primeval_stones >= price and game.gu.energy() >= energy:
            candidates.append((-spec['rank'],price,ident,energy,hours))
    if not candidates:
        return 0
    _,price,ident,energy,hours = min(candidates)
    game.gu.spend(energy)
    shop['stock'][ident] -= 1
    game.loc_sys.primeval_stones -= price
    market.primeval_stones += price
    actor.update(gu=ident,starved=False,hungry=False,food=0,feed_hours=0)
    return hours


def month_step(actor,month):
    if not actor['alive']:
        return
    if month%12 == 0:
        actor['age'] += 1
        if actor['age'] >= 100+actor['years_gained']:
            actor.update(alive=False,goal='Lifespan ended')
            return
    actor['hp'] = min(100,actor['hp']+50)
    game = master(actor,month)
    wounded = actor['hurt'] > month
    training = actor['refining']+actor['travel_days']*24
    actor.update(refining=0,travel_days=0)
    maintain(actor,game)
    if actor['rations'] < 30:
        actor['hp'] = max(1,actor['hp']-25)
        actor['hurt'] = max(actor['hurt'],month+1)
        wounded = True
    actor['rations'] = max(0,actor['rations']-30)
    hours = {'Wealth':2,'Renown':6,'Survival':4}[actor['motive']]
    if training:
        advance(game,training*3600,[2]*24)
    advance(game,MONTH-training*3600,[2]*24 if wounded else PLANS[hours],training%24)
    goal = 'Recover' if wounded else 'Cultivate'
    if not wounded and game.cue >= game.acr and game.rea < 20:
        goal = breakthrough(game) or 'Advanced to '+realm(game.rea).essence
    if game.rea == 20:
        goal = 'Mortal peak'
    if not wounded:
        if actor['starved']:goal='Seek replacement Gu'
        elif short(actor):goal='Buy supplies'
        elif load(actor)*2>=capacity(actor):goal='Sell loot'
    uids = game.gu.ready_group()
    report = preview(game,uids)
    stats = report['stats']
    expense = stats['upfront']+report['upkeep']+report['strike']
    if wounded or not game.gu.spend(expense):
        stats = preview(game)['stats']
    actor.update(level=game.rea,rank=rank_of(game.rea),cue=game.cue,
                 stones=game.loc_sys.primeval_stones,goal=goal,
                 attack=stats['attack'],defense=stats['defense'],
                 power=int(stats['attack']+.5*stats['defense']))


def validate(actor):
    from math import isfinite
    assert type(actor['level']) is int and 1 <= actor['level'] <= 20
    assert actor['rank'] == rank_of(actor['level'])
    assert actor['departure'] in (None,0,6,12)
    assert actor['trip'] in ('Field','Village road','Village','City road','Returning')
    for key in ('rations','bounty','travel_days','refining'):
        assert type(actor[key]) is int and actor[key]>=0
    assert actor['travel_days'] <= 10 and actor['refining'] <= 100
    from economy import resource
    assert len({i['item'] for i in actor['cargo']})==len(actor['cargo'])
    for item in actor['cargo']:
        assert type(item['amount']) is int and item['amount']>0
        assert item==resource(item['category'],item['rank'],item['rarity'],item['amount'])
    assert load(actor)<=capacity(actor)
    assert type(actor['hp']) is int and 0 <= actor['hp'] <= 100
    assert type(actor['starved']) is bool and type(actor['hungry']) is bool
    assert type(actor['aptitude']) is int and 20 <= actor['aptitude'] <= 99
    for field in ('stones','food','age','years_gained','power','cue','feed_hours'):
        assert isfinite(actor[field]) and actor[field]>=0
    assert actor['cue'] <= cost(actor['level'])+1e-8
    sea = actor['sea']
    assert sea['awakened'] is True and sea['essence'] >= 0
    assert sea['reserves'].keys() <= {realm(i).id for i in range(1,actor['level'])}
    assert all(v>=0 for v in sea['reserves'].values())
    assert sea['essence']+sum(sea['reserves'].values()) <= actor['aptitude']+1e-8


def contest(game,district):
    from field_combat import health, state, now
    month = game.wild['month']
    opponent = district['outsider']
    if not opponent['alive'] or opponent['hurt'] > month or opponent['trip'] != 'Field':
        return 'No healthy rival here.'
    if health(game) <= 35:
        return 'Recover above 35 health before challenging a rival.'
    rival = master(opponent,month)
    equip(opponent,rival)
    healths,rounds = duel(game,rival,opponent['hp'],f"{district['seed']}/{now(game)}")
    opponent['hp'] = healths[1]
    if healths[1] <= 35:
        opponent['hurt'] = month+2
    (state(game) or game.wild).update(hp=healths[0],hp_at=now(game))
    winner = 'Draw'
    if min(healths)<=35 and max(healths)>35:
        won = healths[1]<=35
        transfer = min(opponent['stones'] if won else game.loc_sys.primeval_stones,5*opponent['rank'])
        game.loc_sys.primeval_stones += transfer if won else -transfer
        opponent['stones'] += -transfer if won else transfer
        winner = ('Won ' if won else 'Lost ')+f'{transfer:g} stones'
    return f"{winner} · {rounds} rounds · You {healths[0]} HP · {opponent['name']} {healths[1]} HP"


def capacity(actor):
    return 500*actor['rank']


def load(actor):
    return sum(i['amount'] for i in actor['cargo'])


def collect(actor,path,amount,rank=0,rarity='Common'):
    from economy import resource
    if path == 'Food path' and rank == 0:
        kept = min(amount,60-actor['rations'])
        actor['rations'] += kept
        amount -= kept
    amount = min(amount,capacity(actor)-load(actor))
    if amount <= 0:
        return
    entry = resource(path,rank,rarity,amount)
    for held in actor['cargo']:
        if held['item'] == entry['item']:
            held['amount'] += amount
            return
    actor['cargo'].append(entry)


def feed_target(actor):
    from math import ceil
    feeding = catalogue()['worms'][actor['gu']]['feeding']
    return ceil(720/feeding['interval_hours'])*feeding['amount']


def short(actor):
    return actor['rations'] < 30 or actor['starved'] or actor['food'] < feed_target(actor)


def depart(actor):
    if actor['alive'] and (short(actor) or actor['bounty'] or load(actor)*2>=capacity(actor)):
        # Urgent shortages take priority. Other parties leave in three waves.
        actor['departure'] = 0 if short(actor) else 6*(stable_number(actor['name'])%3)
        if not actor['departure']:
            actor['trip'] = 'Village road'


def shop_visit(actor,month,market,shop,home):
    from economy import resource
    g = master(actor,month)
    wallet = g.loc_sys
    if home:
        paid = min(actor['bounty'],int(market.primeval_stones))
        wallet.primeval_stones += paid
        market.primeval_stones -= paid
        actor['bounty'] -= paid
    sold = 0
    for item in actor['cargo']:
        wallet.primeval_stones,count,_,_ = market.trade(actor['cargo'],wallet.primeval_stones,
                                                       item['item'],item['amount'],False)
        sold += count
    actor['cargo'] = [item for item in actor['cargo'] if item['amount']]
    def buy(item,amount):
        if amount <= 0:
            return 0
        wallet.primeval_stones,count,_,_ = market.trade([],wallet.primeval_stones,item['item'],amount)
        return count
    provisions = buy(resource('Food path'),60-actor['rations'])
    actor['rations'] += provisions
    if actor['starved'] and actor['hurt']<=month:
        actor['refining'] = replace(actor,g,market,shop)
    feed = 0
    if not actor['starved']:
        spec = catalogue()['worms'][actor['gu']]
        from gu_food import buy_meals
        feed = buy_meals(spec,3*feed_target(actor)-actor['food'],buy)
        actor['food'] += feed
    actor['stones'] = wallet.primeval_stones
    place = 'village' if home else 'market city'
    return f"{actor['name']} at {place} · sold {sold}, bought {provisions} rations and {feed} Gu feed."


TRIP_DAYS = sorted({wave+offset for wave in (0,6,12) for offset in (0,2,4,7,10)})


def visits(game,day):
    # Checkpoints split journeys at the same boundaries in realtime and skips.
    world = game.wild
    network = game.loc_sys.caravans
    start = world['month']*30
    if not start:
        return
    for checkpoint in TRIP_DAYS:
        if not world['trip_day'] < start+checkpoint <= day:
            continue
        for key,d in sorted(world['districts'].items()):
            hub = network.assignments.get(key,key)
            if checkpoint==7 and hub!=key:
                from resident_market import arrivals
                arrivals(game,key,hub,(start+checkpoint)*DAY)
            for actor in (d['captain'],d['outsider']):
                if not actor['alive'] or actor['departure'] is None:
                    continue
                offset = checkpoint-actor['departure']
                trip = actor['trip']
                if offset == 0:
                    actor['trip'] = 'Village road'
                    continue
                if offset==4 and trip=='Village':
                    if hub != key and (actor['cargo'] or short(actor)):
                        actor['trip'] = 'City road'
                    else:
                        actor.update(trip='Returning',travel_days=7)
                elif (offset==2 and trip=='Village road') or (offset==7 and trip=='City road'):
                    destination = key if offset==2 else hub
                    network.settle_dependencies([destination])
                    note = shop_visit(actor,world['month'],network.market(destination),
                                      game.gu.state['markets'].get(destination),offset==2)
                    network.invalidate_settlements([destination])
                    d['report'] = (d['report']+[note])[-6:]
                    actor.update(trip='Village' if offset==2 else 'Returning',travel_days=offset if offset==2 else 10)
                elif offset>=7 and trip=='Returning' and actor['travel_days']<=offset:
                    actor.update(trip='Field',departure=None)
        world['trip_day'] = start+checkpoint



def duel(game,rival,rival_hp,seed):
    from stat_registry import matchup
    from field_combat import health
    sides = (game,rival)
    healths = [health(game),rival_hp]
    groups = [side.gu.ready_group() for side in sides]
    progress = [0.0,0.0]
    for turn in range(12):
        stats,counts = [],[]
        for i,side in enumerate(sides):
            report = preview(side,groups[i])
            s = report['stats']
            from stat_registry import round_terms
            count,progress[i],expense=round_terms(report,progress[i],turn==0)
            if not side.gu.spend(expense):
                groups[i] = []
                s = preview(side)['stats']
                count = 1
            stats.append(s)
            counts.append(count)
        # Both commit essence. Resolve faster techniques first so a stopped
        # spar cannot deliver a second knockout after the safety threshold.
        def initiative(i):
            s = stats[i]
            return (s['speed']*s['tempo'] + .5*s['stage'] +
                    2*s['rank'] +
                    stable_number(f'{seed}/{turn}/initiative/{i}')%400/100)
        for i in sorted(range(2),key=initiative,reverse=True):
            if min(healths)<=35:
                break
            attack = matchup(stats[i],stats[1-i])
            hits = sum(stable_number(f'{seed}/{turn}/{i}/{j}')%100 < attack['hit']
                       for j in range(counts[i]))
            healths[1-i] = max(1,healths[1-i]-attack['damage']*hits)
        if min(healths) <= 35:
            break
    return healths,turn+1
