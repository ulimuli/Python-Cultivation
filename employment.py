"""Actual work accrues a claim; finite employer purses settle monthly."""
from currency import money
from cultivation import rank_of
from simulation_schedule import DAY,HOUR,MONTH

WORK_MONTH=30*8*HOUR


def initial():return dict(version=1,job=None,claims={},next_payday=None,last_paid=0,total_paid=0)


def quoted_monthly(game):
    return 1 if not game.aperture['awakened'] else 12*3**(min(5,rank_of(game.rea))-1)


def month_end(game):
    phase=game.hour*HOUR+game.minute*60+game.second
    return game.loc_sys.economy_time+(30-game.day+1)*DAY-phase


def hire(game):
    local=game.loc_sys;tribe=local.active_tribe()
    if local.ttt or local.cur_plc!='Workplace' or not tribe:return 'Blocked: Visit the Workshops to get work.'
    from clans import clan_key
    key=clan_key(local.place_coord,tribe['name']);state=local.employment
    if state['job']:return 'You already have work. Quit the existing job before changing employers.'
    salary=quoted_monthly(game)
    state['job']=dict(employer=key,name='Workshop assistant',monthly=salary,workplace='Workplace')
    state['next_payday']=state['next_payday'] or month_end(game)
    return f'Hired as a workshop assistant: {salary:g} stones for 240 hours, paid at month end according to hours worked.'


def quit_job(game):
    game.loc_sys.employment['job']=None;game.loc_sys.working=False
    return 'Job ended. Earned wages remain payable at month end.'


def can_work(game):
    local=game.loc_sys;job=local.employment['job']
    if not job:return 'Get work at the Workshops before scheduling paid shifts.'
    from clans import clan_key
    tribe=local.active_tribe()
    if tribe is None or clan_key(local.place_coord,tribe['name'])!=job['employer']:
        return 'Return to your employer’s village to work.'
    return None


def accrue(local,seconds):
    job=local.employment['job']
    if not job or seconds<=0:return
    row=local.employment['claims'].setdefault(job['employer'],dict(units=0,seconds=0))
    row['units']+=int(seconds)*int(job['monthly']*1_000_000);row['seconds']+=int(seconds)
    local.ct+=seconds


def settle(game):
    local=game.loc_sys;state=local.employment;due=state['next_payday'];now=local.economy_time
    if due is None or due>now:return
    network=local.caravans;keys=set(state['claims'])&set(network.assignments)
    network.settle_dependencies(keys)
    paid=0
    for key in sorted(keys):
        row=state['claims'][key];market=network.market(key)
        owed=row['units']//WORK_MONTH
        amount=min(owed,max(0,int(round(market.coins*1_000_000))))
        market.coins=money(market.coins-amount/1_000_000)
        local.primeval_stones=money(local.primeval_stones+amount/1_000_000)
        row['units']-=amount*WORK_MONTH;row['seconds']=0;paid+=amount
    state['last_paid']=paid/1_000_000;state['total_paid']=money(state['total_paid']+state['last_paid'])
    local.ct=0
    state['next_payday']=month_end(game)
    if state['next_payday']<=now:state['next_payday']=due+((now-due)//MONTH+1)*MONTH
    network.invalidate_settlements(keys)
    if paid and getattr(game,'output',None) is not None:game.output.insert('end',f'Monthly wages: {paid/1_000_000:g} primeval stones.\n')


def validate(state):
    import math
    assert isinstance(state,dict) and state['version']==1
    assert state['next_payday'] is None or type(state['next_payday']) is int and state['next_payday']>=0
    assert isinstance(state['claims'],dict) and len(state['claims'])<=10000
    for field in ('last_paid','total_paid'):
        assert type(state[field]) in (int,float) and math.isfinite(state[field]) and state[field]>=0
    if state['job']:
        job=state['job'];assert isinstance(job['employer'],str) and job['workplace']=='Workplace'
        assert type(job['monthly']) is int and 0<job['monthly']<=100000
    for key,row in state['claims'].items():
        assert isinstance(key,str)
        assert type(row['units']) is int and row['units']>=0
        assert type(row['seconds']) is int and row['seconds']>=0
