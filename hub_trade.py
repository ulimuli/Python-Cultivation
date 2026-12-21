"""Regional market cities and physically travelling, city-owned trade circuits.

The original single-cargo contracts remain readable. New circuits own their
coins and manifest until they return; settlements receive imports only on arrival.
"""
from collections import defaultdict
from bisect import bisect_right
from contextlib import ExitStack, contextmanager
from functools import wraps
from monthly_prices import gu_price
import math

from clans import clan_key
from currency import money
from economy import DAY, resource, TribeMarket
import market_gu


_PRICE_METHODS = {name:getattr(TribeMarket,name) for name in
                  ('price','price_target','_dynamic_quote_terms','_dynamic_terms')}


def _standard_prices(market):
    """Custom/modded prices keep their public Python decision path."""
    return (type(market) is TribeMarket and getattr(market,'imports_caravan_only',False)
            and not market.__dict__.keys() & _PRICE_METHODS.keys()
            and all(getattr(TribeMarket,name) is method for name,method in _PRICE_METHODS.items()))


@contextmanager
def _trade_workers(market):
    """Repeated harvest quotes share jobs during one atomic caravan stop."""
    population=market.population
    if population is None or getattr(population,'_workforce_scope',False):
        yield
        return
    population._workforce_epoch=getattr(population,'_workforce_epoch',0)+1
    population._working_context_cache={}
    population._workforce_scope=True
    try:
        yield
    finally:
        population._workforce_scope=False
        population._working_context_cache={}


def _trade_quotes(method):
    """Share immutable price inputs only inside one atomic caravan trade."""
    @wraps(method)
    def scoped(self, record,**kwargs):
        keys = (record['a'],record['b']) if 'a' in record else (record['source'],record['target'])
        calendar = getattr(self,'calendar_enabled',lambda:False)()
        affected = self.trade_settlement_dependencies(keys) if calendar else keys
        if calendar:
            self.settle_dependencies(affected)
        try:
            with ExitStack() as stack:
                for key in dict.fromkeys(keys):
                    market=self.market(key)
                    if _standard_prices(market):
                        stack.enter_context(_trade_workers(market))
                    scope = getattr(market, 'quote_scope', None)
                    if scope is not None:
                        stack.enter_context(scope())
                return method(self, record,**kwargs)
        finally:
            for key in dict.fromkeys(keys):self.market(key)._fulfill_household_orders()
            if calendar:
                self.invalidate_settlements(keys)
    return scoped


