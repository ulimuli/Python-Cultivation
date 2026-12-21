"""A shared, bounded clan board; every accepted job has one claimant and escrow.

Unclaimed notices are offers, not money. Resident ranges represent the whole
population while at most twelve groups per settlement work on detailed jobs.
"""
import copy
import math
import heapq
from contextlib import nullcontext
from functools import lru_cache

from economy import DAY, resource, _native, TribeMarket
from teams import eligible, simulation_resident, _native_cohorts, TeamNetwork

_STANDARD_ELIGIBLE = eligible
_STANDARD_CHOOSE = TeamNetwork._choose
_STANDARD_RESERVE = TribeMarket.reserve


KINDS = ('watch', 'patrol', 'repair', 'provisions', 'escort', 'discovery')
CENTRES = ('Granary', 'Market', 'Clan Hall', 'Academy', 'Workshop', 'Village gate')
BUILDINGS = ('Granary doors', 'Market stalls', 'Academy benches', 'Workshop tools',
             'Watch platforms', 'Storehouse roof', 'Gate hinges', 'Treasury shelves')
_WATCH_REASON = 'Guard residents and stores; living teammates need fed Gu throughout the duty.'
_WATCH_POSTINGS = tuple((f'watch:{centre}:{shift}',f'{centre}: watch {shift+1}',
                        2 if centre == 'Village gate' and shift == 3 else 1,
                        14 if centre == 'Village gate' and shift == 3 else 8,
                        8 if centre == 'Village gate' and shift == 3 else 4,
                        4 if centre == 'Village gate' and shift == 3 else 2,shift)
                       for centre in CENTRES for shift in range(4))
_REPAIR_POSTINGS = tuple((resource(('Wood path','Metal path','Earth path')[i%3])['item'],
                          (100,40,80)[i%3],building.lower()) for i,building in enumerate(BUILDINGS))
_HALL_FOOD = resource('Food path')['item']


def _mission_copy(value):
    kernel=getattr(_native,'mission_copy',None)
    if kernel is not None:
        result=kernel(value)
        if result is not NotImplemented: return result
    return copy.deepcopy(value)


class _Offer(dict):
    """A board notice with a mutation counter; snapshots remain ordinary data."""
    def __init__(self, values):
        super().__init__(values)
        self.revision = 0

    def __setitem__(self, key, value):
        dict.__setitem__(self,key,value); self.revision += 1

    def __delitem__(self, key):
        dict.__delitem__(self,key); self.revision += 1

    def update(self, *args, **kwargs):
        dict.update(self,*args,**kwargs); self.revision += 1

    def setdefault(self, key, default=None):
        if key not in self: self[key] = default
        return self[key]

    def pop(self, key, *default):
        self.revision += 1; return dict.pop(self,key,*default)

    def popitem(self):
        self.revision += 1; return dict.popitem(self)

    def clear(self):
        dict.clear(self); self.revision += 1

    def __ior__(self, other):
        self.update(other); return self

    def __deepcopy__(self, memo):
        result = {}; memo[id(self)] = result
        result.update((copy.deepcopy(key,memo),copy.deepcopy(value,memo)) for key,value in self.items())
        return result


@lru_cache(maxsize=32)
def _journey_layout(seed, layout_version):
    """Transient pure geometry shared by a settlement's consecutive claims."""
    from frontier import itinerary
    return itinerary(seed, layout_version)


@lru_cache(maxsize=65536)
def local_journey(seed, ident, kind, title, layout_version=3):
    """Pure, growth-stable local itinerary, shared with save validation."""
    from village_missions import destination
    # Keep scalar durations across a large world; a 512-entry cache thrashed on
    # every daily pass through thousands of villages and repeated their exact
    # geometry searches. No population, ownership or GUI state is retained.
    layout = _journey_layout(seed, layout_version)
    origin = layout.landmark('Mission Board').entrance
    _, _, coord = destination(layout, dict(id=ident, kind=kind, title=title))
    route = layout.route(origin, coord)
    distance = sum(abs(b[0]-a[0])+abs(b[1]-a[1]) for a, b in zip(route, route[1:]))
    return max(60, math.ceil(distance*3.6))  # Five-metre cells at five km/h.


