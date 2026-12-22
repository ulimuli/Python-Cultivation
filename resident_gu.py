"""Persistent NPC Gu ownership as disjoint resident-ID ranges.

One range means one Gu per owner, not one shared village Gu. A shortage splits
the range at the last owner who can be fed. Deaths retain tombstones until paid
replacement, so opening a resident panel cannot resurrect a worm. Cost depends
on cohorts and feeding events, never on the number of villagers.
"""
import copy
import heapq
from bisect import bisect_right
from collections import Counter
from operator import itemgetter

from economy import DAY, resource, _native
from simulation_schedule import MONTH_DAYS
from gu_catalogue import catalogue
from clan_offices import BY_ROLE


class _Schedule:
    """Shared clock for owners with identical feeding state, never shared Gu."""
    __slots__ = ('next_feed','missed_since','dead','template','name','count','primary','plain')

    def __init__(self, band, name):
        self.next_feed = band['next_feed']
        self.missed_since = band['missed_since']
        self.dead = band['dead']
        self.template = band['template']
        self.name = name
        self.count = 0
        self.primary = False
        self.plain = []


class _Band(dict):
    """Editable range whose three feeding values live on a shared schedule.

    Schedules let a fully funded meal or a village-wide shortage update a few
    clocks instead of copying every ownership range. Copy/JSON APIs expose the
    current values, and editing one range detaches it from the shared clock.
    """
    __slots__ = ('_owner','_clock')
    _dynamic = frozenset(('next_feed','missed_since','dead'))

    def __init__(self, source, owner):
        dict.__init__(self, source)
        self._owner = owner
        self._clock = None

    def __getitem__(self, key):
        clock = self._clock
        if clock is not None:
            if key == 'next_feed': return clock.next_feed
            if key == 'missed_since': return clock.missed_since
            if key == 'dead': return clock.dead
        return dict.__getitem__(self,key)

    def __setitem__(self, key, value):
        clock = self._clock
        if clock is not None:
            # Preserve all live values when detaching just this range.
            dict.__setitem__(self,'next_feed',clock.next_feed)
            dict.__setitem__(self,'missed_since',clock.missed_since)
            dict.__setitem__(self,'dead',clock.dead)
            self._clock = None
        dict.__setitem__(self,key,value)
        self._owner._edited(key)

    # Defining iteration keeps dict(mapping) on its mapping path; the raw dict
    # contains the previous values of shared clocks until a range is detached.
    def __iter__(self): return dict.__iter__(self)

    def items(self):
        clock = self._clock
        if clock is None: return dict.items(self)
        return ((key, clock.next_feed if key == 'next_feed' else
                 clock.missed_since if key == 'missed_since' else
                 clock.dead if key == 'dead' else value)
                for key,value in dict.items(self))

    def values(self): return (value for _,value in self.items())

    def __repr__(self): return repr(self.copy())

    def get(self, key, default=None):
        try: return self[key]
        except KeyError: return default

    def copy(self):
        result = dict(dict.items(self))
        clock = self._clock
        if clock is not None:
            result['next_feed'] = clock.next_feed
            result['missed_since'] = clock.missed_since
            result['dead'] = clock.dead
        return result

    def __copy__(self): return self.copy()
    def __or__(self, other): return self.copy() | other
    def __ror__(self, other): return other | self.copy()

    def __ior__(self, other):
        self.update(other); return self

    def setdefault(self, key, default=None):
        if key not in self: self[key] = default
        return self[key]

    def update(self, *args, **kwargs):
        for key,value in dict(*args,**kwargs).items(): self[key] = value

    def __deepcopy__(self, memo): return copy.deepcopy(self.copy(),memo)

    def __eq__(self, other):
        if isinstance(other,dict): return self.copy() == dict(other.items())
        return NotImplemented

    def __ne__(self, other):
        equal = self.__eq__(other)
        return NotImplemented if equal is NotImplemented else not equal


class _PlainBand(dict):
    """Normal dictionary speed for structural shortages, with editor tracking."""
    __slots__ = ('_owner',)

    def __init__(self, source, owner):
        dict.__init__(self,source)
        self._owner = owner

    def __setitem__(self, key, value):
        dict.__setitem__(self,key,value)
        self._owner._edited(key)

    def update(self, *args, **kwargs):
        for key,value in dict(*args,**kwargs).items(): self[key] = value

    def __ior__(self, other):
        self.update(other); return self

    def setdefault(self, key, default=None):
        if key not in self: self[key] = default
        return self[key]

    def __deepcopy__(self, memo): return copy.deepcopy(dict(self),memo)


