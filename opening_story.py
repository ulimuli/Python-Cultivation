"""A bounded first-year campaign for any character, over the real game ledgers.

Chapter references describe inspiration, not Fang Yuan's personal biography.
Three named local contenders have dated assessment records; the world economy,
Gu, travel, tuition and player work still use their existing authoritative rules.
Rendering this ledger never advances or rewards it.
"""
import math
from naming import stable_number
from simulation_schedule import DAY,HOUR
from currency import money

CHAPTERS=(
    (5,'awakening','The flower bank','Your own aptitude is revealed.'),
    (7,'inspection','Look inward','Learn the sea, essence and four mortal stages.'),
    (8,'claim','The Gu room','Choose an actual specimen the clan can provide.'),
    (9,'contenders','Other futures','Meet students with their own advantages.'),
    (10,'refinement','A contest of wills','Balance recovery, time and primeval stones.'),
    (11,'patron','The price of help','Choose whether to accept clan sponsorship.'),
    (12,'market','Know your supplies','Inspect the actual local material market.'),
    (17,'refinement','Your first binding','Persist with refinement or finance a faster attempt.'),
    (19,'vital','Your own foundation','Your first refined Gu becomes vital; no inherited rank-six advantage.'),
    (20,'report','The first assessment','Report at the academy; the first finisher competes for twenty stones.'),
    (21,'standings','Recognition and envy','A prize changes opportunity, not whether your life can continue.'),
    (22,'practice','Control before power','Spend real essence practicing your chosen Gu.'),
    (23,'feeding','The cost of a living Gu','Learn feeding and establish a supply reserve.'),
    (24,'spar','Hands, feet and judgement','Read an opponent in a supervised spar.'),
    (25,'routine','A day worth repeating','Plan study, rest and cultivation.'),
    (26,'nurture','The next contest','Nurture the membrane and compete for middle stage.'),
    (27,'pressure','At the academy gate','Respond to pressure over your allowance.'),
    (28,'livelihood','Your means of support','Keep your Gu alive while pursuing your own ambition.'),
    (39,'caravan','A visitor from elsewhere','Trade uses real village stock and arriving caravans.'),
    (50,'middle','A stronger sea','Report your actual middle-stage breakthrough.'),
    (53,'office','A small position','The leading students compete for class office.'),
    (62,'second','A second commitment','Choose a second real Gu when you can sustain it.'),
    (82,'examination','The year-end trial','Complete the year and its final field assessment.'),
    (88,'service','Beyond the classroom','Graduate into clan service with your existing companions.'),
)
AMBITIONS={'cultivation':'Cultivation','independence':'Independence','influence':'Clan influence'}
ACTIONS={'ambition','report_first','report_middle','sponsor','independent','repay','ledger',
         'pay','challenge','avoid','pause','regroup'}


def state(game):return getattr(game,'academy',{}).get('opening')


def home(game):
    key=game.academy.get('home');network=game.loc_sys.caravans
    from clans import clan_key
    return network._villages.get(key) or next((t for coord,rows in game.loc_sys.tiles_col.items() for t in rows
        if clan_key(coord,t['name'])==key),None)


def initialize(game):
    tribe=game.loc_sys.active_tribe();pop=tribe['market'].population;now=int(game.loc_sys.economy_time)
    rivals=[]
    for cohort in pop.cohorts:
        if cohort.job!='Academy student' or cohort.status!='Clansman':continue
        for serial in range(cohort.first,min(cohort.first+cohort.count,cohort.first+3-len(rivals))):
            aptitude=20+stable_number(f'{pop.seed}:{serial}:aptitude')%80
            funded=bool(stable_number(f'{pop.seed}:{serial}:family')%2)
            hours=max(18,160-aptitude-(28 if funded else 0))
            middle=max(12,math.ceil(100/(8*aptitude/60)))+(0 if funded else 7)
            rivals.append(dict(serial=serial,aptitude=aptitude,funded=funded,
                               first_due=now+hours*HOUR,middle_due=now+middle*DAY))
        if len(rivals)==3:break
    return dict(version=1,ambition=None,rivals=rivals,first_report=None,middle_report=None,
        first=dict(winner=None,paid=0,settled=False),middle=dict(winner=None,paid=0,settled=False),
        funding=None,debt=0,debt_due=None,defaulted=False,debt_warned=False,sponsor=None,
        pressure='waiting',pressure_outcome='',office=None,elected=False,ledger=False,
        history=[],notice='Your family, aptitude and local supplies will shape this academy year.')


