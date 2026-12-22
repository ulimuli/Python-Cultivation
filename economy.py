"""Individual resources, finite village purses and resident-driven demand."""
import random
import os
from fractions import Fraction
from functools import lru_cache
from sys import intern
from contextlib import contextmanager
from currency import PrimevalWallet, money
from simulation_schedule import DAY

try:
    if os.environ.get('CULTIVATION_PYTHON_KERNELS') == '1':
        raise ImportError
    from simulation_backend import native as _native
except ImportError:
    _native = None

# A focused initial set of Dao-path resource affinities, not Gu types.
PATH_VALUES = {'Metal path': 5, 'Wood path': 3, 'Water path': 4, 'Fire path': 4,
               'Earth path': 4, 'Wind path': 4, 'Lightning path': 4, 'Ice and snow path': 4,
               'Strength path': 4, 'Soul path': 4, 'Blood path': 4, 'Poison path': 4,
               'Sound path': 4, 'Light path': 4, 'Dark path': 4, 'Food path': 2, 'Wisdom path': 4}
GROUPS = tuple(PATH_VALUES)
LEGACY_GROUPS = {'Herbs': 'Wood path', 'Minerals': 'Metal path',
                 'Beast materials': 'Strength path', 'Provisions': 'Food path'}
RARITIES = ('Common', 'Uncommon', 'Rare')
MATERIAL_UNITS = 250


@lru_cache(maxsize=1024)
def dynamic_value(micros, local, buying, multiplier):
    """Immutable price coefficients shared by markets, never stock or demand."""
    factor = Fraction(6,5)*Fraction(multiplier) if buying else Fraction(4,5)
    return micros*Fraction(local,10)*factor


