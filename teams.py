"""Five-person groups resolved from resident ID ranges, plus finite job ledgers.

The roster represents every eligible resident without allocating every group.
Only accepted assignments and the player's acquaintances have individual state.
"""
import copy
import math
import os
import weakref
from bisect import bisect_right
from collections import Counter
from contextlib import nullcontext

from clans import clan_key, ensure_clans
from clan_offices import BY_ROLE
from economy import DAY, resource, _native
from simulation_schedule import WEEK_DAYS, DueQueue
from population import ADULT, YEAR
from cultivation import rank_of
from group_standings import (ROLES, POLICIES, StandingIndex, demographic_spans,
                             member_roles, base_score, service_score)


_ROSTER_EXCLUDED = frozenset(BY_ROLE)|{'Child','Retired','Academy student'}


def _planning_date(village):
    return min(village['next_dispatch'],village.get('urgent_dispatch',village['next_dispatch']))


class _PlanningVillage(dict):
    """A saved planning date with a live, bounded runtime queue index."""
    __slots__ = ('_planning_owner','_planning_key')

    def __init__(self, values, owner, key):
        dict.__init__(self,values)
        self._planning_owner=weakref.ref(owner); self._planning_key=key

    def _reschedule(self):
        owner=self._planning_owner()
        if owner is not None:
            with owner._planning_lock:
                if 'next_dispatch' in self: owner._planning_events.schedule(self._planning_key,_planning_date(self))
                else: owner._planning_events.discard(self._planning_key)

    def __setitem__(self,key,value):
        dict.__setitem__(self,key,value)
        if key in ('next_dispatch','urgent_dispatch'): self._reschedule()

    def __delitem__(self,key):
        dict.__delitem__(self,key)
        if key in ('next_dispatch','urgent_dispatch'): self._reschedule()

    def update(self,*args,**kwargs):
        for key,value in dict(*args,**kwargs).items(): self[key]=value

    def setdefault(self,key,default=None):
        if key not in self: self[key]=default
        return self[key]

    def pop(self,key,*default):
        if len(default)>1: raise TypeError('pop expected at most 2 arguments')
        if key in self:
            value=self[key]; del self[key]; return value
        if default: return default[0]
        raise KeyError(key)

    def popitem(self):
        key,value=dict.popitem(self)
        if key in ('next_dispatch','urgent_dispatch'): self._reschedule()
        return key,value

    def clear(self):
        dict.clear(self); self._reschedule()

    def __ior__(self,other):
        self.update(other); return self

    def __deepcopy__(self,memo):
        result={}; memo[id(self)]=result
        result.update((copy.deepcopy(key,memo),copy.deepcopy(value,memo)) for key,value in self.items())
        return result


def task_member_ids(tasks, day=None):
    """Read current mission occupancy without materializing editable records."""
    kernel=getattr(_native,'task_ids',None)
    if kernel is not None:
        result=kernel(tasks) if day is None else kernel(tasks,day)
        if result is not NotImplemented: return result
    return {serial for task in tasks.values()
            if day is None or task['start_day'] < day <= task['finish_day']
            for serial in task['members']}


class _RosterRanges(list):
    """Revisioned derived ranges; native dispatch indexes refresh on edits."""
    def __init__(self,values=()):
        super().__init__(values); self.revision=0
    def __setitem__(self,key,value):
        super().__setitem__(key,value); self.revision+=1
    def __delitem__(self,key):
        super().__delitem__(key); self.revision+=1
    def append(self,value):
        super().append(value); self.revision+=1
    def extend(self,values):
        super().extend(values); self.revision+=1
    def insert(self,index,value):
        super().insert(index,value); self.revision+=1
    def pop(self,*args):
        value=super().pop(*args); self.revision+=1; return value
    def remove(self,value):
        super().remove(value); self.revision+=1
    def clear(self):
        super().clear(); self.revision+=1
    def reverse(self):
        super().reverse(); self.revision+=1
    def sort(self,*args,**kwargs):
        super().sort(*args,**kwargs); self.revision+=1
    def __iadd__(self,values):
        self.extend(values); return self
    def __imul__(self,count):
        super().__imul__(count); self.revision+=1; return self


def _native_cohorts(population):
    """Pack immutable range geometry once per demographic revision."""
    pack = getattr(_native,'pack_roster_cohorts',None)
    if pack is None:
        return population.cohorts
    stamp = population.revision,id(population.cohorts)
    cached = getattr(population,'_native_roster_cohorts',None)
    if cached is None or cached[0] != stamp:
        rows = pack(population.cohorts,_ROSTER_EXCLUDED)
        cached = stamp,rows
        population._native_roster_cohorts = cached
    return population.cohorts if cached[1] is NotImplemented else cached[1]


def eligible(person, kind):
    if person is None or person['age'] < ADULT or person['job'] in BY_ROLE or person['job'] in ('Child','Retired','Academy student'):
        return False
    return person['rank'] > 0 and (not person.get('gu_simulated') or any(w['slot'] == 0 and w['rank'] <= person['rank'] and not w['hungry'] for w in person['gu'])) if kind == 'Gu' else person['rank'] == 0 and person['job'] != 'Servant'


_STANDARD_ELIGIBLE = eligible