def record(game,text):
    s=state(game)
    if s is None:return
    s['notice']=text;s['history'].append(dict(time=int(game.loc_sys.economy_time),text=text))
    s['history']=s['history'][-24:]


def focused_gu(game):
    worms=game.gu.state['worms'];vital=game.gu.state['vital']
    uid=vital if vital in worms else next(iter(worms),None)
    return uid,worms.get(uid)


def food_plan(game,days=7):
    uid,worm=focused_gu(game)
    if worm is None:return None
    spec=game.gu.spec(uid);material=game.gu.food_resource(spec);meal=spec['feeding']
    count=max(1,math.ceil(days*24/meal['interval_hours']))*meal['amount']
    held=game.gu.resource_count(material)
    return dict(name=material['item'],held=held,target=count,missing=max(0,count-held),
                days=held/max(1,meal['amount'])*meal['interval_hours']/24)


def _eligible(game,rival):
    tribe=home(game)
    return bool(tribe and tribe['market'].population.simulation_resident(rival['serial'])
                and tribe['market'].resident_gu.ready(rival['serial']))


def _pay(game,contest,winner,prize):
    s=state(game);result=s[contest]
    if result['settled']:return
    tribe=home(game);market=tribe['market'];paid=min(prize,int(market.primeval_stones))
    market.primeval_stones-=paid
    if winner=='player':game.loc_sys.primeval_stones=money(game.loc_sys.primeval_stones+paid)
    else:
        from payroll import receive_bonus
        receive_bonus(market,paid)
    result.update(winner=winner,paid=paid,settled=True)
    name=game.nm if winner=='player' else market.population.resident(int(winner))['name']
    record(game,f'{name} records the {"refinement" if contest=="first" else "middle-stage"} result first. '
                f'The academy pays {paid} primeval stones from its treasury.')


def next_event(game,end):
    s=state(game)
    if not s or game.academy['status']!='Student':return end
    now=int(game.loc_sys.economy_time);events=[end]
    for key,field in (('first','first_due'),('middle','middle_due')):
        if not s[key]['settled']:events.extend(r[field] for r in s['rivals'] if r[field]>now)
    if not s['elected']:events.append(game.academy['enrolled']+90*DAY)
    if s['pressure']=='waiting':events.append(game.academy['enrolled']+7*DAY)
    if s['debt'] and not s['defaulted']:
        events.append(s['debt_due'])
        if not s.get('debt_warned',False):events.append(s['debt_due']-3*DAY)
    return min((value for value in events if value>now),default=end)


