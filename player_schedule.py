"""Player-only event planner. World time and all economic ledgers stay authoritative.

Daily slots are fifteen minutes, but execution jumps between *changes*, arrivals
and order completions. No timer, resident scan or per-minute polling lives here.
"""
from copy import deepcopy
import math

from simulation_schedule import DAY, HOUR

SLOT = 900
ACTIVITIES = {
    'cultivate': ('Nurture aperture', 0, 'Home'),
    'work': ('Work', 1, 'Workplace'),
    'rest': ('Rest / free time', 2, 'Home'),
    'sleep': ('Sleep', 3, 'Home'),
    'meal': ('Meals', 4, 'Home'),
    'academy': ('Academy study', 2, 'Clan Academy'),
    'refine': ('Refine selected Gu', 2, 'Home'),
    'practice': ('Practice selected Gu', 2, 'Home'),
}
PLACES = ('Home', 'Current location', 'Clan Academy', 'Workplace', 'Market Place',
          'Mission Board', 'Clan Hall', 'Clan Treasury', 'Guard Barracks', 'Caravan Hall', 'Local Inn')
OPERATIONS = {'visit', 'academy', 'stone', 'refine', 'upgrade', 'fusion', 'use', 'feed',
              'buy_gu', 'sell_gu', 'office', 'mission', 'mission_accept', 'mission_work',
              'mission_report', 'breakthrough', 'world_step', 'buy_resource', 'rest', 'cultivate','recover','work','clan','hire','quit_job','opening'}
LABELS = {'hire':'Apply for work','quit_job':'Quit job','academy':'Attend lesson', 'stone':'Absorb primeval stone', 'refine':'Refine Gu',
          'upgrade':'Upgrade Gu', 'fusion':'Fuse Gu', 'use':'Practice Gu', 'feed':'Feed Gu',
          'buy_gu':'Obtain Gu', 'sell_gu':'Sell Gu', 'office':'Clan appointment',
          'mission':'Complete local mission', 'mission_accept':'Accept mission',
          'mission_work':'Carry out mission', 'mission_report':'Report mission',
          'breakthrough':'Attempt breakthrough', 'world_step':'World journey',
          'buy_resource':'Buy resources', 'rest':'Rest', 'cultivate':'Nurture aperture','recover':'Recover with group','work':'Workshop shift','clan':'Clan business'}


def validate_order(op,args,place=''):
    assert op in OPERATIONS and isinstance(args,dict) and len(args)<=8
    assert isinstance(place,str) and len(place)<=2000
    assert all(isinstance(k,str) and type(v) in (str,int,float,bool,type(None)) for k,v in args.items())
    for key in ('uid','ident','item','clan','place','action','key'):
        if key in args:assert isinstance(args[key],str) and len(args[key])<=2000
    if op in ('refine','use','upgrade','feed','sell_gu'):assert args.get('uid')
    if op in ('buy_gu','fusion','mission','mission_accept'):assert args.get('ident')
    if op=='opening':
        from opening_story import ACTIONS,AMBITIONS
        assert args.get('action') in ACTIONS
        if args['action']=='ambition':assert args.get('choice') in AMBITIONS
    if op=='world_step':assert args.get('direction') in ('up','down','left','right')
    if op=='buy_resource':
        assert args.get('item') and (args.get('quantity') is None or type(args['quantity']) is int and 0<args['quantity']<=10**9)
        assert type(args.get('budget',0)) in (int,float) and math.isfinite(args.get('budget',0)) and args.get('budget',0)>=0
        assert type(args.get('buying',True)) is bool
    if op=='clan':assert args.get('key') and args.get('action') in ('duty','donate','diplomacy','join','leave','promote','training')
    if op=='office':
        from clan_offices import BY_PLACE
        assert args.get('place') in BY_PLACE and args.get('action') in dict(BY_PLACE[args['place']].actions).values()
    if 'seconds' in args:assert type(args['seconds']) is int and 0<args['seconds']<=7*DAY
    if 'answer' in args:assert args['answer'] is None or isinstance(args['answer'],str) and len(args['answer'])<=40


def action_time(game):
    """An action's validation timestamp; after its work it reads the real clock.

Legacy service transactions validate at their recorded start and commit at the
completion event. This is transaction metadata, never another advancing clock.
    """
    transaction = getattr(game, '_schedule_transaction', None)
    return transaction['start'] if transaction and not transaction['worked'] else game.loc_sys.economy_time


