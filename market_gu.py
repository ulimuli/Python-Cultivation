"""Native Gu arise with ranked resource output; imports are physical assets."""
import math
from collections import defaultdict

from economy import DAY, RARITIES, resource, _native
from naming import stable_number


class _GuValues(dict):
    """Ordinary mutable Gu counts with an exact nonempty-key index.

    All dictionary mutation entry points update the derived index. Copies and
    snapshots are plain dictionaries, so the runtime index is never persisted.
    """
    def __init__(self, values, *, hungry=False):
        super().__init__(values)
        self.hungry = hungry
        self.active = {key for key,value in values.items() if self._present(value)}
        self.clock = None

    def _present(self, value):
        return value is not None if self.hungry else bool(value)

    def __setitem__(self, key, value):
        if not self.hungry and self.clock is not None and not dict.get(self,key,0) and value:
            self.clock.materialize(key)
        dict.__setitem__(self,key,value)
        if self._present(value): self.active.add(key)
        else: self.active.discard(key)

    def __delitem__(self, key):
        dict.__delitem__(self,key)
        self.active.discard(key)

    def update(self, *args, **kwargs):
        for key,value in dict(*args,**kwargs).items(): self[key] = value

    def setdefault(self, key, default=None):
        if key not in self: self[key] = default
        return self[key]

    def pop(self, key, *default):
        if len(default) > 1: raise TypeError('pop expected at most 2 arguments')
        if key in self:
            value = self[key]; del self[key]; return value
        if default: return default[0]
        raise KeyError(key)

    def popitem(self):
        key,value = dict.popitem(self)
        self.active.discard(key)
        return key,value

    def clear(self):
        dict.clear(self); self.active.clear()

    def __ior__(self, other):
        self.update(other); return self

    def __deepcopy__(self, memo):
        result = dict(self); memo[id(self)] = result; return result


