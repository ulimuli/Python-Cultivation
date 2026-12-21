"""Deterministic village populations, represented by ranges of resident IDs.

Work is O(cohorts * elapsed years), never O(residents * elapsed days).
People in one cohort share demographic/work state, not identity. Materializing a
resident for the UI neither changes the simulation nor allocates other residents.
Economic flows are daily; demographic changes occur at 360-day year boundaries.
"""
from bisect import bisect_right
from collections import Counter
from dataclasses import dataclass, field
import weakref
import os

from naming import full_name, given_name, personal_name, stable_number
from clan_offices import BY_ROLE
from simulation_schedule import YEAR_DAYS
import math

try:
    if os.environ.get('CULTIVATION_PYTHON_KERNELS') == '1':
        raise ImportError
    from simulation_backend import native as _native
except ImportError:
    _native = None

_INDEX_METHODS=('population_index','pack_roster_cohorts','pack_workforce_cohorts')
_INDEX_PIPELINE=tuple(getattr(_native,name,None) for name in _INDEX_METHODS)

YEAR = YEAR_DAYS
ADULT = 15
RETIRE = 65
STATUSES = ('Clansman', 'Enslaved')
JOBS = ('Child', 'Academy student', 'Retired', 'Farmer', 'Artisan', 'Laborer', 'Servant', 'Militia soldier',
        'Merchant', 'Gu guard', 'Gu farmer', 'Gu artisan', 'Resource keeper') + tuple(BY_ROLE)
WORKER_WEIGHTS = {'Clansman': (('Farmer', 66), ('Artisan', 12), ('Laborer', 10),
                              ('Servant', 4), ('Merchant', 3), ('Militia soldier', 5)),
                  'Enslaved': (('Farmer', 70), ('Laborer', 20), ('Servant', 10))}
GU_WEIGHTS = (('Gu guard', 50), ('Gu farmer', 20), ('Resource keeper', 20), ('Gu artisan', 10))


def weighted_cycle(roles):
    """One bounded scheduling wheel: even small age groups receive soldiers."""
    assigned = [0] * len(roles)
    cycle = []
    for step in range(100):
        chosen = max(range(len(roles)), key=lambda i: roles[i][1] * (step + 1) - assigned[i] * 100)
        assigned[chosen] += 1
        cycle.append(roles[chosen][0])
    return tuple(cycle)


WORKER_CYCLES = {status: weighted_cycle(roles) for status, roles in WORKER_WEIGHTS.items()}
GU_CYCLE = weighted_cycle(GU_WEIGHTS)
RANK_WEIGHTS = {'young': ((1, 100), (2, 0), (3, 0)),
                'adult': ((1, 85), (2, 15), (3, 0)),
                'mature': ((1, 85), (2, 14), (3, 1))}
RANK_CYCLES = {stage: weighted_cycle(weights) for stage, weights in RANK_WEIGHTS.items()}


