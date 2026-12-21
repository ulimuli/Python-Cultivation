"""Monthly earned NPC income and necessities-first household budgets.

Cash is transferred from funded treasuries/mission escrow, never minted to match
shopping demand. Savings remain in household wallets; arrears are liabilities.
"""
from bisect import bisect_right
from currency import money
from economy import resource
from resident_gu import ResidentGu

_STANDARD_READY=ResidentGu.ready


def initialize(market):
    if market.payroll is None:
        day=market.last_day
        market.payroll=dict(version=1,last_accrual=day,next_payday=(day//30+1)*30,
            earned_units=0,arrears_micros=0,bonus_escrow=0,total_paid=0,last_paid=0,
            actual_workdays=0)


def rate(rank,job):
    if job in ('Child','Retired'):return 0
    if job=='Academy student':return 13_000_000
    if job in ('Clan head','Academy elder'):return 400_000_000
    return (1 if rank==0 else 12*3**(rank-1))*1_000_000


def workforce(market,day):
    pop=market.population;gu=market.resident_gu
    token=pop.revision,gu.availability_revision
    cached=getattr(market,'_payroll_workforce',None)
    if cached is None or cached[0]!=token:
        from economy import _native
        kernel=getattr(_native,'payroll_jobs',None)
        packed=getattr(pop,'_native_workforce_cohorts',None)
        rows=kernel(packed[1],gu.primary) if kernel is not None and packed else NotImplemented
        if rows is NotImplemented:
            rows={}
            cursor=0;bands=gu.primary
            for cohort in pop.cohorts:
                if cohort.status!='Clansman' or not rate(cohort.rank,cohort.job):continue
                # Count intersections with living, fed primary Gu ranges.
                count=cohort.count
                if cohort.rank:
                    while cursor<len(bands) and bands[cursor]['first']+bands[cursor]['count']<=cohort.first:cursor+=1
                    count=0;index=cursor;end=cohort.first+cohort.count
                    while index<len(bands) and bands[index]['first']<end:
                        b=bands[index]
                        if not b['dead'] and b['missed_since'] is None:
                            count+=max(0,min(end,b['first']+b['count'])-max(cohort.first,b['first']))
                        index+=1
                rows[(cohort.rank,cohort.job)]=rows.get((cohort.rank,cohort.job),0)+count
        cached=market._payroll_workforce=(token,rows)
    rows=cached[1]
    totals=getattr(market,'_payroll_totals',None)
    if totals is None or totals[0]!=token:
        totals=market._payroll_totals=(token,sum(rate(rank,job)*count for (rank,job),count in rows.items()),sum(rows.values()))
    units,workers=totals[1:]
    local=getattr(market,'_payroll_local',None)
    if local is not None:
        teams=local.game.teams;key=market._payroll_key
        assigned=teams._assigned_ids(key,day)
        net_token=(token,units,workers,assigned)
        standard=getattr(gu.ready,'__func__',None) is _STANDARD_READY
        net=getattr(market,'_payroll_net',None)
        if standard and net is not None and net[0]==net_token:return net[1]
        for serial in assigned:
            index=bisect_right(pop._starts,serial)-1
            if index<0:continue
            c=pop.cohorts[index]
            if serial>=c.first+c.count or c.status!='Clansman':continue
            if c.rank and not gu.ready(serial):continue
            value=rate(c.rank,c.job)
            if value:units-=value;workers-=1
        result=max(0,units),max(0,workers)
        if standard:market._payroll_net=net_token,result
        return result
    return max(0,units),max(0,workers)


def accrue(market,day,residents=None):
    state=market.payroll
    if state is None or day<=state['last_accrual']:return
    days=day-state['last_accrual'];units,workers=workforce(market,day)
    state['earned_units']+=units*days;state['actual_workdays']+=workers*days
    state['last_accrual']=day


def receive_bonus(market,amount):
    if market.payroll is None:market.population.household_stones=money(market.population.household_stones+amount)
    else:market.payroll['bonus_escrow']=money(market.payroll['bonus_escrow']+amount)


def fulfill_orders(market):
    """Fill signed monthly orders only from actual stock and available savings."""
    if market.monthly_prices is None or not market.household_orders:return
    pop=market.population
    for name,order in tuple(market.household_orders.items()):
        amount=order['quantity']
        if amount<=0:del market.household_orders[name];continue
        if not market.goods[name]['amount'] or pop.household_stones*1_000_000<order['price']:continue
        bought=market.purchase_for_households(name,amount)
        if not bought:continue
        if order['food']:pop.food+=bought
        else:market.household_pantry[name]=market.household_pantry.get(name,0)+bought
        order['quantity']-=bought
        if not order['quantity']:del market.household_orders[name]


def refresh_gu_orders(market,day):
    if market.monthly_prices is None:return
    from monthly_prices import unit
    until=market.payroll['next_payday']
    for name,count in market.pantry_need(day,until_day=until).items():
        missing=max(0,count-market.household_pantry.get(name,0))
        if missing:market.household_orders[name]=dict(quantity=missing,price=unit(market,name,True),food=False)


def validate_orders(orders,goods):
    assert isinstance(orders,dict) and len(orders)<=100
    for name,row in orders.items():
        assert name in goods and isinstance(row,dict)
        assert type(row['quantity']) is int and row['quantity']>0
        assert type(row['price']) is int and row['price']>0
        assert type(row['food']) is bool


def household_market(market,day,residents=None,*,bootstrap=False):
    state=market.payroll;pop=market.population
    if pop is None:return False
    if not bootstrap and day<state['next_payday']:return False
    from monthly_prices import roll
    roll(market,day)
    if not bootstrap:
        owed,carry=divmod(state['earned_units'],30)
        owed+=state['arrears_micros']
        payment=min(owed,max(0,int(round(market.coins*1_000_000))))
        market.coins=money(market.coins-payment/1_000_000)
        bonus=state['bonus_escrow'];state['bonus_escrow']=0
        paid=money(payment/1_000_000+bonus)
        pop.household_stones=money(pop.household_stones+paid)
        state.update(earned_units=carry,arrears_micros=owed-payment,last_paid=paid,
            total_paid=money(state['total_paid']+paid),next_payday=(day//30+1)*30)
        # Share up to a tenth of funded wages after outstanding food orders.
        if payment and pop.cultivators:
            from resident_market import share_pay
            share_pay(market,day,payment)
    market.household_next_trade=state['next_payday']
    # Basic subsistence is normally in kind. Buy real imported rations when the
    # communal granary cannot cover the following month.
    food=resource('Food path')['item'];short=max(0,pop.total*30-pop.food)
    market.household_orders={}
    if short:
        from monthly_prices import unit
        market.household_orders[food]=dict(quantity=short,price=unit(market,food,True),food=True)
    refresh_gu_orders(market,day)
    fulfill_orders(market)
    # Optional tools/household supplies spend at most 80% of the remaining cash.
    reserved=sum(row['quantity']*row['price'] for row in market.household_orders.values())
    budget=max(0,int((pop.household_stones*1_000_000-reserved)*.8))
    market._purchase_budget_micros=budget
    try:
        elapsed=0 if bootstrap else max(0,day-market.household_last_trade)
        for name,count in market.household_demand(residents).items():
            before=pop.household_stones;market.purchase_for_households(name,count*elapsed)
            budget=max(0,budget-int(round((before-pop.household_stones)*1_000_000)))
            market._purchase_budget_micros=budget
    finally:del market._purchase_budget_micros
    market.household_last_trade=day
    return True


def validate(state):
    import math
    if state is None:return
    assert state['version']==1
    for field in ('last_accrual','next_payday','earned_units','arrears_micros','actual_workdays'):
        assert type(state[field]) is int and state[field]>=0
    for field in ('bonus_escrow','last_paid','total_paid'):
        assert type(state[field]) in (int,float) and math.isfinite(state[field]) and state[field]>=0


_NATIVE_LABOR_METHODS=(rate,workforce,accrue)
