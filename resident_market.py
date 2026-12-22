"""Private purchases supplement village-issued Gu. All dates in world seconds."""
from math import ceil
from currency import money
from cultivation import pressure, rank_of, stage_of
from economy import DAY, resource
from gu_catalogue import catalogue
from monthly_prices import gu_price
from stat_registry import profile

MONTH = 30*DAY
RATION = resource('Food path')['item']


def available(pop):
    orders = pop.gu.market.household_orders or {}
    return max(0,money(pop.household_stones-sum(o['quantity']*o['price'] for o in orders.values())/1e6))


def transfer(pop,row,amount):
    paid = min(available(pop),money(amount))
    pop.household_stones = money(pop.household_stones-paid)
    row['wallet'] = money(row['wallet']+paid)
    return paid


def buy(row,market,name,count):
    if count<=0:
        return 0
    row['wallet'],n,_,_ = market.trade([],row['wallet'],name,count)
    return n


def food(spec):
    return resource(spec['path'],spec['rank'])['item']


def feed(row,now):
    ident = row['private']
    if not ident:
        return
    terms = catalogue()['worms'][ident]['feeding']
    interval = terms['interval_hours']*3600
    due = (now-row['next_meal'])//interval+1
    if due<=0:
        return
    meals = min(due,row['feed']//terms['amount'])
    row['feed'] -= meals*terms['amount']
    row['next_meal'] += meals*interval
    if now-row['next_meal'] >= terms['grace_hours']*3600:
        row.update(private='',feed=0,next_meal=0)


def sell_gu(row,market,shop,now):
    ident = row['private']
    if not ident or row['next_meal']<=now:
        return False
    spec = catalogue()['worms'][ident]
    if not getattr(market,'market_city',False) and spec['path']!=market.specialty:
        return False
    bid = gu_price(market,ident,spec)//2
    if bid<=0 or bid>market.primeval_stones:
        return False
    if row['feed']:
        item = resource(spec['path'],spec['rank'],amount=row['feed'])
        row['wallet'],n,_,_ = market.trade([item],row['wallet'],item['item'],row['feed'],False)
        row['feed'] -= n
        if row['feed']:
            return False
    market.primeval_stones = money(market.primeval_stones-bid)
    row.update(wallet=money(row['wallet']+bid),private='',next_meal=0)
    if not shop['stock'][ident]:
        shop['feeding_clock'][ident] = now
        shop['hungry_since'][ident] = None
    shop['stock'][ident] += 1
    return True


def visit(row,market,shop,g,now,student=False,stocked=None):
    """Plan a month's upkeep before committing to a single non-vital combat Gu."""
    feed(row,now)
    row['rations'] += buy(row,market,RATION,10-row['rations'])
    if not shop or student:
        return
    worms = catalogue()['worms']
    current = row['private']
    rank = rank_of(row['level'])
    if current:
        spec = worms[current]
        terms = spec['feeding']
        need = ceil(720/terms['interval_hours'])*terms['amount']
        from gu_food import buy_meals
        row['feed'] += buy_meals(spec,need-row['feed'],lambda item,n:buy(row,market,item['item'],n))
        feed(row,now)
        if row['feed'] < need or row['retired']:
            sell_gu(row,market,shop,now)
            return
        if spec['rank']>=rank:
            return
    reserve = pressure(row['level'])[1]
    if row['retired'] or row['wallet']<=reserve or row['rations']<10:
        return
    options = []
    if stocked is None:
        stocked = shop['stock']
    for ident in stocked:
        n = shop['stock'][ident]
        if not n or shop['hungry_since'][ident] is not None:
            continue
        spec = worms[ident]
        if spec['rank']>rank or current and spec['rank']<=worms[current]['rank']:
            continue
        role = profile(ident).role
        if role not in ('Attack','Defense') or profile(ident).activation=='outside':
            continue
        price = ceil(gu_price(market,ident,spec))
        if price>row['wallet']-reserve:
            continue
        terms = spec['feeding']
        need = ceil(720/terms['interval_hours'])*terms['amount']
        name = food(spec)
        if market.goods.get(name,{}).get('amount',0)<need:
            continue
        total = price+market.quote(name,need,True)/1e6
        if total>row['wallet']-reserve:
            continue
        refine = spec['refinement']
        hours = ceil(100/(refine['progress']*(1+.15*stage_of(row['level']))))
        energy = hours*g.gu.essence_cost(spec,refine['essence'])
        if energy<=g.gu.energy():
            preferred = 'Defense' if row['motive']=='Survival' else 'Attack'
            options.append((-spec['rank'],role!=preferred,total,ident,price,need,energy,hours))
    if not options:
        return
    _,_,_,ident,price,need,energy,hours = min(options)
    if current and not sell_gu(row,market,shop,now):
        return
    if not g.gu.spend(energy):
        return
    shop['stock'][ident] -= 1
    market.primeval_stones = money(market.primeval_stones+price)
    row['wallet'] = money(row['wallet']-price)
    spec = worms[ident]
    row.update(private=ident,feed=buy(row,market,food(spec),need),
               next_meal=now+spec['feeding']['interval_hours']*3600,refined=now+hours*3600)


def arrivals(game,key,hub,now):
    from resident_life import practice,sell
    network = game.loc_sys.caravans
    pop = network.market(key).population
    travellers = [r for r in pop.cultivators.values() if r['trip']==now]
    if not travellers:
        return
    network.settle_dependencies([hub])
    market = network.market(hub)
    for row in travellers:
        sell(market,row)
        g = practice(row,now,resting=True)
        visit(row,market,game.gu.state['markets'].get(hub),g,now)
        row.update(trip=0)
    network.invalidate_settlements([hub])


def gather(market):
    # A keeper working by hand yields at most one common unit per field day,
    # against twelve with a fed Gu. Never touch the next month's subsistence.
    pop = market.population
    if pop.unfed or pop.food<=pop.total*30 or pop.working_jobs(minimum_rank=1,fed_only=True).get('Resource keeper'):
        return 0
    idle = pop.working_jobs(minimum_rank=1).get('Resource keeper',0)
    if not idle:
        return 0
    item = resource(market.specialty,1)
    stock = market.goods[item['item']]
    units = min(idle*15,pop.food-pop.total*30,max(0,market.capacity-stock['amount']))
    if units:
        pop.food -= units
        stock['amount'] += units
        market.record_gu_growth(item,units)
    return units


def share_pay(market,day,payment):
    from payroll import rate
    pop = market.population
    budget = min(payment//10,round(available(pop)*1e6))
    if not budget:
        return
    eligible = []
    total = 0
    local = getattr(market,'_payroll_local',None)
    absent = local.game.teams._assigned_ids(market._payroll_key,day) if local else ()
    for k,row in pop.cultivators.items():
        serial = int(k)
        if serial in absent or row['retired']:
            continue
        p = pop.simulation_resident(serial)
        if p and p['status']=='Clansman':
            # Kin share a subsistence allowance even after a primary Gu dies.
            # This divides funded pay only and never adds days to payroll.
            weight = rate(p['rank'] if pop.gu.ready(serial) else 0,p['job'])//2
            eligible.append((row,weight))
            total += weight
    if not total:
        return
    paid = 0
    for row,weight in eligible:
        share = min(weight,budget*weight//total)
        paid += share
        row['wallet'] = money(row['wallet']+share/1e6)
        row['earned'] = money(row['earned']+share/1e6)
    pop.household_stones = money(pop.household_stones-paid/1e6)