def tick(game):
    s=state(game)
    if not s or game.academy['status']!='Student':return
    now=int(game.loc_sys.economy_time)
    due=[(key,field,prize) for key,field,prize in (('first','first_due',20),('middle','middle_due',30))
         if not s[key]['settled'] and any(r[field]<=now for r in s['rivals'])]
    election=not s['elected'] and now>=game.academy['enrolled']+90*DAY
    if due or election:
        game.loc_sys.caravans.settle_dependencies((game.academy['home'],))
    for key,field,prize in due:
        contenders=sorted((r for r in s['rivals'] if r[field]<=now),key=lambda r:(r[field],r['serial']))
        winner=next((r for r in contenders if _eligible(game,r)),None)
        if winner:_pay(game,key,str(winner['serial']),prize)
    if election:
        candidates=[(r['middle_due'],str(r['serial'])) for r in s['rivals'] if _eligible(game,r)]
        if s['middle_report'] is not None:candidates.append((s['middle_report'],'player'))
        order=[who for _,who in sorted(candidates)]
        position=order.index('player') if 'player' in order else 99
        s.update(elected=True,office='Class monitor' if position==0 else 'Vice-monitor' if position<3 else None)
        record(game,('Elected '+s['office']+'. Your weekly allowance reflects the office.' if s['office']
                     else 'Class offices are settled. Your cultivation, friendships and livelihood remain yours to build.'))
    if s['pressure']=='waiting' and s['first_report'] is not None and now>=game.academy['enrolled']+7*DAY:
        s['pressure']='pending';record(game,'A classmate demands a share of your next allowance. Decide how to answer at the academy.')
    if s['debt'] and not s.get('debt_warned',False) and now>=s['debt_due']-3*DAY:
        s['debt_warned']=True;record(game,'Three days remain before the sponsorship repayment. Keep eight stones available or arrange how to earn them.')
    if s['debt'] and not s['defaulted'] and now>=s['debt_due']:
        s['defaulted']=True
        entry=game.clans['records'].get(game.academy['home'])
        if entry:entry['relation']=max(-100,entry['relation']-5)
        from clans import sync_legacy
        sync_legacy(game)
        record(game,'The sponsorship repayment is overdue. Trust falls once; the outstanding debt can still be repaid.')


def allowance(game):
    s=state(game);office=s.get('office') if s else None
    return 10 if office=='Class monitor' else 5 if office=='Vice-monitor' else 3


def duration(action):return 0 if action in ('ambition','pause') else 15*60 if action.startswith('report') else 8*HOUR if action=='avoid' else HOUR


def destination(action):
    return 'Current location' if action in ('ambition','pause') else 'Clan Hall' if action in ('sponsor','repay','independent') else 'Market Place' if action=='ledger' else 'Home' if action=='avoid' else 'Clan Academy'