def initial(game, preset=None):
    slots=[]
    for category in game.hours:
        kind=('cultivate','work','rest','sleep','meal')[category] if category>=0 else 'rest'
        slots.extend(dict(kind=kind,place=ACTIVITIES[kind][2]) for _ in range(4))
    state = dict(version=2, enabled=False, paused=False, slots=slots, orders=[], history=[],
                 next_id=1, selected_gu=None, stop_on_block=True, blocked='', home=None,
                 presets={}, months={},month_pattern=[None]*30,activity='', practice_seconds=0, rest_seconds=0)
    if preset: state['slots'] = template(preset)
    return state


def template(name):
    sequence = ([(6,'sleep'),(7,'meal'),(11,'academy'),(12,'meal'),(16,'cultivate'),
                 (18,'rest'),(19,'meal'),(22,'cultivate'),(24,'sleep')] if name=='Academy day' else
                [(6,'sleep'),(7,'meal'),(12,'work'),(13,'meal'),(18,'work'),(19,'meal'),
                 (22,'rest'),(24,'sleep')] if name=='Work day' else
                [(6,'sleep'),(7,'meal'),(12,'cultivate'),(13,'meal'),(18,'cultivate'),
                 (19,'meal'),(22,'rest'),(24,'sleep')])
    slots=[]
    for end, kind in sequence:
        slots.extend(dict(kind=kind,place=ACTIVITIES[kind][2]) for _ in range(end*4-len(slots)))
    return slots


def validate(state):
    if state is None: return
    assert isinstance(state,dict) and state['version']==2
    assert type(state['enabled']) is bool and type(state['paused']) is bool
    assert type(state['stop_on_block']) is bool
    assert len(state['slots'])==96
    for slot in state['slots']:
        assert slot['kind'] in ACTIVITIES and slot['place'] in PLACES
    assert isinstance(state['presets'],dict) and len(state['presets'])<=20
    for name,slots in state['presets'].items():
        assert isinstance(name,str) and 1<=len(name)<=40 and len(slots)==96
        for slot in slots: assert slot['kind'] in ACTIVITIES and slot['place'] in PLACES
    choices={None,'Academy day','Cultivation day','Work day',*state['presets']}
    assert len(state['month_pattern'])==30 and all(name in choices for name in state['month_pattern'])
    assert isinstance(state['months'],dict) and len(state['months'])<=120
    for key,days in state['months'].items():
        assert isinstance(key,str) and key.isdigit() and len(days)==30
        assert all(name in choices for name in days)
    assert isinstance(state['orders'],list) and len(state['orders'])<=100
    assert len({o['id'] for o in state['orders']})==len(state['orders'])
    for order in state['orders']:
        assert order['op'] in OPERATIONS and type(order['id']) is int and order['id']>0
        assert isinstance(order['args'],dict) and isinstance(order['label'],str) and len(order['label'])<=200
        for field in ('not_before','start','finish'):
            value=order.get(field,0)
            assert type(value) in (int,float) and math.isfinite(value) and value>=0
        assert isinstance(order.get('place',''),str) and len(order.get('place',''))<=2000
        validate_order(order['op'],order['args'],order.get('place',''))
        assert order.get('finish',order.get('start',0))>=order.get('start',0)
    assert isinstance(state['history'],list) and len(state['history'])<=20
    for row in state['history']:
        assert isinstance(row,dict) and isinstance(row['label'],str) and len(row['label'])<=200
        assert isinstance(row['result'],str) and len(row['result'])<=4000
        assert type(row['time']) is int and row['time']>=0
    assert state['selected_gu'] is None or isinstance(state['selected_gu'],str)
    for field in ('next_id','practice_seconds','rest_seconds'):
        assert type(state[field]) is int and state[field]>=0
    assert state['next_id']>max((o['id'] for o in state['orders']),default=0)
    assert isinstance(state['blocked'],str) and len(state['blocked'])<=4000
    assert state['home'] is None or (isinstance(state['home'],dict) and
           isinstance(state['home']['name'],str) and len(state['home']['coord'])==2 and
           all(type(v) is int and v>=0 for v in state['home']['coord']))


def blocks(slots):
    result=[]
    for i,slot in enumerate(slots):
        if result and result[-1]['kind']==slot['kind'] and result[-1]['place']==slot['place']:
            result[-1]['end']=i+1
        else: result.append(dict(slot,start=i,end=i+1))
    return result