def allocate(total, weights):
    """Largest-remainder allocation, with exact integer population conservation."""
    scale = sum(weights)
    values = [total * weight // scale for weight in weights]
    order = sorted(range(len(weights)), key=lambda i: -(total * weights[i] % scale))
    for i in order[:total - sum(values)]:
        values[i] += 1
    return values


@dataclass(slots=True)
class Cohort:
    first: int
    count: int
    born: int
    status: str
    job: str
    rank: int = 0
    mortality: int = 0
    _owner: object = field(default=None, init=False, repr=False, compare=False)

    def __init__(self, first, count, born, status, job, rank=0, mortality=0):
        # Initial construction has no observers. Attach the range afterward.
        object.__setattr__(self, 'first', first)
        object.__setattr__(self, 'count', count)
        object.__setattr__(self, 'born', born)
        object.__setattr__(self, 'status', status)
        object.__setattr__(self, 'job', job)
        object.__setattr__(self, 'rank', rank)
        object.__setattr__(self, 'mortality', mortality)
        object.__setattr__(self, '_owner', None)

    def __setattr__(self, name, value):
        object.__setattr__(self, name, value)
        if name in ('first', 'count', 'born', 'status', 'job', 'rank'):
            owner = getattr(self, '_owner', None)
            if owner is not None and (population := owner()) is not None:
                population._cohorts_dirty = True


class CohortList(list):
    """Track editor and simulation mutations without scanning millions of rows."""
    def __init__(self, owner, rows=()):
        self.owner = weakref.ref(owner)
        super().__init__(rows)
        bind=getattr(_native,'bind_cohort_owners',None)
        if type(self) is CohortList and bind is not None and bind(self,self.owner) is not NotImplemented:return
        for row in self:
            object.__setattr__(row, '_owner', self.owner)

    def _changed(self, rows=()):
        if (owner := self.owner()) is not None:
            owner._cohorts_dirty = True
        for row in rows:
            object.__setattr__(row, '_owner', self.owner)

    def append(self, row):
        self._changed((row,)); super().append(row)

    def extend(self, rows):
        rows = list(rows); self._changed(rows); super().extend(rows)

    def insert(self, index, row):
        self._changed((row,)); super().insert(index, row)

    def __setitem__(self, index, row):
        if isinstance(index, slice):
            row = list(row); self._changed(row)
        else:
            self._changed((row,))
        super().__setitem__(index, row)

    def __delitem__(self, index):
        self._changed(); super().__delitem__(index)

    def remove(self, row):
        self._changed(); super().remove(row)

    def pop(self, index=-1):
        self._changed(); return super().pop(index)

    def clear(self):
        self._changed(); super().clear()

    def sort(self, *args, **kwargs):
        self._changed(); super().sort(*args, **kwargs)

    def reverse(self):
        self._changed(); super().reverse()

    def __iadd__(self, rows):
        self.extend(rows); return self

    def __imul__(self, count):
        self._changed(); super().__imul__(count); return self


class VillagePopulation:
    VERSION = 4

    @property
    def cohorts(self):
        return self._cohorts

    @cohorts.setter
    def cohorts(self, rows):
        self._cohorts = rows if isinstance(rows, CohortList) and rows.owner() is self else CohortList(self, rows)
        self._cohorts_dirty = True

    def _sync_demographics(self):
        if self._cohorts_dirty:
            self._index()

    def __init__(self, seed, total, identity, day=0):
        if type(total) is not int or total < 0:
            raise ValueError('Population must be a nonnegative integer.')
        self.seed = str(seed)
        self.identity = identity
        self.day = int(day)
        self.next_id = 0
        self.cohorts = []
        self.named = {}
        self.cultivators = {}
        self.recovery = {}
        self.birth_carry = dict.fromkeys(STATUSES, 0)
        self.promotion_carry = {'1': 0, '2': 0}
        self.worker_cursor = dict.fromkeys(STATUSES, 0)
        self.rank_cursor = dict.fromkeys(RANK_WEIGHTS, 0)
        self.awakening_cursor = 0
        self.gu_job_cursor = 0
        self.births = self.deaths = self.unfed = 0
        # In-kind household subsistence is separate from the small trading stall.
        self.food = total * 60
        self.farmland = total * 2  # Maximum daily harvest in rations.
        self.household_stones = total * 2
        self.food_export_carry = 0
        self.last_year = {'births': 0, 'deaths': 0, 'unfed': 0}
        leaders = min(total, len(identity['members']))
        for i, member in enumerate(identity['members'][:leaders]):
            serial = self.next_id
            rank = BY_ROLE[member['role']].rank
            age = 40+i*3
            if rank == 3 and total >= 3000:
                roll = stable_number(f'{seed}/elder/{i}') % 10000
                rank = 5 if roll < 30 else 4 if roll < 850 else rank
                age += {3:0,4:15,5:32}[rank]
            self._append(1, day - age * YEAR, 'Clansman', member['role'], rank)
            self.named[str(serial)] = member['name']
        ages = allocate(total - leaders, [14 if age < ADULT else 10 if age < 55 else 5 for age in range(80)])
        for age, count in enumerate(ages):
            for status, number in zip(STATUSES, allocate(count, [92, 8])):
                born = day - age * YEAR
                if age < ADULT:
                    self._append(number, born, status, 'Child')
                else:
                    self._workers(number, born, status, age)
        self._index()

    def _append(self, count, born, status, job, rank=0, first=None):
        if count <= 0:
            return
        if first is None:
            first = self.next_id
            self.next_id += count
        self.cohorts.append(Cohort(first, count, born, status, job, rank))

    def _workers(self, count, born, status, age, first=None):
        # Half of eligible clan-surname residents awaken. Rank and job are
        # separate: not every cultivator abandons the village's productive work.
        gu = 0
        if status == 'Clansman':
            gu, self.awakening_cursor = divmod(count + self.awakening_cursor, 2)
        mortal = count - gu
        cursor = first
        self._mortal_workers(mortal, born, status, age, cursor)
        if cursor is not None:
            cursor += mortal
        self._gu_workers(gu, born, status, age, cursor)

    def _mortal_workers(self, count, born, status, age, first=None):
        if age >= RETIRE:
            self._append(count, born, status, 'Retired', first=first)
            return
        roles = WORKER_WEIGHTS[status]
        cycles, remainder = divmod(count, 100)
        counts = Counter({role: cycles * weight for role, weight in roles})
        wheel = WORKER_CYCLES[status]
        position = self.worker_cursor[status]
        counts.update(wheel[(position + i) % 100] for i in range(remainder))
        self.worker_cursor[status] = (position + remainder) % 100
        cursor = first
        for job, _ in roles:
            number = counts[job]
            self._append(number, born, status, job, first=cursor)
            if cursor is not None:
                cursor += number

    def _gu_workers(self, count, born, status, age, first=None):
        if age == ADULT:
            self._append(count, born, status, 'Academy student', 1, first)
            return
        stage = 'young' if age < 25 else 'adult' if age < 40 else 'mature'
        cycles, remainder = divmod(count, 100)
        ranked = Counter({rank: weight * cycles for rank, weight in RANK_WEIGHTS[stage]})
        position = self.rank_cursor[stage]
        ranked.update(RANK_CYCLES[stage][(position + i) % 100] for i in range(remainder))
        self.rank_cursor[stage] = (position + remainder) % 100
        cursor = first
        for rank in (1, 2, 3):
            self._gu_jobs(ranked[rank], born, status, rank, cursor)
            if cursor is not None:
                cursor += ranked[rank]

    def _gu_jobs(self, count, born, status, rank, first=None):
        cycles, remainder = divmod(count, 100)
        jobs = Counter({job: cycles * weight for job, weight in GU_WEIGHTS})
        jobs.update(GU_CYCLE[(self.gu_job_cursor + i) % 100] for i in range(remainder))
        self.gu_job_cursor = (self.gu_job_cursor + remainder) % 100
        cursor = first
        for job, _ in GU_WEIGHTS:
            number = jobs[job]
            self._append(number, born, status, job, rank, cursor)
            if cursor is not None:
                cursor += number

    def _index(self):
        self.cohorts = sorted((c for c in self.cohorts if c.count), key=lambda c: c.first)
        kernel=getattr(_native,'population_index',None)
        joint=getattr(_native,'population_indexes',None)
        joint_indexes=(joint(self.cohorts,BY_ROLE,self.day) if joint is not None and
                  all(getattr(_native,name,None) is original for name,original in zip(_INDEX_METHODS,_INDEX_PIPELINE))
                  else NotImplemented)
        if joint_indexes is not NotImplemented:
            indexed=joint_indexes[:11];roster_geometry,workforce_geometry=joint_indexes[11:]
        else:indexed=kernel(self.cohorts,BY_ROLE,self.day) if kernel is not None else NotImplemented
        if indexed is not NotImplemented:
            (self._starts,self._ends,jobs,ranks,statuses,by_rank,self._officeholders,
             count,self._eligible_clansmen,self._awakened_clansmen,self._eligible_until)=indexed
            jobs,ranks,statuses=Counter(jobs),Counter(ranks),Counter(statuses)
            by_rank={rank:Counter(values) for rank,values in by_rank.items()}
            self._eligible_day=self.day
        else:
            self._starts = [c.first for c in self.cohorts]
            self._ends = []
            count = 0
            jobs, ranks, statuses = Counter(), Counter(), Counter()
            by_rank = {}
            for cohort in self.cohorts:
                count += cohort.count
                self._ends.append(count)
                jobs[cohort.job] += cohort.count
                ranks[cohort.rank] += cohort.count
                statuses[cohort.status] += cohort.count
                by_rank.setdefault(cohort.rank,Counter())[cohort.job] += cohort.count
            self._officeholders = {c.job: c.first for c in reversed(self.cohorts) if c.job in BY_ROLE}
            self._refresh_eligibility()
        self.total = count
        self.revision = getattr(self, 'revision', 0) + 1
        self._demographic_jobs, self._demographic_ranks = jobs, ranks
        self._demographic_statuses, self._jobs_by_rank = statuses, by_rank
        self._rank_jobs = {}
        for minimum in range(6):
            combined = Counter()
            for rank, ranked in by_rank.items():
                if rank >= minimum:
                    combined.update(ranked)
            self._rank_jobs[minimum] = combined
        self._cohorts_dirty = False
        # This is a maintained demographic index, built with the population
        # rather than an expensive first-day roster query. It never advances
        # a clock or precomputes future simulation outcomes.
        pack = getattr(_native, 'pack_roster_cohorts', None)
        if joint_indexes is not NotImplemented:
            self._native_roster_cohorts=((self.revision,id(self.cohorts)),roster_geometry)
            self._native_workforce_cohorts=(self.revision,workforce_geometry)
        elif pack is not None:
            excluded = frozenset(BY_ROLE)|{'Child', 'Retired', 'Academy student'}
            self._native_roster_cohorts = ((self.revision, id(self.cohorts)),
                                            pack(self.cohorts, excluded))
        pack_workforce = getattr(_native, 'pack_workforce_cohorts', None)
        if joint_indexes is NotImplemented and pack_workforce is not None:
            self._native_workforce_cohorts = (self.revision, pack_workforce(self.cohorts))

    def _refresh_eligibility(self):
        eligible = awakened = 0
        expires = math.inf
        for cohort in self.cohorts:
            if cohort.status != 'Clansman':
                continue
            birthday = cohort.born + ADULT*YEAR
            if birthday <= self.day:
                eligible += cohort.count
            else:
                expires = min(expires, birthday)
            if cohort.rank:
                awakened += cohort.count
        self._eligible_clansmen, self._awakened_clansmen = eligible, awakened
        self._eligible_day, self._eligible_until = self.day, expires

    def working_jobs(self, day=None, minimum_rank=0, fed_only=False):
        """Current productive labor, excluding people away on funded assignments."""
        self._sync_demographics()
        day = self.day if day is None else day
        scoped = getattr(self, '_workforce_scope', False)
        if scoped:
            gu = getattr(self, 'gu', None)
            token = (day, minimum_rank, bool(fed_only), self.revision,
                     getattr(gu, 'availability_revision', None))
            cached = self._working_context_cache.get(token)
            if cached is not None:
                return cached.copy()
        if fed_only and getattr(self,'gu',None):
            jobs = self.gu.active_jobs(max(1,minimum_rank))
        else:
            jobs = self._rank_jobs.get(max(0, minimum_rank), Counter()).copy()
        callback = getattr(self,'assigned_workers',None)
        if callback:
            for job,count in callback(day,minimum_rank,fed_only).items():
                jobs[job] = max(0,jobs[job]-count)
        if scoped:
            self._working_context_cache[token] = jobs.copy()
        return jobs

    def harvest(self, day=None):
        """Live food output without constructing a full resident-panel summary."""
        working = self.working_jobs(day)
        active = self.working_jobs(day, 1, True) if getattr(self, 'gu', None) else working
        return min(self.farmland, working['Farmer']*4+working['Gu farmer']*4+
                   active.get('Gu farmer', 0)*4)

    def summary(self, day=None):
        self._sync_demographics()
        jobs, ranks, statuses = (self._demographic_jobs, self._demographic_ranks,
                                self._demographic_statuses)
        working = self.working_jobs(day)
        active = self.working_jobs(day,1,True) if getattr(self,'gu',None) else working
        harvest = min(self.farmland, working['Farmer'] * 4 + working['Gu farmer'] * 4 + active.get('Gu farmer',0) * 4)
        if self.day < self._eligible_day or self.day >= self._eligible_until:
            self._refresh_eligibility()
        eligible, awakened = self._eligible_clansmen, self._awakened_clansmen
        return dict(total=self.total, jobs=dict(jobs), working_jobs=dict(working), ranks=dict(ranks), statuses=dict(statuses),
                    eligible_clansmen=eligible, awakened_clansmen=awakened,
                    food=self.food, harvest=harvest, consumption=self.total,
                    normal_output=max(0, (working['Artisan'] + working['Laborer'] + working['Gu artisan'] + active.get('Gu artisan',0)) * 10) if harvest+self.food >= self.total else 0,
                    household_stones=self.household_stones, births=self.births, deaths=self.deaths,
                    cohorts=len(self.cohorts), last_year=dict(self.last_year))

    def simulation_resident(self, serial):
        """Small live demographic record; UI names and Gu descriptions stay lazy."""
        self._sync_demographics()
        if type(serial) is not int or serial < 0:
            return None
        index = bisect_right(self._starts, serial)-1
        if index < 0:
            return None
        cohort = self.cohorts[index]
        if serial >= cohort.first+cohort.count:
            return None
        return dict(serial=serial, age=max(0, (self.day-cohort.born)//YEAR),
                    job=cohort.job, status=cohort.status, rank=cohort.rank)

    def resident(self, serial):
        self._sync_demographics()
        if type(serial) is not int or serial < 0:
            return None
        i = bisect_right(self._starts, serial) - 1
        if i < 0:
            return None
        c = self.cohorts[i]
        if serial >= c.first + c.count:
            return None
        key = stable_number(f'{self.seed}:{serial}')
        name = self.named.get(str(serial))
        if name is None:
            name = full_name(self.identity['surname'], given_name(key)) if c.status == 'Clansman' else personal_name(key)
        return dict(id=f'{self.seed}/{serial}', serial=serial, name=name,
                    age=max(0, (self.day - c.born) // YEAR), gender='Female' if serial % 2 else 'Male',
                    job=c.job, status=c.status, rank=c.rank,
                    gu_simulated=bool(getattr(self,'gu',None)),
                    gu=self.gu.resident(serial) if getattr(self,'gu',None) else [])

    def officeholder(self, role):
        """Resolve the actual living holder, including replacements after death."""
        self._sync_demographics()
        serial = self._officeholders.get(role)
        return self.resident(serial) if serial is not None else None

    def officeholder_id(self, role):
        self._sync_demographics()
        serial = self._officeholders.get(role)
        return f'{self.seed}/{serial}' if serial is not None else None

    def page(self, offset=0, limit=50):
        """O(log cohorts + page size), including pages near resident one billion."""
        if type(offset) is not int or offset < 0 or not 1 <= limit <= 200:
            raise ValueError('Invalid resident page.')
        rows = []
        i = bisect_right(self._ends, offset)
        while i < len(self.cohorts) and len(rows) < limit:
            before = self._ends[i - 1] if i else 0
            c = self.cohorts[i]
            start = c.first + max(0, offset - before)
            stop = min(c.first + c.count, start + limit - len(rows))
            rows.extend(self.resident(serial) for serial in range(start, stop))
            offset = self._ends[i]
            i += 1
        return rows

    def change_resident(self, serial, *, job=None, status=None, rank=None):
        """Extension point for recruitment, liberation, quests and individual NPCs.

        Isolate only the affected ID, rather than materializing its whole cohort.
        Call after bringing the owning market to the current world day.
        """
        person = self.resident(serial)
        if person is None:
            raise ValueError('No living resident with that ID.')
        old = self.cohorts[bisect_right(self._starts, serial) - 1]
        job = old.job if job is None else job
        status = old.status if status is None else status
        rank = old.rank if rank is None else rank
        if job not in JOBS or status not in STATUSES or type(rank) is not int or not 0 <= rank <= 5:
            raise ValueError('Invalid resident change.')
        if person['age'] < ADULT and (job != 'Child' or rank):
            raise ValueError('Children remain dependents.')
        if job in BY_ROLE:
            host = self.officeholder(job)
            if host is not None and host['serial'] != serial:
                raise ValueError('This clan office already has a living holder.')
            if status != 'Clansman' or ((job, rank) != (old.job, old.rank) and rank < BY_ROLE[job].rank):
                raise ValueError('This resident does not qualify for the clan office.')
        if (job, status, rank) == (old.job, old.status, old.rank):
            return
        if status != old.status:
            self.named[str(serial)] = person['name']
        if rank != old.rank:
            self.cultivators.pop(str(serial),None)
            self.recovery.pop(serial,None)
        self.cohorts.remove(old)
        self._append(serial - old.first, old.born, old.status, old.job, old.rank, old.first)
        self._append(1, old.born, status, job, rank, serial)
        self._append(old.first + old.count - serial - 1, old.born, old.status, old.job, old.rank, serial + 1)
        # Preserve accumulated mortality at the cohort level without duplicating
        # fractional deaths across the new pieces.
        self.cohorts[-1].mortality = old.mortality
        self._index()

    def advance(self, day, economic_step=None):
        """Apply identical year-boundary events regardless of observation cadence.

        The callback receives interval days, workforce snapshot and food exports.
        It is invoked before demographic changes, so market labor never comes
        from villagers born at the end of an elapsed interval.
        """
        day = int(day)
        self._sync_demographics()
        while self.day < day:
            if not self.total:
                if day // YEAR > self.day // YEAR:
                    self.last_year = dict(births=0, deaths=0, unfed=0)
                self.day = day
                break
            boundary = (self.day // YEAR + 1) * YEAR
            stop = min(day, boundary, self.day+1) if economic_step else min(day,boundary)
            days = stop - self.day
            if economic_step:
                self._workforce_epoch = getattr(self, '_workforce_epoch', 0)+1
                self._workforce_scope = True
                self._working_context_cache = {}
            try:
                summary = self.summary(stop)
                balance = self.food + (summary['harvest'] - self.total) * days
                self.unfed += max(0, -balance)
                capacity = self.total * 90
                surplus = max(0, balance - capacity)
                self.food = max(0, min(capacity, balance))
                exports = surplus + self.food_export_carry
                self.food_export_carry = 0
                if economic_step:
                    economic_step(days, summary, exports)
            finally:
                if economic_step:
                    self._workforce_scope = False
                    self._working_context_cache = {}
            self.day = stop
            if stop == boundary:
                self._year()

    def _year(self):
        # Mortality is shared risk per cohort; cumulative rounding protects small
        # cohorts from immortality. Dead IDs are never reassigned to newborns.
        hunger = min(700, self.unfed * 700 // max(1, self.total * YEAR))
        kernel=getattr(_native,'population_year',None)
        result=kernel(self,hunger) if kernel is not None else NotImplemented
        if result is NotImplemented:
            deaths,fertile=self._annual_cohorts(hunger)
        else:
            deaths,fertile=result
        births = 0
        for status in STATUSES:
            amount, self.birth_carry[status] = divmod(fertile.get(status,0) * (90 * (1000 - hunger) // 1000) + self.birth_carry[status], 1000)
            self._append(amount, self.day, status, 'Child')
            births += amount
        self.births += births
        self.deaths += deaths
        self.last_year = dict(births=births, deaths=deaths, unfed=self.unfed)
        self.unfed = 0
        self._index()
        if self.cultivators:
            from resident_life import reconcile
            reconcile(self)
        # Office names refer to real living IDs. Vacancies are filled from the
        # existing adult clan, rather than spawning extra leaders from nothing.
        for member in self.identity['members']:
            office = member['role']
            if any(c.job == office for c in self.cohorts):
                continue
            candidates = [c for c in self.cohorts if c.status == 'Clansman' and c.rank >= BY_ROLE[office].rank and c.job in dict(GU_WEIGHTS)]
            if candidates:
                chosen = max(candidates, key=lambda c: (c.rank, c.count, -c.first))
                serial = chosen.first + chosen.count - 1
                chosen.count -= 1
                self._append(1, chosen.born, chosen.status, office, chosen.rank, serial)
                self._index()
        self.named = {serial: name for serial, name in self.named.items() if self.resident(int(serial)) is not None}
        self.food = min(self.food, self.total * 90)

    def _annual_cohorts(self,hunger):
        """Arbitrary-precision reference for the compiled annual range sweep."""
        old = self.cohorts
        self.cohorts = []
        fertile = Counter()
        deaths = 0
        for c in old:
            age = (self.day - c.born) // YEAR
            risk = 1000 if age >= 100 else 12 if age < 5 else 4 if age < 55 else min(900, 15 + (age - 55) ** 2)
            lost, c.mortality = divmod(c.count * min(1000, risk + hunger) + c.mortality, 1000)
            lost = min(c.count, lost)
            c.first += lost
            c.count -= lost
            deaths += lost
            if not c.count:
                continue
            if 18 <= age <= 39:
                # Stable sex assignment permits an exact female count in a range.
                fertile[c.status] += (c.first + c.count) // 2 - c.first // 2
            if c.job == 'Child' and age >= ADULT:
                self._workers(c.count, c.born, c.status, age, c.first)
            elif c.job == 'Academy student' and age > ADULT:
                self._gu_jobs(c.count, c.born, c.status, c.rank, c.first)
            elif c.rank == 0 and age >= RETIRE:
                c.job = 'Retired'
                self.cohorts.append(c)
            elif hunger == 0 and ((age == 25 and c.rank == 1) or (age == 40 and c.rank == 2)):
                promoted, self.promotion_carry[str(c.rank)] = divmod(c.count * (15 if c.rank == 1 else 7) + self.promotion_carry[str(c.rank)], 100)
                if promoted:
                    self._append(promoted, c.born, c.status, c.job, c.rank + 1, c.first + c.count - promoted)
                    c.count -= promoted
                self.cohorts.append(c)
            else:
                self.cohorts.append(c)
        return deaths,fertile

    def to_state(self):
        from copy import deepcopy
        return dict(version=self.VERSION, seed=self.seed, day=self.day, next_id=self.next_id,
                    cultivators=deepcopy(self.cultivators),
                    cohorts=[{'first':c.first,'count':c.count,'born':c.born,'status':c.status,
                              'job':c.job,'rank':c.rank,'mortality':c.mortality}
                             for c in self.cohorts], named=dict(self.named),
                    birth_carry=dict(self.birth_carry), births=self.births, deaths=self.deaths,
                    promotion_carry=dict(self.promotion_carry),
                    worker_cursor=dict(self.worker_cursor),
                    rank_cursor=dict(self.rank_cursor),
                    awakening_cursor=self.awakening_cursor, gu_job_cursor=self.gu_job_cursor,
                    unfed=self.unfed, food=self.food, farmland=self.farmland,
                    household_stones=self.household_stones, food_export_carry=self.food_export_carry,
                    last_year=dict(self.last_year))

    @classmethod
    def from_state(cls, state, identity):
        """Strict validation before a save can alter the running world."""
        def integer(value, maximum=10**30, minimum=0):
            if type(value) is not int or not minimum <= value <= maximum:
                raise ValueError('Invalid population integer.')
        legacy = state['version'] == 1
        if state['version'] not in (1, 2, 3, cls.VERSION) or not isinstance(state['seed'], str):
            raise ValueError('Unsupported population state.')
        for key in ('day', 'next_id', 'births', 'deaths', 'unfed', 'food', 'farmland'):
            integer(state[key])
        assert type(state['household_stones']) in (int,float) and math.isfinite(state['household_stones']) and 0 <= state['household_stones'] <= 10**30
        integer(state['food_export_carry'],999)
        if set(state['birth_carry']) != set(STATUSES) or set(state['last_year']) != {'births', 'deaths', 'unfed'}:
            raise ValueError('Invalid demographic counters.')
        for value in state['birth_carry'].values(): integer(value, 999)
        if set(state['promotion_carry']) != {'1', '2'}:
            raise ValueError('Invalid cultivation counters.')
        for value in state['promotion_carry'].values(): integer(value, 99)
        worker_cursor = dict.fromkeys(STATUSES, 0) if legacy else state['worker_cursor']
        if set(worker_cursor) != set(STATUSES):
            raise ValueError('Invalid worker allocation counters.')
        for value in worker_cursor.values(): integer(value, 99)
        rank_cursor = dict.fromkeys(RANK_WEIGHTS, 0) if legacy else state['rank_cursor']
        if set(rank_cursor) != set(RANK_WEIGHTS):
            raise ValueError('Invalid rank allocation counters.')
        for value in rank_cursor.values(): integer(value, 99)
        for value in state['last_year'].values(): integer(value)
        population = cls.__new__(cls)
        population.identity = identity
        population.cultivators = {}
        population.recovery = {}
        population.worker_cursor = worker_cursor.copy()
        population.rank_cursor = rank_cursor.copy()
        population.awakening_cursor = 0 if state['version'] < 3 else state['awakening_cursor']
        population.gu_job_cursor = 0 if state['version'] < 3 else state['gu_job_cursor']
        integer(population.awakening_cursor, 1); integer(population.gu_job_cursor, 99)
        for key in ('seed', 'day', 'next_id', 'named', 'birth_carry', 'promotion_carry', 'births', 'deaths', 'unfed', 'food', 'farmland', 'household_stones', 'food_export_carry', 'last_year'):
            setattr(population, key, state[key].copy() if isinstance(state[key], dict) else state[key])
        population.cohorts = []
        end = 0
        for row in state['cohorts']:
            c = Cohort(**row)
            integer(c.first); integer(c.count, minimum=1); integer(c.born, state['day'], -100 * YEAR)
            integer(c.rank, 5); integer(c.mortality, 999)
            age = (state['day'] - c.born) // YEAR
            if legacy and c.job == 'Elder':
                c.job = 'Retired'
            if c.first < end or c.status not in STATUSES or c.job not in JOBS or (age < ADULT and (c.job != 'Child' or c.rank)):
                raise ValueError('Invalid resident cohort.')
            end = c.first + c.count
            if end > state['next_id']:
                raise ValueError('Resident ID outside allocated range.')
            population.cohorts.append(c)
        if legacy:
            population._rebalance_legacy_roles()
        if state['version'] < 3:
            population._rebalance_clan_awakening()
        if state['version'] < 4:
            old = population.cohorts; population.cohorts = []
            for cohort in old:
                if cohort.job == 'Child' and (population.day-cohort.born)//YEAR >= ADULT:
                    population._workers(cohort.count, cohort.born, cohort.status,
                                        (population.day-cohort.born)//YEAR, cohort.first)
                else:
                    population.cohorts.append(cohort)
        population._index()
        if 'cultivators' in state:
            from resident_life import restore
            restore(population,state['cultivators'])
        for office in BY_ROLE:
            holders = [c for c in population.cohorts if c.job == office]
            if sum(c.count for c in holders) > 1 or any(c.status != 'Clansman' or c.rank < 2 for c in holders):
                raise ValueError('Invalid clan office assignment.')
        if population.food > population.total * 90 or population.total + population.deaths != population.next_id:
            raise ValueError('Population accounting does not balance.')
        for serial, name in population.named.items():
            if str(int(serial)) != serial or population.resident(int(serial)) is None or not isinstance(name, str) or not 1 <= len(name) <= 200:
                raise ValueError('Invalid named resident.')
        return population

    def _rebalance_legacy_roles(self):
        """Reassign existing adult work without changing counts, IDs or ranks."""
        old = self.cohorts
        self.cohorts = []
        mortal_cycle = WORKER_CYCLES['Clansman']
        cursor = 0
        for c in old:
            if c.job in BY_ROLE or c.job in ('Child', 'Retired') or c.status == 'Enslaved':
                self.cohorts.append(c)
                continue
            if c.rank:
                assignments = zip(('Gu guard', 'Resource keeper'), allocate(c.count, [80, 20]))
            else:
                cycles, remainder = divmod(c.count, 100)
                counts = Counter(mortal_cycle)
                counts = Counter({job: number * cycles for job, number in counts.items()})
                counts.update(mortal_cycle[(cursor + i) % 100] for i in range(remainder))
                cursor = (cursor + remainder) % 100
                assignments = counts.items()
            first = c.first
            for job, count in assignments:
                self._append(count, c.born, c.status, job, c.rank, first)
                first += count
            if c.count:
                self.cohorts[-1].mortality = c.mortality

    def _rebalance_clan_awakening(self):
        """Promote the missing adult share once; existing Gu ranks stay intact."""
        eligible = [c for c in self.cohorts if c.status == 'Clansman' and self.day - c.born >= ADULT * YEAR]
        existing = sum(c.count for c in eligible if c.rank)
        mortal = sum(c.count for c in eligible if not c.rank)
        needed = max(0, (existing + mortal) // 2 - existing)
        old = self.cohorts
        self.cohorts = []
        carry = 0
        for c in old:
            age = (self.day - c.born) // YEAR
            if c.status != 'Clansman' or age < ADULT or c.job in BY_ROLE:
                self.cohorts.append(c)
                continue
            if c.rank:
                self._gu_jobs(c.count, c.born, c.status, c.rank, c.first)
            else:
                awake, carry = divmod(c.count * needed + carry, max(1, mortal))
                left = c.count - awake
                self._mortal_workers(left, c.born, c.status, age, c.first)
                self._gu_workers(awake, c.born, c.status, age, c.first + left)
            self.cohorts[-1].mortality = c.mortality