def perform(game,action,choice=None):
    s=state(game)
    if s is None:return 'Blocked: This life has no academy opening.'
    if action not in ACTIONS:return 'Blocked: Unknown opening action.'
    if action=='pause':return 'A decision is ready in your Journal.'
    if action=='ambition':
        if choice not in AMBITIONS:return 'Blocked: Choose an ambition.'
        if s['ambition'] is None:s['ambition']=choice;record(game,'Your first ambition: '+AMBITIONS[choice]+'.')
        return s['notice']
    if game.academy['status']!='Student':return 'Blocked: This opportunity belongs to your academy year.'
    local=game.loc_sys;tribe=local.active_tribe()
    if local.ttt or not tribe or tribe is not home(game) or local.cur_plc!=destination(action):
        return 'Blocked: Visit '+destination(action)+' in your home village first.'
    tick(game)
    if action.startswith('report'):
        from academy import context
        ctx,message=context(game)
        if not ctx:return 'Blocked: '+message
        field='first_report' if action=='report_first' else 'middle_report'
        if s[field] is not None:return 'Your result is already recorded.'
        _,worm=focused_gu(game)
        if action=='report_first' and (worm is None or worm['refinement']<100):return 'Blocked: Refine a living Gu first.'
        if action=='report_middle' and game.rea<2:return 'Blocked: Reach middle stage before reporting.'
        s[field]=int(local.economy_time);contest='first' if action=='report_first' else 'middle'
        if not s[contest]['settled']:_pay(game,contest,'player',20 if contest=='first' else 30)
        else:record(game,'Your result is recorded. Another student won the prize; your course continues.')
        entry=game.clans['records'][game.academy['home']];ident=ctx[2]['id']
        entry['people'][ident]=min(100,entry['people'].get(ident,0)+2)
        return s['notice']
    market=tribe['market']
    if action=='regroup':
        from academy import replace_classmates
        message=replace_classmates(game)
        if not game.teams.ready(game.academy['home'])[0]:return 'Blocked: '+message
        record(game,message)
    elif action in ('sponsor','independent'):
        if s['funding'] is not None:return 'Your funding decision is already recorded.'
        host=market.population.officeholder('Treasury steward')
        if action=='sponsor':
            if host is None or market.primeval_stones<6:return 'Blocked: The steward cannot fund this offer now.'
            market.primeval_stones-=6;local.primeval_stones=money(local.primeval_stones+6)
            s.update(funding='sponsor',debt=8,debt_due=int(local.economy_time)+30*DAY,sponsor=host['id'])
            record(game,'Six clan stones advanced. Eight are due to the treasury in thirty days. Keep the repayment in your monthly plan.')
        else:s['funding']='independent';record(game,'You keep your independence. Work, the weekly allowance and assignments must fund your progress.')
    elif action=='repay':
        if not s['debt']:return 'No sponsorship debt remains.'
        if local.primeval_stones<s['debt']:return f'Blocked: Repayment needs {s["debt"]} stones.'
        local.primeval_stones=money(local.primeval_stones-s['debt']);market.primeval_stones+=s['debt'];s['debt']=0
        record(game,'Sponsorship repaid from your own purse. Your future earnings are yours again.')
    elif action=='ledger':s['ledger']=True;record(game,'You compare the real local prices and supplies. Keep a food reserve before spending your remaining stones on cultivation.')
    elif action in ('pay','avoid','challenge'):
        if s['pressure']!='pending':return 'This confrontation is already settled or has not arisen.'
        if action=='pay':
            if local.primeval_stones<1:return 'Blocked: You cannot spare a stone. Challenge the demand or avoid the confrontation.'
            local.primeval_stones=money(local.primeval_stones-1);market.population.household_stones=money(market.population.household_stones+1)
            s.update(pressure='resolved',pressure_outcome='Paid one stone');record(game,'One stone changes hands. You preserve your training time without accepting a continuing levy.')
        elif action=='avoid':s.update(pressure='resolved',pressure_outcome='Avoided the confrontation');record(game,'You lose eight hours taking a quieter route and refuse to make this dispute your priority.')
        else:
            from field_combat import start_spar
            message=start_spar(game)
            if not game.academy['journey']['battle'] or game.academy['journey']['battle']['status']!='active':return 'Blocked: '+message
            rival=next((tribe['market'].population.resident(r['serial']) for r in s['rivals']
                        if tribe['market'].population.simulation_resident(r['serial'])),None)
            if rival:game.academy['journey']['battle']['enemy']=rival['name']
            s['pressure']='challenge';record(game,'Settle the demand in a supervised courtyard bout. The encounter uses your actual Gu and essence.')
    return s['notice']


def spar_finished(game,won):
    s=state(game)
    if s and s['pressure']=='challenge':
        s.update(pressure='resolved',pressure_outcome='Held your ground' if won else 'Withdrew from the challenge')
        record(game,'The allowance dispute is over. '+('Your composure earns respect.' if won else 'You keep your Gu and can rebuild your standing.'))
        entry=game.clans['records'].get(game.academy['home'])
        if entry and won:entry['relation']=min(100,entry['relation']+1)
        from clans import sync_legacy
        sync_legacy(game)


