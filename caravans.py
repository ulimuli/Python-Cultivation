"""An event ledger for funded caravans between materialized village neighbors.

Routes and cargo are independent of the viewport. Cargo leaves its source once;
prepaid freight remains in escrow until delivery. No random restocking or money.
"""
import copy
import math
import os
from collections import defaultdict
from contextlib import contextmanager

from clans import clan_key
from economy import DAY, resource, unit_scale
from currency import money
from naming import stable_number
from hub_trade import HubTrade
from simulation_schedule import DueQueue, FORTNIGHT_DAYS


class CaravanNetwork(HubTrade):
    def __init__(self, local):
        self.local = local
        if getattr(local,'game',None) is not None:
            local.game.wild = None
        self.day = int(local.economy_time//DAY)
        self.routes = {}
        self.shipments = {}
        self.next_id = 0
        self.history = []
        self.busy = False
        self._villages = {}
        self.world_active = False
        self.hubs = {}
        self.assignments = {}
        self._read_indexes = None
        self._markets_sync_token = None
        self._route_events = DueQueue()
        self._route_events_token = None
        self._settlement_calendar = None

    def calendar_enabled(self):
        from simulation_policy import policy_for
        return (self.world_active and policy_for(getattr(self.local,'game',None)).household_interval > 1
                and os.environ.get('CULTIVATION_DAILY_SETTLEMENT') != '1')

    def settlement_calendar(self):
        if self._settlement_calendar is None:
            from settlement_calendar import SettlementCalendar
            self._settlement_calendar = SettlementCalendar(self)
        return self._settlement_calendar

    def reset_settlement_calendar(self):
        if self._settlement_calendar is not None:self._settlement_calendar.workers.close()
        self._settlement_calendar = None
        self._markets_sync_token = None

    def _settlement_next_event(self, key, after_day):
        """First local decision, labor change, replacement or unfunded meal."""
        market = self.market(key)
        if getattr(market,'household_interval',1) <= 1:
            return after_day+1
        times = [(after_day//30+1)*30]
        times.append(max(after_day+1,market.household_next_trade))
        game = self.local.game
        teams = getattr(game,'teams',None)
        if teams and (worker := teams.next_worker_event(key,after_day)) is not None:
            times.append(worker)
        import settlement_span
        span=settlement_span.boundary(game,key,self._villages[key],after_day,min(times))
        if span is not None:return span
        import market_gu
        shop_due = market_gu.calendar_next_event(game.gu,key,self._villages[key],after_day)
        if shop_due is not None:
            times.append(shop_due)
        due = min(times)
        owned = market.resident_gu
        if due > after_day+1 and not owned.pantry_funded_until(due-1):
            low,high = after_day,due-1
            while low < high:
                middle = (low+high+1)//2
                if owned.pantry_funded_until(middle): low = middle
                else: high = middle-1
            due = min(due,low+1)
        return due

    def _settle_market_steps(self, key, day):
        """Catch up one whole settlement, batching only certified quiet prefixes."""
        import market_gu
        game = self.local.game; market = self.market(key); tribe = self._villages[key]
        market._payroll_local=self.local;market._payroll_key=key
        record=market_gu.ensure(game.gu,key,tribe,self.day)
        while market.last_day < day:
            previous = market.last_day
            boundary = self.settlement_calendar().deadline_for(key,previous)
            if boundary is None:
                boundary = day+1
            quiet = min(day,boundary-1)
            import settlement_span
            prefix=quiet if quiet>previous else previous+1
            if settlement_span.advance(game,key,tribe,prefix,record=record):
                yield None
                continue
            plan = market_gu.prepare_quiet(game.gu,key,tribe,quiet) if quiet > previous else None
            if plan is not None:
                residents = market.population.summary(previous+1)
                advance = getattr(market,'advance_quiet',None)
                if advance is not None and advance(quiet,residents=residents):
                    if not market_gu.apply_quiet(plan):
                        raise RuntimeError('A certified Gu-shop interval changed during settlement.')
                    yield None
                    continue
            target = previous+1
            market.advance(target*DAY)
            market_gu.advance(game.gu,key,tribe,target)
            yield None

    def settle_dependencies(self, keys, day=None):
        if self.calendar_enabled():
            self.settlement_calendar().settle_keys(keys,self.day if day is None else day)

    def trade_dependencies(self, keys):
        result = set(keys)
        for key in tuple(result):
            if key in self.hubs:
                result.update(self.hubs[key]['villages'])
        return result

    def trade_settlement_dependencies(self,keys):
        """Monthly regional requests can be read without advancing their owner.

        Conflict ordering still includes those informational dependencies.
        Source/destination assets must always settle before a real transfer.
        """
        if getattr(self.local.game,'simulation_policy',None)=='monthly':
            for key in keys:
                for child in self.hubs.get(key,{}).get('villages',()):
                    book=self.market(child).monthly_prices
                    if book is None or 'import_requests' not in book:return self.trade_dependencies(keys)
            return set(keys)
        return self.trade_dependencies(keys)

    def invalidate_settlements(self, keys):
        if self.calendar_enabled():
            calendar = self.settlement_calendar()
            for key in set(keys):
                # Refreshing a cache must never execute a purchase.
                calendar.invalidate(key)

    def reset_route_events(self):
        """Rebuild the derived index after restoration or direct ledger edits."""
        self._route_events.reset((key, route['next_dispatch']) for key, route in self.routes.items()
                                 if not route.get('retired'))
        self._route_events_token = (id(self.routes), len(self.routes), self.world_active)

    def _sync_route_events(self, *, force=False):
        token = (id(self.routes), len(self.routes), self.world_active)
        if force or self._route_events_token != token:
            self.reset_route_events()

    def reschedule_route(self, key, day=None):
        """Publish an editor's new deadline, including moves before the head.

        The next later-day advance also reconstructs the queue for compatibility
        with fixture/legacy code that edits saved route dictionaries directly.
        """
        route = self.routes[key]
        if day is not None:
            route['next_dispatch'] = int(day)
        self._sync_route_events()
        if route.get('retired'):
            self._route_events.discard(key)
        else:
            self._route_events.schedule(key, route['next_dispatch'])

    def next_route_event(self):
        self._sync_route_events()
        while (event := self._route_events.peek()) is not None:
            at, key = event
            route = self.routes.get(key)
            if route is None or route.get('retired'):
                self._route_events.discard(key)
            elif route['next_dispatch'] != at:
                self._route_events.schedule(key, route['next_dispatch'])
            else:
                return at
        return None

    def _due_route_ids(self, day):
        # The boundary is the earliest due time, so the heap's stable string
        # keys preserve the original ID order for simultaneous dispatches.
        # Leave other due entries queued until their atomic operation begins.
        while (at := self.next_route_event()) is not None and at <= day:
            _, key = self._route_events.pop()
            yield key

    def _hub_route(self, *args, **kwargs):
        super()._hub_route(*args, **kwargs)
        self._route_events_token = None

    def bootstrap(self):
        if self.world_active:
            return
        try:
            super().bootstrap()
        finally:
            # Bootstrap also retires old paths or reuses an existing route.
            self._route_events_token = None

    @contextmanager
    def read_index_scope(self):
        """Reuse local route and convoy references during one ordered phase.

        These indexes never enter saves. Outside a scope reads inspect the live
        dictionaries, preserving callers that directly edit fixture ledgers.
        Stages, cargo, fees and escort flags remain live through the references.
        """
        outer = self._read_indexes
        if outer is None:
            routes,sources,targets,journeys = (defaultdict(dict) for _ in range(4))
            for ident,route in sorted(self.routes.items()):
                routes[route['a']][ident] = routes[route['b']][ident] = route
            for ident,shipment in self.shipments.items():
                sources[shipment['source']][ident] = shipment
                targets[shipment['target']][ident] = shipment
                journeys[shipment['route']][ident] = shipment
            self._read_indexes = routes,sources,targets,journeys
        try:
            yield
        finally:
            self._read_indexes = outer

    def local_routes(self, key):
        if self._read_indexes is not None:
            rows = self._read_indexes[0].get(key,{}).values()
        else:
            rows = (r for _,r in sorted(self.routes.items()) if key in (r['a'],r['b']))
        return [route for route in rows if not route.get('retired')]

    def source_shipments(self, key):
        if self._read_indexes is not None:
            return list(self._read_indexes[1].get(key,{}).values())
        return [s for s in self.shipments.values() if s['source'] == key]

    def route_shipments(self, key):
        if self._read_indexes is not None:
            return list(self._read_indexes[3].get(key,{}).values())
        return [s for s in self.shipments.values() if s['route'] == key]

    def target_shipments(self, key):
        if self._read_indexes is not None:
            return list(self._read_indexes[2].get(key,{}).values())
        return [s for s in self.shipments.values() if s['target'] == key]

    def _add_shipment(self, shipment):
        self.shipments[shipment['id']] = shipment
        if self._read_indexes is not None:
            _,sources,targets,journeys = self._read_indexes
            sources[shipment['source']][shipment['id']] = shipment
            targets[shipment['target']][shipment['id']] = shipment
            journeys[shipment['route']][shipment['id']] = shipment
        teams = getattr(getattr(self.local,'game',None),'teams',None)
        if teams and shipment['stage'] == 'Preparing':
            request = getattr(teams,'request_dispatch',None)
            if request is not None:
                request(shipment['source'],self.day)

    def _remove_shipment(self, shipment):
        del self.shipments[shipment['id']]
        if self._read_indexes is not None:
            _,sources,targets,journeys = self._read_indexes
            for rows,key in ((sources,shipment['source']),(targets,shipment['target']),(journeys,shipment['route'])):
                rows[key].pop(shipment['id'],None)

    def market(self, key):
        if key not in self._villages:
            self._villages.update({clan_key(coord, tribe['name']): tribe
                                   for coord, tribes in self.local.tiles_col.items() for tribe in tribes})
        if key not in self._villages:
            raise ValueError('Unknown caravan settlement.')
        return self._villages[key]['market']

    def activate(self, coord):
        if self.world_active:
            return
        geo = self.local.world_economy.geography
        if self.busy or geo is None or (self.local.world_economy.generation >= 3 and coord not in geo.settlements):
            return
        self.busy = True
        try:
            origins = self.local.ensure_collections(coord, activate=False)
            if not origins:
                return
            origin = next((t for t in origins if coord == self.local.place_coord and t['name'] == self.local.cur_col), origins[0])
            for dest, path in geo.neighbors(coord):
                targets = self.local.ensure_collections(dest, activate=False)
                if not targets:
                    continue
                a, b = clan_key(coord, origin['name']), clan_key(dest, targets[0]['name'])
                if a > b:
                    a, b = b, a
                    start, end = dest, coord
                else:
                    start, end = coord, dest
                key = a+' -> '+b
                if key in self.routes:
                    continue
                days = max(1, math.ceil(path['hours']/12))  # Rest/camp half the day.
                self.routes[key] = {'id': key, 'a': a, 'b': b, 'start': list(start), 'end': list(end),
                                    'days': days, 'risk': path['risk'], 'security': 25,
                                    'secured_day': self.day, 'next_dispatch': self.day+1,
                                    'departures': 0, 'delivered': 0, 'lost': 0}
                self._route_events_token = None
                for market in (self.market(a), self.market(b)):
                    market.regional = True
                teams = getattr(getattr(self.local,'game',None),'teams',None)
                if teams:
                    teams.activate(start); teams.activate(end)
        finally:
            self.busy = False

    def security(self, route):
        return max(10, route['security']-(self.day-route['secured_day'])//2)

    def danger(self, route):
        # Rain/fog and seasonal beast pressure affect routes; deterministic by month.
        pressure = stable_number(f'{self.local.world_economy.seed}:{route["id"]}:{self.day//30}') % 21
        wild = getattr(getattr(self.local,'game',None),'wild',None)
        if wild:
            for end in ('a','b'):
                district = wild['districts'].get(route[end])
                if not district:
                    continue
                pressure += district['pressure']//4+5*bool(district['war'])
        return max(2, min(75, route['risk']+pressure-self.security(route)//3))

    def next_event(self):
        route_event = self.next_route_event()
        times = [] if route_event is None else [route_event]
        times += [s['depart_day'] if s['stage'] == 'Preparing' else s['arrival_day']
                  if s['stage'] in ('Traveling','Returning') else self.day+1 for s in self.shipments.values()
                  if s['stage'] != 'Unloading' or s['quantity']]
        teams = getattr(getattr(self.local,'game',None),'teams',None)
        if teams and (event := teams.next_event()) is not None: times.append(event)
        gu = getattr(getattr(self.local,'game',None),'gu',None)
        if self.calendar_enabled():
            if (event := self.settlement_calendar().next_event()) is not None:
                times.append(event)
            # Food in an actual travelling manifest is independent of village
            # ledgers. Its existing daily scarcity rules retain that boundary.
            if any(s.get('gu_cargo') for s in self.shipments.values()):
                times.append(self.day+1)
        elif self.world_active or gu and gu.state['markets']:
            times.append(self.day+1)
        return min(times, default=None)

    def _market_sync_signature(self, day):
        gu = getattr(getattr(self.local,'game',None),'gu',None)
        teams = getattr(getattr(self.local,'game',None),'teams',None)
        return (day,id(self.local.tiles_col),len(self.local.tiles_col),id(self.assignments),len(self.assignments),
                id(self.routes),len(self.routes),id(gu.state) if gu else None,
                id(gu.state['markets']) if gu else None,len(gu.state['markets']) if gu else 0,
                id(gu.data['worms']) if gu else None,len(gu.data['worms']) if gu else 0,
                id(teams.villages) if teams else None,len(teams.villages) if teams else 0)

    def _markets_to_steps(self, day):
        token = self._market_sync_signature(day)
        if self._markets_sync_token == token:
            return
        if self.calendar_enabled():
            yield from self.settlement_calendar().sync_all_steps(day)
            self._markets_sync_token = self._market_sync_signature(day)
            return
        keys = sorted({r[k] for r in self.routes.values() for k in ('a', 'b')})
        teams = getattr(getattr(self.local,'game',None),'teams',None)
        if teams: keys = sorted(set(keys)|teams.villages.keys())
        gu = getattr(getattr(self.local,'game',None),'gu',None)
        if gu: keys = sorted(set(keys)|gu.state['markets'].keys())
        if self.world_active:
            keys = sorted(self.assignments)
        for key in keys:
            market = self.market(key)
            if gu:
                import market_gu
                market_gu.ensure(gu,key,self._villages[key],self.day)
            market.advance(day*DAY)
            if gu:
                import market_gu
                market_gu.advance(self.local.game.gu,key,self._villages[key],day)
            yield
        self._markets_sync_token = self._market_sync_signature(day)


    def advance(self, day):
        for _ in self.advance_steps(day):
            pass

    def finish_settlements_steps(self, day=None):
        """Commit every village before a public time advance exposes its result."""
        target = self.day if day is None else int(day)
        if target != self.day:
            raise ValueError('Finish settlements at the committed network date.')
        yield from self._markets_to_steps(target)

    def advance_steps(self, day, *, sync_all=True):
        """Cooperative simulation; every yield follows a complete ledger unit.

        The time coordinator may defer the final global read barrier while it
        processes internal events. It must call finish_settlements_steps before
        returning control to player actions, saves or the UI.
        """
        day = int(day)
        if day < self.day:
            raise ValueError('Cannot move the caravan ledger backwards in time.')
        # Catch direct fixture/editor mutations once per actual advance. Minute
        # polling on an already settled day only validates the live queue head.
        self._sync_route_events(force=day > self.day)
        if day == self.day and self._markets_sync_token == self._market_sync_signature(day):
            event = self.next_event()
            if event is None or event > day:
                return
        with self.read_index_scope():
            while (event := self.next_event()) is not None and event <= day:
                if event < self.day:
                    raise ValueError('Caravan event precedes network time.')
                calendar_mode = self.calendar_enabled()
                if calendar_mode:
                    calendar = self.settlement_calendar()
                    yield from calendar.advance_due_steps(event)
                    # Settle independent reads in one barrier before this day's
                    # ordered trades. Actual transfers still execute in their
                    # original order, seeing all preceding stock/money edits.
                    trade_reads=set()
                    for shipment in self.shipments.values():
                        if ((shipment['stage']=='Preparing' and shipment['depart_day']<=event) or
                            (shipment['stage'] in ('Traveling','Returning') and shipment['arrival_day']<=event) or
                            shipment['stage']=='Unloading'):
                            trade_reads.update(self.trade_settlement_dependencies((shipment['source'],shipment['target'])))
                    for route in self.routes.values():
                        if route['next_dispatch']<=event and not route.get('retired'):
                            trade_reads.update(self.trade_settlement_dependencies((route['a'],route['b'])))
                    if trade_reads:yield from calendar.settle_keys_steps(trade_reads,event)
                    teams = getattr(getattr(self.local,'game',None),'teams',None)
                    if teams:
                        needed = set(teams.due_planning_keys(event))
                        needed.update(teams.game.missions.hall.due_event_keys(event))
                        yield from calendar.settle_keys_steps(needed,event)
                else:
                    yield from self._markets_to_steps(event)
                self.day = event
                import parallel_trades
                serials=sorted(self.shipments,key=int)
                if (calendar_mode and parallel_trades.enabled(self) and
                    getattr(self._trade_stop,'__func__',None) is HubTrade._trade_stop and
                    getattr(self._arrive,'__func__',None) is CaravanNetwork._arrive and
                    getattr(self._feed_cargo,'__func__',None) is HubTrade._feed_cargo):
                    yield from parallel_trades.shipment_steps(self,serials,event)
                else:
                    for serial in serials:yield from self._shipment_steps(serial,event,calendar_mode)
                # Keep the queue live across generator closes. Only the parallel
                # scheduler requires a materialized batch.
                due_routes=self._due_route_ids(event)
                if parallel_trades.enabled(self):
                    due_routes=list(due_routes)
                if (due_routes and parallel_trades.enabled(self) and
                    all(self.routes[key].get('hub') for key in due_routes)):
                    yield from parallel_trades.dispatch_steps(self,due_routes,event)
                    due_routes=[]
                for key in due_routes:
                    route = self.routes[key]
                    if route['next_dispatch'] <= event and not route.get('retired'):
                        if calendar_mode:
                            dependencies = self.trade_settlement_dependencies((route['a'],route['b']))
                            yield from calendar.settle_keys_steps(dependencies,event)
                        if route.get('hub'):
                            self._dispatch_hub(route)
                        else:
                            self._plan(route, route['a'], route['b'])
                            self._plan(route, route['b'], route['a'])
                        route['next_dispatch'] = event+max(FORTNIGHT_DAYS, route['days']*2+2)
                        self.reschedule_route(key)
                        if calendar_mode:
                            self.invalidate_settlements((route['a'],route['b']))
                    yield
                teams = getattr(getattr(self.local,'game',None),'teams',None)
                if teams:
                    if calendar_mode:
                        needed = set(teams.due_planning_keys(event))
                        needed.update(teams.game.missions.hall.due_event_keys(event))
                        yield from calendar.settle_keys_steps(needed,event)
                        yield from teams.tick_selected_steps(event,needed)
                        self.invalidate_settlements(needed)
                    elif hasattr(teams,'tick_steps'):
                        yield from teams.tick_steps(event)
                    else:
                        teams.tick(event)
                        yield
            if sync_all or not self.calendar_enabled():
                yield from self._markets_to_steps(day)
            self.day = day
            if self.calendar_enabled():
                for shipment in self.shipments.values():
                    if shipment.get('circuit') and shipment['cargo_clock'] < day*DAY:
                        self._feed_cargo(shipment)

    def _shipment_steps(self,serial,event,calendar_mode):
        shipment=self.shipments[serial]
        transfer=((shipment['stage']=='Preparing' and shipment['depart_day']<=event)
                  or (shipment['stage'] in ('Traveling','Returning') and shipment['arrival_day']<=event)
                  or (shipment['stage']=='Unloading' and not shipment.get('circuit')))
        if calendar_mode and transfer:
            dependencies=self.trade_settlement_dependencies((shipment['source'],shipment['target']))
            yield from self.settlement_calendar().settle_keys_steps(dependencies,event)
        if shipment.get('circuit'):self._feed_cargo(shipment)
        if shipment['stage']=='Preparing' and shipment['depart_day']<=event:self._depart(shipment)
        if shipment['stage']=='Traveling' and shipment['arrival_day']<=event:self._arrive(shipment)
        if serial in self.shipments and shipment['stage']=='Returning' and shipment['arrival_day']<=event:self._homecoming(shipment)
        if serial in self.shipments and shipment['stage']=='Unloading' and not shipment.get('circuit'):self._unload(shipment)
        if calendar_mode and transfer:self.invalidate_settlements((shipment['source'],shipment['target']))
        if transfer:
            for key in (shipment['source'],shipment['target']):self.market(key)._fulfill_household_orders()
        yield None

    def _plan(self, route, source_key, target_key):
        if any(s['target'] == target_key for s in self.source_shipments(source_key)):
            return
        if route.get('legacy_travel') and self.route_shipments(route['id']):
            return
        self._refresh_travel(route)
        source, target = self.market(source_key), self.market(target_key)
        if source.population.total == 0 or target.population.total == 0:
            return
        if source.population.officeholder('Caravan merchant') is None:
            return
        candidates = []
        food = resource('Food path')['item']
        food_need = max(0, target.population.total*30-target.population.food)
        for name, entry in source.goods.items():
            if entry['category'] != source.specialty and name != food:
                continue
            if entry['rank'] > 3 or entry['amount'] <= source.reserve(name):
                continue
            target.accept_inventory([dict(entry, amount=1)])
            stock = target.goods[name]['amount']
            inbound = sum(s['quantity'] for s in self.target_shipments(target_key) if s['item'] == name)
            desired = max(target.reserve(name,14),24*unit_scale(entry['category'],entry['rank']) if entry['rank'] == 0 else 0)
            need = max(0, food_need-inbound) if name == food and food_need else max(0, desired-stock-inbound)
            if need:
                candidates.append((10**15 if name == food and food_need else desired-stock, name, need))
        if not candidates:
            return
        _, name, need = max(candidates)
        entry = source.goods[name]
        required = max(entry['rank'], 3 if route['days'] >= 8 or route['risk'] >= 25 else 2 if route['days'] >= 3 else 1)
        guard = self._available_guard(source_key, required)
        if guard is None:
            return
        # Cargo is counted in individual units; local feeding reserves stay home.
        scale = unit_scale(entry['category'],entry['rank'])
        carrying = max(24*scale//max(1,4**entry['rank']),source.population.summary()['jobs'].get('Merchant',0)*250)
        quantity = min(need,carrying,entry['amount']-source.reserve(name),
                       food_need if name == food and food_need else target.capacity-target.goods[name]['amount'])
        unit_price = source.price(name,False)
        freight = money(max(2,route['days']//2+1)/scale)
        quantity = min(quantity,int((target.coins+1e-8)//(unit_price+freight)))
        if quantity <= 0:
            return
        goods_cost, fee = money(quantity*unit_price),money(quantity*freight)
        target.coins -= goods_cost+fee
        source.coins += goods_cost
        entry['amount'] -= quantity
        serial = str(self.next_id); self.next_id += 1
        self._add_shipment({'id': serial, 'route': route['id'], 'source': source_key, 'target': target_key,
                                 'item': name, 'quantity': quantity, 'original': quantity,
                                 'fee': fee, 'escort_pay': min(int(fee//2), max(4, route['days']*2)),
                                 'escort': False, 'joined': False, 'guard_rank': guard[1], 'leader': guard[0],
                                 'depart_day': self.day+1, 'arrival_day': self.day+1+route['days'],
                                 'stage': 'Preparing', 'lost': 0})

    def _available_guard(self, source_key, required, exclude=None):
        """Reserve distinct leaders without expanding any resident ranges."""
        reserved = {s['leader'] for s in self.source_shipments(source_key)
                    if s['id'] != exclude
                    and (s['stage'] in ('Preparing', 'Traveling') or s.get('circuit'))}
        teams = getattr(getattr(self.local,'game',None),'teams',None)
        if teams:
            from teams import task_member_ids
            reserved.update(task_member_ids(teams.villages.get(source_key,{}).get('tasks',{})))
            if teams.player and teams.player['clan'] == source_key: reserved.update(teams.player['members'])
        cohorts = sorted((c for c in self.market(source_key).population.cohorts
                          if c.job == 'Gu guard' and c.rank >= required),
                         key=lambda c: (-c.rank, -c.count, c.first))
        ledger = self.market(source_key).resident_gu
        for cohort in cohorts:
            serial = ledger.ready_serial(cohort.first,cohort.first+cohort.count,reserved)
            if serial is not None:
                return serial,cohort.rank
        return None

    def _depart(self, shipment):
        route = self.routes[shipment['route']]
        source = self.market(shipment['source'])
        required = max(source.goods[shipment['item']]['rank'], 3 if route['days'] >= 8 or route['risk'] >= 25 else 2 if route['days'] >= 3 else 1)
        if shipment.get('circuit'):
            required = 3
        guard = self._available_guard(shipment['source'], required, shipment['id'])
        if guard is None:
            # Never send a ghost escort after death, recruitment, or office succession.
            shipment['depart_day'] += 7
            shipment['arrival_day'] += 7
            return
        shipment['leader'], shipment['guard_rank'] = guard
        danger = max(0, self.danger(route)-shipment['guard_rank']*5-(15 if shipment.get('joined') else 0)
                     -(shipment.get('group_bonus',0) if shipment.get('joined') or shipment.get('npc_team') else 0))
        roll = stable_number(f'{self.local.world_economy.seed}:convoy:{shipment["id"]}') % 100
        loss = max(1, shipment['quantity']//3) if roll < danger else 0
        shipment['lost'] = loss
        shipment['quantity'] -= loss
        if shipment.get('circuit'):
            loss = 0
            if roll < danger:
                for item, count in shipment['cargo'].items():
                    portion = count//3
                    shipment['cargo'][item] -= portion; loss += portion
                for ident,count in shipment['gu_cargo'].items():
                    shipment['gu_cargo'][ident] -= max(1,count//3) if count else 0
            shipment['lost'] = loss
            shipment['quantity'] = sum(shipment['cargo'].values())
        # Fog delays the whole convoy rather than creating/replacing its cargo.
        if roll % 13 == 0:
            shipment['arrival_day'] += 1
        shipment['stage'] = 'Traveling'
        route['departures'] += 1
        route['lost'] += loss

    def _arrive(self, shipment):
        if shipment.get('circuit'):
            self._trade_stop(shipment)
            return
        shipment['stage'] = 'Unloading'
        source = self.market(shipment['source'])
        pay = shipment['escort_pay'] if shipment['escort'] else 0
        from payroll import receive_bonus
        receive_bonus(source,shipment['fee']-pay)
        shipment['fee'] = pay  # Player's wage remains reserved until the contract settles.
        self._unload(shipment)

    def _unload(self, shipment):
        target = self.market(shipment['target'])
        entry = target.goods[shipment['item']]
        count = 0
        if shipment['item'] == resource('Food path')['item']:
            missing = max(0, target.population.total*90-target.population.food)
            rations = min(shipment['quantity'], missing)
            target.population.food += rations
            shipment['quantity'] -= rations
            count += rations
        amount = min(shipment['quantity'], target.capacity-entry['amount'])
        entry['amount'] += amount
        shipment['quantity'] -= amount
        count += amount
        self.routes[shipment['route']]['delivered'] += count
        if shipment['quantity'] == 0 and not shipment['escort']:
            self._finish(shipment)

    def _finish(self, shipment):
        self.history.append({'id': shipment['id'], 'item': shipment['item'],
                             'delivered': shipment['original']-shipment['lost'],
                             'lost': shipment['lost'], 'day': self.day})
        self.history = self.history[-30:]
        self._remove_shipment(shipment)
        self._refresh_travel(self.routes[shipment['route']])

    def settle_escort(self, serial, player, success=True):
        shipment = self.shipments.get(serial)
        if shipment is None:
            return False
        if success and shipment['stage'] != 'Unloading':
            return False
        pay = shipment['escort_pay']
        if success:
            player.primeval_stones += pay
        else:
            from payroll import receive_bonus
            receive_bonus(self.market(shipment['source']),pay)
        shipment['fee'] -= pay
        shipment['escort'] = False
        shipment['joined'] = False
        shipment.pop('group_bonus',None)
        if shipment.get('circuit') and shipment['stage'] == 'Unloading':
            self._return_leg(shipment)
            return True
        if shipment['stage'] == 'Unloading' and shipment['quantity'] == 0:
            self._finish(shipment)
        return True

    def to_state(self):
        return copy.deepcopy({'version': 2 if self.world_active else 1, 'day': self.day, 'routes': self.routes,
                              'shipments': self.shipments, 'next_id': self.next_id, 'history': self.history,
                              **(dict(hubs=self.hubs,assignments=self.assignments) if self.world_active else {})})

    def restore(self, state):
        for field in ('day', 'routes', 'shipments', 'next_id', 'history'):
            setattr(self, field, copy.deepcopy(state[field]))
        self.world_active = state['version'] == 2
        self.hubs = copy.deepcopy(state.get('hubs',{}))
        self.assignments = copy.deepcopy(state.get('assignments',{}))
        self._villages.clear()
        self._read_indexes = None
        self._markets_sync_token = None
        self.local.world_economy.hubs = {tuple(h['coord']):h for h in self.hubs.values()}
        for route in self.routes.values():
            self.market(route['a']).regional = self.market(route['b']).regional = True
        self.reset_route_events()