@lru_cache(maxsize=4096)
def dynamic_quote_terms(micros, local, buying, multiplier, target):
    """Immutable exact curve coefficients, independent of stock and wallets."""
    value = dynamic_value(micros,local,buying,multiplier)
    numerator,denominator = value.numerator,value.denominator*target
    floor_price = max(1,(18*value.numerator+20*value.denominator)//(40*value.denominator))
    return numerator,denominator,51*target//40,floor_price,target


@lru_cache(maxsize=1024)
def legacy_price_terms(micros, local, buying, multiplier):
    factor = Fraction(6,5)*Fraction(multiplier) if buying else Fraction(4,5)
    value = micros*Fraction(local,100)*factor
    return value.numerator,value.denominator


def unit_scale(group, rank=0):
    return 1000 if group == 'Food path' and rank == 0 else MATERIAL_UNITS


def legacy_value(group, rank, rarity):
    return PATH_VALUES[group] * 5**rank * (1, 3, 8)[RARITIES.index(rarity)]


def floor_sum(count, denominator, slope, intercept):
    """Sum floor((slope*i+intercept)/denominator) in logarithmic time."""
    if _native is not None:
        result = _native.floor_sum(count, denominator, slope, intercept)
        if result is not NotImplemented:
            return result
    total = 0
    while True:
        quotient, slope = divmod(slope, denominator)
        total += quotient*count*(count-1)//2
        quotient, intercept = divmod(intercept, denominator)
        total += quotient*count
        top = slope*count+intercept
        if top < denominator:
            return total
        count, intercept = divmod(top, denominator)
        denominator, slope = slope, denominator


def dynamic_quote(count, stock, buying, terms):
    """Sum a fixed exact price curve at the current stock, without rescanning demand."""
    if terms[2]==-1:return max(0,count)*terms[3]
    if _native is not None:
        result = _native.dynamic_quote(count, stock, buying, terms)
        if result is not NotImplemented:
            return result
    if count <= 0:
        return 0
    numerator,denominator,boundary,floor_price,target = terms
    if buying:
        fixed = min(count,max(0,stock-boundary))
        linear_stock,linear_count = stock-fixed,count-fixed
    else:
        linear_count = min(count,max(0,boundary-stock+1))
        fixed,linear_stock = count-linear_count,stock
    if not linear_count:
        return fixed*floor_price
    intercept = 2*numerator*(3*target-2*linear_stock)+denominator
    slope = (4 if buying else -4)*numerator
    return fixed*floor_price+floor_sum(linear_count,2*denominator,slope,intercept)


@lru_cache(maxsize=1024)
def _resource_terms(group, rank, rarity, raw_value, scale):
    """Share immutable descriptions; each caller still owns its stock dict."""
    tier = 'Normal' if rank == 0 else f'Rank {rank}'
    # Resource descriptions have a bounded vocabulary. Intern these shared
    # keys once, avoiding cross-worker reference-count traffic in free-threaded
    # Python without retaining generated people/place names permanently.
    return intern(f'{tier} {rarity} {group} materials'), money(raw_value / scale)


def resource(group, rank=0, rarity='Common', amount=0):
    if group not in GROUPS or type(rank) is not int or not 0 <= rank <= 9 or rarity not in RARITIES:
        raise ValueError('Unknown resource group, rank, or rarity.')
    item, base = _resource_terms(group, rank, rarity, legacy_value(group, rank, rarity), unit_scale(group, rank))
    return dict(item=item, category=group, rank=rank,
                rarity=rarity, amount=amount, value=base, weight=1)


def production_schedule(rank, rarity):
    """Units per cycle and cycle length in days; rare exports grow slowly."""
    if rarity == 'Rare':
        return MATERIAL_UNITS, 7 * 2 ** max(0, rank - 1)
    if rarity == 'Uncommon':
        return MATERIAL_UNITS, max(2, rank * 2)
    return MATERIAL_UNITS * max(1, 6 // max(1, rank * rank)), 1


def production_text(rank, rarity):
    units, days = production_schedule(rank, rarity)
    return f'{units}/day' if days == 1 else f'{units} every {days} days'


_HOUSEHOLD_ITEMS = tuple(resource(path)['item'] for path in
                         ('Wood path','Metal path','Earth path','Water path','Fire path'))


class TribeMarket(PrimevalWallet):
    """Each tribe owns its stock, production recipe, and finite treasury.

    Time is absolute session seconds. Disconnected markets catch up lazily;
    activated trading partners settle at the shared caravan event boundaries.
    Production is arithmetic; regional financial flows have a fixed daily order.
    """
    @property
    def capacity(self):
        return self.storage_capacity

    @property
    def storage_capacity(self):
        population = self._population
        return max(getattr(self,'_storage_capacity',120000),population.next_id*60 if population else 0)

    @storage_capacity.setter
    def storage_capacity(self, value):
        self._storage_capacity = value

    @property
    def population(self):
        return getattr(self, '_population', None)

    @population.setter
    def population(self, population):
        self.bind_population(population)

    def bind_population(self, population, state=None, seed_stock=True):
        self._population = population
        self.resident_gu = None
        if population is not None:
            from resident_gu import ResidentGu
            self.resident_gu = ResidentGu(self, state)
            population.gu = self.resident_gu
            if seed_stock:
                # Starting assets belong to the generated world, never to a UI visit.
                for name, demand in self.resident_gu.demand(14).items():
                    self.goods[name]['amount'] = min(self.capacity, max(self.goods[name]['amount'], demand))

    def __init__(self, specialty, rank=1, rarity='Common', now=0, seed=None):
        self.product = resource(specialty, rank, rarity)
        rng = random.Random(seed)
        self.specialty = specialty
        self.rank = rank
        self.last_day = int(now // DAY)
        units, period = production_schedule(rank, rarity)
        self.daily_output = units / period
        self.production_label = production_text(rank, rarity)
        self.daily_income = 20 * 5**rank
        self.treasury_limit = 1500 * 5**rank
        self.coins = self.treasury_limit // 2
        self.goods = {}
        for group in GROUPS:
            if group=='Wisdom path' and group!=specialty:continue  # must import from a natural source
            for tier in range(rank + 1):
                entry = resource(group, tier)
                low, high = ((10, 20) if group != specialty else (40, 60)) if tier == 0 else ((6, 12) if tier == 1 else (2, 5) if tier == 2 else (0, 2))
                entry['amount'] = rng.randint(low, high) * unit_scale(group, tier)
                if tier and group == 'Food path' and group != specialty:
                    entry['amount'] = 0
                self.goods[entry['item']] = entry
        initial_stock = rng.randint(0, 1) if rarity == 'Rare' else rng.randint(1, 3)
        self.goods.setdefault(self.product['item'], dict(self.product, amount=initial_stock * MATERIAL_UNITS))
        self.production = {resource(specialty)['item']: 12 * unit_scale(specialty),
                           self.product['item']: units}
        self.production_periods = {self.product['item']: period}
        self.production_progress = {}
        self.gu_progress = {}
        # The legacy/reference policy remains daily. New worlds explicitly
        # enable staggered household markets after their opening assets exist.
        self.household_interval = 1
        self.household_pantry = {}
        self.household_last_trade = self.last_day
        self.household_next_trade = self.last_day+1
        self.payroll=None
        self.monthly_prices=None
        self.household_orders={}
        self.population = None
        self.regional = False
        self._quote_curves = {}

    def advance(self, now):
        native_advance = getattr(_native, 'market_advance', None)
        if self.household_interval > 1 and not callable(getattr(_native,'market_quiet',None)):
            native_advance = None
        if native_advance is not None and type(self) is TribeMarket and '_resident_economy' not in self.__dict__:
            from population import VillagePopulation
            if type(self.population) is VillagePopulation:
                applied = native_advance(self, now)
                if applied is not NotImplemented:
                    return
        day = int(now // DAY)
        if self.population is not None:
            self.population.advance(day, self._resident_economy)
            self.last_day = self.population.day
            if self.resident_gu.day < self.last_day:
                self.resident_gu.advance_day(self.last_day)
            return
        days = day - self.last_day
        if days <= 0:
            return
        for name, entry in self.goods.items():
            if name in self.production:
                cycles, remainder = divmod(days + self.production_progress.get(name, 0),
                                           self.production_periods.get(name, 1))
                self.production_progress[name] = remainder
                change = cycles * self.production[name]
                self.record_gu_growth(entry, change)
            else:
                change = -days
            entry['amount'] = max(0, min(self.capacity, entry['amount'] + change))
        # Income represents trade with background residents; the purse is bounded.
        self.coins += min(max(0, self.treasury_limit - self.coins), self.daily_income * days)
        self.last_day = day

    def advance_quiet(self, day, residents=None):
        """Batch a certified interval without planning or external transactions.

        The world coordinator must stop before work assignments, arrivals,
        household markets or demographic boundaries. Unsupported cases leave
        canonical state unchanged and return False for ordinary event handling.
        """
        if (type(self) is not TribeMarket or '_resident_economy' in self.__dict__
                or self.household_interval <= 1 or self.population is None):
            return False
        day = int(day)
        if day <= self.last_day or day >= self.household_next_trade or day//30 != self.last_day//30:
            return False
        native = getattr(_native,'market_quiet',None)
        if native is None:
            return False
        pop = self.population
        if residents is None and getattr(pop,'assigned_workers',None):
            return False
        scoped = getattr(pop,'_workforce_scope',False)
        if not scoped:
            pop._workforce_epoch = getattr(pop,'_workforce_epoch',0)+1
            pop._workforce_scope = True
            pop._working_context_cache = {}
        try:
            residents = pop.summary(pop.day+1) if residents is None else residents
            return native(self,pop,residents,day) is not NotImplemented
        finally:
            if not scoped:
                pop._workforce_scope = False
                pop._working_context_cache = {}

    def household_demand(self, residents=None):
        if not residents and not hasattr(self.population,'_demographic_jobs'):
            residents = self.population.summary()
        jobs = residents['jobs'] if residents else self.population._demographic_jobs
        total = residents['total'] if residents else self.population.total
        # Daily replacement of worn tools, clothing, fuel and workshop inputs.
        wood,metal,earth,water,fire = _HOUSEHOLD_ITEMS
        return {wood: total//100,
                metal: (jobs.get('Artisan',0)+jobs.get('Farmer',0))//20,
                earth: total//250, water: total//100, fire: total//100}

    def configure_household_market(self, interval=7, *, day=None, bootstrap=True):
        """Select an actual shopping cadence; stock and money remain finite.

        Opening supplies are bought before the first staggered market date.
        Restores provide the persisted fields and never repeat that purchase.
        """
        if type(interval) is not int or not 1 <= interval <= 360:
            raise ValueError('Invalid household market interval.')
        day = self.last_day if day is None else int(day)
        from simulation_policy import next_due
        seed = self.population.seed if self.population is not None else self.specialty
        self.household_interval = interval
        self.household_last_trade = day
        self.household_next_trade = next_due(day,seed,interval)
        if interval > 1 and bootstrap and self.population is not None:
            self._household_market(day,bootstrap=True)

    def configure_households(self, *, bootstrap=True):
        """Initialize the cadence already selected by the central world policy."""
        self.configure_household_market(self.household_interval,bootstrap=bootstrap)

    def pantry_need(self, day, until_day=None):
        """Food for living worms through the day before the next market.

        A hungry worm can recover at today's meal only while it remains within
        grace. Dead equipment creates replacement demand, never phantom meals.
        """
        until_day = self.household_next_trade if until_day is None else until_day
        return self.resident_gu.feeding_need(int(until_day)-1,start_seconds=int(day)*DAY)

    def _household_market(self, day, residents=None, *, bootstrap=False):
        """A funded village market day, with Gu provisions before equipment."""
        if self.payroll is not None:
            from payroll import household_market
            return household_market(self,day,residents,bootstrap=bootstrap)
        if self.household_interval <= 1 or self.population is None:
            return False
        if not bootstrap and day < self.household_next_trade:
            return False
        from simulation_policy import next_due
        if not bootstrap:
            self.household_next_trade = next_due(day,self.population.seed,self.household_interval)
        needs = self.pantry_need(day)
        needs = {name:max(0,count-self.household_pantry.get(name,0)) for name,count in needs.items()}
        elapsed = 0 if bootstrap else max(0,day-self.household_last_trade)
        households = {name:count*elapsed for name,count in self.household_demand(residents).items()} if elapsed else {}
        ranks = residents['ranks'] if residents else self.population._demographic_ranks
        levy = max(1,sum(n for rank,n in ranks.items() if rank)//500)*elapsed
        upkeep = sum(self.expected_household_cost(name,count) for name,count in needs.items())
        equipment = sum(self.expected_household_cost(name,count) for name,count in households.items())
        paid = min(money(upkeep+equipment+levy),self.coins)
        self.coins -= paid
        self.population.household_stones = money(self.population.household_stones+paid)
        for name,need in needs.items():
            if need:
                bought = self.purchase_for_households(name,need)
                if bought:
                    self.household_pantry[name] = self.household_pantry.get(name,0)+bought
        for name,need in households.items():
            if need:
                self.purchase_for_households(name,need)
        tax = min(levy,self.population.household_stones)
        self.population.household_stones = money(self.population.household_stones-tax)
        self.coins += tax
        self.household_last_trade = day
        return True

    def demand(self, days=7):
        result = self.resident_gu.demand(days) if self.resident_gu else {}
        if self.population:
            for name, amount in self.household_demand().items():
                result[name] = result.get(name,0)+amount*days
        return result

    def reserve(self, name, days=7):
        return self.demand(days).get(name,0)

    def household_quote(self, name, count, labour=0):
        """A funded household purchase, in integer millionths of a stone."""
        if getattr(self,'imports_caravan_only',False):
            materials = self.quote(name,count,True)
        else:
            materials = int(round(self.goods[name]['value']*1000000))*count
        return materials+int(round(labour*1000000))*count

    def purchase_for_households(self, name, requested, labour=0, *, _feeding_quotes=None):
        entry = self.goods[name]
        limit = max(0,min(requested,entry['amount']))
        if not limit:
            return 0
        budget = int(round(self.population.household_stones*1000000))
        budget=min(budget,getattr(self,'_purchase_budget_micros',budget))
        if budget <= 0 and labour >= 0:
            return 0
        if self.monthly_prices is not None:
            from monthly_prices import unit
            price=unit(self,name,True)+int(round(labour*1_000_000))
            low=min(limit,budget//max(1,price));payment=money(low*price/1_000_000)
            entry['amount']-=low
            self.population.household_stones=money(self.population.household_stones-payment)
            self.coins=money(self.coins+payment)
            return low
        if _feeding_quotes is None or labour:
            quote = lambda count: self.household_quote(name,count,labour)
            native_terms = None
        else:
            # Only ResidentGu's uninterrupted feeding phase uses this context.
            # Its ranked material targets cannot change until that phase ends;
            # stock, affordability and payment still settle for each meal.
            quote = _feeding_quotes.get(name)
            native_terms = _feeding_quotes.get((name,'terms'))
            if quote is None:
                if getattr(self,'imports_caravan_only',False):
                    terms = self._dynamic_quote_terms(entry,True,1.0)
                    native_terms = _feeding_quotes[name,'terms'] = terms
                    quote = lambda count: dynamic_quote(count,entry['amount'],True,terms)
                else:
                    micros = int(round(entry['value']*1000000))
                    quote = lambda count: micros*count
                _feeding_quotes[name] = quote
        native_purchase = NotImplemented
        if _native is not None and not labour and getattr(self, 'imports_caravan_only', False):
            native_purchase = _native.affordable(limit, entry['amount'], budget, True,
                                                 native_terms if native_terms is not None else
                                                 self._dynamic_quote_terms(entry, True, 1.0))
        if native_purchase is not NotImplemented:
            low, total = native_purchase
        else:
            total = quote(limit)
            if total <= budget:
                low = limit
            else:
                low,high = 0,limit
                while low < high:
                    mid = (low+high+1)//2
                    if quote(mid) <= budget:
                        low = mid
                    else:
                        high = mid-1
                total = quote(low)
        payment = money(total/1000000)
        entry['amount'] -= low
        self.population.household_stones = money(self.population.household_stones-payment)
        self.coins += payment
        return low

    def expected_household_cost(self, name, count):
        """Today's wages include the current import price of missing supplies."""
        available = min(count,self.goods[name]['amount'])
        if not getattr(self,'imports_caravan_only',False):
            return money(self.goods[name]['value']*count)
        cost = self.household_quote(name,available)
        cost += (count-available)*int(round(self.price(name,True,stock=0)*1000000))
        return money(cost/1000000)

    def _accrue_payroll(self, day, residents=None):
        if self.payroll is not None:
            from payroll import accrue
            accrue(self,day,residents)

    def _fulfill_household_orders(self):
        if self.monthly_prices is not None:
            from payroll import fulfill_orders
            fulfill_orders(self)

    def _resident_economy(self, days, residents, food_exports):
        self._accrue_payroll(self.population.day+days,residents)
        # Population advances one day per callback when attached to this ledger.
        native_flow = getattr(_native, 'market_day', None)
        if self.household_interval > 1 and not callable(getattr(_native,'market_quiet',None)):
            native_flow = None
        if native_flow is not None:
            applied = native_flow(self, days, residents, food_exports)
            if applied is not NotImplemented:
                return
        day = self.population.day+days
        normal, food = resource(self.specialty)['item'], resource('Food path')['item']
        for name, change in ((food, food_exports), (normal, residents['normal_output']*days)):
            if name == food and normal == food and change != food_exports:
                continue
            self.goods[name]['amount'] = min(self.capacity,self.goods[name]['amount']+change)
        # Common tending sites support ordinary Gu upkeep. Higher ranks require
        # qualified keepers; uncommon/rare special exports keep their site limit.
        fed = residents['harvest']+residents['food'] >= residents['consumption']
        keeper_counts = {}
        for rank in range(1,4):
            keepers = self.population.working_jobs(day,rank,True).get('Resource keeper',0)
            keeper_counts[rank] = keepers
            if keepers and fed:
                entry = resource(self.specialty,rank)
                stock = self.goods.setdefault(entry['item'],entry)
                stock['amount'] = min(self.capacity,stock['amount']+keepers*12*days)
                self.record_gu_growth(entry, keepers*12*days)
        name = self.product['item']
        keepers = (keeper_counts[self.rank] if self.rank in keeper_counts else
                   self.population.working_jobs(day,self.rank,True).get('Resource keeper',0))
        productive = days if fed and keepers else 0
        cycles, remainder = divmod(productive+self.production_progress.get(name,0),self.production_periods[name])
        self.production_progress[name] = remainder
        if self.product['rarity'] != 'Common':
            self.goods[name]['amount'] = min(self.capacity,self.goods[name]['amount']+cycles*self.production[name])
            self.record_gu_growth(self.product, cycles*self.production[name])
        if self.household_interval > 1:
            self._household_market(day,residents)
            self._fulfill_household_orders()
            self.resident_gu.advance_day(day)
            return
        household = self.household_demand(residents)
        if getattr(self,'imports_caravan_only',False):
            daily_upkeep = sum(self.expected_household_cost(name,count)
                               for name,count in self.resident_gu.feeding_due(day).items())
            equipment = sum(self.expected_household_cost(name,count) for name,count in household.items())
        else:
            daily_upkeep = sum(b['count']*self.material_value(b)*24/self.resident_gu.templates[b['template']]['interval_hours']
                               for b in self.resident_gu.bands if not b['dead'])
            equipment = sum(self.goods[n]['value']*v for n,v in household.items())
        levy = max(1,sum(n for r,n in residents['ranks'].items() if r)//500)
        wage = money(daily_upkeep+equipment+levy)
        paid = min(wage,self.coins)
        self.coins -= paid
        self.population.household_stones = money(self.population.household_stones+paid)
        # Gu feeding takes priority over replaceable household equipment.
        self.resident_gu.advance_day(day)
        for name, need in household.items():
            self.purchase_for_households(name,need)
        tax = min(levy,self.population.household_stones)
        self.population.household_stones = money(self.population.household_stones-tax)
        self.coins += tax

    def record_gu_growth(self, entry, units):
        """Only real ranked output contributes to native Gu birth habitats."""
        if units > 0 and 1 <= entry['rank'] <= 3:
            name = entry['item']
            self.gu_progress[name] = self.gu_progress.get(name, 0)+units

    def material_value(self, band):
        return self.resident_gu.material(band)['value']

    def actual_production_label(self):
        if self.population is None:
            return self.production_label
        summary = self.population.summary()
        if not any(rank >= self.rank and n for rank, n in summary['ranks'].items()):
            return 'Stopped: no qualified Gu Master'
        if summary['harvest']+summary['food'] < summary['consumption']:
            return 'Paused: village food deficit'
        workers = self.population.working_jobs(minimum_rank=self.rank,fed_only=True).get('Resource keeper',0)
        if not workers:
            if self.resident_gu.active_jobs(self.rank).get('Resource keeper',0):
                return 'Paused: resource keepers are away on assignments'
            return 'Paused: resource keepers have no fed working Gu'
        if self.product['rarity'] == 'Common':
            return f'{workers*12:,}/day (resident tending Gu)'
        return self.production_label+' (site limit)'

    def accept_inventory(self, inventory):
        """Offer unfamiliar imports without creating pages of empty resource rows."""
        for item in inventory:
            if item.get('amount', 0) <= 0 or not 0 <= item.get('rank', -1) <= 5:
                continue
            try:
                entry = resource(item['category'], item['rank'], item['rarity'])
            except (KeyError, ValueError):
                continue
            if entry['item'] == item['item']:
                self.goods.setdefault(entry['item'], entry)

    def price_target(self, name):
        """Useful local stock, rather than a fraction of warehouse capacity.

        A month of actual household and Gu consumption sets the main target.
        Smaller trading reserves price goods without regular local consumers,
        including rare materials. No per-resident objects are constructed.
        """
        if self.monthly_prices is not None:
            from monthly_prices import row
            return row(self,name)[2]
        entry = self.goods[name]
        population = self._population
        if population:
            token = (population,population.day,population.revision,self.resident_gu,
                     self.resident_gu.day,getattr(self.resident_gu,'state_revision',0))
            if getattr(self,'_price_demand_token',None) != token:
                self._price_demand = self.demand(30)
                self._price_demand_token = token
            demand = self._price_demand.get(name,0)
            people = population.total
        else:
            demand, people = 0, 3000
        rank = entry['rank']
        capacity = self.capacity
        city = bool(getattr(self,'market_city',False))
        food = population and name == 'Normal Common Food path materials'
        if not food:
            # Ordinary resource targets depend on demand and demographics,
            # never the fluctuating stock or wallets used by marginal prices.
            stamp = (getattr(self,'_price_demand_token',None) if population else None,
                     people,capacity,city)
            if getattr(self,'_price_target_stamp',None) != stamp:
                self._price_target_cache = {}
                self._price_target_stamp = stamp
            key = name,rank,entry['rarity']
            if key in self._price_target_cache:
                return self._price_target_cache[key]
        rarity = RARITIES.index(entry['rarity'])
        baseline = max(25,people//(10*5**rank))//(1,3,8)[rarity]
        if city:
            baseline *= 3
        if food:
            # A failed harvest and a low granary create genuine ration demand.
            demand = max(demand,max(0,people-population.harvest())*30,
                         max(0,people*14-population.food))
        result = min(capacity,max(25,baseline,demand))
        if not food:
            self._price_target_cache[key] = result
        return result

    def price(self, name, buying, stock=None, buy_multiplier=1.0):
        if self.monthly_prices is not None:
            from monthly_prices import unit
            return money(unit(self,name,buying,buy_multiplier)/1_000_000)
        entry = self.goods[name]
        stock = entry['amount'] if stock is None else stock
        if getattr(self,'imports_caravan_only',False):
            numerator,denominator,boundary,floor_price,target = self._dynamic_quote_terms(entry,buying,buy_multiplier)
            if stock > boundary:
                return money(floor_price/1000000)
            raw = numerator*(3*target-2*max(0,stock))
            return money(max(1,(2*raw+denominator)//(2*denominator))/1000000)
        numerator, denominator = self._price_terms(entry,buying,buy_multiplier)
        raw = numerator*(3*self.capacity-2*min(self.capacity,max(0,stock)))
        return money(max(1,(2*raw+denominator)//(2*denominator))/1000000)

    def _price_terms(self, entry, buying, multiplier):
        local = 65 if entry['category'] == self.specialty else 145
        numerator,denominator = legacy_price_terms(int(round(entry['value']*1000000)),local,buying,str(multiplier))
        return numerator,denominator*2*self.capacity

    def _dynamic_terms(self, entry, buying, multiplier):
        local = 9 if entry['category'] == self.specialty else 11
        value = dynamic_value(int(round(entry['value']*1000000)),local,buying,str(multiplier))
        return value,self.price_target(entry['item'])

    @contextmanager
    def quote_scope(self):
        """Reuse nonfood demand terms during one ordered caravan transaction.

        The transaction cannot advance population or Gu ownership. Stock and
        money remain live, and normal ration prices still read the live granary.
        Nested home/source/destination scopes share the outer transaction cache.
        """
        current = getattr(self, '_quote_phase', None)
        if current is not None:
            yield self
            return
        self._quote_phase = {}
        try:
            yield self
        finally:
            self._quote_phase = None

    def _dynamic_quote_terms(self, entry, buying, multiplier):
        if self.monthly_prices is not None:
            from monthly_prices import unit,row
            return (0,1,-1,unit(self,entry['item'],buying,multiplier),row(self,entry['item'])[2])
        local = 9 if entry['category'] == self.specialty else 11
        phase = getattr(self, '_quote_phase', None)
        phase_key = None
        if phase is not None and entry['item'] != 'Normal Common Food path materials':
            phase_key = (entry['item'],buying,multiplier,entry['value'],local,
                         entry['rank'],entry['rarity'],self.capacity,
                         bool(getattr(self,'market_city',False)))
            scoped = phase.get(phase_key)
            if scoped is not None:
                return scoped
        target = self.price_target(entry['item'])
        key = entry['item'],buying,multiplier
        stamp = entry['value'],local,target
        cached = self._quote_curves.get(key)
        if cached is not None and cached[0] == stamp:
            if phase_key is not None:
                phase[phase_key] = cached[1]
            return cached[1]
        terms = dynamic_quote_terms(int(round(entry['value']*1000000)),local,buying,str(multiplier),target)
        if len(self._quote_curves) >= 256: self._quote_curves.clear()
        self._quote_curves[key] = stamp,terms
        if phase_key is not None:
            phase[phase_key] = terms
        return terms

    def quote(self, name, count, buying=True, buy_multiplier=1.0, stock=None):
        """Exact sum of individual marginal prices, including microstone rounding."""
        if self.monthly_prices is not None:
            from monthly_prices import unit
            return max(0,count)*unit(self,name,buying,buy_multiplier)
        entry = self.goods[name]
        stock = entry['amount'] if stock is None else stock
        if count <= 0:
            return 0
        if getattr(self,'imports_caravan_only',False):
            return dynamic_quote(count,stock,buying,self._dynamic_quote_terms(entry,buying,buy_multiplier))
        numerator, denominator = self._price_terms(entry,buying,buy_multiplier)
        intercept = 2*numerator*(3*self.capacity-2*stock)+denominator
        slope = (4 if buying else -4)*numerator
        return floor_sum(count,2*denominator,slope,intercept)

    def trade(self, inventory, coins, name, quantity=1, buying=True, buy_multiplier=1.0):
        """Buy/sell up to quantity (None = max). Reprice each unit like split trades.

        Quotes and affordable quantities use integer arithmetic and logarithmic
        work, even when a warehouse holds billions of individual units.
        Returns (remaining player coins, units traded, total price, message).
        """
        if not buying:
            if getattr(self,'imports_caravan_only',False) and not getattr(self,'market_city',False):
                item = next((entry for entry in inventory if entry['item'] == name),None)
                if item and item['category'] != self.specialty and item['item'] != resource('Food path')['item']:
                    return coins, 0, 0, 'Foreign supplies enter village stores through caravans. Sell them at a market city.'
            self.accept_inventory(inventory)
        if name not in self.goods or (quantity is not None and (type(quantity) is not int or quantity <= 0)):
            return coins, 0, 0, 'Select a resource and a positive quantity.'
        entry = self.goods[name]
        owned = next((item for item in inventory if item['item'] == name), None)
        available = entry['amount'] if buying else min(
            self.capacity - entry['amount'], owned['amount'] if owned else 0)
        limit = available if quantity is None else min(quantity,available)
        budget = coins if buying else self.coins
        budget_micros = int(round(budget*1000000))
        lo, hi = 0, limit
        if self.monthly_prices is not None:
            from monthly_prices import unit
            lo=min(limit,budget_micros//unit(self,name,buying,buy_multiplier));hi=lo
        while lo < hi:
            mid = (lo+hi+1)//2
            if self.quote(name,mid,buying,buy_multiplier) <= budget_micros:
                lo = mid
            else:
                hi = mid-1
        count = lo
        total = money(self.quote(name,count,buying,buy_multiplier)/1000000)
        if count == 0:
            return coins, 0, 0, 'No trade: check stock, owned goods, storage, and available primeval stones.'
        if owned is None:
            owned = dict(entry, amount=0)
            inventory.append(owned)
        sign = 1 if buying else -1
        owned['amount'] += sign * count
        entry['amount'] -= sign * count
        self.coins += sign * total
        coins = money(coins-sign*total)
        action = 'Bought' if buying else 'Sold'
        return coins, count, total, f'{action} {count} {name} for {total} primeval stones.'