class ResidentGu:
    VERSION = 1

    def __init__(self, market, state=None):
        self.market = market
        self.population = market.population
        # Each settlement owns its mutable feeding rules. Sharing these tiny
        # dictionaries across all workers causes contended reference counts
        # even though the represented ownership ranges themselves are disjoint.
        self.templates = {key:dict(value) for key,value in catalogue()['resident_templates'].items()}
        self.day = self.population.day
        self.bands = []
        self.consumed = Counter()
        self.unmet = Counter()
        self.lost = 0
        self.replacements = 0
        self.revision = -1
        self.state_revision = 0
        self.availability_revision = 0
        self._availability_signature = None
        self._active_population_revision = None
        self._materials = {}
        self._demand_cache = {}
        self._demand_profiles = None
        self._demand_template_stamp = None
        self._pantry_coverage = None
        self._active_cache = {}
        self._missing_cache = None
        self._schedules = ()
        self._schedule_dirty = True
        self._schedule_template_stamp = None
        self._merge_pairs = ()
        self._shared_clocks = True
        if state is not None:
            self._restore(state)
        self.reconcile(starting=state is None)

    def loadout(self, cohort):
        if not cohort.rank:
            return []
        office = cohort.job in BY_ROLE
        main = 'attack' if cohort.job in ('Gu guard', 'Academy student') or office else 'work'
        # A senior cultivator still has to work with locally supplied Gu.
        result = [(main, self.market.specialty, min(cohort.rank,3), 'Common')]
        if cohort.job != 'Academy student':
            result.append(('defense', self.market.specialty, min(cohort.rank,2), 'Common'))
        if office or cohort.rank >= 2 and cohort.job == 'Gu guard':
            result.append(('movement',self.market.specialty if office else 'Wind path',
                           min(cohort.rank,self.market.rank) if office else 1,
                           self.market.product['rarity'] if office else 'Common'))
        return result

    def reconcile(self, starting=False):
        if self.revision == self.population.revision:
            return
        # Intersect existing ownership with living IDs in one ordered sweep.
        old = sorted(self.bands, key=lambda b: (b['first'], b['slot']))
        kernel=getattr(_native,'intersect_gu_ranges',None)
        kept=kernel(old,self.population.cohorts,True) if kernel is not None else NotImplemented
        ci = 0
        cohorts = self.population.cohorts
        reference=kept is NotImplemented
        if reference:kept=[]
        for band in old if reference else ():
            start, end = band['first'], band['first'] + band['count']
            while ci < len(cohorts) and cohorts[ci].first + cohorts[ci].count <= start:
                ci += 1
            j = ci
            while j < len(cohorts) and cohorts[j].first < end:
                c = cohorts[j]
                left, right = max(start, c.first), min(end, c.first + c.count)
                if c.rank and right > left:
                    kept.append(dict(band, first=left, count=right-left))
                j += 1
        coverage = {}
        for b in kept:
            coverage.setdefault(b['slot'], []).append((b['first'], b['first']+b['count']))
        for slot in coverage:
            coverage[slot].sort()
        # Keep a cursor per slot. Initial generation and reconciliation used to
        # rescan every earlier owner's range for every population cohort.
        coverage_cursor = {slot:0 for slot in coverage}
        for c in cohorts:
            for slot, (template, path, rank, rarity) in enumerate(self.loadout(c)):
                cursor, end = c.first, c.first+c.count
                spans = coverage.get(slot, [])
                index = coverage_cursor.get(slot,0)
                while index < len(spans) and spans[index][1] <= cursor:
                    index += 1
                coverage_cursor[slot] = index
                # Visit only intersecting intervals. A tail slice copied every
                # later owner's references for each cohort, even when the first
                # interval already covered this cohort completely.
                for position in range(index,len(spans)):
                    left,right=spans[position]
                    if right <= cursor:
                        continue
                    if left >= end:
                        break
                    if left > cursor:
                        kept.append(self._band(cursor, min(left, end)-cursor, slot, template, path, rank, rarity, starting))
                    cursor = max(cursor, right)
                    if cursor >= end:
                        break
                if cursor < end:
                    kept.append(self._band(cursor, end-cursor, slot, template, path, rank, rarity, starting))
        self.bands = kept
        self.revision = self.population.revision
        ensure=getattr(_native,'ensure_gu_materials',None)
        ensured=ensure(self,self.bands) if ensure is not None else NotImplemented
        if ensured is NotImplemented:
            for b in self.bands:
                entry = self.material(b)
                self.market.goods.setdefault(entry['item'], entry)
        self._compact()

    def _band(self, first, count, slot, template, path, rank, rarity, acquired):
        terms = self.templates[template]
        return dict(first=first, count=count, slot=slot, template=template, path=path,
                    rank=rank, rarity=rarity, next_feed=self.day*DAY+terms['interval_hours']*3600,
                    missed_since=None, dead=not acquired, generation=0)

    def material(self, band):
        # Return an independent stock entry; cached metadata is never an asset.
        return dict(self._material(band))

    def _material(self, band):
        token = band['path'],band['rank'],band['rarity']
        entry = self._materials.get(token)
        if entry is None:
            entry = self._materials[token] = resource(*token[:2])
        return entry

    def material_name(self, band):
        return self._material(band)['item']

    def _compact(self):
        self._native_partial_cache=None
        ordered=sorted(self.bands,key=itemgetter('slot','first'))
        reindex=getattr(_native,'reindex_gu',None)
        indexed=reindex(self,ordered) if reindex is not None else NotImplemented
        if indexed is not NotImplemented:
            (self.bands,self.primary,self.starts,self._resident_slots,signature,
             self._merge_pairs,self._schedules)=indexed
            changed=signature!=self._availability_signature
            if changed:self.availability_revision+=1;self._availability_signature=signature
            self.state_revision+=1;self._demand_cache.clear();self._demand_profiles=None
            if changed or self._active_population_revision!=self.population.revision:
                self._active_cache.clear();self._active_population_revision=self.population.revision
            self._missing_cache=None;self._shared_clocks=True;self._schedule_dirty=False
            self._schedule_template_stamp=tuple((key,t['interval_hours'],t['amount'],t['grace_hours']) for key,t in self.templates.items())
            return
        kernel=getattr(_native,'compact_gu_bands',None)
        packed=kernel(ordered) if kernel is not None else NotImplemented
        pairs=None
        if packed is not NotImplemented:result,pairs=packed
        else:
            result = []
            for b in ordered:
                if result and result[-1]['first']+result[-1]['count'] == b['first'] and all(
                        result[-1][key] == value for key, value in b.items() if key not in ('first', 'count')):
                    result[-1]['count'] += b['count']
                else:
                    result.append(b)
        if self._shared_clocks:
            result = [b if isinstance(b,_Band) and b._owner is self else _Band(b,self) for b in result]
        else:
            result = [b if isinstance(b,_PlainBand) and b._owner is self else
                      _PlainBand(b.copy() if isinstance(b,_Band) else b,self) for b in result]
        self.bands = result
        self.primary = [b for b in result if b['slot'] == 0]
        self.starts = [b['first'] for b in self.primary]
        signature = tuple((b['first'],b['count'],b['rank'],b['dead'],b['missed_since'] is not None)
                          for b in self.primary)
        availability_changed = signature != self._availability_signature
        if availability_changed:
            self.availability_revision += 1
            self._availability_signature = signature
        self._resident_slots = {}
        for band in self.bands:
            self._resident_slots.setdefault(band['slot'],([],[]))
            starts,bands = self._resident_slots[band['slot']]
            starts.append(band['first']); bands.append(band)
        self.state_revision += 1
        self._demand_cache.clear()
        self._demand_profiles = None
        if availability_changed or self._active_population_revision != self.population.revision:
            self._active_cache.clear()
            self._active_population_revision = self.population.revision
        self._missing_cache = None
        # Only these neighbours can become mergeable as clocks advance. Most
        # villages have none, making healthy days independent of range count.
        self._merge_pairs = tuple((left,right) for left,right in zip(result,result[1:])
            if left['first']+left['count'] == right['first'] and all(
                left[key] == value for key,value in right.items()
                if key not in ('first','count','next_feed','missed_since','dead'))) if pairs is None else ()
        # The native pairs refer to the pre-wrapping objects. Index by identity
        # once when plain dictionaries were wrapped into tracked bands.
        if pairs is not None:
            indexes={id(b):i for i,b in enumerate(packed[0])}
            self._merge_pairs=tuple((result[indexes[id(left)]],result[indexes[id(right)]]) for left,right in pairs)
        self._schedule_dirty = True
        self._ensure_schedules()

    def _edited(self, key):
        """Keep direct scenario/editor edits visible without daily range scans."""
        self._native_partial_cache=None
        self._schedule_dirty = True
        self._demand_cache.clear()
        self._demand_profiles = None
        self._missing_cache = None
        self.state_revision += 1
        if key not in ('next_feed','generation'):
            self.availability_revision += 1
            self._availability_signature = None
            self._active_cache.clear()

    def _ensure_schedules(self):
        stamp = tuple((key,t['interval_hours'],t['amount'],t['grace_hours'])
                      for key,t in self.templates.items())
        if not self._schedule_dirty and stamp == self._schedule_template_stamp:
            return
        schedules = {}
        for band in self.bands:
            key = (band['template'],band['path'],band['rank'],band['rarity'],
                   band['next_feed'],band['missed_since'],band['dead'])
            schedule = schedules.get(key)
            if schedule is None:
                schedule = schedules[key] = _Schedule(band,self.material_name(band))
            schedule.count += band['count']
            schedule.primary |= band['slot'] == 0
            if isinstance(band,_Band): band._clock = schedule
            else: schedule.plain.append(band)
        self._schedules = tuple(schedules.values())
        self._schedule_dirty = False
        self._schedule_template_stamp = stamp
        self._demand_cache.clear()
        self._demand_profiles = None

    @staticmethod
    def _write_plain_clock(schedule):
        # Villages with repeatedly splitting shortages retain ordinary dicts.
        # Updating their clock values in place still avoids copies and indexes.
        for band in schedule.plain:
            dict.__setitem__(band,'next_feed',schedule.next_feed)
            dict.__setitem__(band,'missed_since',schedule.missed_since)
            dict.__setitem__(band,'dead',schedule.dead)

    def _settled_clocks(self, availability_changed=False, missing_changed=False):
        self._native_partial_cache=None
        self.state_revision += 1
        self._demand_cache.clear()
        self._demand_profiles = None
        if missing_changed:
            self._missing_cache = None
        if availability_changed:
            self.availability_revision += 1
            self._availability_signature = None
            self._active_cache.clear()
            self._missing_cache = None
        if any(left['next_feed'] == right['next_feed'] and
               left['missed_since'] == right['missed_since'] and left['dead'] == right['dead']
               for left,right in self._merge_pairs):
            self._compact()

    def _purchase(self, band, requested, feeding_quotes=None):
        name = self.material_name(band)
        count = 0
        if getattr(self.market,'household_interval',1) > 1:
            pantry = self.market.household_pantry
            count = min(requested,pantry.get(name,0))
            if count:
                pantry[name] -= count
        if count < requested:
            # A real shortage can still trigger an emergency purchase. Supplies
            # and savings must exist; calendar batching stops before this case.
            if self.market.monthly_prices is None:
                count += self.market.purchase_for_households(name,requested-count,_feeding_quotes=feeding_quotes)
        self.consumed[name] += count
        return count

    def feeding_need(self, until_day, start_seconds=None):
        """Living owners' actual meals through an absolute day, without dead-Gu demand."""
        self.reconcile(); self._ensure_schedules()
        now = self.day*DAY if start_seconds is None else start_seconds
        end = until_day*DAY
        result = Counter()
        for schedule in self._schedules:
            if schedule.dead:
                continue
            terms = self.templates[schedule.template]
            interval = terms['interval_hours']*3600
            if schedule.missed_since is not None:
                if now >= schedule.missed_since+terms['grace_hours']*3600:
                    continue
                first = now
            else:
                first = schedule.next_feed
            if first <= end:
                result[schedule.name] += ((end-first)//interval+1)*schedule.count*terms['amount']
        return dict(result)

    def pantry_funded_until(self, target_day):
        """Whether unchanged living Gu can eat through a quiet interval without trade."""
        if getattr(self.market,'household_interval',1) <= 1 or target_day < self.day:
            return False
        self.reconcile(); self._ensure_schedules()
        pantry = self.market.household_pantry
        # Plain pantry dictionaries and editable feeding definitions remain
        # authoritative. Their exact values certify reuse; identity alone does
        # not detect retail purchases, scenario edits or nested template edits.
        stamp = (self.state_revision,self.day,self._schedule_template_stamp,tuple(pantry.items()))
        cached = self._pantry_coverage
        if cached is None or cached[0] != stamp:
            hungry = any(not schedule.dead and schedule.missed_since is not None
                         for schedule in self._schedules)
            cached = self._pantry_coverage = [stamp,self.day-1,None,hungry]
        if cached[3]:
            return False
        # With unchanged clocks and supplies, coverage is monotonic in time.
        # Binary deadline searches can reuse both certified bounds without
        # rescanning schedules or constructing another demand Counter.
        if target_day <= cached[1]:
            return True
        if cached[2] is not None and target_day >= cached[2]:
            return False
        end = target_day*DAY
        needed = {}
        for schedule in self._schedules:
            if schedule.dead or schedule.next_feed > end:
                continue
            terms = self.templates[schedule.template]
            interval = terms['interval_hours']*3600
            count = ((end-schedule.next_feed)//interval+1)*schedule.count*terms['amount']
            name = schedule.name
            needed[name] = needed.get(name,0)+count
            if needed[name] > pantry.get(name,0):
                cached[2] = target_day
                return False
        cached[1] = target_day
        return True

    def span_funded_until(self,target_day):
        """Stable labor through prepaid meals or already unavailable, penniless Gu.

        Hunger/death still resolve each due day in the interval kernel. Healthy
        owners must have all their meals reserved; new shortages use normal
        owner-priority transactions before another interval can be certified.
        """
        self.reconcile();self._ensure_schedules()
        end=target_day*DAY;needed={};pantry=self.market.household_pantry
        for s in self._schedules:
            if s.dead:continue
            if s.missed_since is not None:
                if self.population.household_stones or pantry.get(s.name,0):return False
                continue
            if s.next_feed>end:continue
            terms=self.templates[s.template];interval=terms['interval_hours']*3600
            needed[s.name]=needed.get(s.name,0)+((end-s.next_feed)//interval+1)*s.count*terms['amount']
            if needed[s.name]>pantry.get(s.name,0):return False
        return True

    def advance_funded(self, target_day):
        """Exact prepaid meals; the caller must stop at replacement/demographic events."""
        if target_day < self.day or target_day >= (self.day//MONTH_DAYS+1)*MONTH_DAYS:
            return False
        if not self.pantry_funded_until(target_day):
            return False
        if not self._feed_all(target_day*DAY):
            raise RuntimeError('A prepaid feeding interval changed during settlement.')
        self.day = target_day
        self._settled_clocks()
        return True

    def feeding_due(self, day):
        """Aggregate real feeding events due today for the finite wage budget."""
        self.reconcile()
        self._ensure_schedules()
        now = day*DAY
        result = Counter()
        for b in self._schedules:
            if b.dead or b.next_feed > now:
                continue
            terms = self.templates[b.template]
            if b.missed_since is not None:
                meals = int(now < b.missed_since+terms['grace_hours']*3600)
            else:
                meals = (now-b.next_feed)//(terms['interval_hours']*3600)+1
            result[b.name] += meals*b.count*terms['amount']
        return dict(result)

    def _feed_all(self, now):
        """Settle fully funded meals by material; shortages retain owner priority.

        With unchanged demand during this atomic feeding phase, marginal-price
        sums telescope to the same quote. No ownership ranges are merged here.
        """
        self._ensure_schedules()
        due, demand = [], Counter()
        prepaid = getattr(self.market,'household_interval',1) > 1
        for band in self._schedules:
            if band.dead or band.next_feed > now:
                continue
            if band.missed_since is not None:
                return False
            terms = self.templates[band.template]
            interval = terms['interval_hours']*3600
            meals = (now-band.next_feed)//interval+1
            name = band.name
            demand[name] += band.count*terms['amount']*meals
            available = self.market.household_pantry.get(name,0) if prepaid else self.market.goods[name]['amount']
            if demand[name] > available:
                return False
            due.append((band,meals*interval))
        if not due:
            return True
        if prepaid:
            for name,count in demand.items():
                self.market.household_pantry[name] -= count
                self.consumed[name] += count
            for band,advance in due:
                band.next_feed += advance
                self._write_plain_clock(band)
            return True
        budget = int(round(self.population.household_stones*1000000))
        if sum(self.market.household_quote(name,count) for name,count in demand.items()) > budget:
            return False
        for name,count in demand.items():
            purchased = self.market.purchase_for_households(name,count)
            if purchased != count:
                raise RuntimeError('Funded Gu feeding changed during settlement.')
            self.consumed[name] += purchased
        for band,advance in due:
            band.next_feed += advance
            self._write_plain_clock(band)
        return True

    def _starve_all(self, now):
        """Exact group settlement when no due owner can purchase any food."""
        due = [s for s in self._schedules if not s.dead and s.next_feed <= now]
        if getattr(self.market,'household_interval',1) > 1 and any(
                self.market.household_pantry.get(s.name,0) for s in due):
            return False
        if self.market.monthly_prices is None and self.population.household_stones > 0 and any(
                self.market.goods[s.name]['amount'] for s in due):
            return False
        availability_changed = missing_changed = False
        for schedule in due:
            terms = self.templates[schedule.template]
            grace = terms['grace_hours']*3600
            before = schedule.dead,schedule.missed_since is not None
            if schedule.missed_since is not None and now >= schedule.missed_since+grace:
                self.lost += schedule.count
                schedule.dead = True; schedule.missed_since = None
            else:
                self.consumed[schedule.name] += 0
                self.unmet[schedule.name] += schedule.count*terms['amount']
                if schedule.missed_since is None: schedule.missed_since = schedule.next_feed
                if now >= schedule.missed_since+grace:
                    self.lost += schedule.count
                    schedule.dead = True; schedule.missed_since = None
            availability_changed |= schedule.primary and before != (schedule.dead,schedule.missed_since is not None)
            # Replacement/trade demand includes every equipment slot, while
            # workforce availability depends only on the primary working Gu.
            missing_changed |= schedule.dead
            self._write_plain_clock(schedule)
        self._settled_clocks(availability_changed, missing_changed)
        return True

    def advance_day(self, day):
        self.reconcile()
        self.market._fulfill_household_orders()
        now = day*DAY
        if self._feed_all(now):
            self.day = day
            if day % MONTH_DAYS == 0:
                self._replace()
            self._settled_clocks()
            return
        if self._starve_all(now):
            self.day = day
            if day % MONTH_DAYS == 0:
                self._replace()
            return
        native_feed = getattr(_native, 'resident_gu_feed', None)
        if native_feed is not None and type(self) is ResidentGu:
            applied = native_feed(self, day)
            if applied is not NotImplemented:
                if day%MONTH_DAYS==0:self._replace()
                return
        # Shortages can split ranges. Work on ordinary value dictionaries in
        # this rare structural phase, avoiding mapping callbacks on each copy.
        self._shared_clocks = False
        self.bands = [band.copy() if isinstance(band,_Band) else band for band in self.bands]
        result = []
        feeding_quotes = {}
        for band in self.bands:
            if band['dead'] or band['next_feed'] > now:
                result.append(band)
                continue
            terms = self.templates[band['template']]
            interval, grace = terms['interval_hours']*3600, terms['grace_hours']*3600
            pending = [band]
            while pending:
                b = pending.pop()
                if b['next_feed'] > now:
                    result.append(b)
                    continue
                if b['missed_since'] is not None and now >= b['missed_since']+grace:
                    self.lost += b['count']
                    result.append(dict(b, dead=True, missed_since=None))
                    continue
                when = now if b['missed_since'] is not None else b['next_feed']
                units = terms['amount']
                fed = self._purchase(b, b['count']*units,feeding_quotes)//units
                if fed:
                    pending.append(dict(b, count=fed, missed_since=None, next_feed=when+interval))
                if fed < b['count']:
                    hungry = dict(b, first=b['first']+fed, count=b['count']-fed,
                                  missed_since=b['missed_since'] if b['missed_since'] is not None else b['next_feed'])
                    self.unmet[self.material_name(b)] += hungry['count']*units
                    if now >= hungry['missed_since']+grace:
                        self.lost += hungry['count']
                        hungry.update(dead=True, missed_since=None)
                    result.append(hungry)
        self.bands = result
        self.day = day
        # Replacement and newly awakened students use real stock and savings.
        if day % MONTH_DAYS == 0:
            self._replace()
        self._compact()

    def _replace(self):
        self._ensure_schedules()
        if not any(schedule.dead for schedule in self._schedules): return
        changes = {}
        supply=getattr(self.market,'gu_supply',None)
        from market_gu import purchase_resident
        monotonic=getattr(supply,'_monotonic_purchase',None) is purchase_resident
        if monotonic and self.population.household_stones==0:return
        exhausted=set()
        groups=self._replacement_groups() if monotonic else None
        candidates=self._replacement_candidates(groups,exhausted) if groups is not None else self.bands
        for b in candidates:
            if not b['dead']:
                continue
            spec=b['path'],b['rank'],b['rarity']
            number = supply(b,b['count']) if supply and (not monotonic or spec not in exhausted) else 0
            if monotonic and number<b['count']:exhausted.add(spec)
            if number:
                self.replacements += number
                rows=[dict(b,count=number,dead=False,missed_since=None,generation=b['generation']+1,
                           next_feed=self.day*DAY+self.templates[b['template']]['interval_hours']*3600)]
                if number<b['count']:rows.append(dict(b,first=b['first']+number,count=b['count']-number))
                changes[id(b)]=rows
        if not changes:return
        self.bands=[row for band in self.bands for row in changes.get(id(band),(band,))]
        self._compact()

        if self.market.monthly_prices is not None:
            from payroll import refresh_gu_orders,fulfill_orders
            refresh_gu_orders(self.market,self.day);fulfill_orders(self.market)

    def _replacement_groups(self):
        """Derived clock buckets; purchase order remains the original ID order."""
        cached=getattr(self,'_replacement_group_cache',None)
        if cached is not None and cached[0] is self.bands and cached[1] is self._schedules:return cached[2]
        groups={}
        for index,band in enumerate(self.bands):
            clock=getattr(band,'_clock',None)
            if clock is None:return None
            spec=band['path'],band['rank'],band['rarity']
            key=id(clock),spec
            if key not in groups:groups[key]=(clock,spec,[])
            groups[key][2].append((index,band))
        result=tuple(groups.values());self._replacement_group_cache=(self.bands,self._schedules,result)
        return result

    @staticmethod
    def _replacement_candidates(groups,exhausted):
        pending=[(rows[0][0],index,0) for index,(clock,spec,rows) in enumerate(groups) if clock.dead]
        heapq.heapify(pending)
        while pending:
            _,index,offset=heapq.heappop(pending)
            _,spec,rows=groups[index]
            if spec in exhausted:continue
            yield rows[offset][1]
            offset+=1
            if offset<len(rows) and spec not in exhausted:heapq.heappush(pending,(rows[offset][0],index,offset))

    def demand(self, days=7):
        self.reconcile()
        self._ensure_schedules()
        if days in self._demand_cache:
            return dict(self._demand_cache[days])
        template_stamp = tuple((key,t['interval_hours'],t['amount']) for key,t in self.templates.items())
        if self._demand_profiles is None or self._demand_template_stamp != template_stamp:
            # Identical material/feeding schedules have the same demand for
            # every horizon. Aggregate counts while retaining first-use order.
            profiles = Counter()
            for b in self._schedules:
                name = b.name
                if b.dead:
                    profiles[name,0,0] += b.count
                else:
                    terms = self.templates[b.template]
                    start = max(self.day*DAY,b.next_feed)
                    profiles[name,start,terms['interval_hours']*3600] += b.count*terms['amount']
            self._demand_profiles = tuple((name,start,interval,amount)
                for (name,start,interval),amount in profiles.items())
            self._demand_template_stamp = template_stamp
        result = Counter()
        end = (self.day+days)*DAY
        for name,start,interval,amount in self._demand_profiles:
            meals = max(0,(end-start)//interval+1) if interval else 1
            result[name] += meals*amount
        if len(self._demand_cache) >= 64:
            self._demand_cache.clear()
        self._demand_cache[days] = dict(result)
        return dict(result)

    def missing_loadouts(self):
        self.reconcile()
        if self._missing_cache is None:
            missing = Counter()
            self._ensure_schedules()
            groups=self._replacement_groups()
            if groups is not None:
                for clock,spec,rows in groups:
                    if clock.dead:missing[spec]+=sum(band['count'] for _,band in rows)
            else:
                for band in self.bands:
                    if band['dead']:missing[(band['path'],band['rank'],band['rarity'])]+=band['count']
            self._missing_cache = missing
        return self._missing_cache

    def active_jobs(self, minimum_rank=1):
        self.reconcile()
        # A cohort editor can change jobs before a population query rebuilds
        # its demographic index. Never return extra native rank-cache entries
        # from the previous geometry in that interval.
        if self.population._cohorts_dirty:
            self._active_cache.clear()
        if minimum_rank in self._active_cache:
            return self._active_cache[minimum_rank].copy()
        native = getattr(_native, 'active_jobs', None)
        packed = getattr(self.population, '_native_workforce_cohorts', None)
        if (native is not None and packed is not None and packed[0] == self.population.revision
                and not self.population._cohorts_dirty and minimum_rank in range(4)):
            result = native(packed[1], self.primary)
            if result is not NotImplemented:
                self._active_cache.update((rank,Counter(jobs)) for rank,jobs in enumerate(result))
                return self._active_cache[minimum_rank].copy()
        jobs = Counter()
        ci = 0
        for b in self.primary:
            if b['dead'] or b['missed_since'] is not None or b['rank'] < minimum_rank:
                continue
            while ci < len(self.population.cohorts) and self.population.cohorts[ci].first+self.population.cohorts[ci].count <= b['first']:
                ci += 1
            j = ci
            while j < len(self.population.cohorts) and self.population.cohorts[j].first < b['first']+b['count']:
                c = self.population.cohorts[j]
                if c.rank >= b['rank']:
                    jobs[c.job] += max(0,min(b['first']+b['count'],c.first+c.count)-max(b['first'],c.first))
                j += 1
        self._active_cache[minimum_rank] = jobs
        return jobs.copy()

    def ready(self, serial):
        self.reconcile()
        i = bisect_right(self.starts, serial)-1
        if i < 0:
            return False
        b = self.primary[i]
        owner = self.population.cohorts[bisect_right(self.population._starts,serial)-1]
        return serial < b['first']+b['count'] and b['rank'] <= owner.rank and not b['dead'] and b['missed_since'] is None

    def ready_serial(self, first, end, reserved=()):
        """Find an equipped escort without scanning a billion hungry residents."""
        self.reconcile()
        i = max(0, bisect_right(self.starts, first)-1)
        for position in range(i,len(self.primary)):
            b=self.primary[position]
            if b['first'] >= end:
                break
            if b['dead'] or b['missed_since'] is not None:
                continue
            left, right = max(first,b['first']),min(end,b['first']+b['count'])
            ci = max(0,bisect_right(self.population._starts,left)-1)
            for position in range(ci,len(self.population.cohorts)):
                c=self.population.cohorts[position]
                if c.first >= right:
                    break
                if c.rank < b['rank']:
                    continue
                serial = max(left,c.first)
                while serial in reserved:
                    serial += 1
                if serial < min(right,c.first+c.count):
                    return serial
        return None

    def resident(self, serial):
        self.reconcile()
        worms = []
        for starts,bands in self._resident_slots.values():
            index = bisect_right(starts,serial)-1
            if index < 0:
                continue
            b = bands[index]
            if b['first'] <= serial < b['first']+b['count'] and not b['dead']:
                terms = self.templates[b['template']]
                worms.append(dict(id=f'{self.population.seed}/{serial}/gu/{b["slot"]}/{b["generation"]}', slot=b['slot'],
                                  name=f'{b["path"]} {terms["name"]}', rank=b['rank'], rarity=b['rarity'],
                                    path=b['path'],template=b['template'],
                                  food=self.material_name(b), amount=terms['amount'],
                                  interval_hours=terms['interval_hours'], hungry=b['missed_since'] is not None))
        return worms

    def summary(self):
        self.reconcile()
        self._ensure_schedules()
        return dict(owned=sum(b.count for b in self._schedules if not b.dead),
                    hungry=sum(b.count for b in self._schedules if not b.dead and b.missed_since is not None),
                    lost=self.lost, replacements=self.replacements, ranges=len(self.bands))

    def to_state(self):
        self.reconcile()
        return copy.deepcopy(dict(version=self.VERSION, day=self.day, bands=[dict(b.items()) for b in self.bands],
                                  consumed=dict(self.consumed), unmet=dict(self.unmet),
                                  lost=self.lost, replacements=self.replacements))

    def _restore(self, state):
        def integer(value, lo=0, hi=10**30):
            if type(value) is not int or not lo <= value <= hi:
                raise ValueError('Invalid resident Gu count or date.')
        if state['version'] != self.VERSION or state['day'] != self.population.day:
            raise ValueError('Resident Gu clock does not match population.')
        integer(state['lost']); integer(state['replacements'])
        if not isinstance(state['bands'], list) or len(state['bands']) > 100000:
            raise ValueError('Invalid resident Gu ranges.')
        seen = {}
        for b in sorted(state['bands'], key=lambda b: (b['slot'], b['first'])):
            integer(b['first'], 0, self.population.next_id-1); integer(b['count'], 1, self.population.next_id-b['first'])
            integer(b['slot'], 0, 2); integer(b['rank'], 1, 3); integer(b['next_feed'], 1); integer(b['generation'])
            if b['template'] not in self.templates or type(b['dead']) is not bool:
                raise ValueError('Unknown resident Gu template.')
            self.material(b)
            if b['first'] < seen.get(b['slot'], 0):
                raise ValueError('Overlapping resident Gu owners.')
            seen[b['slot']] = b['first']+b['count']
            if b['missed_since'] is not None:
                integer(b['missed_since'], 0, self.day*DAY)
                if b['dead'] or b['missed_since'] != b['next_feed']:
                    raise ValueError('Invalid resident Gu hunger state.')
            elif not b['dead'] and b['next_feed'] <= self.day*DAY:
                raise ValueError('Unsettled resident Gu feeding event.')
            # Every owner must still exist and have an aperture.
            cursor, end = b['first'], b['first']+b['count']
            cohorts = self.population.cohorts
            ci = max(0, bisect_right(self.population._starts, cursor)-1)
            while ci < len(cohorts) and cursor < end:
                c = cohorts[ci]
                ci += 1
                if c.first+c.count <= cursor:
                    continue
                if c.first > cursor or not c.rank:
                    raise ValueError('Resident Gu owner is missing or unqualified.')
                cursor = min(end, c.first+c.count)
            if cursor != end:
                raise ValueError('Missing resident Gu owner.')
        for key in ('consumed', 'unmet'):
            if not isinstance(state[key], dict):
                raise ValueError('Invalid resident demand ledger.')
            for name, count in state[key].items():
                integer(count)
                if name not in self.market.goods:
                    raise ValueError('Unknown consumed resource.')
        self.bands = copy.deepcopy(state['bands'])
        self.consumed = Counter(state['consumed']); self.unmet = Counter(state['unmet'])
        self.lost = state['lost']; self.replacements = state['replacements']
