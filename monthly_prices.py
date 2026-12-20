"""Settlement price books fixed for one 30-day month, in integer microstones.

Supply, demand and granaries are sampled at the monthly boundary. Transactions
move real assets immediately, at that month's price. New imported goods use the
same saved monthly demand snapshot and zero opening stock, rather than repricing
the rest of the book during a trade.
"""
from fractions import Fraction


def enabled(market):return market.monthly_prices is not None


def enable(market):
    if market.monthly_prices is None:roll(market,market.last_day,force=True)


def roll(market,day,*,force=False):
    month=int(day)//30;old=market.monthly_prices
    if not force and old is not None and old['month']==month:return False
    pop=market.population;people=pop.total if pop else 3000
    demand=market.demand(30) if pop else {}
    food_target=max(0,people-pop.harvest())*30 if pop else 0
    if pop:food_target=max(food_target,max(0,people*14-pop.food))
    owned=market.resident_gu
    state=dict(version=1,month=month,people=people,capacity=market.capacity,
        city=bool(getattr(market,'market_city',False)),demand=dict(demand),food_target=food_target,
        goods={},gu={},gu_stock={},gu_missing={},ranks={})
    if pop:
        state['ranks']={str(rank):count for rank,count in pop._demographic_ranks.items()}
        state['gu_missing']={'|'.join(map(str,key)):count for key,count in owned.missing_loadouts().items()}
    local=getattr(market,'_payroll_local',None);key=getattr(market,'_payroll_key',None)
    if local is not None:
        record=local.game.gu.state['markets'].get(key)
        if record:
            stock=record['stock']
            state['gu_stock']={ident:stock[ident] for ident in getattr(stock,'active',stock) if stock[ident]}
    market.monthly_prices=state
    from economy import _native
    kernel=getattr(_native,'monthly_price_book',None)
    book=kernel(market,state) if kernel is not None else NotImplemented
    if book is NotImplemented:
        for name,entry in market.goods.items():row(market,name,entry,entry['amount'])
    else:state['goods']=book
    # Published import requests are an information ledger, not delivered goods
    # or a prepaid order. Caravans still have to transport and sell every unit.
    state['import_requests']={name:max(0,max(amount,food_target if name=='Normal Common Food path materials' else 0)
                                     -market.goods.get(name,{}).get('amount',0))
                              for name,amount in demand.items()}
    market._quote_curves.clear()
    return True


def row(market,name,entry=None,opening_stock=0):
    state=market.monthly_prices
    known=state['goods'].get(name)
    if known is not None:return known
    from economy import RARITIES
    entry=market.goods[name] if entry is None else entry
    rank=entry['rank'];rarity=RARITIES.index(entry['rarity'])
    baseline=max(25,state['people']//(10*5**rank))//(1,3,8)[rarity]
    if state['city']:baseline*=3
    demand=state['demand'].get(name,0)
    if name=='Normal Common Food path materials':demand=max(demand,state['food_target'])
    target=min(state['capacity'],max(25,baseline,demand))
    local=9 if entry['category']==market.specialty else 11
    prices=[]
    for buying in (False,True):
        n=int(round(entry['value']*1_000_000))*local*(6 if buying else 4)
        d=50*target;boundary=51*target//40
        floor=max(1,(18*n+1000)//2000)
        raw=n*(3*target-2*max(0,opening_stock))
        prices.append(floor if opening_stock>boundary else max(1,(2*raw+d)//(2*d)))
    known=state['goods'][name]=[prices[0],prices[1],target]
    return known


def unit(market,name,buying,multiplier=1.0):
    value=row(market,name)[1 if buying else 0]
    if buying and multiplier!=1:
        value=max(1,int(Fraction(value)*Fraction(str(multiplier))+Fraction(1,2)))
    return value


def gu_price(market,ident,definition):
    state=market.monthly_prices
    if state is None:return definition['market']['price']
    cache=getattr(market,'_monthly_gu_price_cache',None)
    if cache is None or cache[0] is not state:cache=market._monthly_gu_price_cache=(state,{})
    known=cache[1].get(ident)
    if known is not None:return known
    rank=definition['rank'];rarity=('Common','Uncommon','Rare').index(definition['rarity'])
    buyers=sum(count for r,count in state['ranks'].items() if int(r)>=rank)
    spec='|'.join(map(str,(definition['path'],rank,definition['rarity'])))
    target=max(1,buyers//(100*(1,3,8)[rarity]),state['gu_missing'].get(spec,0))
    stock=state['gu_stock'].get(ident,0)
    # A bounded scarcity premium preserves catalogue rarity while allowing
    # regional caravan margins. All buyers use the same monthly reference.
    factor=max(target*3,min(target*12,target*12-stock*8))
    value=max(1,(definition['market']['price']*factor+target*4)//(target*8))
    cache[1][ident]=value
    return value


def validate(state,goods):
    if state is None:return
    assert state['version']==1 and type(state['month']) is int and state['month']>=0
    assert type(state['people']) is int and state['people']>=0
    assert type(state['capacity']) is int and state['capacity']>=25
    assert type(state['city']) is bool
    assert type(state['food_target']) is int and state['food_target']>=0
    assert isinstance(state['goods'],dict) and set(state['goods'])<=set(goods)
    for value in state['goods'].values():
        assert len(value)==3 and all(type(x) is int and x>0 for x in value)
        assert value[0]<=value[1]
    for field in ('demand','gu_stock','gu_missing','ranks','gu'):
        assert isinstance(state[field],dict) and len(state[field])<=10000
        assert all(isinstance(k,str) and type(v) is int and v>=0 for k,v in state[field].items())
    if 'import_requests' in state:
        assert isinstance(state['import_requests'],dict) and len(state['import_requests'])<=10000
        assert all(name in goods and type(amount) is int and amount>=0 for name,amount in state['import_requests'].items())