class _EmptyGuClocks(dict):
    """Exact empty-inventory clocks advanced analytically on access.

    Empty stock cannot eat, starve or affect another ledger. Its feeding clock
    follows a pure interval formula. Active specimens retain explicit clocks;
    acquiring stock first materializes the empty clock at the committed day.
    """
    def __init__(self, values, stock, intervals, now):
        super().__init__(values)
        self.stock, self.intervals, self.now = stock,intervals,now
        self._initial_now = now
        self._written_at = {}

    def __getitem__(self, key):
        clock = dict.__getitem__(self,key)
        if not self.stock.get(key,0) and self._written_at.get(key,self._initial_now) < self.now:
            interval = self.intervals.get(key)
            if interval is not None:
                clock += max(0,(self.now-clock)//interval)*interval
        return clock

    def __setitem__(self, key, value):
        dict.__setitem__(self,key,value)
        self._written_at[key] = self.now

    def __delitem__(self, key):
        dict.__delitem__(self,key)
        self._written_at.pop(key,None)

    def update(self, *args, **kwargs):
        for key,value in dict(*args,**kwargs).items(): self[key] = value

    def __ior__(self, other):
        self.update(other); return self

    def __or__(self, other): return self.copy() | other
    def __ror__(self, other): return other | self.copy()

    def clear(self):
        dict.clear(self); self._written_at.clear()

    def materialize(self, key):
        if key in self: dict.__setitem__(self,key,self[key])

    def __iter__(self):
        return dict.__iter__(self)

    def get(self, key, default=None):
        return self[key] if key in self else default

    def setdefault(self, key, default=None):
        if key not in self: self[key] = default
        return self[key]

    def pop(self, key, *default):
        if len(default) > 1: raise TypeError('pop expected at most 2 arguments')
        if key in self:
            value = self[key]; del self[key]; return value
        if default: return default[0]
        raise KeyError(key)

    def popitem(self):
        if not self: raise KeyError('popitem(): dictionary is empty')
        key = next(reversed(self))
        return key,self.pop(key)

    def copy(self):
        return {key:self[key] for key in self}

    def items(self): return self.copy().items()
    def values(self): return self.copy().values()
    def __repr__(self): return repr(self.copy())
    def __eq__(self, other):
        return self.copy() == (other.copy() if isinstance(other,_EmptyGuClocks) else other)
    def __ne__(self, other): return not self == other

    def __deepcopy__(self, memo):
        result = self.copy(); memo[id(self)] = result; return result

    def __copy__(self): return self.copy()


def feeding_entries(network):
    token = id(network.data['worms']),len(network.data['worms'])
    cached = getattr(network,'_market_feeding_entries',None)
    if cached is None or cached[0] != token:
        rows = entries(network)
        indexed = {ident:(definition,name) for ident,definition,name in rows}
        intervals = {ident:int(definition['feeding']['interval_hours']*3600)
                     for ident,definition,_ in rows}
        order = {ident:index for index,(ident,_,_) in enumerate(rows)}
        cached = network._market_feeding_entries = token,indexed,intervals,order
    return cached[1:]


def _index_record(network, record):
    if (isinstance(record['stock'],_GuValues) and isinstance(record['hungry_since'],_GuValues)
            and isinstance(record['wild'],_GuValues) and isinstance(record['feeding_clock'],_EmptyGuClocks)):
        return
    stock = record['stock'] = _GuValues(record['stock'])
    record['wild'] = _GuValues(record['wild'])
    record['hungry_since'] = _GuValues(record['hungry_since'],hungry=True)
    intervals = feeding_entries(network)[1]
    clock = record['feeding_clock'] = _EmptyGuClocks(record['feeding_clock'],stock,intervals,
                                                    record['last_day']*DAY)
    stock.clock = clock


def birth_units(rank, rarity):
    return (1000, 2000, 8000)[RARITIES.index(rarity)]*2**(rank-1)


def local_source(market, definition):
    if definition['path'] != market.specialty or definition['rank'] > 3:
        return False
    entry = resource(definition['path'], definition['rank'], definition['rarity'])
    if market.population is None:
        return entry['item'] in market.production
    keepers = market.population.working_jobs(market.last_day, definition['rank'], True).get('Resource keeper', 0)
    return bool(keepers and (definition['rarity'] == 'Common' or entry['item'] == market.product['item']))


def pools(network):
    token = id(network.data['worms']),len(network.data['worms'])
    cached = getattr(network,'_habitat_pools',None)
    if cached is not None and cached[0] == token:
        return cached[1]
    groups = defaultdict(list)
    for ident, definition in network.data['worms'].items():
        groups[resource(definition['path'], definition['rank'], definition['rarity'])['item']].append(ident)
    network._habitat_pools = token,groups
    return groups


def entries(network):
    """Catalogue identities and material names shared by every settlement."""
    token = id(network.data['worms']),len(network.data['worms'])
    cached = getattr(network,'_market_entries',None)
    if cached is None or cached[0] != token:
        rows = tuple((ident,definition,resource(definition['path'],definition['rank'],definition['rarity'])['item'])
                     for ident,definition in network.data['worms'].items())
        network._market_entries = token,rows
    return network._market_entries[1]


def _ensure_token(network, market, record):
    if record is None or 'next_restock' in record:
        return None
    fields = ('stock','wild','feeding_clock','hungry_since','births')
    if any(not isinstance(record.get(field),dict) for field in fields):
        return None
    # Asset values change every day, but legal purchases/feedings do not change
    # catalogue keys. Replacement maps and missing migration fields invalidate.
    size = len(network.data['worms'])
    if any(len(record[field]) != size for field in fields[:-1]):
        return None
    return (id(network.data['worms']),size,id(market),id(record),
            *(id(record[field]) for field in fields))


def ensure(network, key, tribe, day):
    market = tribe['market']
    record = network.state['markets'].get(key)
    cache = getattr(network,'_market_ensure_cache',None)
    if cache is None:
        cache = network._market_ensure_cache = {}
    token = _ensure_token(network,market,record)
    if (token is not None and cache.get(key) == token
            and getattr(market,'gu_supply',None) is getattr(market,'_gu_supply_function',None)
            and callable(getattr(market,'gu_supply',None))):
        return record
    if record is None:
        record = dict(last_day=day, stock={}, wild={}, births={}, feeding_clock={}, hungry_since={})
        # These native specimens are opening world assets, never imports or
        # repeated shop visits. Definitions sharing a habitat divide its stock.
        for name, ids in pools(network).items():
            definition = network.data['worms'][ids[0]]
            if not local_source(market, definition): continue
            food = market.goods.get(name)
            count = (food['amount'] if food else 0)//birth_units(definition['rank'], definition['rarity'])
            for index, ident in enumerate(ids):
                record['stock'][ident] = count//len(ids)+(index < count%len(ids))
        network.state['markets'][key] = record
    record.pop('next_restock', None)
    for field in ('feeding_clock', 'hungry_since', 'wild', 'births'):
        record.setdefault(field, {})
    for ident,_,_ in entries(network):
        record['stock'].setdefault(ident, 0)
        record['wild'].setdefault(ident, 0)
        record['feeding_clock'].setdefault(ident, day*DAY)
        record['hungry_since'].setdefault(ident, None)
    binding = id(network),key
    if (getattr(market,'_gu_supply_binding',None) != binding
            or getattr(market,'gu_supply',None) is not getattr(market,'_gu_supply_function',None)
            or not callable(getattr(market,'gu_supply',None))):
        market.gu_supply = lambda band, requested: purchase_resident(network, key, market, band, requested)
        market.gu_supply._monotonic_purchase=purchase_resident
        market._gu_supply_binding = binding
        market._gu_supply_function = market.gu_supply
    _index_record(network, record)
    cache[key] = _ensure_token(network,market,record)
    return record


def _feed_shop_python(market, record, indexed, active, now):
    """Explicit reference path for sparse, ordered shop feeding."""
    for ident in active:
        definition,name = indexed[ident]
        feeding = definition['feeding']; interval = int(feeding['interval_hours']*3600)
        meals = (now-record['feeding_clock'][ident])//interval
        count = record['stock'][ident]
        if meals:
            need = count*meals
            food = (market.goods.get(name)
                    if count else None)
            if not count or food and food['amount'] >= need:
                if count: food['amount'] -= need
                record['hungry_since'][ident] = None
            elif record['hungry_since'][ident] is None:
                record['hungry_since'][ident] = record['feeding_clock'][ident]+interval
            record['feeding_clock'][ident] += meals*interval
        hungry = record['hungry_since'][ident]
        if hungry is not None and now >= hungry+feeding['grace_hours']*3600:
            record['stock'][ident] = 0; record['hungry_since'][ident] = None
    record['feeding_clock'].now = now


def _birth_shop_python(market, record, plans, now):
    """Explicit reference for the bounded compiled birth-distribution packet."""
    for name, ids, units, offset in plans:
        total, remainder = divmod(market.gu_progress.get(name, 0), units)
        if name in market.gu_progress: market.gu_progress[name] = remainder
        if not total: continue
        start = record['births'].get(name, 0)
        # Arithmetic distribution also works for huge populations and catalogues.
        for index, ident in enumerate(ids):
            residue = (index-offset)%len(ids)
            first = start+(residue-start)%len(ids)
            count = max(0, (start+total-1-first)//len(ids)+1)
            # Count the intersection of this definition's cycle and every fifth birth.
            if math.gcd(len(ids), 5) == 1:
                wild_first = first+len(ids)*((4-first)*pow(len(ids), -1, 5)%5)
                wild = max(0, (start+total-1-wild_first)//(len(ids)*5)+1)
            elif first%5 == 4: wild = count
            else: wild = 0
            captive = count-wild
            if captive and not record['stock'][ident]:
                record['feeding_clock'][ident] = now; record['hungry_since'][ident] = None
            record['stock'][ident] += captive; record['wild'][ident] += wild
        record['births'][name] = start+total


def _birth_shop(network, key, market, record, now):
    # Rarity is limited by the output of the matching material habitat.
    habitats = pools(network)
    token = id(habitats),tuple(market.gu_progress),key
    active = getattr(market,'_active_gu_habitats',None)
    if active is None or active[0] != token:
        active = market._active_gu_habitats = token,tuple(
            (name,tuple(ids),stable_number(key+':'+name)%len(ids))
            for name,ids in habitats.items() if name in market.gu_progress)
    # Read editable rank/rarity definitions live; only habitat geometry is cached.
    plans = tuple((name,ids,birth_units(network.data['worms'][ids[0]]['rank'],
                                     network.data['worms'][ids[0]]['rarity']),offset)
                  for name,ids,offset in active[1])
    native_births = getattr(_native,'shop_births',None)
    applied = native_births(market.gu_progress,record,plans,now) if native_births is not None else NotImplemented
    if applied is NotImplemented:
        _birth_shop_python(market,record,plans,now)


def _calendar_enabled(market, record=None):
    return (getattr(market,'household_interval',1) > 1 or
            record is not None and record.get('emergence_interval',1) > 1)


def _next_provision(market, day):
    from simulation_policy import next_due
    if market.monthly_prices is not None:return (day//30+1)*30
    interval = max(1,getattr(market,'household_interval',7))
    scheduled = getattr(market,'household_next_trade',None)
    if type(scheduled) is int and scheduled > day:
        return scheduled
    seed = getattr(market.population,'seed',market.specialty)
    return next_due(day,seed,interval)


def _active_shop_ids(record, order):
    return sorted((ident for ident in record['stock'].active | record['hungry_since'].active
                   if ident in order),key=order.__getitem__)


def _provision_shop(network, market, record, end_day):
    """Reserve a real week's business food; this transfers units, never coins."""
    indexed,_,order = feeding_entries(network)
    needs = {}
    now = end_day*DAY
    for ident in _active_shop_ids(record,order):
        count = record['stock'][ident]
        if not count:
            continue
        definition,name = indexed[ident]
        interval = int(definition['feeding']['interval_hours']*3600)
        meals = max(0,(now-record['feeding_clock'][ident])//interval)
        needs[name] = needs.get(name,0)+count*meals
    pantry = record['pantry']
    for name,need in needs.items():
        entry = market.goods.get(name)
        if entry is None:
            continue
        take = min(max(0,need-pantry.get(name,0)),entry['amount'])
        if take:
            entry['amount'] -= take
            pantry[name] = pantry.get(name,0)+take


def configure_calendar(network, key, tribe, *, day=None, bootstrap=True, emergence_interval=30):
    """Enable monthly natural emergence and finite weekly shop feeding stores.

    New-world bootstrap is a one-time inventory transfer. A restored calendar
    record is returned unchanged, so loading or opening a shop cannot restock it.
    """
    market = tribe['market']
    day = market.last_day if day is None else int(day)
    if day < 0 or type(emergence_interval) is not int or not 2 <= emergence_interval <= 360:
        raise ValueError('Invalid Gu habitat calendar.')
    record = ensure(network,key,tribe,day)
    if all(field in record for field in ('emergence_interval','next_emergence','pantry','next_provision')):
        return record
    if record['last_day'] != day:
        raise ValueError('Settle the Gu shop before changing its calendar.')
    from simulation_policy import next_due
    seed = getattr(market.population,'seed',key)
    record['emergence_interval'] = emergence_interval
    record['next_emergence'] = ((day//30+1)*30 if market.monthly_prices is not None else
                                next_due(day,str(seed)+'habitats',emergence_interval))
    record['pantry'] = {}
    record['next_provision'] = _next_provision(market,day)
    if bootstrap:
        _provision_shop(network,market,record,record['next_provision'])
    return record


def _feed_shop_calendar(market, record, indexed, active, now):
    pantry = record['pantry']
    for ident in active:
        definition,name = indexed[ident]
        feeding = definition['feeding']; interval = int(feeding['interval_hours']*3600)
        clock = record['feeding_clock'][ident]
        meals = max(0,(now-clock)//interval)
        count = record['stock'][ident]
        if meals:
            need = count*meals
            entry = market.goods.get(name) if count else None
            private = pantry.get(name,0)
            public = entry['amount'] if entry else 0
            if not count or private+public >= need:
                if count:
                    take = min(private,need)
                    if take:
                        pantry[name] -= take
                    if need > take:
                        entry['amount'] -= need-take
                record['hungry_since'][ident] = None
            elif record['hungry_since'][ident] is None:
                record['hungry_since'][ident] = clock+interval
            record['feeding_clock'][ident] = clock+meals*interval
        hungry = record['hungry_since'][ident]
        if hungry is not None and now >= hungry+feeding['grace_hours']*3600:
            record['stock'][ident] = 0
            record['hungry_since'][ident] = None
    record['feeding_clock'].now = now


class _QuietPlan:
    """An uncommitted shop calculation and the inputs that certify it."""
    __slots__ = ('network','key','tribe','market','record','day','stock','hunger',
                 'clock','pantry','token','stock_active','hungry_active',
                 'observations','needed','clocks')


def prepare_quiet(network, key, tribe, day):
    """Prepare prepaid meals once, without changing canonical shop assets.

    The owner economy may then commit its independent quiet interval before
    ``apply_quiet`` commits this shop. Relevant shop edits invalidate the plan.
    """
    day = int(day)
    market = tribe['market'];record = ensure(network,key,tribe,market.last_day)
    if (not _calendar_enabled(market,record) or 'pantry' not in record or
            day <= record['last_day'] or day >= record['next_emergence'] or day >= record['next_provision']):
        return None
    indexed,_,order = feeding_entries(network)
    needed = {};clocks = [];observations = []
    now = day*DAY
    for ident in _active_shop_ids(record,order):
        if record['hungry_since'][ident] is not None:
            return None
        count = record['stock'][ident]
        if not count:
            continue
        definition,name = indexed[ident]
        interval = int(definition['feeding']['interval_hours']*3600)
        clock = record['feeding_clock'][ident]
        if clock > record['last_day']*DAY:
            return None
        meals = (now-clock)//interval
        needed[name] = needed.get(name,0)+count*meals
        if needed[name] > record['pantry'].get(name,0):
            return None
        if meals:
            clocks.append((ident,clock+meals*interval))
        observations.append((ident,count,clock,definition['feeding']['interval_hours']))
    plan = _QuietPlan()
    plan.network,plan.key,plan.tribe,plan.market = network,key,tribe,market
    plan.record,plan.day = record,day
    plan.stock,plan.hunger = record['stock'],record['hungry_since']
    plan.clock,plan.pantry = record['feeding_clock'],record['pantry']
    plan.token = (record['last_day'],record['next_emergence'],record['next_provision'],
                  plan.clock.now,getattr(market,'household_interval',1))
    plan.stock_active,plan.hungry_active = frozenset(plan.stock.active),frozenset(plan.hunger.active)
    plan.observations = observations
    plan.needed = tuple((name,count,plan.pantry.get(name,0)) for name,count in needed.items())
    plan.clocks = clocks
    return plan


def apply_quiet(plan):
    """Commit a prepared interval only while every relevant input is unchanged.

    No stock, meal or clock mutation happens before this validation completes.
    This avoids repeating catalogue ordering and meal aggregation after the
    owner's transaction, while rejecting stale or already committed plans.
    """
    if not isinstance(plan,_QuietPlan):
        return False
    record = plan.record
    if (plan.network.state['markets'].get(plan.key) is not record or
            plan.tribe.get('market') is not plan.market or
            record.get('stock') is not plan.stock or record.get('hungry_since') is not plan.hunger or
            record.get('feeding_clock') is not plan.clock or record.get('pantry') is not plan.pantry or
            (record.get('last_day'),record.get('next_emergence'),record.get('next_provision'),
             plan.clock.now,getattr(plan.market,'household_interval',1)) != plan.token or
            plan.stock.active != plan.stock_active or plan.hunger.active != plan.hungry_active):
        return False
    worms = plan.network.data['worms']
    for ident,count,clock,hours in plan.observations:
        definition = worms.get(ident)
        if (plan.stock.get(ident) != count or plan.hunger.get(ident) is not None or
                plan.clock.get(ident) != clock or definition is None or
                definition['feeding']['interval_hours'] != hours):
            return False
    if any(plan.pantry.get(name,0) != before for name,_,before in plan.needed):
        return False
    for name,count,before in plan.needed:
        if count:
            plan.pantry[name] = before-count
    for ident,clock in plan.clocks:
        plan.clock[ident] = clock
    plan.clock.now = plan.day*DAY
    record['last_day'] = plan.day
    return True


def can_advance_quiet(network, key, tribe, day):
    """Read-only preflight used before the owner economy commits a bulk span."""
    return prepare_quiet(network,key,tribe,day) is not None


def advance_quiet(network, key, tribe, day):
    """Consume fully reserved meals arithmetically, with no hidden simulation."""
    plan = prepare_quiet(network,key,tribe,day)
    if plan is None:
        return False
    return apply_quiet(plan)


def calendar_next_event(network, key, tribe, after_day):
    """Earliest provisioning, emergence, shortage or hunger decision day."""
    market = tribe['market'];record = ensure(network,key,tribe,market.last_day)
    if not _calendar_enabled(market,record) or 'pantry' not in record:
        return after_day+1
    after_day = int(after_day)
    end = min(record['next_emergence'],record['next_provision'])
    if end <= after_day:
        return after_day+1
    indexed,_,_ = feeding_entries(network)
    stock,clock,hunger,pantry = (record[field] for field in
                                ('stock','feeding_clock','hungry_since','pantry'))
    # A deadline is a minimum over aggregate meals, so it does not depend on
    # catalogue order. Identical feeding clocks share arithmetic, not assets.
    # Read public mappings and editable feeding definitions on every query.
    profiles = {}
    for ident in stock.active | hunger.active:
        if ident not in indexed:
            continue
        definition,name = indexed[ident]
        feeding = definition['feeding']
        interval = int(feeding['interval_hours']*3600)
        fed,hungry,count = clock[ident],hunger[ident],stock[ident]
        if hungry is not None:
            meal = (fed+interval+DAY-1)//DAY
            death = (hungry+int(feeding['grace_hours']*3600)+DAY-1)//DAY
            end = min(end,max(after_day+1,min(meal,death)))
        if count:
            rows = profiles.setdefault(name,{})
            schedule = fed,interval
            rows[schedule] = rows.get(schedule,0)+count
    for name,rows in profiles.items():
        budget = pantry.get(name,0)
        if len(rows) == 1:
            ((fed,interval),count), = rows.items()
            # The first unaffordable meal has an exact integer date.
            shortage = (fed+(budget//count+1)*interval+DAY-1)//DAY
            end = min(end,max(after_day+1,shortage))
            continue
        def covered(day):
            now = day*DAY
            return sum(count*max(0,(now-fed)//interval)
                       for (fed,interval),count in rows.items()) <= budget
        if covered(end):
            continue
        low,high = after_day+1,end
        while low < high:
            mid = (low+high)//2
            if covered(mid):low = mid+1
            else:high = mid
        end = low
    return end


def _advance_shop_calendar(network, key, tribe, record, day):
    market = tribe['market']
    indexed,_,order = feeding_entries(network)
    # The coordinator settles owner production through each intrinsic date
    # before calling this fallback. Feeding and death still visit every due day.
    for current in range(record['last_day']+1,day+1):
        now = current*DAY
        _feed_shop_calendar(market,record,indexed,_active_shop_ids(record,order),now)
        emerged = current >= record['next_emergence']
        if emerged:
            _birth_shop(network,key,market,record,now)
            interval = record['emergence_interval']
            record['next_emergence'] += ((current-record['next_emergence'])//interval+1)*interval
        if emerged or current >= record['next_provision']:
            record['next_provision'] = _next_provision(market,current)
            _provision_shop(network,market,record,record['next_provision'])
        record['last_day'] = current
    return record


def advance(network, key, tribe, day):
    market = tribe['market']; record = ensure(network, key, tribe, day)
    if day <= record['last_day']: return record
    if _calendar_enabled(market,record):
        if 'pantry' not in record:
            configure_calendar(network,key,tribe,day=record['last_day'])
        if advance_quiet(network,key,tribe,day):
            return record
        return _advance_shop_calendar(network,key,tribe,record,day)
    now = day*DAY
    indexed, intervals, order = feeding_entries(network)
    active = _active_shop_ids(record,order)
    native_feed = getattr(_native, 'shop_feed', None)
    applied = native_feed(market.goods,record,indexed,active,now) if native_feed is not None else NotImplemented
    if applied is NotImplemented:
        _feed_shop_python(market,record,indexed,active,now)
    _birth_shop(network,key,market,record,now)
    record['last_day'] = day
    return record


def demand(network, market, ident):
    """Trade demand depends on residents and price, never storage capacity."""
    definition = network.data['worms'][ident]
    ranks = getattr(market.population,'_demographic_ranks',None)
    if ranks is None:
        ranks = market.population.summary()['ranks']
    buyers = sum(n for r, n in ranks.items() if r >= definition['rank'])
    share = (1, 3, 8)[RARITIES.index(definition['rarity'])]
    missing = market.resident_gu.missing_loadouts().get(
        (definition['path'],definition['rank'],definition['rarity']),0)
    return max(1, missing, buyers//(100*share))


def trade_demands(network, market, identifiers=None):
    """One demographic lookup for an entire trading catalogue."""
    rows = entries(network) if identifiers is None else (
           (ident,network.data['worms'][ident],None) for ident in identifiers)
    rows = tuple(rows)
    if not rows:
        return {}
    ranks = getattr(market.population,'_demographic_ranks',None)
    if ranks is None:
        ranks = market.population.summary()['ranks']
    buyers = {rank:sum(n for r,n in ranks.items() if r >= rank)
              for rank in {definition['rank'] for _,definition,_ in rows}}
    missing = market.resident_gu.missing_loadouts()
    return {ident:max(1,missing.get((definition['path'],definition['rank'],definition['rarity']),0),
                      buyers.get(definition['rank'],0)//(100*(1,3,8)[RARITIES.index(definition['rarity'])]))
            for ident,definition,_ in rows}


def purchase_resident(network, key, market, band, requested):
    """NPC replacements buy living specimens; imported materials cannot mint Gu."""
    record = network.state['markets'][key]; bought = 0
    candidates = [ident for ident in pools(network).get(resource(band['path'],band['rank'],band['rarity'])['item'],())
                  if record['stock'].get(ident,0) and record['hungry_since'].get(ident) is None]
    from monthly_prices import gu_price
    for ident in sorted(candidates,key=lambda i:gu_price(market,i,network.data['worms'][i])):
        price = gu_price(market,ident,network.data['worms'][ident])
        take = min(requested-bought,record['stock'][ident],int(market.population.household_stones//price))
        if take:
            record['stock'][ident] -= take; bought += take
            market.population.household_stones -= take*price; market.primeval_stones += take*price
        if bought == requested: break
    return bought


def provision(network, cargo, stock, market, days, capacity):
    for ident, count in stock.items():
        if not count: continue
        definition = network.data['worms'][ident]
        entry = resource(definition['path'], definition['rank'], definition['rarity'])
        food = market.goods.get(entry['item'])
        need = count*math.ceil(days*24/definition['feeding']['interval_hours'])
        take = min(max(0, need-cargo.get(entry['item'], 0)), food['amount'] if food else 0,
                   max(0, capacity-sum(cargo.values())))
        if take:
            food['amount'] -= take
            cargo[entry['item']] = cargo.get(entry['item'], 0)+take