class MissionHall:
    def __init__(self, missions):
        self.missions = missions
        self.villages = {}
        self._local_events = []
        self._legacy_events = []
        self._legacy_index_token = None
        self._offer_cache = {}
        self._journeys = {}
        self._journey_source = local_journey

    def journey(self,seed,ident,kind,title,layout_version=3):
        """Keep scalar itineraries with their settlement, avoiding LRU churn.

        The shared 65k-entry cache cannot retain the possible postings of a
        multi-thousand-village world. Geometry remains transient and no tile,
        resident or route object is retained in this bounded per-owner cache.
        """
        if self._journey_source is not local_journey:
            self._journeys.clear();self._journey_source=local_journey
        rows=self._journeys.get(seed)
        if rows is None:rows=self._journeys[seed]={}
        token=ident,kind,title,layout_version
        value=rows.get(token)
        if value is None:
            value=local_journey(seed,ident,kind,title,layout_version)
            if len(rows)>=128:rows.clear()
            rows[token]=value
        return value

    def _schedule_local(self, key, ident, task):
        if task.get('local_mission_version') != 1:
            return
        if not task['work_done']:
            heapq.heappush(self._local_events, (task['work_end'], 0, key, ident))
        heapq.heappush(self._local_events, (task['return_at'], 1, key, ident))

    def _schedule_legacy(self,key,ident,task):
        if task.get('local_mission_version')==1: return
        heapq.heappush(self._legacy_events,(task['finish_day'],key,ident))

    def _ensure_legacy_index(self):
        villages=self.game.teams.villages
        token=id(villages),len(villages)
        if self._legacy_index_token==token: return
        self._legacy_events.clear()
        for key,village in villages.items():
            for ident,task in village['tasks'].items(): self._schedule_legacy(key,ident,task)
        self._legacy_index_token=token

    def next_legacy_event(self):
        self._ensure_legacy_index()
        while self._legacy_events:
            at,key,ident=self._legacy_events[0]
            task=self.game.teams.villages.get(key,{}).get('tasks',{}).get(ident)
            if task is not None and task.get('local_mission_version')!=1 and at==task['finish_day']:
                return at
            heapq.heappop(self._legacy_events)
        return None

    def reset_local_events(self):
        """Reconstruct the derived due heap once after the team ledger restores."""
        self._local_events.clear()
        self._legacy_events.clear()
        for key, village in self.game.teams.villages.items():
            for ident, task in village['tasks'].items():
                self._schedule_local(key, ident, task)
                self._schedule_legacy(key,ident,task)
        self._legacy_index_token=id(self.game.teams.villages),len(self.game.teams.villages)

    def due_event_keys(self,day, *, seconds=None):
        """Read only active due heap branches, without a full-village scan."""
        self.next_local_event(); self.next_legacy_event()
        result=set()
        for heap,limit,local in ((self._local_events,day*DAY if seconds is None else seconds,True),
                                (self._legacy_events,day,False)):
            stack=[0]
            while stack:
                index=stack.pop()
                if index>=len(heap): continue
                row=heap[index]
                if row[0]>limit: continue
                if local: at,phase,key,ident=row
                else: at,key,ident=row
                task=self.game.teams.villages.get(key,{}).get('tasks',{}).get(ident)
                if task is not None:
                    if local:
                        if (task.get('local_mission_version')==1 and at==task['work_end' if phase==0 else 'return_at']
                                and (phase==1 or not task['work_done'])): result.add(key)
                    elif task.get('local_mission_version')!=1 and at==task['finish_day']: result.add(key)
                stack.extend((index*2+1,index*2+2))
        return result

    def advance_legacy_steps(self,day):
        while (at:=self.next_legacy_event()) is not None and at<=day:
            _,key,ident=heapq.heappop(self._legacy_events)
            village=self.game.teams.villages[key];task=village['tasks'][ident]
            if 'offer' not in task:
                yield from self.game.teams._tick_steps(day,{key},legacy_only=True)
                for other,record in village['tasks'].items():
                    if 'offer' not in record: self._schedule_legacy(key,other,record)
                continue
            if task['offer']['kind']=='escort':
                shipment=self.network.shipments.get(task['offer']['shipment'])
                if shipment and shipment['stage'] in ('Preparing','Traveling') and day<task['deadline']:
                    task['finish_day']=min(task['deadline'],max(day+1,shipment['arrival_day']))
                    self._schedule_legacy(key,ident,task)
                    yield None
                    continue
            self._finish(key,ident,task,day)
            yield None

    def next_local_event(self, now=None):
        """Next exact work/report time; stale entries cost only one heap pop."""
        while self._local_events:
            at, phase, key, ident = self._local_events[0]
            task = self.game.teams.villages.get(key, {}).get('tasks', {}).get(ident)
            if (task is not None and task.get('local_mission_version') == 1
                    and at == task['work_end' if phase == 0 else 'return_at']
                    and (phase == 1 or not task['work_done'])):
                return at
            heapq.heappop(self._local_events)
        return None

    def advance_local(self, now):
        for _ in self.advance_local_steps(now):
            pass

    def advance_local_steps(self, now):
        """Resolve due bounded tasks, never scan all villages during a minute."""
        while (at := self.next_local_event()) is not None and at <= now:
            _, phase, key, ident = heapq.heappop(self._local_events)
            task = self.game.teams.villages[key]['tasks'][ident]
            if phase == 0:
                self._perform_local_work(key, task)
            else:
                self._finish(key, ident, task, at//DAY, reported_at=at)
            yield None

    @property
    def game(self): return self.missions.game

    @property
    def network(self): return self.game.loc_sys.caravans

    def state(self, key):
        return self.villages.setdefault(key, dict(offers={}, cooldowns={}))

    def refresh(self, key, day=None):
        day = self.network.day if day is None else day
        hall = self.state(key)
        hall['cooldowns'] = {i:until for i,until in hall['cooldowns'].items() if until > day}
        market = self.network.market(key); pop = market.population
        tribe = self.network._villages[key]
        # Canonical clan keys carry their coordinate. Resolve it directly and
        # retain an identity fallback for custom/legacy settlement registries.
        try:
            coord = tuple(map(int,key.partition(':')[0].split(',')))
            if not any(t is tribe for t in self.game.loc_sys.tiles_col.get(coord,())): raise ValueError
        except ValueError:
            coord = next(c for c,ts in self.game.loc_sys.tiles_col.items() if any(t is tribe for t in ts))
        tasks = self.game.teams.villages.get(key, {}).get('tasks', {})
        kernel=getattr(_native,'task_offer_ids',None)
        occupied=kernel(tasks) if kernel is not None else NotImplemented
        if occupied is NotImplemented:
            occupied = {t['offer']['id'] for t in tasks.values() if 'offer' in t}
        if self.missions.active and self.missions.active['clan'] == key:
            occupied.add(self.missions.active['id'])
        previous = {ident:o for ident,o in hall['offers'].items()
                    if o['deadline'] > day*DAY and ident not in occupied}
        hall['offers'] = {}
        routes = (self.network.local_routes(key) if hasattr(self.network,'local_routes') else
                  sorted((r for r in self.network.routes.values() if key in (r['a'],r['b']) and not r.get('retired')),key=lambda r:r['id']))
        hosts = {}; reserves = None
        reserve_method=market.reserve
        standard_reserve=getattr(reserve_method,'__func__',None) is _STANDARD_RESERVE
        templates = self._offer_cache.setdefault(key,{})
        def reserve(item):
            nonlocal reserves
            if standard_reserve:
                if reserves is None: reserves=market.demand()
                return reserves.get(item,0)
            if reserves is None: reserves={}
            if item not in reserves: reserves[item] = reserve_method(item)
            return reserves[item]
        def post(token, kind, title, reason, reward, merit, role, hours=8, rank=1, deadline_days=14, **fields):
            ident = key+'|hall|'+token
            if ident in occupied or hall['cooldowns'].get(ident, 0) > day:
                hall['offers'].pop(ident, None); return
            if role not in hosts:
                reader = getattr(pop,'officeholder_id',None)
                if reader is not None:
                    hosts[role] = reader(role)
                else:
                    host = pop.officeholder(role)
                    hosts[role] = host['id'] if host is not None else None
            host_id = hosts[role]
            if host_id is None or kind != 'escort' and reward > market.primeval_stones:
                hall['offers'].pop(ident, None); return
            signature = (kind,title,reason,reward,merit,role,hours,rank,deadline_days,
                         fields,host_id,coord,tribe['name'])
            cached = templates.get(token) if kind != 'escort' else None
            if (cached is not None and cached[0] == signature and cached[1].revision == cached[2]
                    and previous.get(ident) is cached[1] and tuple(cached[1]['coord']) == coord):
                hall['offers'][ident] = cached[1]
                return
            offer = _Offer(dict(id=ident, clan=key, coord=list(coord), clan_name=tribe['name'],
                         kind=kind, title=title, reason=reason, reward=reward, merit=merit,
                         issuer=host_id, role=role, rank=rank, duration=hours, hours=hours,
                         member=kind != 'provisions', deadline=(day+deadline_days)*DAY,
                         status='Available', hall=True, **fields))
            # Keep an offer's deadline stable while somebody browses the board.
            offer['deadline'] = previous.get(ident, offer)['deadline']
            hall['offers'][ident] = offer
            if kind != 'escort':
                templates[token] = signature,offer,offer.revision
                # Fixed objective slots have bounded caches even if a custom
                # catalogue changes repeatedly during a long running session.
                while len(templates) > 128:
                    del templates[next(iter(templates))]
        # Guard shifts remain necessary even after a successful patrol: route
        # security decays with time, and the village has stores worth defending.
        native_watch=getattr(_native,'watch_offers',None)
        watches=NotImplemented
        if native_watch is not None:
            reader=getattr(pop,'officeholder_id',None)
            if reader is not None: host=reader('Guard captain')
            else:
                owner=pop.officeholder('Guard captain')
                host=owner['id'] if owner is not None else None
            hosts['Guard captain']=host
            watches=native_watch(hall['offers'],templates,previous,occupied,hall['cooldowns'],
                key,coord,tribe['name'],host,market.primeval_stones,routes,day,
                _WATCH_POSTINGS,_Offer,_WATCH_REASON,'Guard captain')
        if watches is NotImplemented:
            for token,title,rank,reward,merit,gain,shift in _WATCH_POSTINGS:
                post(token,'watch',title,_WATCH_REASON,reward,merit,'Guard captain',
                     rank=rank,route=routes[shift%len(routes)]['id'] if routes else None,
                     security_gain=gain)
        world = getattr(self.game,'wild',None)
        district = world['districts'].get(key) if world else None
        if district and district['tide']:
            post('tide','patrol' if routes else 'watch','Emergency response: beast tide',
                 'Drive beasts off the approach and reinforce the gate before caravans arrive.',
                 30,16,'Guard captain',hours=12,rank=2,deadline_days=4,
                 route=routes[0]['id'] if routes else None,security_gain=18)
        if district and district['war']:
            post('border','watch','Border conflict: hold the pass',
                 'Prevent raids on the supply line during the clan conflict.',
                 20,12,'Guard captain',hours=10,rank=1,deadline_days=5,
                 route=routes[-1]['id'] if routes else None,security_gain=12)
        refreshed=self._refresh_native(key,day,tribe,coord,market,pop,hall,templates,previous,
                                       occupied,routes,hosts,reserve,standard_reserve)
        if refreshed is not NotImplemented:
            return list(hall['offers'].values())
        for route in routes[:4]:
            danger = self.network.danger(route)
            security = self.network.security(route)
            for sector in range(3):
                rank = 2 if danger >= 30 and sector == 2 else 1
                post(f'patrol:{route["id"]}:{sector}', 'patrol', f'Trail patrol: sector {sector+1}',
                     f'Route to {route["b"] if route["a"] == key else route["a"]}; danger {danger}%, security {security}/100.',
                     12 if rank == 1 else 20, 8 if rank == 1 else 12, 'Guard captain',
                     hours=16 if rank == 1 else 24, rank=rank, route=route['id'],
                     security_gain=8 if rank == 1 else 12)
        for index, building in enumerate(BUILDINGS):
            item = resource(('Wood path', 'Metal path', 'Earth path')[index%3])['item']
            amount = (100,40,80)[index%3]
            if market.goods[item]['amount'] >= amount+reserve(item):
                post('repair:'+str(index), 'repair', 'Repair '+building.lower(),
                     f'Consume {amount} {item} for clan buildings. Materials cannot be used twice.',
                     math.ceil(amount*market.goods[item]['value'])+4, 3, 'Treasury steward',
                     hours=8,rank=0, materials={item:amount}, route=None)
            else:
                hall['offers'].pop(key+'|hall|repair:'+str(index), None)
        food = resource('Food path')['item']
        available = max(0,market.goods[food]['amount']-reserve(food))
        incoming = self.network.incoming(key,food)
        need = max(0,pop.total*60-pop.food-incoming)
        remaining = min(available,need)
        for lot in range(6):
            ident = key+'|hall|granary:'+str(lot)
            amount = min(3000,remaining); remaining -= amount
            if amount:
                post('granary:'+str(lot), 'provisions', f'Granary ration delivery {lot+1}',
                     f'Move {amount:,} rations into the clan granary; reserve {pop.food/max(1,pop.total):.1f} days.',
                     math.ceil(amount*market.goods[food]['value'])+4, 4, 'Treasury steward',
                     hours=8,rank=0, item=food, quantity=amount, route=None)
            else: hall['offers'].pop(ident, None)
        record = self.game.gu.shop(key, tribe)
        wild = record['wild']
        active=getattr(wild,'active',None)
        discoveries=(sorted(active)[:6] if active is not None else
                     sorted(ident for ident,n in wild.items() if n)[:6])
        for ident in discoveries:
            spec = self.game.gu.data['worms'][ident]
            post('discovery:'+ident, 'discovery', 'Find '+spec['name'],
                 f"Search local Rank {spec['rank']} {spec['rarity']} {spec['path']} habitats. A wild specimen is reported; capture it unrefined.",
                 4*spec['rank'], 6, 'Guard captain', hours=8*spec['rank'], rank=spec['rank'],
                 gu_definition=ident, route=None)
        shipments = (self.network.source_shipments(key) if hasattr(self.network,'source_shipments') else
                     (s for s in self.network.shipments.values() if s['source'] == key))
        for shipment in shipments:
            if shipment['source'] != key or shipment['stage'] != 'Preparing' or shipment['escort'] or shipment.get('npc_team') or shipment['fee'] < shipment['escort_pay']:
                continue
            post('escort:'+shipment['id'], 'escort', 'Escort caravan '+shipment['id'],
                 f'Guard a real convoy to {shipment["target"]}. Return when it reaches its trading stop.',
                 shipment['escort_pay'], 12, 'Caravan merchant', hours=route_hours(self.network,shipment),
                 rank=2,deadline_days=max(14,shipment['arrival_day']+3-day),shipment=shipment['id'], route=shipment['route'])
        # Invalidated convoy notices must not survive a departure or a claim.
        for ident,offer in list(hall['offers'].items()):
            if offer['kind'] == 'escort':
                s = self.network.shipments.get(offer['shipment'])
                if s is None or s['stage'] != 'Preparing' or s['escort'] or s.get('npc_team'):
                    del hall['offers'][ident]
        return list(hall['offers'].values())

    def _refresh_native(self,key,day,tribe,coord,market,pop,hall,templates,previous,
                        occupied,routes,hosts,reserve,standard_reserve):
        kernel=getattr(_native,'mission_refresh',None)
        if kernel is None or not standard_reserve: return NotImplemented
        def host(role):
            if role not in hosts:
                reader=getattr(pop,'officeholder_id',None)
                if reader is not None: hosts[role]=reader(role)
                else:
                    person=pop.officeholder(role)
                    hosts[role]=person['id'] if person is not None else None
            return hosts[role]
        guard=host('Guard captain'); treasurer=host('Treasury steward'); merchant=host('Caravan merchant')
        reserve_items=dict.fromkeys([entry[0] for entry in _REPAIR_POSTINGS]+[_HALL_FOOD])
        reserved={name:reserve(name) for name in reserve_items}
        route_data=[(route,self.network.danger(route),self.network.security(route)) for route in routes[:4]]
        record=self.game.gu.shop(key,tribe); wild=record['wild']; active=getattr(wild,'active',None)
        discoveries=(sorted(active)[:6] if active is not None else sorted(i for i,n in wild.items() if n)[:6])
        shipments=(list(self.network.source_shipments(key)) if hasattr(self.network,'source_shipments') else
                   [s for s in self.network.shipments.values() if s['source']==key])
        return kernel(hall['offers'],templates,previous,occupied,hall['cooldowns'],key,coord,tribe['name'],
            market.primeval_stones,day,_Offer,guard,treasurer,merchant,route_data,market.goods,
            _REPAIR_POSTINGS,_HALL_FOOD,pop.food,pop.total,self.network.incoming(key,_HALL_FOOD),
            reserved,discoveries,self.game.gu.data['worms'],shipments,self.network.routes)

    def available(self, key):
        return copy.deepcopy(self.refresh(key))

    def claimed(self, offer):
        self.state(offer['clan'])['offers'].pop(offer['id'], None)

    def finished(self, offer, success, day):
        self.claimed(offer)
        self.state(offer['clan'])['cooldowns'][offer['id']] = day+(3 if success else 1)
        # IDs are fixed objective slots: this ledger never grows with the years.

    def effect(self, offer, day):
        if offer['kind'] in ('watch','patrol','repair'):
            village = self.game.teams.villages[offer['clan']]
            gain = offer.get('security_gain',1)
            village['security'] = min(100,village['security']+gain)
            route = self.network.routes.get(offer.get('route'))
            if route:
                route['security'] = min(100,self.network.security(route)+gain)
                route['secured_day'] = day

    def _group_ready(self, population, task):
        """The actual living crew, including its surviving leader and fed Gu."""
        offer = task['offer']
        pop = population
        native_ready = getattr(_native,'native_group_ready',None)
        if native_ready is not None and eligible is _STANDARD_ELIGIBLE and task['kind'] in ('Gu','Mortal'):
            sync = getattr(pop,'_sync_demographics',None)
            if sync is not None: sync()
            gu = getattr(pop,'gu',None)
            if gu: gu.reconcile()
            result = native_ready(_native_cohorts(pop),gu._resident_slots if gu else None,
                                  pop.day,task['members'],task['kind'] == 'Gu',task['roles'],
                                  offer['rank'] if task['kind'] == 'Gu' else 0)
            if result is not NotImplemented: return result
        survivors = [p for serial in task['members'] if eligible(p := simulation_resident(pop,serial),task['kind'])]
        leaders = [serial for serial,role in task['roles'].items() if role == 'leader']
        return (len(survivors) >= 3 and any(str(p['serial']) in leaders for p in survivors)
                and (task['kind'] != 'Gu' or max((p['rank'] for p in survivors),default=0) >= offer['rank']))

    def _perform_local_work(self, key, task):
        """One physical handover/effect at the objective; no reward is paid."""
        kernel=None if self._district_patrol(key,task) else getattr(_native,'mission_work',None)
        if (kernel is not None and eligible is _STANDARD_ELIGIBLE
                and getattr(self._group_ready,'__func__',None) is _STANDARD_READY):
            result=kernel(self,key,task)
            if result is not NotImplemented: return result
        if task['work_done']:
            return
        market = self.network.market(key); pop = market.population
        offer = task['offer']
        success = self._group_ready(pop, task)
        if success:
            from field_combat import npc_patrol
            success = npc_patrol(self.game,task)
            if success and self._district_patrol(key,task):
                from resident_life import patrol
                success = patrol(self.game,task)
        if offer['kind'] == 'provisions':
            success = success and pop.total*90-pop.food >= task['cargo']
            if success: pop.food += task['cargo']; task['cargo'] = 0
        if success:
            self.effect(offer, task['work_end']//DAY)
        task['work_done'] = True
        task['work_success'] = bool(success)

    def _finish(self, key, ident, task, day, *, reported_at=None):
        result = self._settle_report(key,ident,task,day,reported_at=reported_at)
        if result and task['kind']=='Gu':
            from resident_life import report
            task = _mission_copy(task)
            history = self.game.teams.villages[key]['history'][-1]
            report(self.network.market(key),task['members'],history['result']=='Completed',
                   history['paid'],task['offer']['merit'],day*DAY if reported_at is None else reported_at,
                   task['roles'],task.get('start_at',task['start_day']*DAY),bonus=True)
        return result

    def _district_patrol(self,key,task):
        wild = getattr(self.game,'wild',None)
        if not (wild and key in wild['districts'] and task.get('local_mission_version')==1
                and task['kind']=='Gu' and _mission_copy(task)['offer']['kind']=='patrol'):
            return False
        # The supervised academy trail already resolves its own finite packs.
        return not (self.game.academy.get('journey') and self.game.academy.get('home')==key)

    def _settle_report(self,key,ident,task,day,*,reported_at=None):
        kernel=None if self._district_patrol(key,task) else getattr(_native,'mission_finish',None)
        if (kernel is not None and eligible is _STANDARD_ELIGIBLE
                and getattr(self._group_ready,'__func__',None) is _STANDARD_READY
                and getattr(self._perform_local_work,'__func__',None) is _STANDARD_WORK):
            result=kernel(self,key,ident,task,day,day*DAY if reported_at is None else reported_at)
            if result is not NotImplemented: return result
        market = self.network.market(key); pop = market.population
        village = self.game.teams.villages[key]; offer = task['offer']
        physical = task.get('local_mission_version') == 1
        at = day*DAY if reported_at is None else reported_at
        if physical:
            if at < task['return_at']:
                return False
            if not task['work_done']:
                self._perform_local_work(key, task)
            success = task['work_success'] and self._group_ready(pop, task)
        else:
            success = self._group_ready(pop, task)
            if offer['kind'] == 'provisions':
                success = success and pop.total*90-pop.food >= task['cargo']
                if success: pop.food += task['cargo']; task['cargo'] = 0
        if offer['kind'] == 'escort':
            s = self.network.shipments.get(offer['shipment'])
            success = success and s is not None and s['lost'] < s['original'] and s['stage'] in ('Returning','Unloading')
            if s:
                s.pop('npc_team', None); s.pop('group_bonus',None)
        if success:
            if offer['kind'] == 'discovery':
                record = self.game.gu.state['markets'][key]; gu_id = offer['gu_definition']
                if not record['stock'][gu_id]:
                    record['feeding_clock'][gu_id] = at; record['hungry_since'][gu_id] = None
                record['stock'][gu_id] += 1
            from payroll import receive_bonus
            receive_bonus(market,task['escrow']); village['completed'] += 1
            if not physical:
                self.effect(offer,day)
        else:
            if offer['kind'] == 'discovery':
                self.game.gu.state['markets'][key]['wild'][offer['gu_definition']] += 1
            if offer['kind'] == 'escort' and (s := self.network.shipments.get(offer['shipment'])):
                s['fee'] += task['escrow']
            else: market.primeval_stones += task['escrow']
            village['failed'] += 1
            # Successful repair work has already consumed its reserved parts.
            # A loss on the return journey cannot recreate those materials.
            if not physical or not task['work_success']:
                for name,amount in task['materials'].items():
                    market.goods[name]['amount'] = min(market.capacity,market.goods[name]['amount']+amount)
            if task['cargo']:
                food = resource('Food path')['item']
                market.goods[food]['amount'] = min(market.capacity,market.goods[food]['amount']+task['cargo'])
        self.game.teams.record_result(key,task['group'],success,task['escrow'] if success else 0,offer['merit'] if success else 0)
        village['history'].append(dict(day=day,group=task['group'],job=task['job'],
                                      members=task['members'],result='Completed' if success else 'Failed',
                                      paid=task['escrow'] if success else 0))
        if physical:
            # Preserve the day's occupied workers after an intraday report.
            # Otherwise deleting a task before harvest would also award the
            # crew a complete ordinary workday's production for that same day.
            village['history'][-1].update(local_mission_version=1,
                                           start_at=task['start_at'], return_at=task['return_at'])
        village['history'] = village['history'][-20:]
        del village['tasks'][ident]; self.finished(offer,success,day)
        return True

    def _claim(self, key, offer, group, day):
        kernel=getattr(_native,'mission_claim',None)
        if kernel is not None:
            result=kernel(self,key,offer,group,day,self.journey)
            if result is not NotImplemented: return result
        market = self.network.market(key); village = self.game.teams.villages[key]
        if offer['kind'] != 'escort' and offer['reward'] > market.primeval_stones: return False
        materials = offer.get('materials',{})
        if any(market.goods[n]['amount'] < q+market.reserve(n) for n,q in materials.items()): return False
        cargo = offer.get('quantity',0) if offer['kind'] == 'provisions' else 0
        if cargo and market.goods[offer['item']]['amount'] < cargo+market.reserve(offer['item']): return False
        if offer['kind'] == 'discovery':
            wild = self.game.gu.state['markets'][key]['wild']
            if wild.get(offer['gu_definition'], 0) < 1: return False
        finish = day+max(1,math.ceil(offer['hours']/24))
        timing = None
        if offer['kind'] != 'escort':
            travel = self.journey(str(market.population.seed), str(offer['id']),
                                   offer['kind'], offer['title'])
            start_at = day*DAY
            work_start = start_at+travel
            work_end = work_start+offer['hours']*3600
            return_at = work_end+travel
            if return_at > offer['deadline']:
                return False
            finish = (return_at+DAY-1)//DAY
            timing = dict(local_mission_version=1, layout_version=3, start_at=start_at,
                          work_start=work_start, work_end=work_end, return_at=return_at,
                          work_done=False, work_success=False)
        if offer['kind'] == 'escort':
            s = self.network.shipments.get(offer['shipment'])
            if not s or s['escort'] or s.get('npc_team') or s['stage'] != 'Preparing' or s['fee'] < offer['reward']: return False
            s['npc_team'] = group['id']; s['group_bonus'] = 5
            s['fee'] -= offer['reward']  # Move freight wages into this task's escrow.
            finish = s['arrival_day']
        else: market.primeval_stones -= offer['reward']
        for name,amount in materials.items(): market.goods[name]['amount'] -= amount
        if cargo: market.goods[offer['item']]['amount'] -= cargo
        if offer['kind'] == 'discovery': wild[offer['gu_definition']] -= 1
        ident = str(village['sequence']); village['sequence'] += 1
        village['tasks'][ident] = dict(group=group['id'],kind=group['kind'],job=offer['title'],
            members=[p['serial'] for p in group['members']],escrow=offer['reward'],cargo=cargo,
            materials=_mission_copy(materials),offer=_mission_copy(offer),
            roles={str(p['serial']):p.get('role','frontline') for p in group['members']},
            start_day=day,finish_day=finish,deadline=max(day+14,finish+3),route=offer.get('route'))
        if timing is not None:
            village['tasks'][ident].update(timing)
            self._schedule_local(key, ident, village['tasks'][ident])
        else:
            self._schedule_legacy(key,ident,village['tasks'][ident])
        self.claimed(offer); return True

    def tick(self, day):
        for _ in self.tick_steps(day): pass

    def _dispatch_native(self,key,village,offers,board,day):
        kernel=getattr(_native,'mission_dispatch',None)
        teams=self.game.teams
        if (kernel is None or eligible is not _STANDARD_ELIGIBLE
                or _STANDARD_CHOOSE.__globals__['eligible'] is not _STANDARD_ELIGIBLE
                or getattr(teams._choose,'__func__',None) is not _STANDARD_CHOOSE
                or getattr(self._claim,'__func__',None) is not _STANDARD_CLAIM):
            return NotImplemented
        market=self.network.market(key); pop=market.population
        gu_roster=teams.roster(market,'Gu'); mortal_roster=teams.roster(market,'Mortal')
        owned=getattr(pop,'gu',None)
        if owned: owned.reconcile()
        return kernel(self,key,village,gu_roster,mortal_roster,_native_cohorts(pop),
                      owned._resident_slots if owned else None,day,pop.day,
                      teams.busy_ids(key),offers,board,self.journey)

    def tick_steps(self, day):
        """Cooperate with the UI between complete claims and settlements."""
        scope = getattr(self.network,'read_index_scope',None)
        with scope() if scope else nullcontext():
            yield from self._tick_steps(day)

    def tick_selected_steps(self,day,keys):
        scope=getattr(self.network,'read_index_scope',None)
        with scope() if scope else nullcontext():
            yield from self._tick_steps(day,set(keys))

    def _tick_steps(self, day, keys=None):
        teams = self.game.teams
        yield from self.advance_local_steps(day*DAY)
        calendar=teams.planning_interval()>1
        if calendar:
            yield from self.advance_legacy_steps(day)
            selected=teams.due_planning_keys(day)
            if keys is not None: selected=[key for key in selected if key in keys]
            rows=((key,teams.villages[key]) for key in selected)
        else:
            rows=teams.villages.items() if keys is None else ((key,teams.villages[key]) for key in keys if key in teams.villages)
        rows=sorted(rows)
        if calendar:
            workers=self.network.settlement_calendar().workers
            if workers.enabled(len(rows)):
                jobs=[(key,day,not teams.regular_planning_day(key,day)) for key,_ in rows]
                yield from workers.execute_steps(jobs,self._plan_batch)
                return
        for key,village in rows:
            if calendar:
                yield from self._plan_village_steps(key,village,day,urgent=not teams.regular_planning_day(key,day))
                continue
            for ident,task in list(village['tasks'].items()):
                if 'offer' not in task: continue  # Legacy assignments keep their own resolver.
                if task.get('local_mission_version') == 1:
                    continue  # Exact work and hall-report events own these jobs.
                if task['finish_day'] <= day:
                    if task['offer']['kind'] == 'escort':
                        s = self.network.shipments.get(task['offer']['shipment'])
                        if s and s['stage'] in ('Preparing','Traveling') and day < task['deadline']:
                            task['finish_day'] = min(task['deadline'],max(day+1,s['arrival_day']))
                            yield None
                            continue
                    self._finish(key,ident,task,day)
                    yield None
            if village['next_dispatch'] > day:
                yield None
                continue
            yield from self._plan_village_steps(key,village,day)

    def _plan_batch(self,rows):
        for key,day,urgent in rows:
            for _ in self._plan_village_steps(key,self.game.teams.villages[key],day,urgent=urgent):pass
        return []

    def _plan_village_steps(self,key,village,day,*,urgent=False):
        teams=self.game.teams
        offers=self.refresh(key,day)
        if urgent:offers=[offer for offer in offers if offer['kind']=='escort']
        from simulation_policy import policy_for
        if not urgent and policy_for(self.game).name=='monthly':
            standing=[]
            for source in offers:
                offer=dict(source)
                if offer['kind'] in ('watch','patrol','repair','discovery'):
                    # Standing crews complete a real round trip before the
                    # next monthly council. Keeping their occupied workdays
                    # aligned avoids repeatedly rebuilding otherwise unchanged
                    # village labor. Urgent rations and convoy escorts retain
                    # their own physical delivery deadlines.
                    travel=self.journey(str(self.network.market(key).population.seed),str(offer['id']),
                                         offer['kind'],offer['title'])
                    hours=max(offer['hours'],((teams.next_planning_day(key,day)-day)*DAY-2*travel)//3600)
                    offer.update(hours=hours,duration=hours,deadline=max(offer['deadline'],(day+35)*DAY),
                                 reward=offer['reward']*4,merit=offer['merit']*4)
                standing.append(offer)
            offers=standing
        board=self.state(key)['offers']
        priority={'escort':0,'provisions':1,'discovery':2,'patrol':3,'repair':4,'watch':5}
        offers.sort(key=lambda offer:(priority[offer['kind']],-offer['reward']/max(1,offer['hours']),offer['id']))
        # Reserve one choice for an uncovered gate. Escorted freight still
        # takes precedence and an unfunded notice cannot claim a party.
        if not urgent and not any(t.get('offer',{}).get('kind')=='watch' for t in village['tasks'].values()):
            gate = next((o for o in offers if o['kind']=='watch' and o['rank']==1
                         and o['title'].startswith('Village gate')), None)
            if gate:
                offers.remove(gate)
                index = next((i for i,o in enumerate(offers) if o['kind']!='escort'),len(offers))
                offers.insert(index,gate)
        if not urgent and len(village['tasks'])<12:
            dispatched=self._dispatch_native(key,village,offers,board,day)
            if dispatched is not NotImplemented:
                village['next_dispatch']=teams.next_planning_day(key,day)
                village.pop('urgent_dispatch',None)
                yield None
                return
        # A normal council chooses two field groups and two work crews. Urgent
        # convoy planning only recruits escorts; it does not repeat the council.
        for kind in (('Gu','Gu') if urgent else ('Gu','Gu','Mortal','Mortal')):
            if len(village['tasks'])>=12: break
            group=teams._choose(key,kind,detailed=False)
            if group is None: continue
            choices=[offer for offer in offers if offer['id'] in board
                     and ((offer['kind'] in ('watch','patrol','escort','discovery'))==(kind=='Gu'))
                     and group['rank']>=offer['rank']]
            for offer in choices:
                if self._claim(key,offer,group,day): break
            yield None
        village['next_dispatch']=teams.next_planning_day(key,day)
        village.pop('urgent_dispatch',None)
        yield None

    def to_state(self): return copy.deepcopy(dict(version=1,villages=self.villages))

    def restore(self, state):
        self.villages = copy.deepcopy(state['villages'])
        self._offer_cache.clear()
        self.reset_local_events()


def route_hours(network, shipment):
    return (network.routes[shipment['route']]['days']+1)*24


_STANDARD_CLAIM = MissionHall._claim
_STANDARD_READY = MissionHall._group_ready
_STANDARD_WORK = MissionHall._perform_local_work
_STANDARD_EVENT_METHODS = (MissionHall._group_ready, MissionHall.effect, MissionHall.finished,
                          MissionHall.claimed, MissionHall.state, MissionHall._perform_local_work)