class HubTrade:
    @staticmethod
    def _active_gu_entries(network, record):
        """Actual specimens, ordered exactly as the catalogue's trade loop."""
        stock = record['stock']
        active = getattr(stock, 'active', None)
        if active is None:
            return ((ident, definition, name) for ident, definition, name in market_gu.entries(network)
                    if stock[ident])
        indexed, _, order = market_gu.feeding_entries(network)
        return ((ident, *indexed[ident]) for ident in sorted(active, key=order.__getitem__))

    def bootstrap(self):
        if self.world_active:
            return
        checkpoint = getattr(self.local,'_world_build_checkpoint',lambda:None)
        checkpoint()
        geo = self.local.world_economy.geography
        if geo is None or self.local.world_economy.generation < 3:
            return
        components, number = geo.settlement_components()
        districts = defaultdict(list)
        for coord in geo.settlements:
            region = geo.region(coord)
            district = ((region['major_region'], region['id']) if self.local.world_economy.generation >= 5
                        else region['id'])
            districts[(district, components[coord])].append(coord)
        city_coords = []
        player = getattr(self.local.current_map, 'player_pos', None)
        for coords in districts.values():
            # Keep a new character's birth village ordinary when possible.
            choices = [c for c in coords if c != player] or coords
            city_coords.append(min(choices, key=lambda c: (sum(abs(c[0]-p[0])+abs(c[1]-p[1]) for p in coords), c)))
        economy = self.local.world_economy
        economy.hubs = {coord: True for coord in city_coords}
        self.busy = True
        try:
            for coord in geo.settlements:
                checkpoint()
                self.local.ensure_collections(coord, activate=False)
            self._villages.clear()
            for district, city in zip(districts.values(), city_coords):
                checkpoint()
                tribe = self.local.tiles_col[city][0]
                key = clan_key(city, tribe['name'])
                self.hubs[key] = dict(coord=list(city), name=tribe['identity']['surname']+' Clan Market City',
                                      region=geo.region(city)['name'], villages=[])
                for coord in district:
                    for entry in self.local.tiles_col[coord]:
                        village = clan_key(coord, entry['name'])
                        self.assignments[village] = key
                        self.hubs[key]['villages'].append(village)
                        if village != key:
                            self._hub_route(key, village, city, coord, key)
            # Ships and mortal escorts use physical paths through both adjacent
            # regional walls. Each region has its own city network before its
            # cities link to the wider world; no inventories cross a wall here.
            for component in range(number):
                keys = sorted(k for k,h in self.hubs.items() if components[tuple(h['coord'])] == component)
                if economy.generation >= 5:
                    self._connect_regions(keys, geo)
                else:
                    self._connect_cities(keys)
            # Old funded journeys finish normally; old village dispatch routes retire.
            for route in self.routes.values():
                if 'hub' not in route:
                    route['retired'] = True
            self.world_active = True
            economy.hubs = {tuple(h['coord']): h for h in self.hubs.values()}
            economy.specs.cache_clear()
            game = getattr(self.local, 'game', None)
            for coord, entries in self.local.tiles_col.items():
                checkpoint()
                for tribe in entries:
                    tribe['market'].regional = True
                    tribe['market'].imports_caravan_only = True
                    tribe['market'].market_city = coord in economy.hubs
                    if game and hasattr(game, 'gu'):
                        market_gu.ensure(game.gu, clan_key(coord,tribe['name']),tribe,self.day)
                if game and hasattr(game, 'teams'):
                    game.teams.activate(coord)
            checkpoint()
        finally:
            self.busy = False

    def _city_distance(self, pair):
        return (sum(abs(x-y) for x,y in zip(self.hubs[pair[0]]['coord'], self.hubs[pair[1]]['coord'])), pair)

    def _connect_cities(self, keys):
        if not keys:
            return
        # Prim's original ordering is (distance, (linked city, remaining city)).
        # Keep each remaining city's best edge instead of comparing the entire
        # growing frontier again after every addition (cubic on large worlds).
        best = {key:self._city_distance((keys[0],key)) for key in keys[1:]}
        while best:
            _,(a,b) = min(best.values())
            self._hub_route(a,b,tuple(self.hubs[a]['coord']),tuple(self.hubs[b]['coord']),a)
            del best[b]
            for target,current in best.items():
                candidate = self._city_distance((b,target))
                if candidate < current:
                    best[target] = candidate

    def _connect_regions(self, keys, geo):
        regions = defaultdict(list)
        for key in keys:
            regions[geo.region(tuple(self.hubs[key]['coord']))['major_region']].append(key)
        for cities in regions.values():
            self._connect_cities(cities)
        if not regions:
            return
        linked, remaining = {min(regions)}, set(regions)-{min(regions)}
        while remaining:
            a,b = min(((a,b) for region in linked for other in remaining
                       for a in regions[region] for b in regions[other]), key=self._city_distance)
            self._hub_route(a,b,tuple(self.hubs[a]['coord']),tuple(self.hubs[b]['coord']),a)
            other = geo.region(tuple(self.hubs[b]['coord']))['major_region']
            linked.add(other); remaining.remove(other)

    def travel_days(self, route, source, returning=False):
        """Directed Rank 3 travel, preserving every older contracted duration."""
        start,end = route['start'],route['end']
        if (source != route['a']) != returning:
            start,end = end,start
        geo = self.local.world_economy.geography
        duration = getattr(geo, 'route_hours', None)
        if not route.get('legacy_travel') and self.local.world_economy.generation >= 5 and duration is not None:
            hours = duration(start, end)
            if hours is None:
                raise ValueError('A caravan route no longer has a travel path.')
            return max(1,math.ceil(hours/12))
        physical = self._travel_path(route,start,end)
        if physical is None:
            raise ValueError('A caravan route no longer has a travel path.')
        if 'days' in physical:
            return physical['days']
        if self.local.world_economy.generation < 5:
            return route['days']
        return max(1,math.ceil(physical['hours']/12))

    def _travel_path(self, route, start, end):
        legacy = route.get('legacy_travel')
        if legacy:
            direction = 'forward' if tuple(start) == tuple(route['start']) else 'reverse'
            return legacy[direction]
        return self.local.world_economy.geography.route(tuple(start),tuple(end))

    def _refresh_travel(self, route):
        """Replan after the final funded journey, without touching its assets."""
        if 'legacy_travel' not in route or self.route_shipments(route['id']):
            return
        physical = self.local.world_economy.geography.route(tuple(route['start']),tuple(route['end']))
        if physical is None:
            raise ValueError('A caravan route no longer has a travel path.')
        route['days'] = max(1,math.ceil(physical['hours']/12))
        route['risk'] = physical['risk']
        del route['legacy_travel']

    def _hub_route(self, a, b, start, end, owner):
        checkpoint = getattr(self.local,'_world_build_checkpoint',None)
        if checkpoint:
            checkpoint()
        if a > b:
            a,b = b,a; start,end = end,start
        physical = self.local.world_economy.geography.route(start,end)
        if physical is None:
            raise ValueError('A trading district contains an unreachable village.')
        ident = a+' -> '+b
        if ident in self.routes:
            # Preserve funded legacy journeys and patrol work on a reused path.
            self.routes[ident]['hub'] = owner
            self.routes[ident].pop('retired',None)
            return
        self.routes[ident] = dict(id=ident,a=a,b=b,start=list(start),end=list(end),
                days=max(1,math.ceil(physical['hours']/12)),risk=physical['risk'],security=25,
                secured_day=self.day,next_dispatch=self.day+1,departures=0,delivered=0,lost=0,hub=owner)

    def _desired(self, key, days):
        market = self.market(key)
        desired = market.demand(days)
        food = resource('Food path')['item']
        # Only a poor harvest creates a human-food import, rather than consuming
        # farmland exports simply because a large warehouse has spare capacity.
        deficit = max(0, market.population.total-market.population.harvest())
        desired[food] = max(desired.get(food,0), deficit*days)
        game = self.local.game
        record = game.gu.state['markets'][key]
        token = id(game.gu.data['worms']), len(game.gu.data['worms'])
        names = getattr(game.gu, '_trade_material_names', None)
        if names is None or names[0] != token:
            names = game.gu._trade_material_names = token,tuple(dict.fromkeys(
                item for _,_,item in market_gu.entries(game.gu)))
        # Keep the exact observable keys/insertion order, while arithmetic only
        # visits specimens that actually exist in this settlement.
        for item in names[1]:
            desired.setdefault(item,0)
        for ident,definition,item in self._active_gu_entries(game.gu,record):
            desired[item] += record['stock'][ident]*math.ceil(days*24/definition['feeding']['interval_hours'])
        if key in self.hubs:
            for village in self.hubs[key]['villages']:
                if village == key:
                    continue
                child = self.market(village)
                book=child.monthly_prices
                if getattr(game,'simulation_policy',None)=='monthly' and book is not None and 'import_requests' in book:
                    for name,amount in book['import_requests'].items():desired[name]=desired.get(name,0)+amount*max(30,days)//30
                else:
                    for name, amount in child.demand(days).items():
                        desired[name] = desired.get(name,0)+max(0,amount-child.goods.get(name,{}).get('amount',0))
        return desired

    @staticmethod
    def _affordable(market, name, limit, budget, buying, multiplier=1.0):
        """Maximum funded marginal quote, without visiting every cargo unit."""
        low,high = 0,max(0,limit)
        micros = int(round(budget*1000000))
        if market.monthly_prices is not None:
            from monthly_prices import unit
            price=unit(market,name,buying,multiplier)
            amount=min(high,max(0,micros//price))
            return amount,money(amount*price/1_000_000)
        from economy import _native
        if _native is not None and micros >= 0 and getattr(market, 'imports_caravan_only', False):
            result = _native.affordable(high, market.goods[name]['amount'], micros, buying,
                                       market._dynamic_quote_terms(market.goods[name], buying, multiplier))
            if result is not NotImplemented:
                return result[0], money(result[1]/1000000)
        while low < high:
            mid = (low+high+1)//2
            if market.quote(name,mid,buying,multiplier) <= micros:
                low = mid
            else:
                high = mid-1
        return low,money(market.quote(name,low,buying,multiplier)/1000000)

    def _sell_resource(self, shipment, market, name, limit, rations=False):
        entry = market.goods[name]
        count,total = self._affordable(market,name,min(limit,shipment['cargo'].get(name,0),
                market.capacity-entry['amount']),market.primeval_stones,False)
        if not count:
            return 0
        market.primeval_stones -= total
        shipment['purse'] = money(shipment['purse']+total)
        shipment['revenue'] = money(shipment.get('revenue',0)+total)
        granary = min(count,max(0,market.population.total*60-market.population.food)) if rations else 0
        market.population.food += granary
        entry['amount'] += count-granary
        if market.monthly_prices is not None:
            orders=market.monthly_prices.get('import_requests',{})
            if name in orders:orders[name]=max(0,orders[name]-count)
        shipment['cargo'][name] -= count
        shipment['sold'] += count
        self.routes[shipment['route']]['delivered'] += count
        return count

    def _buy_resource(self, shipment, market, name, limit, multiplier=.8):
        entry = market.goods[name]
        room = max(0,shipment['capacity']-sum(shipment['cargo'].values()))
        count,total = self._affordable(market,name,min(limit,entry['amount'],room),
                                      shipment['purse'],True,multiplier)
        if count:
            entry['amount'] -= count
            shipment['cargo'][name] = shipment['cargo'].get(name,0)+count
            shipment['purse'] = money(shipment['purse']-total)
            shipment['purchase_cost'] = money(shipment.get('purchase_cost',0)+total)
            market.primeval_stones += total
        return count

    def _profitable_quantity(self, shipment, market, home, name, limit):
        """Last profitable marginal unit includes freight and a risk buffer."""
        route = self.routes[shipment['route']]
        freight = shipment['fee']/max(1000,shipment['capacity']//4)
        premium = 1.08+min(.2,route['risk']/500)
        source_stock = market.goods[name]['amount']
        destination_stock = home.goods[name]['amount']+shipment['cargo'].get(name,0)
        from economy import _native
        native_quantity = getattr(_native,'trade_profitable',None)
        if native_quantity is not None and _standard_prices(market) and _standard_prices(home):
            result = native_quantity(max(0,limit),source_stock,destination_stock,
                market._dynamic_quote_terms(market.goods[name],True,.8),
                home._dynamic_quote_terms(home.goods[name],False,1.0),premium,freight)
            if result is not NotImplemented:
                return result
        low,high = 0,max(0,limit)
        while low < high:
            mid = (low+high+1)//2
            cost = market.price(name,True,stock=source_stock-mid+1,buy_multiplier=.8)
            value = home.price(name,False,stock=destination_stock+mid-1)
            if value >= cost*premium+freight:
                low = mid
            else:
                high = mid-1
        return low

    @_trade_quotes
    def _dispatch_hub(self, route,*,defer_publish=False):
        if self.route_shipments(route['id']):
            return
        self._refresh_travel(route)
        owner = route['hub']
        # Both cities can own a convoy, but every village convoy is city-owned.
        if route['a'] in self.hubs and route['b'] in self.hubs:
            owner = (route['a'],route['b'])[route['departures']%2]
        target_key = route['b'] if owner == route['a'] else route['a']
        source, target = self.market(owner), self.market(target_key)
        if not source.population.total or not target.population.total:
            return
        # Mountain trade is organised around a Rank 3 escort in this mortal model.
        guard = self._available_guard(owner,3)
        if guard is None or source.population.officeholder_id('Caravan merchant') is None:
            return
        outward_days = self.travel_days(route,owner)
        return_days = self.travel_days(route,owner,returning=True)
        fee = max(8,outward_days+return_days)
        if source.primeval_stones < fee+1:
            return
        purse = money(min(source.primeval_stones-fee, max(500, source.population.total//10)))
        source.primeval_stones -= money(fee+purse)
        cargo = {}
        opening_stocks = {name:entry['amount'] for name,entry in source.goods.items()}
        capacity = max(100000,source.population.total*10)
        game = self.local.game
        stock = game.gu.state['markets'][owner]['stock']
        target_stock = game.gu.state['markets'][target_key]['stock']
        gu_cargo = {}
        specimens = [ident for ident,_,_ in self._active_gu_entries(game.gu,game.gu.state['markets'][owner]) if stock[ident] > 1
                     and game.gu.state['markets'][owner]['hungry_since'].get(ident) is None]
        gu_needs = market_gu.trade_demands(game.gu,target,specimens)
        for ident in specimens:
            need = max(0,gu_needs[ident]-target_stock[ident])
            count = min(need,max(0,stock[ident]-1))
            if count:
                gu_cargo[ident] = count; stock[ident] -= count
        # Feed provisions have priority over filling the entire carrying space
        # with commercial resources; neither can exceed the same physical limit.
        market_gu.provision(game.gu,cargo,gu_cargo,source,outward_days+return_days+3,capacity)
        for name in cargo:
            target.accept_inventory([dict(source.goods[name],amount=1)])
        desired = self._desired(target_key, max(30,route['days']*3+14))
        # A profitable export may have no resident demand (rare materials are
        # collected and traded), but a destination never buys limitless stock.
        from economy import _native
        native_exports = getattr(_native,'trade_exports',None)
        exports = NotImplemented
        if native_exports is not None and _standard_prices(source) and _standard_prices(target):
            for name,entry in source.goods.items():
                if name not in target.goods:
                    target.accept_inventory([dict(entry,amount=1)])
            exports = native_exports(source,target)
        if exports is NotImplemented:
            exports = {}
            for name,entry in source.goods.items():
                if name not in target.goods:
                    target.accept_inventory([dict(entry,amount=1)])
                if source.price(name,False) < target.price(name,False)*.85:
                    exports[name] = target.price_target(name)
        for name,amount in exports.items():
            desired[name] = max(desired.get(name,0),amount)
        source_reserves = source.demand(7)
        carried = sum(cargo.values())
        incoming_goods=self.incoming_totals(target_key)
        for name, need in sorted(desired.items(), key=lambda p:(-p[1],p[0])):
            entry = source.goods.get(name)
            if not entry:
                continue
            incoming = incoming_goods.get(name,0)
            shortage = max(0,need-target.goods.get(name,{}).get('amount',0)-incoming)
            count = min(shortage, max(0,entry['amount']-source_reserves.get(name,0)), capacity-carried)
            if count:
                cargo[name] = cargo.get(name,0)+count; entry['amount'] -= count
                carried += count
                target.accept_inventory([dict(entry,amount=1)])
        # The primary field preserves existing mission and table APIs. The
        # manifest is authoritative and may carry several paths and Gu together.
        item = max(cargo,key=cargo.get,default=resource('Food path')['item'])
        cargo_cost = money(sum(source.quote(name,opening_stocks[name]-source.goods[name]['amount'],
                             False,stock=source.goods[name]['amount']+1)/1000000 for name in cargo)
                          +sum(gu_price(source,ident,game.gu.data['worms'][ident])*.8*count
                               for ident,count in gu_cargo.items()))
        ident = '' if defer_publish else str(self.next_id)
        if not defer_publish:self.next_id += 1
        count = sum(cargo.values())
        shipment=dict(id=ident,route=route['id'],source=owner,target=target_key,
                item=item,quantity=count,original=max(1,count),lost=0,fee=fee,escort_pay=fee//2,
                escort=False,joined=False,guard_rank=guard[1],leader=guard[0],
                depart_day=self.day+1,arrival_day=self.day+1+outward_days,stage='Preparing',
                circuit=True,cargo=cargo,gu_cargo=gu_cargo,purse=purse,capacity=capacity,
                cargo_clock=self.day*DAY,gu_hunger={},sold=0,bought=0,gu_sold=0,gu_bought=0,
                cargo_cost=cargo_cost,revenue=0,purchase_cost=0,freight_cost=fee,opening_purse=purse,
                accounting_known=True)
        if defer_publish:return shipment
        self._add_shipment(shipment)

    def incoming(self, key, name):
        return sum(s.get('cargo',{}).get(name,0) if s.get('circuit') else
                   s['quantity'] if s['item']==name else 0
                   for s in self._incoming_shipments(key)
                   if (s['source'] if s['stage']=='Returning' else s['target'])==key)

    def _incoming_shipments(self,key):
        if self._read_indexes is not None:
            _,sources,targets,_ = self._read_indexes
            rows = dict(targets.get(key,{}))
            rows.update(sources.get(key,{}))
            return rows.values()
        else:
            return self.shipments.values()

    def incoming_totals(self,key):
        """One manifest pass for every resource needed by an atomic trade."""
        totals={}
        for shipment in self._incoming_shipments(key):
            if (shipment['source'] if shipment['stage']=='Returning' else shipment['target'])!=key:continue
            if shipment.get('circuit'):
                for name,count in shipment.get('cargo',{}).items():totals[name]=totals.get(name,0)+count
            else:
                name=shipment['item'];totals[name]=totals.get(name,0)+shipment['quantity']
        return totals

    def _feed_cargo(self, shipment):
        now = self.day*DAY
        from economy import _native
        indexed=market_gu.feeding_entries(self.local.game.gu)[0]
        kernel=getattr(_native,'cargo_feed',None)
        if kernel is not None and kernel(shipment,indexed,now) is not NotImplemented:return
        # Daily boundaries are shared by village Gu and cargo Gu. Do not feed
        # twice on repeated map/UI reads or while a convoy waits for an escort.
        previous = shipment['cargo_clock']
        for ident,count in list(shipment['gu_cargo'].items()):
            definition,item = indexed[ident]
            interval = int(definition['feeding']['interval_hours']*3600)
            meals = now//interval-previous//interval
            need = meals*count
            if need:
                if shipment['cargo'].get(item,0) >= need:
                    shipment['cargo'][item] -= need
                    shipment['gu_hunger'].pop(ident,None)
                else:
                    shipment['gu_hunger'].setdefault(ident,(previous//interval+1)*interval)
            hungry = shipment['gu_hunger'].get(ident)
            if hungry is not None and now >= hungry+definition['feeding']['grace_hours']*3600:
                del shipment['gu_cargo'][ident]
                shipment['gu_hunger'].pop(ident,None)
        shipment['cargo_clock'] = now
        shipment['quantity'] = sum(shipment['cargo'].values())

    @_trade_quotes
    def _trade_stop(self, shipment):
        target_key = shipment['target']; market = self.market(target_key)
        cargo = shipment['cargo']; game = self.local.game
        route = self.routes[shipment['route']]
        days = self.travel_days(route,shipment['source'],returning=True)
        desired = self._desired(target_key,max(30,days*3+14))
        food_name = resource('Food path')['item']
        shipment.setdefault('revenue',0)
        shipment.setdefault('purchase_cost',0)
        for name,count in list(cargo.items()):
            if not count:
                continue
            entry = market.goods[name]
            need = max(0,max(desired.get(name,0),market.price_target(name))-entry['amount'])
            if name == food_name:
                need += max(0,market.population.total*60-market.population.food)
            # Keep food for specimens staying in the convoy through the return.
            retained = sum(n*math.ceil((days+2)*24/game.gu.data['worms'][ident]['feeding']['interval_hours'])
                           for ident,n in shipment['gu_cargo'].items()
                           if resource(game.gu.data['worms'][ident]['path'],game.gu.data['worms'][ident]['rank'],
                                       game.gu.data['worms'][ident]['rarity'])['item'] == name)
            self._sell_resource(shipment,market,name,min(need,max(0,count-retained)),name == food_name)
        record = game.gu.state['markets'][target_key]
        gu_needs = market_gu.trade_demands(game.gu,market,
                    [ident for ident,count in shipment['gu_cargo'].items() if count and ident not in shipment['gu_hunger']])
        for ident,count in list(shipment['gu_cargo'].items()):
            if not count or ident in shipment['gu_hunger']:
                continue
            definition = game.gu.data['worms'][ident]
            price = gu_price(market,ident,definition)
            room = max(0,gu_needs[ident]-record['stock'][ident])
            quantity = min(count,room,int(market.primeval_stones//price))
            if quantity:
                total = quantity*price
                market.primeval_stones -= total; shipment['purse'] = money(shipment['purse']+total)
                shipment['revenue'] = money(shipment['revenue']+total)
                record['stock'][ident] += quantity; shipment['gu_cargo'][ident] -= quantity
                shipment['gu_sold'] += quantity
        home = self.market(shipment['source'])
        home_needs = self._desired(shipment['source'],max(60,days*4+14))
        candidates = []
        local_reserves = market.demand(14)
        incoming=self.incoming_totals(shipment['source']);room=max(0,shipment['capacity']-sum(cargo.values()))
        from economy import _native
        kernel=getattr(_native,'monthly_return_buy',None);applied=NotImplemented
        if (kernel is not None and market.monthly_prices is not None and home.monthly_prices is not None
            and _standard_prices(market) and _standard_prices(home)
            and getattr(self._buy_resource,'__func__',None) is HubTrade._buy_resource
            and getattr(self._profitable_quantity,'__func__',None) is HubTrade._profitable_quantity):
            for name,entry in market.goods.items():
                if name not in home.goods and (target_key in self.hubs or entry['category']==market.specialty or name==food_name):
                    home.accept_inventory([dict(entry,amount=1)])
            applied=kernel(market,home,shipment,home_needs,local_reserves,incoming,target_key in self.hubs,route['risk'])
        if applied is NotImplemented:
            for name,entry in market.goods.items():
                if target_key not in self.hubs and entry['category'] != market.specialty and name != food_name:
                    continue
                if name not in home.goods:home.accept_inventory([dict(entry,amount=1)])
                spare = max(0,entry['amount']-local_reserves.get(name,0))
                shortage = max(0,home_needs.get(name,0)-home.goods[name]['amount']-cargo.get(name,0)-incoming.get(name,0))
                buffer = max(0,home.price_target(name)-home.goods[name]['amount']-cargo.get(name,0))
                limit = min(spare,max(shortage,buffer),room)
                margin = home.price(name,False)-market.price(name,True,buy_multiplier=.8)
                candidates.append((shortage > 0,margin,name,limit,shortage))
            # Essentials retain priority over the best actual commercial spread.
            for essential,margin,name,limit,shortage in sorted(candidates,key=lambda v:(-v[0],-v[1],v[2])):
                if limit <= 0:continue
                profitable = self._profitable_quantity(shipment,market,home,name,limit)
                quantity = self._buy_resource(shipment,market,name,min(limit,max(min(shortage,limit),profitable)))
                shipment['bought'] += quantity
        from resident_life import sell_to_convoy
        sell_to_convoy(market,home,shipment,self.day*DAY)
        home_stock = game.gu.state['markets'][shipment['source']]['stock']
        specimens = [ident for ident,definition,_ in self._active_gu_entries(game.gu,record)
                     if record['stock'][ident] > 1 and record['hungry_since'].get(ident) is None
                     and (target_key in self.hubs or definition['path'] == market.specialty)]
        home_gu_needs = market_gu.trade_demands(game.gu,home,specimens)
        for ident in specimens:
            definition = game.gu.data['worms'][ident]
            price = math.ceil(gu_price(market,ident,definition)*.8)
            # The owning city sells its returning stock at its retail quote.
            # Comparing two wholesale quotes prevented equal-price legacy
            # markets from ever exporting specimens, despite the retail margin.
            if gu_price(home,ident,definition)<=price:continue
            quantity = min(max(0,record['stock'][ident]-1),max(0,home_gu_needs[ident]-home_stock[ident]-shipment['gu_cargo'].get(ident,0)),int(shipment['purse']//price))
            if quantity:
                total = quantity*price
                record['stock'][ident] -= quantity; shipment['gu_cargo'][ident] = shipment['gu_cargo'].get(ident,0)+quantity
                shipment['purse'] = money(shipment['purse']-total); market.primeval_stones += total
                shipment['purchase_cost'] = money(shipment['purchase_cost']+total)
                shipment['gu_bought'] += quantity
        # Newly sold Gu create matching path-material demand at the same stop.
        for ident,count in record['stock'].items():
            if not count:
                continue
            definition = game.gu.data['worms'][ident]
            entry_spec = resource(definition['path'],definition['rank'],definition['rarity'])
            name = entry_spec['item']
            if not cargo.get(name,0):
                continue
            market.accept_inventory([dict(entry_spec,amount=1)])
            need = max(0,count*math.ceil(30*24/definition['feeding']['interval_hours'])-market.goods[name]['amount'])
            self._sell_resource(shipment,market,name,need)
        # Buying provisions uses the same marginal prices and finite purse.
        for ident,count in shipment['gu_cargo'].items():
            definition = game.gu.data['worms'][ident]
            name = resource(definition['path'],definition['rank'],definition['rarity'])['item']
            need = max(0,count*math.ceil((days+2)*24/definition['feeding']['interval_hours'])-cargo.get(name,0))
            entry = market.goods.get(name)
            if entry:
                self._buy_resource(shipment,market,name,need)
                home.accept_inventory([dict(entry,amount=1)])
        shipment['quantity'] = sum(cargo.values())
        shipment['stage'] = 'Unloading'
        if not shipment['escort']:
            self._return_leg(shipment)

    def _return_leg(self, shipment):
        # The convoy stays one day for trade, then takes the physical path home.
        shipment['stage'] = 'Returning'
        shipment['depart_day'] = self.day+1
        shipment['arrival_day'] = self.day+1+self.travel_days(
            self.routes[shipment['route']],shipment['source'],returning=True)

    def _homecoming(self, shipment):
        home = self.market(shipment['source'])
        returned_value = shipment.get('returned_value',0)
        # Wait at the city if storage is full; cargo is still a finite asset.
        for name,count in list(shipment['cargo'].items()):
            entry = home.goods[name]
            accepted = min(count,max(0,home.capacity-entry['amount']))
            returned_value = money(returned_value+home.quote(name,accepted,False)/1000000)
            entry['amount'] += accepted; shipment['cargo'][name] -= accepted
        stock = self.local.game.gu.state['markets'][shipment['source']]['stock']
        for ident,count in list(shipment['gu_cargo'].items()):
            accepted = count
            returned_value = money(returned_value+accepted*gu_price(home,ident,self.local.game.gu.data['worms'][ident])*.8)
            stock[ident] += accepted; shipment['gu_cargo'][ident] -= accepted
        shipment['returned_value'] = returned_value
        shipment['quantity'] = sum(shipment['cargo'].values())
        if any(shipment['cargo'].values()) or any(shipment['gu_cargo'].values()):
            shipment['arrival_day'] = self.day+1
            return
        home.primeval_stones += shipment['purse']
        from payroll import receive_bonus
        receive_bonus(home,shipment['fee'])
        accounting = {name:shipment.get(name,0) for name in
                      ('cargo_cost','revenue','purchase_cost','freight_cost','opening_purse','returned_value')}
        accounting['accounting_known'] = shipment.get('accounting_known',False)
        accounting['realised_profit'] = money(accounting['revenue']-accounting['cargo_cost']-
                                              accounting['purchase_cost']-accounting['freight_cost'])
        accounting['profit'] = money(accounting['realised_profit']+returned_value)
        self.history.append(dict(id=shipment['id'],item='Market circuit',delivered=shipment['sold'],lost=shipment['lost'],day=self.day,
                                 bought=shipment['bought'],gu_sold=shipment['gu_sold'],gu_bought=shipment['gu_bought'],**accounting))
        self.history = self.history[-30:]
        self._remove_shipment(shipment)
        self._refresh_travel(self.routes[shipment['route']])
        home._fulfill_household_orders()

    def position(self, shipment, now=None):
        """A weighted path position: 12 hours travelling, then 12 hours camp."""
        route = self.routes[shipment['route']]
        start = route['start'] if shipment['source'] == route['a'] else route['end']
        end = route['end'] if shipment['source'] == route['a'] else route['start']
        if shipment['stage'] == 'Returning':
            start,end = end,start
        if shipment['stage'] == 'Preparing':
            return tuple(start)
        if shipment['stage'] == 'Unloading':
            return tuple(end)
        now = self.local.economy_time if now is None else now
        elapsed = max(0,now-shipment['depart_day']*DAY)
        days,hours = divmod(elapsed,DAY)
        travel_hours = days*12+min(12,hours/3600)
        physical = self._travel_path(route,start,end)
        if physical is None:
            return tuple(start)
        # A delayed convoy camps on the final approach rather than teleporting.
        if now < shipment['arrival_day']*DAY:
            travel_hours = min(travel_hours,max(0,physical['hours']-0.001))
        spent = 0
        previous = tuple(start)
        geo = self.local.world_economy.geography
        regional = self.local.world_economy.generation >= 5
        if 'cumulative_hours' in physical and shipment['guard_rank'] == 3:
            cumulative = physical['cumulative_hours']
            index = bisect_right(cumulative,travel_hours)-1
            if index >= len(physical['path'])-1:
                return tuple(end)
            current,coord = tuple(physical['path'][index]),tuple(physical['path'][index+1])
            step = cumulative[index+1]-cumulative[index]
            if regional and geo.wall(coord) and travel_hours >= cumulative[index]+min(12,step/2):
                return coord
            return current
        for index, point in enumerate(physical['path'][1:]):
            coord = tuple(point)
            step = (physical['step_hours'][index] if 'step_hours' in physical else
                    geo.step_hours(previous,coord,rank=shipment['guard_rank']))
            if spent+step > travel_hours:
                # Most of a wall crossing is spent inside its suppressing mist,
                # so the map marker remains visibly in the wall during transit.
                if regional and geo.wall(coord) and travel_hours >= spent+min(12,step/2):
                    return coord
                return previous
            spent += step
            previous = coord
        return tuple(end)

    def transit(self, shipment, now=None):
        """Read-only map detail; wall/sea facts come from the actual position."""
        if self.local.world_economy.generation < 5:
            return ''
        coord = self.position(shipment,now)
        geo = self.local.world_economy.geography
        wall = geo.wall(coord)
        if wall:
            return 'Crossing '+wall['name']
        if geo.tile(coord) == 'o':
            return 'Sailing Eastern Sea'
        return ''

    def markers(self):
        result = defaultdict(list)
        if self.local.world_economy.geography is None:
            return {}
        for shipment in self.shipments.values():
            result[self.position(shipment)].append(shipment)
        return dict(result)