def simulation_resident(population, serial, *, slots=False):
    """Read simulation inputs without constructing names or Gu display records.

    The authoritative cohort and ownership indexes retain every resident ID.
    ``slots`` is used only when selecting complementary group duties; ordinary
    eligibility and workforce accounting need the primary Gu alone.
    """
    reader = getattr(population, 'simulation_resident', None)
    if reader is not None:
        person = reader(serial)
    else:
        if type(serial) is not int or serial < 0:
            return None
        index = bisect_right(population._starts, serial)-1
        if index < 0:
            return None
        cohort = population.cohorts[index]
        if serial >= cohort.first+cohort.count:
            return None
        person = dict(serial=serial, age=max(0,(population.day-cohort.born)//YEAR),
                      rank=cohort.rank, job=cohort.job)
    if person is None:
        return None
    gu = getattr(population, 'gu', None)
    person['gu_simulated'] = bool(gu)
    person['gu'] = []
    if not gu:
        return person
    gu.reconcile()
    if slots:
        for starts, bands in gu._resident_slots.values():
            index = bisect_right(starts, serial)-1
            if index < 0:
                continue
            band = bands[index]
            if serial < band['first']+band['count'] and not band['dead']:
                person['gu'].append(dict(slot=band['slot'], rank=band['rank'],
                                         hungry=band['missed_since'] is not None))
    else:
        index = bisect_right(gu.starts, serial)-1
        if index >= 0:
            band = gu.primary[index]
            if serial < band['first']+band['count'] and not band['dead']:
                person['gu'].append(dict(slot=0, rank=band['rank'],
                                         hungry=band['missed_since'] is not None))
    return person


class Roster:
    """Stable five-ID buckets; deaths leave vacancies instead of renumbering."""
    def __init__(self, population, kind):
        self.population, self.kind = population, kind
        sync = getattr(population,'_sync_demographics',None)
        if sync is not None: sync()
        intervals = []
        self.expires = math.inf
        primary = population.gu.primary if kind == 'Gu' and getattr(population,'gu',None) else None
        native_roster = getattr(_native,'native_roster',None)
        if native_roster is not None and eligible is _STANDARD_ELIGIBLE and kind in ('Gu','Mortal'):
            result = native_roster(_native_cohorts(population),primary,population.day,
                                   kind == 'Gu',_ROSTER_EXCLUDED)
            if result is not NotImplemented:
                self.intervals,self.ends,self.total,self.expires = result
                self.intervals,self.ends = _RosterRanges(self.intervals),_RosterRanges(self.ends)
                return
        band_index = 0
        for cohort in population.cohorts:
            # Range eligibility needs only demographics. Materializing a name
            # and every owned Gu for each cohort repeats expensive roster work.
            person = dict(age=max(0,(population.day-cohort.born)//YEAR), rank=cohort.rank, job=cohort.job,
                          gu_simulated=False)
            # Both eligibility and standing scores depend on age. Legacy or
            # later-created villages need not have calendar-aligned birthdays.
            birthday = cohort.born+((population.day-cohort.born)//YEAR+1)*YEAR
            if cohort.job not in BY_ROLE and cohort.job not in ('Child','Retired','Academy student'):
                if (kind == 'Gu' and cohort.rank > 0 or kind == 'Mortal' and cohort.rank == 0 and cohort.job != 'Servant'):
                    self.expires = min(self.expires,birthday)
            if eligible(person,kind):
                spans = [(cohort.first,cohort.first+cohort.count)]
                if primary is not None:
                    end = cohort.first+cohort.count
                    while band_index < len(primary) and primary[band_index]['first']+primary[band_index]['count'] <= cohort.first:
                        band_index += 1
                    spans = []
                    index = band_index
                    while index < len(primary) and primary[index]['first'] < end:
                        band = primary[index]
                        if not band['dead'] and band['missed_since'] is None and band['rank'] <= cohort.rank:
                            spans.append((max(cohort.first,band['first']),min(end,band['first']+band['count'])))
                        index += 1
                for start,end in spans:
                    first, last = start//5,(end-1)//5
                    if intervals and first <= intervals[-1][1]+1:
                        intervals[-1] = (intervals[-1][0],max(last,intervals[-1][1]))
                    else:
                        intervals.append((first,last))
        self.intervals, self.ends = _RosterRanges(intervals), _RosterRanges()
        count = 0
        for first,last in intervals:
            count += last-first+1; self.ends.append(count)
        self.total = count

    def group(self, bucket, *, detailed=True):
        native_group = getattr(_native,'native_group',None)
        if not detailed and native_group is not None and eligible is _STANDARD_ELIGIBLE and self.kind in ('Gu','Mortal'):
            pop = self.population
            sync = getattr(pop,'_sync_demographics',None)
            if sync is not None: sync()
            gu = getattr(pop,'gu',None)
            if gu: gu.reconcile()
            result = native_group(_native_cohorts(pop),pop.cohorts,
                                  gu._resident_slots if gu else None,bucket,pop.day,self.kind == 'Gu')
            if result is not NotImplemented: return result
        if detailed:
            members = [p for serial in range(bucket*5,bucket*5+5)
                       if eligible(p := self.population.resident(serial), self.kind)]
        else:
            members = [p for serial in range(bucket*5,bucket*5+5)
                       if eligible(p := simulation_resident(self.population,serial,slots=True), self.kind)]
        if not members:
            return None
        leader = max(members, key=lambda p:(p['rank'],p['age'],-p['serial']))
        roles = member_roles(members)
        return {'id':f'{self.kind}:{bucket}', 'kind':self.kind, 'bucket':bucket,
                'name':leader['name']+(' group' if self.kind == 'Gu' else ' work crew') if detailed else '',
                'members':members, 'rank':leader['rank'], 'roles':roles,
                'leader':leader['serial']}

    def dispatch_group(self, bucket):
        """NPC dispatch needs IDs, cultivation rank and complementary roles."""
        native_group = getattr(_native,'native_group',None)
        if native_group is not None and eligible is _STANDARD_ELIGIBLE and self.kind in ('Gu','Mortal'):
            pop=self.population
            sync=getattr(pop,'_sync_demographics',None)
            if sync is not None: sync()
            gu=getattr(pop,'gu',None)
            if gu: gu.reconcile()
            result=native_group(_native_cohorts(pop),None,gu._resident_slots if gu else None,
                                bucket,pop.day,self.kind == 'Gu',True)
            if result is not NotImplemented: return result
        return self.group(bucket,detailed=False)

    def score_members(self, bucket):
        """Resolve score demographics without generating names or Gu panels."""
        pop = self.population; gu = getattr(pop,'gu',None)
        members = []
        for serial in range(bucket*5,bucket*5+5):
            index = bisect_right(pop._starts,serial)-1
            if index < 0: continue
            cohort = pop.cohorts[index]
            if serial >= cohort.first+cohort.count: continue
            person = dict(age=max(0,(pop.day-cohort.born)//YEAR),rank=cohort.rank,job=cohort.job,gu_simulated=False)
            if not eligible(person,self.kind): continue
            if self.kind == 'Gu' and gu and not gu.ready(serial): continue
            members.append(person)
        return members

    def page(self, offset=0, limit=40):
        if type(offset) is not int or offset < 0 or not 1 <= limit <= 100:
            raise ValueError('Invalid group page.')
        rows = []; index = bisect_right(self.ends, offset)
        while index < len(self.intervals) and len(rows) < limit:
            first,last = self.intervals[index]
            prior = self.ends[index-1] if index else 0
            start = first+max(0,offset-prior)
            for bucket in range(start,min(last+1,start+limit-len(rows))):
                rows.append(self.group(bucket))
            offset = self.ends[index]; index += 1
        return rows


class TeamNetwork:
    def __init__(self, game):
        self.game = game
        self.enabled = game.character is not None
        self.villages = {}
        self.player = None
        self.cache = {}
        self.standing_cache = {}
        self._workforce_generation = 0
        self._planning_events = DueQueue()
        from threading import RLock
        self._planning_lock=RLock()
        self._planning_token = None

    @property
    def local(self): return self.game.loc_sys

    def planning_interval(self):
        """Old/reference worlds remain daily unless a policy is attached."""
        if getattr(self.game,'simulation_policy',None) is None:
            return 1
        from simulation_policy import policy_for
        return policy_for(self.game).npc_planning_interval

    def next_planning_day(self,key,day):
        interval=self.planning_interval()
        if getattr(self.game,'simulation_policy',None)=='monthly':return 1 if day==0 else (day//30+1)*30
        if interval<=1: return day+1
        from simulation_policy import next_due
        seed=self.local.caravans.market(key).population.seed
        return next_due(day,seed,interval)

    def regular_planning_day(self,key,day):
        interval=self.planning_interval()
        if getattr(self.game,'simulation_policy',None)=='monthly':return day==1 or day%30==0
        if interval<=1: return True
        from simulation_policy import settlement_phase
        seed=self.local.caravans.market(key).population.seed
        return day%interval==settlement_phase(seed,interval)

    def _sync_planning(self):
        interval=self.planning_interval()
        token=(id(self.villages),len(self.villages),interval)
        if self._planning_token==token: return
        if interval>1:
            for key,village in list(self.villages.items()):
                if not isinstance(village,_PlanningVillage) or village._planning_owner() is not self:
                    self.villages[key]=_PlanningVillage(village,self,key)
            self._planning_events.reset((key,_planning_date(village)) for key,village in self.villages.items())
        else:
            self._planning_events.reset()
        self._planning_token=token

    def configure_planning(self, *, reschedule=True):
        """Rebuild derived dates after an explicit simulation policy change."""
        self._planning_token=None; self._sync_planning()
        if reschedule:
            day=self.local.caravans.day
            for key,village in self.villages.items():
                village['next_dispatch']=self.next_planning_day(key,day)
        hall=getattr(getattr(self.game,'missions',None),'hall',None)
        if hall is not None: hall.reset_local_events()

    def planning_due(self,day):
        """Yield one due council at a time; retain it until its atomic update."""
        self._sync_planning()
        while (event:=self._planning_events.peek()) is not None and event[0]<=day:
            _,key=event
            yield key
            if self._planning_events.peek()==event:
                raise RuntimeError('A completed mission planning cycle did not reschedule itself.')

    def due_planning_keys(self,day):
        """Read due keys by pruning the min-heap, without scanning the world."""
        self._sync_planning()
        queue=self._planning_events; stack=[0]; result=set()
        while stack:
            index=stack.pop()
            if index>=len(queue._heap): continue
            at,key=queue._heap[index]
            if at>day: continue
            if queue._due.get(key)==at: result.add(key)
            stack.extend((index*2+1,index*2+2))
        return sorted(result)

    def request_dispatch(self,key,day=None):
        """A new convoy can request guards without waiting for clan council."""
        if key not in self.villages or self.planning_interval()<=1: return False
        self._sync_planning()
        day=self.local.caravans.day if day is None else int(day)
        if day<self.local.caravans.day: raise ValueError('Cannot request mission planning in the past.')
        village=self.villages[key]
        village['urgent_dispatch']=min(village.get('urgent_dispatch',day),day)
        return True

    def activate(self, coord):
        if self.local.caravans.world_active: self.enabled = True
        if not self.enabled: return
        self._sync_planning()
        interval=self.planning_interval()
        for tribe in self.local.tiles_col.get(coord, []):
            tribe['market'].regional = True
            key = clan_key(coord,tribe['name'])
            if key not in self.villages:
                village=dict(next_dispatch=self.next_planning_day(key,self.local.caravans.day),
                             sequence=0,gu_cursor=0,mortal_cursor=0,
                             tasks={},history=[],completed=0,failed=0,security=25)
                if interval>1:
                    village=_PlanningVillage(village,self,key)
                    self._planning_events.schedule(key,village['next_dispatch'])
                self.villages[key]=village
            if self.local.caravans.world_active: self._bind_workers(key)
        self._planning_token=(id(self.villages),len(self.villages),interval)
        if self.local.caravans.world_active and self.player and 'id' not in self.player:
            self._player_defaults()

    def roster(self, market, kind):
        pop = market.population
        sync = getattr(pop,'_sync_demographics',None)
        if sync is not None: sync()
        key = (pop.seed,kind)
        cached = self.cache.get(key)
        gu = getattr(pop,'gu',None) if kind == 'Gu' else None
        if gu:
            gu.reconcile()
            availability = getattr(gu,'availability_revision',None)
            if availability is None:
                # Compatibility with older/custom Gu ledgers. Feeding clocks
                # do not change which resident IDs have working primary Gu.
                availability = tuple((b['first'],b['count'],b['rank'],b['dead'],b['missed_since'] is not None)
                                     for b in gu.primary)
        else: availability = None
        stamp = (pop.revision,pop.day//YEAR,availability)
        if cached is None or cached[0] is not pop or cached[1] != stamp or pop.day >= cached[2].expires:
            cached = (pop,stamp,Roster(pop,kind)); self.cache[key] = cached
        return cached[2]

    def next_event(self):
        if self.local.caravans.world_active and self.planning_interval()>1:
            self._sync_planning()
            planned=self._planning_events.peek()
            hall=getattr(getattr(self.game,'missions',None),'hall',None)
            times=[] if planned is None else [planned[0]]
            if hall is not None:
                if (at:=hall.next_local_event()) is not None: times.append((at+DAY-1)//DAY)
                if (at:=hall.next_legacy_event()) is not None: times.append(at)
            return min(times,default=None)
        times = [v['next_dispatch'] for v in self.villages.values()]
        times += [t['finish_day'] for v in self.villages.values() for t in v['tasks'].values()]
        return min(times,default=None)

    def busy_ids(self, key, include_player=True):
        result = task_member_ids(self.villages.get(key,{}).get('tasks',{}))
        from field_combat import injured
        result.update(injured(self.game,key))
        pop = self.local.caravans.market(key).population
        result.update(i for i,t in pop.recovery.items() if t>self.local.economy_time)
        if include_player and self.player and self.player['clan'] == key:
            result.update(self.player['members'])
        shipments = (self.local.caravans.source_shipments(key) if hasattr(self.local.caravans,'source_shipments') else
                     (s for s in self.local.caravans.shipments.values() if s['source'] == key))
        result.update(s['leader'] for s in shipments)
        return result

    def _choose(self, key, kind, *, detailed=True):
        market = self.local.caravans.market(key); village = self.villages[key]
        roster = self.roster(market,kind)
        if not roster.total: return None
        cursor = 'gu_cursor' if kind == 'Gu' else 'mortal_cursor'
        busy = self.busy_ids(key)
        # Bounded search even in a village representing billions of people.
        for _ in range(min(40,roster.total)):
            offset = village[cursor]%roster.total
            index = bisect_right(roster.ends,offset)
            prior = roster.ends[index-1] if index else 0
            bucket = roster.intervals[index][0]+offset-prior
            row = roster.group(bucket) if detailed else roster.dispatch_group(bucket)
            village[cursor] += 1
            if len(row['members']) >= 3 and not any(p['serial'] in busy for p in row['members']):
                if self.local.caravans.world_active:
                    for person in row['members']: person['role'] = row['roles'][str(person['serial'])]
                return row
        return None

    def tick(self, day):
        for _ in self.tick_steps(day): pass

    def tick_steps(self, day):
        """The same ordered ledger, yielding only between atomic assignments."""
        scope = getattr(self.local.caravans,'read_index_scope',None)
        with scope() if scope else nullcontext():
            yield from self._tick_steps(day)

    def tick_selected_steps(self,day,keys):
        """Settle only selected planning ledgers; exact active events stay global."""
        scope=getattr(self.local.caravans,'read_index_scope',None)
        with scope() if scope else nullcontext():
            yield from self._tick_steps(day,set(keys))

    def _tick_steps(self, day, keys=None, *, legacy_only=False):
        world = self.local.caravans.world_active
        rows=self.villages.items() if keys is None else ((key,self.villages[key]) for key in keys if key in self.villages)
        if world and self.planning_interval()>1 and not legacy_only:
            rows=()  # Exact hall events and its planning heap own calendar worlds.
        for key,village in sorted(rows):
            if world and not any('offer' not in task for task in village['tasks'].values()): continue
            market = self.local.caravans.market(key); pop = market.population
            for ident,task in list(village['tasks'].items()):
                if 'offer' in task: continue  # The shared hall owns these jobs.
                if task['finish_day'] > day: continue
                survivors = [p for serial in task['members'] if eligible(p := simulation_resident(pop,serial),task['kind'])]
                success = len(survivors) >= 3
                if success and task['job'] == 'Granary delivery':
                    fit = max(0,(pop.total*90-pop.food))
                    count = min(task['cargo'],fit)
                    pop.food += count; task['cargo'] -= count
                    if task['cargo'] and day < task['deadline']:
                        task['finish_day'] = day+1
                        yield None
                        continue
                    success = task['cargo'] == 0
                if success and task['job'] in ('Road patrol','Road repairs'):
                    route = self.local.caravans.routes.get(task['route'])
                    if route:
                        route['security'] = min(100,self.local.caravans.security(route)+(10 if task['kind'] == 'Gu' else 5))
                        route['secured_day'] = day
                    else:
                        village['security'] = min(100,village['security']+5)
                if success:
                    pop.household_stones += task['escrow']; village['completed'] += 1
                else:
                    market.primeval_stones += task['escrow']; village['failed'] += 1
                    # Undelivered goods return where there is space; overflow is
                    # explicitly lost, never duplicated into another stock.
                    if task['cargo']:
                        item = market.goods[resource('Food path')['item']]
                        item['amount'] = min(market.capacity,item['amount']+task['cargo'])
                village['history'].append(dict(day=day,group=task['group'],job=task['job'],
                                              members=task['members'],result='Completed' if success else 'Failed',
                                              paid=task['escrow'] if success else 0))
                village['history'] = village['history'][-20:]; del village['tasks'][ident]
                yield None
            if not world and village['next_dispatch'] <= day:
                self._dispatch(key,day); village['next_dispatch'] = day+WEEK_DAYS
            yield None
        if world and not legacy_only:
            if keys is None: yield from self.game.missions.hall.tick_steps(day)
            else: yield from self.game.missions.hall.tick_selected_steps(day,keys)

    def _dispatch(self, key, day):
        village = self.villages[key]; market = self.local.caravans.market(key); pop = market.population
        routes = [r for r in self.local.caravans.routes.values() if key in (r['a'],r['b'])]
        route = max(routes,key=self.local.caravans.danger,default=None)
        pending_jobs = {t['job'] for t in village['tasks'].values()}
        def assign(kind,job,reward,duration,role,cargo=0,materials=()):
            if job in pending_jobs or reward > market.primeval_stones or pop.officeholder(role) is None:
                return
            group = self._choose(key,kind,detailed=False)
            if group is None: return
            for name,count in materials:
                if market.goods[name]['amount'] < count+market.reserve(name): return
            for name,count in materials: market.goods[name]['amount'] -= count
            if cargo: market.goods[resource('Food path')['item']]['amount'] -= cargo
            market.primeval_stones -= reward
            ident = str(village['sequence']); village['sequence'] += 1
            village['tasks'][ident] = dict(group=group['id'],kind=kind,job=job,
                members=[p['serial'] for p in group['members']], escrow=reward,cargo=cargo,
                start_day=day,finish_day=day+duration,deadline=day+7,route=route['id'] if route else None)
        if route and (self.local.caravans.security(route) < 60 or self.local.caravans.danger(route) >= 25):
            assign('Gu','Road patrol',6,2,'Guard captain')
            wood = resource('Wood path')['item']
            assign('Mortal','Road repairs',3,1,'Treasury steward',materials=((wood,500),))
        elif not route and village['security'] < 60:
            assign('Gu','Road patrol',6,2,'Guard captain')
        food = market.goods[resource('Food path')['item']]['amount']
        need = max(0,(pop.total*60-pop.food))
        units = min(3000,max(0,food-market.reserve(resource('Food path')['item'])),need)
        if units:
            assign('Mortal','Granary delivery',3,1,'Treasury steward',cargo=units)

    def join(self, group_id):
        here = self.game.missions.here()
        if here is None: return 'Visit the clan before joining a group.'
        key,tribe = here
        if ensure_clans(self.game)['member'] != key: return 'Join this clan before its mission groups.'
        if self.game.academy['status'] not in ('Graduated','Legacy'): return 'Finish academy instruction before joining a field group.'
        if self.game.missions.active: return 'Finish your accepted mission before changing group.'
        if self.player and self.player['clan'] == key and self.player.get('source_group') == group_id:
            return 'You already belong to this group.'
        try:
            kind,bucket = group_id.split(':'); bucket = int(bucket)
        except (ValueError,AttributeError): return 'Select a Gu group.'
        if kind != 'Gu': return 'Mortal work crews perform village labor; choose a Gu mission group.'
        row = self.roster(tribe['market'],'Gu').group(bucket)
        if row is None or len(row['members']) < 4: return 'This group has too few living members; choose another.'
        if self.local.caravans.world_active:
            row = self._decorate(key,row)
            required = row['requirements']; entry = ensure_clans(self.game)['records'][key]
            if (rank_of(self.game.rea) < required['rank'] or entry['merit'] < required['merit']
                    or entry['relation'] < required['relation']):
                return (f"This group requires cultivation Rank {required['rank']}, "
                        f"{required['merit']} lifetime merit and {required['relation']} clan relations.")
        members = sorted(row['members'],key=lambda p:(-p['rank'],p['serial']))[:4]
        busy = self.busy_ids(key,include_player=False)
        if any(p['serial'] in busy for p in members): return 'This group is away on an assignment; wait for its return.'
        self.player = dict(clan=key,name=(self.game.nm or 'Wanderer')+' group',
                           members=[p['serial'] for p in members],completed=0,cohesion=10)
        if self.local.caravans.world_active:
            roles = member_roles(members)
            used = set(roles.values())
            self.player.update(id=group_id,source_group=group_id,created=False,name=row['name'],roles=roles,
                               player_role=next(r for r in ROLES if r not in used),policy='Balanced',
                               failed=0,earned=0,merit=0)
        return 'Joined a five-person group: you and four living clan Gu Masters.'

    def student_group(self, key):
        if self.player and self.player['clan'] == key and self.ready(key)[0]: return True
        pop = self.local.caravans.market(key).population
        busy = self.busy_ids(key,False)
        candidates = []
        ordered = sorted(pop.cohorts,key=lambda c:(c.job != 'Academy student',c.rank != 1,c.born*-1,c.first))
        for cohort in ordered:
            if cohort.rank == 0 or cohort.job in BY_ROLE: continue
            serial = cohort.first
            while serial < cohort.first+cohort.count and len(candidates) < 4:
                if getattr(pop,'gu',None):
                    serial = pop.gu.ready_serial(serial,cohort.first+cohort.count,busy)
                    if serial is None: break
                if serial not in busy: candidates.append(serial)
                serial += 1
                if len(candidates) == 4:
                    self.player = dict(clan=key,name=(self.game.nm or 'Student')+' study group',
                                       members=candidates,completed=0,cohesion=10)
                    if self.local.caravans.world_active: self._player_defaults()
                    return True
        return False

    def ready(self, key):
        if not self.player or self.player['clan'] != key: return False,'Form or join a five-person group first.'
        if len(self.player['members']) != 4: return False,'Recruit four clan Gu Masters to complete your five-person group.'
        from field_combat import injured
        recovering = self.local.caravans.market(key).population.recovery
        if (set(self.player['members']).intersection(injured(self.game,key)) or
                any(recovering.get(i,0)>self.local.economy_time for i in self.player['members'])):
            return False,'An injured teammate needs recovery at the academy or inn.'
        pop = self.local.caravans.market(key).population
        members = [pop.resident(i) for i in self.player['members']]
        if any(p is None or p['rank'] < 1 or p['job'] in BY_ROLE for p in members):
            return False,'A teammate is missing or has taken an office. Re-form the group with living Gu Masters.'
        if getattr(pop,'gu',None) and any(not pop.gu.ready(p['serial']) for p in members):
            return False,'A teammate has no fed working Gu. Obtain its feeding materials before the assignment.'
        busy = self.busy_ids(key,False)
        if any(i in busy for i in self.player['members']): return False,'A teammate is already assigned to another duty.'
        return True,''

    def to_state(self):
        if self.local.caravans.world_active and self.player and 'id' not in self.player:
            self._player_defaults()
        return copy.deepcopy(dict(version=2 if self.local.caravans.world_active else 1,
                                  enabled=self.enabled,villages=self.villages,player=self.player))

    def restore(self,state):
        self.enabled,self.villages,self.player = state['enabled'],copy.deepcopy(state['villages']),copy.deepcopy(state['player'])
        self.cache.clear(); self.standing_cache.clear()
        self._workforce_generation+=1
        self._planning_token=None
        self._sync_planning()
        if self.local.caravans.world_active: self._player_defaults()
        for key in self.villages: self.local.caravans.market(key).regional = True
        if self.local.caravans.world_active:
            self.enabled = True
            for coord in self.local.tiles_col: self.activate(coord)
        hall = getattr(getattr(self.game, 'missions', None), 'hall', None)
        if hall is not None:
            hall.reset_local_events()

    def _bind_workers(self, key):
        market=self.local.caravans.market(key)
        market._payroll_local=self.local;market._payroll_key=key
        pop = market.population
        if getattr(pop,'_worker_binding_owner',None) is self:return
        pop._worker_binding_owner=self
        pop.assigned_workers = lambda day,minrank=0,fed_only=False: self.assigned_workers(key,day,minrank,fed_only)
        pop._assigned_workers_binding=pop.assigned_workers
        pop._economic_workforce=lambda day:self.economic_workforce(key,day)

    def economic_workforce(self,key,day):
        """Private immutable inputs shared across unchanged labor intervals.

        Custom assigned-worker callbacks keep their public query sequence.
        Changes to actual mission occupancy, deaths or Gu availability rebuild
        all four counters together; day alone does not discard a valid result.
        """
        pop=self.local.caravans.market(key).population
        if (pop.assigned_workers is not pop._assigned_workers_binding or
            getattr(self.assigned_workers,'__func__',None) is not TeamNetwork.assigned_workers):return None
        pop._sync_demographics();gu=getattr(pop,'gu',None)
        if gu:gu.reconcile()
        serials=self._assigned_ids(key,day)
        stamp=self._workforce_generation,pop.revision,getattr(gu,'availability_revision',None),serials
        cached=getattr(pop,'_economic_workforce_cache',None)
        if cached is not None and cached[0]==stamp:return cached[1]
        pop._assigned_ids_context=(self._workforce_generation,getattr(pop,'_workforce_epoch',None),day),serials
        result=[]
        for rank,fed in ((0,False),(1,True),(2,True),(3,True)):
            jobs=gu.active_jobs(rank) if fed and gu else pop._rank_jobs.get(rank,Counter()).copy()
            for job,count in self.assigned_workers(key,day,rank,fed).items():jobs[job]=max(0,jobs[job]-count)
            result.append(jobs)
        values=tuple(result);pop._economic_workforce_cache=stamp,values
        return values

    def assigned_workers(self, key, day, minrank=0, fed_only=False):
        """Only detailed assignments remove labor; idle group membership does not."""
        if not self.local.caravans.world_active: return Counter()
        pop = self.local.caravans.market(key).population
        scope = getattr(pop,'_workforce_scope',False)
        gu=getattr(pop,'gu',None)
        memo=getattr(pop,'_assigned_scope_cache',None)
        scope_token=(self._workforce_generation,getattr(pop,'_workforce_epoch',None),day,pop.revision,
               getattr(gu,'availability_revision',None))
        query=(minrank,bool(fed_only))
        if scope and not pop._cohorts_dirty and (gu is None or gu.revision==pop.revision):
            if memo is not None and memo[0]==scope_token and query in memo[1]:return memo[1][query].copy()
        phase = (self._workforce_generation,getattr(pop,'_workforce_epoch',None),day)
        cached = getattr(pop,'_assigned_ids_context',None) if scope else None
        if cached is not None and cached[0] == phase:
            serials = cached[1]
        else:
            serials = self._assigned_ids(key,day)
            if scope: pop._assigned_ids_context = phase,serials
        sync = getattr(pop,'_sync_demographics',None)
        if sync is not None: sync()
        gu = getattr(pop,'gu',None)
        if gu:
            gu.reconcile()
        availability = getattr(gu,'availability_revision',None)
        if gu and availability is None:
            availability = tuple((b['first'],b['count'],b['rank'],b['dead'],b['missed_since'] is not None)
                                 for b in gu.primary)
        stamp = (self._workforce_generation,pop.revision,availability,frozenset(serials))
        entry = getattr(pop,'_assigned_worker_counts',None)
        if entry is None or entry[0] != stamp:
            entry = (stamp,{})
            pop._assigned_worker_counts = entry
        token = minrank,bool(fed_only)
        cached = entry[1].get(token)
        if cached is not None:
            if scope:
                if memo is None or memo[0]!=scope_token:memo=pop._assigned_scope_cache=(scope_token,{})
                memo[1][query]=cached
            return cached.copy()
        jobs = Counter()
        for serial in serials:
            index = bisect_right(pop._starts,serial)-1
            if index < 0:
                continue
            cohort = pop.cohorts[index]
            if serial >= cohort.first+cohort.count or cohort.rank < minrank:
                continue
            if fed_only and gu:
                index = bisect_right(gu.starts,serial)-1
                if index < 0:
                    continue
                band = gu.primary[index]
                if (serial >= band['first']+band['count'] or band['dead']
                        or band['missed_since'] is not None or not minrank <= band['rank'] <= cohort.rank):
                    continue
            jobs[cohort.job] += 1
        entry[1][token] = jobs
        if scope:
            phase=(self._workforce_generation,getattr(pop,'_workforce_epoch',None),day,pop.revision,getattr(gu,'availability_revision',None))
            if memo is None or memo[0]!=phase:memo=pop._assigned_scope_cache=(phase,{})
            memo[1][query]=jobs
        return jobs.copy()

    def _assigned_ids(self, key, day):
        """Detailed mission occupancy, reused only inside one atomic market day."""
        serials = task_member_ids(self.villages.get(key,{}).get('tasks',{}),day)
        # A crew can finish and report before the next daily harvest.  Keep
        # its occupied workday accounted for after removing the active task.
        # The bounded history holds at least the current day's 12 active plus
        # four newly dispatched groups, without enumerating ordinary residents.
        serials.update(serial for row in self.villages.get(key,{}).get('history',())
                       if row.get('local_mission_version') == 1
                       and row['start_at'] < day*DAY and row['return_at'] > (day-1)*DAY
                       for serial in row['members'])
        mission = self.game.missions.active
        from field_combat import injured
        serials.update(injured(self.game,key,at=(day-1)*DAY))
        recovery = self.local.caravans.market(key).population.recovery
        serials.update(i for i,t in recovery.items() if t>(day-1)*DAY)
        serials.update(serial for row in getattr(self.game.missions,'history',())
                       if row.get('local_mission_version') == 1 and row.get('clan') == key
                       and row['start_at'] < day*DAY and row['return_at'] > (day-1)*DAY
                       for serial in row['members'])
        if mission and mission['clan'] == key and mission['accepted'] < day*DAY <= mission['deadline']:
            serials.update(mission.get('team',[]))
        return frozenset(serials)

    def next_worker_event(self,key,after_day):
        """Next daily labor boundary from bounded active work/history records."""
        times=[]
        def add(day):
            if day>after_day: times.append(day)
        village=self.villages.get(key,{})
        # Active NPC work/report events already settle the village before
        # changing occupancy. Keep only an unaccounted intraday history tail:
        # a crew returning after today's harvest still occupied tomorrow's
        # workday. Daily/calendar reference schedulers retain all boundaries.
        if (getattr(self.game,'simulation_policy',None)!='monthly' or
                os.environ.get('CULTIVATION_NPC_LABOR_EVENTS')=='1'):
            for task in village.get('tasks',{}).values():
                add(task['start_day']+1);add(task['finish_day']+1)
            for row in village.get('history',()):
                if row.get('local_mission_version')==1:
                    add(row['start_at']//DAY+1);add((row['return_at']+DAY-1)//DAY+1)
        else:
            for row in village.get('history',()):
                if row.get('local_mission_version')==1 and row['return_at']>after_day*DAY:
                    add(row['start_at']//DAY+1);add((row['return_at']+DAY-1)//DAY+1)
        mission=self.game.missions.active
        if mission and mission['clan']==key:
            add(mission['accepted']//DAY+1);add(mission['deadline']//DAY+1)
        for row in getattr(self.game.missions,'history',()):
            if row.get('local_mission_version')==1 and row.get('clan')==key:
                add(row['start_at']//DAY+1);add((row['return_at']+DAY-1)//DAY+1)
        for until in self.local.caravans.market(key).population.recovery.values():
            add((until+DAY-1)//DAY+1)
        academy=getattr(self.game,'academy',{})
        if academy.get('home')==key:
            journey=academy.get('journey') or {}
            for until in journey.get('wounds',{}).values(): add((until+DAY-1)//DAY+1)
        return min(times,default=None)

    def _player_defaults(self):
        if self.player is None: return
        pop = self.local.caravans.market(self.player['clan']).population
        people = [p for serial in self.player['members'] if (p := pop.resident(serial))]
        roles = member_roles(people)
        for serial in self.player['members']:
            if str(serial) not in roles:
                roles[str(serial)] = next(r for r in ROLES if r not in roles.values())
        values = dict(id='Player',source_group=None,created=False,roles=roles,
                      player_role=next((r for r in ROLES if r not in roles.values()),'support'),
                      policy='Balanced',failed=0,earned=0,merit=0)
        for field,value in values.items(): self.player.setdefault(field,value)

    def _standings(self, key, kind):
        market = self.local.caravans.market(key); roster = self.roster(market,kind)
        village = self.villages.get(key,{})
        overrides = {}; party_stamp = None
        if kind == 'Gu' and self.player and self.player['clan'] == key and self.player.get('source_group'):
            bucket = int(self.player['source_group'].split(':')[1])
            members = [p for serial in self.player['members'] if (p := market.population.resident(serial))]
            actor = self._actor()
            overrides[bucket] = members+[actor]
            party_stamp = (bucket,tuple(self.player['members']),actor['rank'],actor['age'])
        stamp = (id(roster),village.get('standings_revision',0),party_stamp)
        cached = self.standing_cache.get((key,kind))
        if cached is None or cached[0] != stamp:
            cached = (stamp,StandingIndex(roster,village.get('standings',{}),overrides))
            self.standing_cache[key,kind] = cached
        return cached[1]

    def _decorate(self, key, row):
        if self.player and self.player['clan'] == key and self.player.get('source_group') == row['id']:
            pop = self.local.caravans.market(key).population
            row['members'] = [p for serial in self.player['members'] if (p := pop.resident(serial))]+[self._actor()]
            row['roles'] = dict(self.player['roles'],**{'-1':self.player['player_role']})
        for person in row['members']: person['role'] = row['roles'][str(person['serial'])]
        record = self.villages.get(key,{}).get('standings',{}).get(row['id'],{})
        row.setdefault('score',base_score(row['members'])+service_score(record))
        row.setdefault('position',self._standings(key,row['kind']).position(row['bucket']))
        row.update(completed=record.get('completed',0),failed=record.get('failed',0),earned=record.get('earned',0))
        score = row['score']
        row['requirements'] = dict(rank=2 if score >= 350 else 1,
                                   merit=100 if score >= 350 else 30 if score >= 250 else 15 if score >= 200 else 0,
                                   relation=15 if score >= 350 else 5 if score >= 250 else 0)
        busy = self.busy_ids(key,False)
        row['status'] = 'On assignment' if any(p['serial'] in busy for p in row['members']) else 'Available'
        if self.player and self.player['clan'] == key and self.player.get('source_group') == row['id']:
            row['status'] = 'Your group'
        elif self.player and self.player['clan'] == key and any(p['serial'] in self.player['members'] for p in row['members']):
            row['status'] = 'Members recruited'
        return row

    def rows(self, key, kind='Gu', offset=0, limit=40):
        """Paged local standings, with one virtual span per demographic range."""
        if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError('Invalid group page.')
        index = self._standings(key,kind)
        own = self.player if kind == 'Gu' and self.player and self.player['clan'] == key and self.player.get('created') else None
        if own is None:
            return [self._decorate(key,row) for row in index.page(offset,limit)]
        pop = self.local.caravans.market(key).population
        members = [pop.resident(i) for i in own['members']]
        members = [p for p in members if p]
        actor = self._actor()
        for p in members: p['role'] = own['roles'].get(str(p['serial']),'frontline')
        score = base_score(members+[actor])+service_score(self.villages.get(key,{}).get('standings',{}).get('Player',{}))
        position = 1+sum(end-start for value,start,end in index.spans if value >= score)
        # Insert one owned group into an otherwise compressed sorted roster.
        start = offset-(1 if offset >= position else 0)
        result = index.page(max(0,start),limit)
        for row in result:
            if row['position'] >= position: row['position'] += 1
            self._decorate(key,row)
        if offset < position <= offset+limit:
            result.insert(position-offset-1,dict(id='Player',kind='Gu',name=own['name'],rank=actor['rank'],members=members+[actor],
                    position=position,score=score,requirements=dict(rank=2,merit=0,relation=0),status='Your group',
                    completed=own['completed'],failed=own.get('failed',0),earned=own.get('earned',0)))
        return result[:limit]

    standings = rows

    def _actor(self):
        profile = self.game.character or {}
        from mortal_life import age as current_age
        age = current_age(profile,self.local.economy_time)
        return dict(serial=-1,name=self.game.nm or 'You',rank=rank_of(self.game.rea),age=age,
                    role=self.player.get('player_role','leader') if self.player else 'leader',job='Group member',gu=[])

    def record_result(self, key, group_id, success, reward=0, merit=0):
        village = self.villages[key]
        records = village.setdefault('standings',{})
        record = records.setdefault(group_id,dict(completed=0,failed=0,earned=0,merit=0,last_day=self.local.caravans.day))
        record['completed' if success else 'failed'] += 1
        if success:
            record['earned'] += reward; record['merit'] += merit
        record['last_day'] = self.local.caravans.day
        # Keep only groups with recent individual activity. Every other group
        # continues to exist through the virtual demographic roster.
        while len(records) > 128:
            protected = self.player.get('id') if self.player and self.player['clan'] == key else None
            oldest = min((ident for ident in records if ident != protected),key=lambda ident:(records[ident]['last_day'],ident))
            del records[oldest]
        village['standings_revision'] = village.get('standings_revision',0)+1
        if self.player and self.player['clan'] == key and group_id == self.player.get('id'):
            self.player['failed'] = record['failed']; self.player['earned'] = record['earned']; self.player['merit'] = record['merit']

    def _management(self):
        here = self.game.missions.here()
        if here is None: return None,'Visit your clan to manage a group.'
        key,tribe = here
        if ensure_clans(self.game)['member'] != key: return None,'Join this clan before organizing its Gu Masters.'
        if self.game.academy['status'] not in ('Graduated','Legacy'): return None,'Graduate from the academy before leading a field group.'
        if self.game.missions.active: return None,'Finish your accepted mission before changing the group.'
        return (key,tribe),''

    def create(self, name):
        here,message = self._management()
        if here is None: return message
        if rank_of(self.game.rea) < 2: return 'Reach cultivation Rank 2 before founding your own group.'
        if not isinstance(name,str) or not name.strip() or len(name.strip()) > 80: return 'Choose a group name between 1 and 80 letters.'
        key,tribe = here
        self.player = dict(clan=key,name=name.strip(),members=[],completed=0,cohesion=10,
                           id='Player',source_group=None,created=True,roles={},player_role='leader',
                           policy='Balanced',failed=0,earned=0,merit=0)
        self.villages[key].get('standings',{}).pop('Player',None)
        self.villages[key]['standings_revision'] = self.villages[key].get('standings_revision',0)+1
        return 'Group registered. Recruit four living Gu Masters; you are its Rank 2 captain.'

    def _owned(self):
        here,message = self._management()
        if here is None: return None,message
        if not self.player or self.player['clan'] != here[0] or not self.player.get('created'):
            return None,'Found your own group at Rank 2 before managing recruits and duties.'
        return here,''

    def leave(self):
        if self.game.missions.active: return 'Finish your accepted mission before leaving the group.'
        if self.player is None: return 'You have no current group.'
        self.player = None
        return 'Left the group. Its clan residents return to their ordinary duties.'

    def candidate_count(self, key):
        pop = self.local.caravans.market(key).population
        return sum(end-first for first,end in demographic_spans(pop,'Gu'))

    def candidates(self, key, offset=0, limit=40):
        if type(offset) is not int or offset < 0 or not 1 <= limit <= 100: raise ValueError('Invalid recruit page.')
        pop = self.local.caravans.market(key).population
        rows = []; before = 0; busy = self.busy_ids(key)
        entry = ensure_clans(self.game)['records'][key]
        for first,end in demographic_spans(pop,'Gu'):
            if before+end-first <= offset:
                before += end-first; continue
            start = first+max(0,offset-before)
            for serial in range(start,min(end,start+limit-len(rows))):
                person = pop.resident(serial)
                if serial in busy: reason = 'Already assigned to a group or caravan'
                elif not eligible(person,'Gu'): reason = 'Needs a fed working Gu'
                elif person['rank'] > rank_of(self.game.rea): reason = 'Will only follow a captain of equal or higher cultivation'
                elif entry['people'].get(person['id'],0) <= -25: reason = 'Personal relations are hostile'
                else: reason = ''
                person.update(available=not reason,reason=reason)
                rows.append(person)
            before += end-first
            if len(rows) == limit: break
        return rows

    def recruit(self, serial):
        here,message = self._owned()
        if here is None: return message
        if type(serial) is not int: return 'Choose a living clan resident.'
        if len(self.player['members']) >= 4: return 'A five-person group already has its four teammates.'
        key,tribe = here; pop = tribe['market'].population
        person = pop.resident(serial)
        if not eligible(person,'Gu'): return 'Recruit an adult clan Gu Master with a fed working Gu.'
        if serial in self.busy_ids(key): return 'This Gu Master is already assigned to another duty or your group.'
        if person['rank'] > rank_of(self.game.rea): return 'A recruit will only follow a captain of equal or higher cultivation.'
        if ensure_clans(self.game)['records'][key]['people'].get(person['id'],0) <= -25: return 'This resident refuses while personal relations are hostile.'
        self.player['members'].append(serial)
        used = set(self.player['roles'].values())
        role = next(r for r in ROLES[1:] if r not in used)
        self.player['roles'][str(serial)] = role
        return f"Recruited {person['name']} as {role}. The group now has {len(self.player['members'])+1}/5 members."

    def dismiss(self, serial):
        here,message = self._owned()
        if here is None: return message
        if serial not in self.player['members']: return 'Select one of your current teammates.'
        self.player['members'].remove(serial); self.player['roles'].pop(str(serial),None)
        self.player['cohesion'] = max(0,self.player['cohesion']-3)
        return 'Teammate released to ordinary clan duties; group cohesion -3.'

    def set_role(self, serial, role):
        here,message = self._owned()
        if here is None: return message
        if role not in ROLES: return 'Choose leader, frontline, scout, support or defense.'
        if serial in ('player',-1): return 'You are the captain of the group you founded.'
        if serial not in self.player['members']: return 'Select one of your current teammates.'
        if role == 'leader': return 'You hold the captain role in your own group.'
        old = self.player['roles'][str(serial)]
        for other,assigned in self.player['roles'].items():
            if assigned == role: self.player['roles'][other] = old
        self.player['roles'][str(serial)] = role
        return f'Duties assigned: {role}; overlapping duties were exchanged.'

    def set_policy(self, policy):
        here,message = self._owned()
        if here is None: return message
        if policy not in POLICIES: return 'Choose Balanced, Cautious or Ambitious mission policy.'
        self.player['policy'] = policy
        return f'Group policy set to {policy}.'

    def group_effects(self, key):
        """Concrete mission effects for a prepared complementary five-member team."""
        if not self.player or self.player['clan'] != key or len(self.player['members']) != 4:
            return dict(route_security=0,duration_multiplier=1.0)
        roles = set(self.player.get('roles',{}).values()) | {self.player.get('player_role','frontline')}
        complete = roles == set(ROLES)
        policy = self.player.get('policy','Balanced')
        pop = self.local.caravans.market(key).population
        bonus = 0
        for serial in self.player['members']:
            person = pop.resident(serial)
            if person is None: continue
            ready_slots = {w['slot'] for w in person.get('gu',[]) if not w['hungry'] and w['rank'] <= person['rank']}
            role = self.player.get('roles',{}).get(str(serial))
            if role == 'frontline' and person['job'] == 'Gu guard' and 0 in ready_slots: bonus += 1
            if role == 'defense' and 1 in ready_slots: bonus += 1
            if role == 'scout' and 2 in ready_slots: bonus += 2
            if role == 'support' and person['job'] in ('Gu farmer','Gu artisan','Resource keeper') and 0 in ready_slots: bonus += 1
        return dict(route_security=(bonus if complete else 0)+(3 if policy == 'Cautious' else 0),
                    duration_multiplier=1.25 if policy == 'Cautious' else .85 if policy == 'Ambitious' else 1.0)