def scene(game):
    """Read-only next decision, ordered like the early academy chapters."""
    s=state(game);school=game.gu.state['school'];a=game.academy
    uid,worm=focused_gu(game)
    from field_combat import active,health,injured
    if active(game):return 'battle'
    if s['ambition'] is None:return 'ambition'
    if a['status']=='Ceremony':return 'awakening'
    if game.missions.active:return 'mission'
    if health(game)<35 or injured(game,a['home']):return 'recover'
    if a['status']!='Student':return 'service'
    if a['lesson']>=7 and not game.teams.ready(a['home'])[0]:return 'group'
    if not a['inspected'] or a['lesson']==0:return 'inspection'
    if not school['claimed']:return 'claim'
    if worm is None:return 'replacement'
    if worm['refinement']<100:return 'refinement'
    if s['first_report'] is None:return 'report'
    if not school['used']:return 'practice'
    if not school['fed']:return 'feeding'
    if not a['journey']['sparred']:return 'spar'
    if s['pressure']=='pending':return 'pressure'
    if a['lesson']<6:return 'nurture'
    if game.rea>=2 and s['middle_report'] is None:return 'middle'
    if a['lesson']<8:return 'field'
    if s['funding'] is None:return 'funding'
    if not s['ledger']:return 'market'
    if s['debt'] and game.loc_sys.economy_time>=s['debt_due']-3*DAY:return 'debt'
    if game.cue>=game.acr:return 'breakthrough'
    if game.loc_sys.economy_time-a['enrolled']>=360*DAY:return 'examination'
    return 'livelihood'


def validate(data,villages):
    s=data['player']['academy'].get('opening')
    if s is None:return
    now=int(data['local']['economy_time']);school=data['player']['academy'];pop=villages[school['home']]['population']
    def integer(value,lo=0,hi=10**30):assert type(value) is int and lo<=value<=hi
    assert s['version']==1 and s['ambition'] in (None,*AMBITIONS)
    assert isinstance(s['rivals'],list) and len(s['rivals'])<=3
    seen=set()
    for rival in s['rivals']:
        integer(rival['serial'],0,pop['next_id']-1);assert rival['serial'] not in seen;seen.add(rival['serial'])
        integer(rival['aptitude'],20,99);assert type(rival['funded']) is bool
        integer(rival['first_due'],school['enrolled'],school['enrolled']+7*DAY)
        integer(rival['middle_due'],school['enrolled'],school['enrolled']+90*DAY)
    for field in ('first_report','middle_report'):
        if s[field] is not None:integer(s[field],school['enrolled'],now)
    for key,maximum in (('first',20),('middle',30)):
        value=s[key];assert type(value['settled']) is bool;integer(value['paid'],0,maximum)
        assert value['winner'] in (None,'player',*(str(serial) for serial in seen))
        assert value['settled']==(value['winner'] is not None)
        if not value['settled']:assert value['paid']==0
        if value['winner']=='player':assert s['first_report' if key=='first' else 'middle_report'] is not None
    assert s['funding'] in (None,'sponsor','independent');integer(s['debt'],0,8)
    if s['debt_due'] is not None:integer(s['debt_due'],school['enrolled'])
    assert not s['debt'] or s['funding']=='sponsor' and s['debt_due'] is not None
    if s['funding']!='sponsor':assert s['debt']==0 and s['debt_due'] is None and s['sponsor'] is None
    else:
        assert isinstance(s['sponsor'],str) and s['sponsor'].startswith(pop['seed']+'/')
        serial=s['sponsor'][len(pop['seed'])+1:]
        assert serial.isdecimal() and str(int(serial))==serial
        integer(int(serial),0,pop['next_id']-1)
    assert s['pressure'] in ('waiting','pending','challenge','resolved')
    assert isinstance(s['pressure_outcome'],str) and len(s['pressure_outcome'])<100
    assert s['office'] in (None,'Class monitor','Vice-monitor')
    for key in ('defaulted','elected','ledger'):assert type(s[key]) is bool
    if s['office'] is not None:assert s['elected'] and s['middle_report'] is not None
    if s['elected']:assert now>=school['enrolled']+90*DAY
    if s['defaulted']:assert s['funding']=='sponsor' and now>=s['debt_due']
    assert type(s.get('debt_warned',False)) is bool
    assert isinstance(s['notice'],str) and len(s['notice'])<=2000
    assert isinstance(s['history'],list) and len(s['history'])<=24
    for row in s['history']:integer(row['time'],0,now);assert isinstance(row['text'],str) and len(row['text'])<=2000