def warning(slots):
    sleep=sum(s['kind']=='sleep' for s in slots)/4
    meals=sum(s['kind']=='meal' for s in slots)/4
    return '' if sleep>=6 and meals>=2 else 'Assign at least 6 hours of sleep and 2 hours of meals.'


class PlayerSchedule:
    def __init__(self, game): self.game=game

    @property
    def state(self):
        if self.game.daily_schedule is None: self.game.daily_schedule=initial(self.game)
        return self.game.daily_schedule

    @property
    def enabled(self):
        return bool(self.game.daily_schedule and self.game.daily_schedule['enabled'] and
                    not getattr(self.game,'_schedule_suspended',0))

    def enable(self, preset=None):
        s=self.state
        if preset: s['slots']=template(preset)
        s['enabled']=True
        local=self.game.loc_sys
        tribe=local.active_tribe()
        if s['home'] is None and tribe:
            s['home']=dict(coord=list(local.place_coord),name=tribe['name'])
        self.sync_legacy()

    def sync_legacy(self):
        g=self.game
        slots=self.current_slots()
        g.hours=[ACTIVITIES[slots[i*4]['kind']][1] for i in range(24)]
        g._sync_plan_totals()

    def phase(self): return int(self.game.hour*HOUR+self.game.minute*60+self.game.second)

    def configure(self, values, upkeep=None):
        candidate=deepcopy(self.state);candidate.update(deepcopy(values));validate(candidate)
        self.state.update(deepcopy(values));self.state['blocked']=''
        if upkeep:self.game.gu.state.update(upkeep)
        self.sync_legacy()

    def current_slots(self, offset=0):
        g=self.game;s=self.state
        absolute=g.year*360+(g.month-1)*30+g.day-1+offset
        month,day=divmod(absolute,30)
        profile=s['months'].get(str(month),s['month_pattern'])[day]
        if profile is None:return s['slots']
        if profile in s['presets']:return s['presets'][profile]
        cache=self.__dict__.setdefault('_templates',{})
        if profile not in cache:cache[profile]=template(profile)
        return cache[profile]

    def slot(self): return self.current_slots()[self.phase()//SLOT]

    def boundary(self):
        phase=self.phase(); index=phase//SLOT; slots=self.current_slots();slot=slots[index]
        end=index+1
        while end<96 and slots[end]==slot: end+=1
        return self.game.loc_sys.economy_time+end*SLOT-phase

    def queue(self, op, args=None, *, place=None, when='now', label=None):
        if op not in OPERATIONS: raise ValueError('Unknown character order.')
        try:validate_order(op,args or {},place or '')
        except (AssertionError,KeyError,TypeError):return 'Select a valid action and its required target first.'
        self.enable()
        s=self.state
        if len(s['orders'])>=100: return 'The order queue is full (100 orders).'
        now=self.game.loc_sys.economy_time
        due=now if when=='now' else self.boundary()
        if when=='free':
            phase=self.phase(); first=phase//SLOT
            offset=next((j for j in range(96*30) if self.current_slots((first+j)//96)[(first+j)%96]['kind']=='rest'),None)
            if offset is None: return 'Assign some rest / free time before scheduling an errand there.'
            due=now+max(0,offset*SLOT-phase%SLOT)
        order=dict(id=s['next_id'],op=op,args=deepcopy(args or {}),place=place or '',
                   label=str(label or LABELS.get(op,'Visit '+str(place)))[:200],not_before=due,stage='pending')
        s['next_id']+=1
        if s['blocked'] and when=='now' and op in ('rest','stone','feed','buy_resource','recover'):
            s['orders'].insert(0,order)
        else:s['orders'].append(order)
        s['blocked']='';s['paused']=False
        return 'Planned: '+order['label']+'. Open Schedule to manage it.'

    def _tribe(self, order=None):
        local=self.game.loc_sys
        rows=local.ensure_collections()
        name=(order or {}).get('args',{}).get('clan')
        home=self.state['home']
        if not name and not order and home and list(local.place_coord)==home['coord']: name=home['name']
        if not name:name=local.cur_col
        found=next((t for t in rows if t['name']==name),None)
        if found:return found
        return None if (order or {}).get('args',{}).get('clan') else rows[0] if rows else None

    def walk(self, place, order=None):
        """Create the same physical journey used by local map overlays, without UI."""
        local=self.game.loc_sys
        if place=='Current location': return True
        tribe=self._tribe(order)
        if tribe is None: return 'No settlement is available here.'
        if local.cur_col==tribe['name'] and local.cur_plc==place: return True
        from village_context import place_position
        layout=local.village_scene(tribe).layout
        target=place_position(local,layout,place)
        if target is None: return 'The planned destination is not available here.'
        origin=local.village_player_position(layout,tribe) or layout.entry
        if local.cur_col == tribe['name'] and origin == target == layout.center:
            local.enter_service(place)
            return True
        route=layout.route(origin,target)
        distance=sum(abs(b[0]-a[0])+abs(b[1]-a[1]) for a,b in zip(route,route[1:]))
        duration=max(60,math.ceil(distance*3.6))
        if local.cur_col!=tribe['name']: duration+=6*HOUR;local.renting=False;local.ctr=0
        local.working=False
        local.ch_col,local.ch_plc=tribe['name'],place
        local.fmw=1;local.ttt=local.trv_r_time=duration
        return False

    def blocked(self, message):
        self.game.loc_sys.working=False
        output=getattr(self.game,'output',None)
        if output is not None and self.state['blocked']!=str(message):
            output.insert('end','Schedule: '+str(message)+'\n')
        self.state['blocked']=str(message)[:4000]
        self.state['activity']='Blocked: '+str(message)
        return dict(category=2,end=None if self.state['stop_on_block'] else self.game.loc_sys.economy_time+HOUR,suspended=True,
                    stop=str(message) if self.state['stop_on_block'] else None)

    def decision(self):
        """Return one exclusive activity up to its next meaningful event."""
        g=self.game;local=g.loc_sys;s=self.state;now=local.economy_time
        if s['paused']:
            local.working=False
            if s['orders'] and s['orders'][0].get('escort_target') and g.missions.active:
                return self._escort(s['orders'][0],g.missions.active) or dict(category=2,end=None,suspended=True)
            return dict(category=2,end=None,suspended=True)
        if local.ttt:
            s['blocked']=''
            s['activity']='Traveling to '+local.local_place_name(local.ch_plc)
            return dict(category=2,end=now+local.trv_r_time)
        for _ in range(256):
            order=s['orders'][0] if s['orders'] and s['orders'][0]['not_before']<=now else None
            if order:
                result=self._order(order)
                if result is None: continue
                return result
            slot=self.slot();end=self.boundary()
            if s['orders']: end=min(end,s['orders'][0]['not_before'])
            place=slot['place']
            if slot['kind']=='academy' and g.academy['status']!='Student':
                return self.blocked('Academy study requires an enrolled student. Change this block after graduation.')
            at=self.walk(place)
            if isinstance(at,str): return self.blocked(at)
            if at is False: return self.decision()
            s['blocked']='';s['activity']=ACTIVITIES[slot['kind']][0]
            if slot['kind'] in ('refine','practice'):
                uid=s['selected_gu']
                if uid not in g.gu.state['worms']: return self.blocked('Choose a living Gu in Schedule first.')
                if slot['kind']=='refine' and g.gu.state['worms'][uid]['refinement']>=100:
                    s['activity']='Gu refined · resting';return dict(category=2,end=end)
                duration=HOUR if slot['kind']=='refine' else 60
                if end-now<duration:
                    s['activity']='Resting · not enough time left for another Gu activity'
                    return dict(category=2,end=end,kind='rest')
                if len(s['orders'])>=100:return self.blocked('The order queue is full; free space before routine Gu work.')
                self.queue('refine' if slot['kind']=='refine' else 'use',{'uid':uid},place=place,
                           label=ACTIVITIES[slot['kind']][0])
                created=s['orders'].pop();created['routine']=True;s['orders'].insert(0,created)
                continue
            local.working=slot['kind']=='work' and local.cur_plc=='Workplace'
            if local.working:
                from employment import can_work
                problem=can_work(g)
                if problem:return self.blocked(problem)
            if local.working:end=min(end,now+HOUR-self.phase()%HOUR)
            return dict(category=ACTIVITIES[slot['kind']][1],end=end,kind=slot['kind'])
        return self.blocked('Too many immediate orders; review the queue.')

    def _duration(self, order):
        g=self.game;op=order['op'];args=order['args']
        if op=='opening':
            from opening_story import duration
            return duration(args['action'])
        if op in ('visit','mission_accept','mission_report','breakthrough','buy_gu','sell_gu','buy_resource','feed','hire','quit_job'): return 0
        if op=='world_step':
            from academy import restricted
            if restricted(g): raise ValueError('Graduate before leaving the home village.')
            offsets={'up':(-1,0),'down':(1,0),'left':(0,-1),'right':(0,1)}
            dr,dc=offsets[args['direction']];old=g.current_map.player_pos;target=(old[0]+dr,old[1]+dc)
            terrain=g.current_map.terrain
            if not g.current_map.can_move_to(*target): raise ValueError('The route leaves the traversable world map.')
            from cultivation import rank_of
            order['target']=list(target)
            return math.ceil(g.loc_sys.world_economy.geography.step_hours(old,target,rank_of(g.rea))*HOUR)
        if op=='stone': return HOUR//2
        if op=='recover':return 6*HOUR
        if op=='use': return 60
        if op in ('rest','cultivate','work'): return max(60,min(7*DAY,int(args.get('seconds',HOUR))))
        if op=='upgrade': return int(g.gu.upgrade_terms(args['uid'])['hours']*HOUR)
        if op=='fusion': return int(g.gu.data['recipes'][args['ident']]['hours']*HOUR)
        if op in ('office','clan'):
            return {'provisions':2,'audience':1,'training':8,'duty':6,'diplomacy':4}.get(args['action'],0)*HOUR
        if op in ('mission','mission_work'):
            m=g.missions.active
            if m is None: raise ValueError('The mission is no longer active.')
            if m.get('student_patrol'): return 0
            if m.get('kind') in ('provisions','supplies'):return HOUR
            if m.get('kind')=='escort': raise ValueError('Caravan escorts require their own departure; open Missions.')
            multiplier=g.teams.group_effects(m['clan'])['duration_multiplier'] if m.get('team') and m.get('hall') else 1
            return math.ceil(m.get('hours',1)*HOUR*multiplier)
        return HOUR

    def _place(self, order):
        if order['place']: return order['place']
        op=order['op']
        if op=='opening':
            from opening_story import destination
            return destination(order['args']['action'])
        if op in ('academy','upgrade','fusion'): return 'Clan Academy'
        if op in ('work','hire'):return 'Workplace'
        if op=='quit_job':return 'Current location'
        if op=='recover':return 'Clan Academy'
        if op=='buy_gu':return 'Clan Academy' if order['args'].get('academy') else 'Market Place'
        if op in ('mission_accept','mission_report'): return 'Mission Board'
        if op in ('buy_resource','sell_gu'): return 'Market Place'
        if op in ('world_step','use','breakthrough'): return 'Current location'
        if op=='office': return order['args']['place']
        if op=='clan':return {'training':'Clan Academy','duty':'Guard Barracks','donate':'Clan Treasury'}.get(order['args']['action'],'Clan Hall')
        if op=='mission_work':
            from village_missions import place_for_site
            m=self.game.missions.active
            if not m or not m.get('local_site'): return None
            return place_for_site(m['id'],m['local_site'],m['kind'],m['title'])
        return 'Home'

    def _order(self, order):
        g=self.game;s=self.state;local=g.loc_sys;now=local.economy_time
        if order['op']=='mission_work' and order['args'].get('ident'):
            active_id = (g.missions.active or {}).get('id')
            if active_id != order['args']['ident'] or g.missions.active.get('work_done'):
                self._finish(order,'This assignment no longer requires work.')
                return None
        if order['op']=='refine':
            worm=g.gu.state['worms'].get(order['args']['uid'])
            if worm and worm['refinement']>=100:
                self._finish(order,'Gu already refined; the redundant attempt spends no additional time or essence.')
                return None
        if order['op']=='mission':
            mission=g.missions.active
            if mission is None:
                if order.get('accepted'):
                    self._finish(order,'Mission ended.');return None
                place='Mission Board'
                at=self.walk(place,order)
                if at is not True: return self.decision() if at is False else self.blocked(at)
                message=g.missions.accept(order['args']['ident'])
                if not g.missions.active: return self.blocked(message)
                order['accepted']=g.missions.active['id']
                return None
            if mission['id']!=order.get('accepted',order['args'].get('ident')):
                return self.blocked('Finish the active contract before starting this mission order.')
            order['accepted']=mission['id']
            if mission['kind']=='escort':return self._escort(order,mission)
            if mission.get('work_done'):
                at=self.walk('Mission Board',order)
                if at is not True: return self.decision() if at is False else self.blocked(at)
                message=g.missions.report()
                if g.missions.active:return self.blocked(message)
                self._finish(order,message);return None
        place=self._place(order) if order['op']!='mission' else self._place(dict(order,op='mission_work'))
        if order['op']=='mission_work' and g.missions.active and g.missions.active['kind']=='escort':
            return self._escort(order,g.missions.active)
        if place is None: return self.blocked('This assignment has no local mission site.')
        at=self.walk(place,order)
        if at is not True: return self.decision() if at is False else self.blocked(at)
        if order.get('finish') is None:
            problem=self._ready(order)
            if problem:return self.blocked(problem)
            try: duration=self._duration(order)
            except (ValueError,KeyError,TypeError) as exc: return self.blocked(str(exc))
            order['start']=now;order['finish']=now+duration
            if order['op'] in ('mission','mission_work') and g.missions.active and duration:
                g.missions.active['work_started']=now
        if now<order['finish']:
            s['activity']=order['label'];s['blocked']='';local.working=order['op']=='work'
            end=min(order['finish'],now+HOUR-self.phase()%HOUR) if local.working else order['finish']
            return dict(category=0 if order['op']=='cultivate' else 1 if order['op']=='work' else 2,end=end,
                        kind=order['op'] if order['op'] in ('rest','cultivate') else None,
                        trading=order['op'] not in ('mission','mission_work','world_step'))
        from field_combat import active
        result=self._commit(order)
        if order['op']=='mission' and (active(g) or (g.missions.active and g.missions.active.get('work_done'))):
            order.pop('finish',None)
            if active(g): return self.blocked('Resolve the encounter in your Journal; the mission order will resume afterward.')
            return None
        if order['op']=='mission' and g.missions.active:
            order.pop('finish',None);order.pop('start',None)
            return self.blocked(result)
        if result and result.startswith('Blocked:'):
            order.pop('finish',None);order.pop('start',None)
            return self.blocked(result.removeprefix('Blocked:'))
        self._finish(order,result)
        if order['op']=='opening' and order['args']['action']=='pause':
            return dict(category=2,end=None,stop='A decision is ready in your Journal.')
        if order['op']=='visit' and not s['orders']:
            s['activity']=str(result)
            return dict(category=2,end=None,stop=str(result))
        if active(g): return self.blocked('Resolve the encounter in your Journal.')
        return None

    def _escort(self,order,mission):
        """Join the actual convoy before departure and settle its existing escrow."""
        g=self.game;local=g.loc_sys;network=local.caravans;now=local.economy_time
        shipment=network.shipments.get(mission['shipment'])
        if shipment is None:
            result=g.missions.abandon('The convoy is no longer available.')
            self._finish(order,result);return None
        if 'finish' not in order:
            at=self.walk('Caravan Hall',order)
            if at is not True:return self.decision() if at is False else self.blocked(at)
            if shipment['stage']!='Preparing':
                result=g.missions.abandon('The caravan departed without you.')
                self._finish(order,result);return None
            if shipment['arrival_day']*DAY>mission['deadline']:
                result=g.missions.abandon('The convoy cannot meet the contract deadline.')
                self._finish(order,result);return None
            if mission.get('team'):
                ready,message=g.teams.ready(mission['clan'])
                if not ready:return self.blocked(message)
            if g.gu.state['school']['required'] or g.gu.state['next_id']:
                ready,message,_=g.gu.activate_combat(required=True)
                if not ready:return self.blocked(message)
            shipment['joined']=True
            if mission.get('team'):
                shipment['group_bonus']=g.teams.group_effects(mission['clan'])['route_security'] if mission.get('hall') else 5
            order.update(start=now,finish=max(now+1,shipment['arrival_day']*DAY),escort_target=shipment['target'])
        if shipment['stage']!='Unloading':
            due=max(order['finish'],shipment['arrival_day']*DAY)
            if due>mission['deadline']:
                result=g.missions.abandon('The delayed caravan cannot meet the contract deadline.')
                self._finish(order,result);return None
            order['finish']=due if due>now else min(now+HOUR,mission['deadline']+1)
            local.working=False;self.state['blocked']='';self.state['activity']='Escorting the caravan'
            return dict(category=2,end=order['finish'],trading=False)
        target=order['escort_target'];route=network.routes[shipment['route']]
        coord=tuple(route['end'] if target==route['b'] else route['start'])
        success=shipment['lost']<shipment['original']
        if mission.get('team'):success=success and g.teams.ready(mission['clan'])[0]
        delivered,lost=shipment['original']-shipment['lost'],shipment['lost']
        network.settle_escort(shipment['id'],local,success)
        if hasattr(g,'root'):g.arrive_with_caravan(coord,target)
        else:
            g.current_map.player_pos=g.cur_loc=coord;g.loc_nr=2;g.place='Settlement'
            from world_rules import visit
            visit(g)
            local.update_place('Settlement');local.place_nr=2;local.col_list_update(coord)
            local.cur_col=target.split(':',1)[1];local.cur_plc='Caravan Hall';local.ensure_collections()
        result=g.missions._close(success,f'Convoy delivered {delivered} units; {lost} lost. Escort settled.')
        self._finish(order,result)
        return None

    def _finish(self, order, result):
        s=self.state
        if self.game.academy.get('opening') and not (order['op']=='opening' and order['args']['action']=='pause'):
            self.game.academy_notice=str(result)
        s['history'].append(dict(label=order['label'],result=str(result)[:4000],time=self.game.loc_sys.economy_time))
        s['history']=s['history'][-20:]
        s['orders'].remove(order)
        output=getattr(self.game,'output',None)
        if output is not None: output.insert('end',str(result)+'\n')

    def _commit(self, order):
        """Apply existing service rules once, at the paid completion event."""
        g=self.game;op=order['op'];args=order['args']
        g._schedule_transaction=dict(start=order['start'],worked=False)
        try:
            if op=='opening':
                from opening_story import perform
                return perform(g,args['action'],args.get('choice'))
            if op in ('rest','cultivate','work'): return order['label']+' completed.'
            if op=='hire':
                from employment import hire
                return hire(g)
            if op=='quit_job':
                from employment import quit_job
                return quit_job(g)
            if op=='visit': return 'Arrived at '+order['place']+'.'
            if op=='academy':
                from academy import attend
                before=g.academy['lesson'];result=attend(g,args.get('answer'))
                return result if g.academy['lesson']!=before else 'Blocked: '+result
            if op=='stone':
                from aperture import action
                return action(g,'stone')
            if op=='recover':
                from field_combat import recover
                return recover(g)
            if op in ('refine','upgrade','use','feed','sell_gu'):
                uid=args['uid']
                if uid not in g.gu.state['worms']: return 'Blocked: The selected Gu is no longer living.'
                before=deepcopy(g.gu.state['worms'][uid]);attempts=g.gu.state['attempts']
                result=getattr(g.gu,'sell' if op=='sell_gu' else op)(uid)
                if op in ('refine','upgrade') and before==g.gu.state['worms'].get(uid) and attempts==g.gu.state['attempts']:
                    return 'Blocked: '+result
                return result
            if op=='fusion': return g.gu.fusion(args['ident'])
            if op=='buy_gu': return g.gu.buy(args['ident'],args.get('academy',False))
            if op=='office':
                from clan_offices import perform_office
                return perform_office(g,args['place'],args['action'])
            if op=='clan':
                from clans import perform
                return perform(g,args['key'],args['action'])
            if op=='mission_accept': return g.missions.accept(args['ident'])
            if op in ('mission','mission_work'): return g.missions.complete()
            if op=='mission_report': return g.missions.report()
            if op=='breakthrough':
                from cultivation import breakthrough, STAGES, stage_of
                obstruction=breakthrough(g)
                if obstruction: return 'Blocked: '+obstruction
                return f'Reached {g.step}, {STAGES[stage_of(g.rea)]}.'
            if op=='buy_resource':
                market=g.loc_sys.active_market()
                if market is None: return 'Blocked: No market is available.'
                item=market.goods.get(args['item'])
                if not item: return 'Blocked: This resource is not traded here.'
                quantity=args.get('quantity',1)
                if quantity is None:quantity=item['amount'] if args.get('buying',True) else next((v['amount'] for v in g.user_items if v['item']==item['item']),0)
                quantity=max(1,min(10**9,quantity))
                buying=args.get('buying',True)
                multiplier=g.loc_sys.clan_price_modifier()
                wallet=g.loc_sys.primeval_stones
                budget=min(wallet,args.get('budget',wallet)) if buying else wallet
                coins,count,total,message=market.trade(g.user_items,budget,item['item'],quantity,buying,buy_multiplier=multiplier)
                from currency import money
                g.loc_sys.primeval_stones=money(wallet-total if buying else wallet+total)
                return message if count else 'Blocked: '+message
            if op=='world_step':
                target=tuple(order['target']);g.current_map.player_pos=target;g.cur_loc=target
                from world_rules import visit
                visit(g)
                terrain=g.current_map.get_player_terrain();g.loc_nr=int(terrain) if terrain.isdecimal() else 0
                from geography import TERRAIN_NAMES
                g.place=TERRAIN_NAMES.get(terrain,'Wilderness');local=g.loc_sys
                local.place_nr=g.loc_nr;local.update_place(g.place);local.col_list_update(target)
                if hasattr(g,'root'): g.render_map()
                return 'Arrived in '+g.place+'.'
            raise ValueError('Unknown character order.')
        finally: g._schedule_transaction=None

    def _ready(self,order):
        g=self.game;op=order['op'];args=order['args']
        from cultivation import aptitude,rank_of
        if op in ('refine','upgrade','use','feed','sell_gu') and args['uid'] not in g.gu.state['worms']:
            return 'The selected Gu is no longer living.'
        if op=='refine':
            uid=args['uid'];worm=g.gu.state['worms'][uid];spec=g.gu.spec(uid)
            if not g.aperture['awakened']:return 'Awaken your aperture before refinement.'
            if spec['rank']>rank_of(g.rea):return 'Your aperture rank is too low for this Gu.'
            if g.gu.now<g.gu.state['strain_until']:return 'Recover from aperture backlash first.'
            if worm['missed_since'] is not None:return 'Feed this hungry Gu before refinement.'
            if worm['refinement']>=100:return 'This Gu is already refined.'
            cost=g.gu.essence_cost(spec,spec['refinement']['essence'])
            if g.gu.energy()<cost:return f'Refinement requires {cost:g} usable essence. Schedule recovery first.'
        if op=='use' and not g.gu.usable(args['uid']):return 'Practice requires a refined, fed Gu and sufficient cultivation rank.'
        if op=='use' and g.gu.energy()<g.gu.essence_cost(g.gu.spec(args['uid'])):return 'Recover essence before practicing this Gu.'
        if op=='upgrade':
            uid=args['uid'];worm=g.gu.state['worms'][uid]
            if worm['rank']>=5 or rank_of(g.rea)<worm['rank']+1:return 'Reach the next mortal cultivation rank before upgrading.'
            if not g.gu.usable(uid):return 'An upgrade needs a refined, fed Gu and no backlash.'
            terms=g.gu.upgrade_terms(uid)
            for item,n in terms['inputs']:
                if g.gu.resource_count(item)<n:return f"Upgrade needs {n} units of {item['item']}."
            if g.loc_sys.primeval_stones<terms['stones'] or g.gu.energy()<terms['essence']:return 'Insufficient stones or essence for the upgrade.'
        if op=='work':
            from employment import can_work
            return can_work(g)
        if op=='stone':
            if g.loc_sys.primeval_stones<1:return 'One primeval stone is required.'
            if g.gu.energy()>=aptitude(g)-1e-9:return 'The primeval sea is already full.'
        if op=='academy':
            from academy import context
            ctx,message=context(g)
            if ctx is None:return message
            if g.academy['status']!='Student':return 'You are not enrolled in the academy.'
            index=g.academy['lesson']
            for lesson,flag,message in ((0,'inspected','Inspect your aperture first.'),(1,'practiced','Schedule one hour of nurture first.'),
                                        (2,'rested','Schedule one hour of recovery first.')):
                if index==lesson and not g.academy[flag]:return message
        if op in ('mission','mission_work'):
            mission=g.missions.active
            if mission is None:return 'No active mission.'
            if mission.get('team'):
                ready,message=g.teams.ready(mission['clan'])
                if not ready:return message
            for name,count in mission.get('materials',{}).items():
                if sum(i['amount'] for i in g.user_items if i['item']==name)<count:return f'Bring {count} {name} before this duty.'
        return None

    def elapsed(self, seconds, decision):
        s=self.state
        if decision.get('suspended'):
            for order in s['orders']:
                if 'finish' in order:order['finish']+=seconds
            return
        kind=decision.get('kind')
        if kind in ('cultivate','rest','sleep'):
            if kind!='cultivate' and not self.game.academy['practiced']:return
            field='practice_seconds' if kind=='cultivate' else 'rest_seconds'
            before=s[field]//HOUR;s[field]+=seconds
            key='practiced' if kind=='cultivate' else 'rested'
            self.game.academy[key]+=s[field]//HOUR-before
