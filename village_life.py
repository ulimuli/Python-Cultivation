"""Read-only, spatial daily life for every real resident of a village.

Residents keep the IDs, demographic state and assignments of ``population``.
There is no separately spawned visual population.  ID intervals and a small
schedule wheel let counts remain exact even when a village has billions of
residents; spatial queries subdivide intervals only at visible bin boundaries.
All clocks are supplied game seconds.  Looking at the map never runs production,
advances time, creates money, or changes a resident's job.
"""
from bisect import bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass
from heapq import merge
from functools import lru_cache
import math

from clan_offices import BY_ROLE
from naming import full_name, given_name, personal_name, stable_number


DAY = 86_400
HOUR = 3_600
YEAR = 360
# Three guard shifts, eight staggered starts.  This is a scheduling wheel, not
# a limit on homes or people: a resident's actual serial determines their home.
WHEEL = 24


def _count(first, end, residue, step=WHEEL):
    start = first + (residue - first) % step
    return max(0, (end - 1 - start) // step + 1)


def _first(first, residue, step=WHEEL):
    return first + (residue - first) % step


def _intersects(a, b):
    return a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1]


def _contains(outer, inner):
    return (outer[0] <= inner[0] and outer[1] <= inner[1]
            and outer[2] >= inner[2] and outer[3] >= inner[3])


def _union(a, b):
    return min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])


def _inside(coord, bounds):
    return coord is not None and bounds[0] <= coord[0] < bounds[2] and bounds[1] <= coord[1] < bounds[3]


@dataclass(frozen=True, slots=True)
class _Demographic:
    first: int
    count: int
    born: int
    status: str
    job: str
    rank: int


class _PopulationSnapshot:
    """Only plain demographic data; safe to hand to a rendering worker."""

    def __init__(self, population):
        self.seed = str(population.seed)
        self.identity = dict(population.identity)
        self.identity['members'] = tuple(dict(row) for row in self.identity.get('members', ()))
        self.named = dict(population.named)
        self.cohorts = tuple(_Demographic(c.first, c.count, c.born, c.status, c.job, c.rank)
                             for c in population.cohorts)
        self._starts = tuple(c.first for c in self.cohorts)
        self.day = population.day
        self.revision = population.revision
        self.total = population.total
        self.next_id = population.next_id

    def resident(self, serial):
        if type(serial) is not int or serial < 0:
            return None
        index = bisect_right(self._starts, serial) - 1
        if index < 0:
            return None
        cohort = self.cohorts[index]
        if serial >= cohort.first + cohort.count:
            return None
        key = stable_number(f'{self.seed}:{serial}')
        name = self.named.get(str(serial))
        if name is None:
            name = (full_name(self.identity['surname'], given_name(key))
                    if cohort.status == 'Clansman' else personal_name(key))
        return dict(id=f'{self.seed}/{serial}', serial=serial, name=name,
                    age=max(0, (self.day-cohort.born)//YEAR),
                    gender='Female' if serial % 2 else 'Male', job=cohort.job,
                    status=cohort.status, rank=cohort.rank)


def _archetype(cohort, day):
    # Different adult ages retain their actual identity but may share a workday.
    # Young dependants stay with their household; older children attend school.
    young = cohort.job == 'Child' and day-cohort.born < 6*YEAR
    return cohort.job, cohort.status, bool(cohort.rank), young


@lru_cache(maxsize=2048)
def _normal_schedule(archetype, residue):
    """(start second, activity, destination kind) in daily cyclic order."""
    job, status, ranked, young = archetype
    morning = 'Cultivating' if ranked else 'Household chores'
    evening = 'Cultivating' if ranked else 'Resting'
    if job in ('Gu guard', 'Militia soldier'):
        # All three watches are staffed, including midnight.  Meals happen
        # before the watch; nobody is simultaneously on duty and at home.
        shift = residue % 3
        duty_start = (6 + shift*8) % 24
        points = {(duty_start-9) % 24: ('Sleeping', 'home'),
                  (duty_start-1) % 24: ('Eating', 'home'),
                  duty_start: ('Guard duty', 'work'),
                  (duty_start+8) % 24: ('Training', 'work'),
                  (duty_start+10) % 24: (evening, 'home')}
        return tuple((hour*HOUR, *points[hour]) for hour in sorted(points))
    if job == 'Child':
        if young:
            return ((0, 'Sleeping', 'home'), (6*HOUR, 'Eating', 'home'),
                    (7*HOUR, 'Family care', 'home'), (12*HOUR, 'Eating', 'home'),
                    (13*HOUR, 'Playing', 'leisure'), (18*HOUR, 'Eating', 'home'),
                    (20*HOUR, 'Sleeping', 'home'))
        return ((0, 'Sleeping', 'home'), (6*HOUR, 'Eating', 'home'),
                (7*HOUR, 'Village lessons', 'school'), (12*HOUR, 'Eating', 'home'),
                (13*HOUR, 'Village lessons', 'school'), (16*HOUR, 'Playing', 'leisure'),
                (18*HOUR, 'Eating', 'home'), (21*HOUR, 'Sleeping', 'home'))
    if job == 'Retired':
        return ((0, 'Sleeping', 'home'), (6*HOUR, 'Eating', 'home'),
                (8*HOUR, 'Household chores', 'home'), (10*HOUR, 'Visiting market', 'market'),
                (12*HOUR, 'Eating', 'home'), (14*HOUR, 'Resting', 'leisure'),
                (18*HOUR, 'Eating', 'home'), (21*HOUR, 'Sleeping', 'home'))
    if job == 'Academy student':
        return ((0, 'Sleeping', 'home'), (5*HOUR, 'Cultivating', 'home'),
                (6*HOUR, 'Eating', 'home'), (7*HOUR, 'Academy lessons', 'work'),
                (12*HOUR, 'Eating', 'meal'), (13*HOUR, 'Academy training', 'work'),
                (17*HOUR, 'Visiting market', 'market'), (18*HOUR, 'Eating', 'home'),
                (19*HOUR, 'Cultivating', 'home'), (22*HOUR, 'Sleeping', 'home'))
    action = {'Farmer': 'Farming', 'Gu farmer': 'Tending resource fields',
              'Resource keeper': 'Tending resources', 'Artisan': 'Crafting',
              'Gu artisan': 'Gu material work', 'Laborer': 'Laboring',
              'Servant': 'Serving households', 'Merchant': 'Trading'}.get(job, 'Clan office duty')
    if status == 'Enslaved':
        # This is an existing legal/work status, never an extra fabricated NPC
        # pool.  Their longer workday and sleeping quarters remain inspectable.
        return ((0, 'Sleeping', 'home'), (5*HOUR, 'Eating', 'home'),
                (6*HOUR, action, 'work'), (12*HOUR, 'Eating', 'meal'),
                (13*HOUR, action, 'work'), (18*HOUR, 'Eating', 'home'),
                (19*HOUR, 'Household chores', 'home'), (21*HOUR, 'Sleeping', 'home'))
    start = 6 if job in ('Farmer', 'Gu farmer', 'Resource keeper', 'Merchant') else 8
    rows = ((0, 'Sleeping', 'home'), (5*HOUR, morning, 'home'),
            ((start-1)*HOUR, 'Eating', 'home'), (start*HOUR, action, 'work'),
            (12*HOUR, 'Eating', 'meal'), (13*HOUR, action, 'work'),
            (17*HOUR, 'Visiting market', 'market'), (18*HOUR, 'Eating', 'home'),
            (19*HOUR, evening, 'home'), (22*HOUR, 'Sleeping', 'home'))
    # Early field workers eat at 05:00.  Keep one nonempty block at a boundary.
    return tuple((start, *value) for start, value in sorted({row[0]: row[1:] for row in rows}.items()))


class VillageLife:
    """Physical homes, jobs and deterministic daily schedules for real IDs.

    ``assignments`` is a compact sequence of dictionaries with ``first,count``
    (or ``serial``), absolute ``start,end`` game seconds, ``activity,place`` and
    optional ``coord``.  A missing coordinate is a real absence from this map.
    Later assignments take precedence on overlapping IDs/times.  Dead IDs are
    always excluded.  Calling :meth:`snapshot` removes all live simulation refs.
    """

    def __init__(self, population, layout, *, assignments=()):
        self.population = population
        self.layout = layout
        self._token = None
        self._groups = ()
        self._cohorts = ()
        self._starts = ()
        self._summary_cache = None
        self._query_cache = None
        self._bounds_cache = {}
        self._phase_cache = {}
        self._motion_cache = {}
        self._route_cache = {}
        self._pattern_residents = {}
        self._coverage_cache = {}
        self._spatial_counters = {}
        self._counter_time = None
        self.set_assignments(assignments)
        self._refresh()

    def set_assignments(self, assignments=()):
        def point(coord):
            if coord is None: return None
            if len(coord)!=2 or not all(math.isfinite(float(value)) for value in coord):
                raise ValueError('Invalid assignment coordinate.')
            return tuple(int(value) if float(value).is_integer() else float(value) for value in coord)
        rows = []
        for source in assignments:
            row = dict(source)
            first = row.get('first', row.get('serial'))
            count = row.get('count', 1)
            if type(first) is not int or first < 0 or type(count) is not int or count <= 0:
                raise ValueError('Assignment IDs must be nonnegative integer ranges.')
            start, end = float(row.get('start', -math.inf)), float(row.get('end', math.inf))
            if math.isnan(start) or math.isnan(end) or end <= start:
                raise ValueError('Assignment end must follow its start.')
            coord = point(row.get('coord'))
            rows.append(dict(first=first, end_id=first+count, start=start, end=end,
                             activity=str(row.get('activity', 'Away on assignment')),
                             place=str(row.get('place', 'Outside village')), coord=coord,
                             assignment_id=row.get('assignment_id', row.get('id')),
                             walking=bool(row.get('walking',False) and coord is not None),
                             origin=point(row.get('origin',coord)),
                             destination=point(row.get('destination',coord)),
                             route=tuple(point(coord) for coord in row.get('route',())),
                             progress=max(0,min(1,float(row.get('progress',1))))))
        self.assignments = tuple(rows)
        self._active_cache = None
        self._summary_cache = self._query_cache = None

    def snapshot(self):
        """Plain-data worker copy, with no Gu, economic or UI object references."""
        population = _PopulationSnapshot(self.population)
        rows = [dict(first=row['first'], count=row['end_id']-row['first'],
                     start=row['start'], end=row['end'], activity=row['activity'],
                     place=row['place'], coord=row['coord'], assignment_id=row['assignment_id'],
                     walking=row['walking'],origin=row['origin'],destination=row['destination'],
                     route=row['route'],progress=row['progress'])
                for row in self.assignments]
        return type(self)(population, self.layout, assignments=rows)

    freeze = snapshot

    def _refresh(self):
        population = self.population
        token = population.revision, population.day
        if token == self._token:
            return
        groups = defaultdict(list)
        self._cohorts = tuple(population.cohorts)
        self._starts = tuple(c.first for c in self._cohorts)
        for cohort in self._cohorts:
            key = _archetype(cohort, population.day)
            spans = groups[key]
            end = cohort.first+cohort.count
            if spans and spans[-1][1] == cohort.first:
                spans[-1] = spans[-1][0], end
            else:
                spans.append((cohort.first, end))
        self._groups = tuple((key, tuple(spans)) for key, spans in groups.items())
        self._token = token
        self._summary_cache = self._query_cache = self._active_cache = None
        self._bounds_cache.clear()
        self._phase_cache.clear()
        self._motion_cache.clear()
        self._route_cache.clear()
        self._pattern_residents.clear()
        self._coverage_cache.clear()
        self._spatial_counters.clear()
        self._counter_time = None

    def _cohort(self, serial):
        self._refresh()
        if type(serial) is not int or serial < 0:
            return None
        index = bisect_right(self._starts, serial)-1
        if index < 0:
            return None
        cohort = self._cohorts[index]
        return cohort if serial < cohort.first+cohort.count else None

    @staticmethod
    def _seconds(seconds):
        value = float(seconds)
        if not math.isfinite(value):
            raise ValueError('Game time must be finite.')
        return value

    def _active(self, seconds):
        """Disjoint ID ranges, latest assignment wins, no duplicate absences."""
        if self._active_cache and self._active_cache[0] == seconds:
            return self._active_cache[1]
        active = [row for row in self.assignments if row['start'] <= seconds < row['end']]
        points = sorted({point for row in active for point in (row['first'], row['end_id'])})
        rows = []
        for first, end in zip(points, points[1:]):
            row = next((row for row in reversed(active)
                        if row['first'] <= first and row['end_id'] >= end), None)
            if row:
                rows.append((first, end, row))
        result = tuple(rows)
        self._active_cache = seconds, result
        return result

    @staticmethod
    def _subtract(first, end, active):
        cursor = first
        for a, b, _ in active:
            if b <= cursor:
                continue
            if a >= end:
                break
            if cursor < a:
                yield cursor, min(end, a)
            cursor = max(cursor, b)
            if cursor >= end:
                return
        if cursor < end:
            yield cursor, end

    def _location(self, kind, job, serial, status, activity=None):
        if kind == 'home':
            interior = getattr(self.layout, 'resident_home', None)
            return tuple(interior(serial, status, activity) if interior
                         else self.layout.home(serial, status))
        role = {'market': 'Market Place', 'meal': 'Local Inn',
                'school': 'Academy student', 'leisure': 'Clan Hall'}.get(kind, job)
        interior = getattr(self.layout, 'resident_worksite', None)
        return tuple(interior(role, serial, status, activity) if interior
                     else self.layout.worksite(role, serial, status))

    def _task_route(self, kind, job, serial, status, activity):
        """A workplace task follows the floor plan's real, closed work path."""
        method = getattr(self.layout, 'task_route', None)
        if kind != 'work' or method is None:
            return ()
        return tuple(tuple(point) for point in method(job, serial, status, activity))

    @staticmethod
    def _route_position(route, progress):
        if not route:
            return None
        progress = max(0., min(1., float(progress)))
        lengths = tuple(math.hypot(b[0]-a[0], b[1]-a[1])
                        for a, b in zip(route, route[1:]))
        remaining = sum(lengths)*progress
        for a, b, length in zip(route, route[1:], lengths):
            if remaining <= length and length:
                fraction = remaining/length
                return a[0]+(b[0]-a[0])*fraction, a[1]+(b[1]-a[1])*fraction
            remaining -= length
        return route[-1]

    @staticmethod
    def _place(kind, job, status):
        if kind == 'home':
            return 'Household quarters' if status == 'Enslaved' else 'Home'
        if kind == 'market':
            return 'Market Place'
        if kind == 'meal':
            return 'Local Inn'
        if kind == 'school':
            return 'Village school'
        if kind == 'leisure':
            return 'Neighborhood courtyard'
        if job in BY_ROLE:
            return BY_ROLE[job].place
        return {'Child': 'Neighborhood courtyard', 'Retired': 'Neighborhood courtyard',
                'Academy student': 'Clan Academy', 'Farmer': 'Fields', 'Gu farmer': 'Resource fields',
                'Resource keeper': 'Resource site', 'Artisan': 'Workplace', 'Gu artisan': 'Workplace',
                'Laborer': 'Workplace', 'Servant': 'Clan households', 'Merchant': 'Market Place',
                'Gu guard': 'Guard Barracks', 'Militia soldier': 'Guard Barracks'}.get(job, 'Workplace')

    def _phase(self, archetype, residue, seconds):
        schedule = _normal_schedule(archetype, residue)
        # Eight staggered starts, independent from guard shift.  All clock
        # phases are deterministic, including across midnight and save loads.
        stagger = (residue//3)*37
        clock = (seconds-stagger) % DAY
        index = bisect_right(tuple(row[0] for row in schedule), clock)-1
        row = schedule[index]
        previous = schedule[index-1]
        elapsed = (clock-row[0]) % DAY
        # Inside a home, getting up from one's bed and reaching the table also
        # takes a real path.  Cross-site walks include both doors and interiors.
        duration = 2*60 if previous[2] == row[2] == 'home' else 12*60
        job, status = archetype[:2]
        origin = self._location(previous[2], job, residue, status, previous[1])
        destination = self._location(row[2], job, residue, status, row[1])
        transition = origin != destination and elapsed < duration
        task_route = self._task_route(row[2], job, residue, status, row[1])
        # Workers prepare at their assigned point after arrival and finish their
        # last complete task before leaving.  Shared twelve-minute work cycles
        # keep every staggered commute continuous, while normal working hours
        # can still be counted as a single arithmetic stream at immense scale.
        cycle = 12*60
        event_start = seconds-elapsed
        next_start = schedule[(index+1) % len(schedule)][0]
        block_duration = (next_start-row[0]) % DAY
        task_start = math.ceil((event_start+(duration if origin != destination else 0))/cycle)*cycle
        task_end = math.floor((event_start+block_duration)/cycle)*cycle
        task = (not transition and task_start <= seconds < task_end
                and len(set(task_route)) > 1)
        task_progress = (seconds % cycle)/cycle if task else 1.
        walking = transition or task
        return dict(activity='Walking' if transition else row[1], destination_activity=row[1],
                    kind=row[2], from_kind=previous[2] if transition else row[2],
                    from_activity=previous[1] if transition else row[1],
                    progress=elapsed/duration if transition else task_progress,
                    walking=walking, task=task, transition=transition,
                    start=row[0]+stagger, end=(schedule[(index+1) % len(schedule)][0]+stagger) % DAY)

    def _phase_streams(self, archetype, seconds):
        """Collapse identical shifts without changing any individual schedule.

        During most of a day all 24 ordinary streams are in the same place and
        activity, so one contiguous ID interval suffices.  Guards retain three
        watches; staggered walkers retain whichever distinct streams they need.
        """
        key = archetype, seconds
        cached = self._phase_cache.get(key)
        if cached is not None:
            return cached
        phases = tuple(self._phase(archetype, residue, seconds) for residue in range(WHEEL))
        keys = tuple((p['activity'], p['destination_activity'], p['kind'],
                      p['from_kind'], p['from_activity'], p['progress'],
                      p['walking'], p['task']) for p in phases)
        step = next(d for d in (1, 2, 3, 4, 6, 8, 12, 24)
                    if all(keys[index] == keys[index % d] for index in range(WHEEL)))
        result = tuple((residue, step, phases[residue]) for residue in range(step))
        if len(self._phase_cache) >= 512:
            self._phase_cache.clear()
        self._phase_cache[key] = result
        return result

    def routine(self, serial):
        """A complete repeating day, with actual destinations and walk routes."""
        cohort = self._cohort(serial)
        if cohort is None:
            return ()
        archetype = _archetype(cohort, self.population.day)
        schedule = _normal_schedule(archetype, serial % WHEEL)
        stagger = (serial % WHEEL//3)*37
        rows = []
        for index, (start, activity, kind) in enumerate(schedule):
            stop = schedule[(index+1) % len(schedule)][0]
            if stop <= start:
                stop += DAY
            previous = schedule[index-1]
            origin = self._location(previous[2], cohort.job, serial, cohort.status, previous[1])
            destination = self._location(kind, cohort.job, serial, cohort.status, activity)
            rows.append(dict(start=start+stagger, end=stop+stagger,
                             activity=activity, place=self._place(kind, cohort.job, cohort.status),
                             coord=destination, origin=origin, destination=destination,
                             walking_seconds=(2*60 if previous[2] == kind == 'home' else 12*60)
                             if origin != destination else 0,
                             route=tuple(self.layout.route(origin, destination)),
                             task_route=self._task_route(kind, cohort.job, serial, cohort.status, activity)))
        return tuple(rows)

    def resident_state(self, serial, seconds):
        """Resolve one living resident without creating anyone else."""
        seconds = self._seconds(seconds)
        cohort = self._cohort(serial)
        if cohort is None:
            return None
        person = self.population.resident(serial)
        state = dict(person)
        home = self._location('home', cohort.job, serial, cohort.status, 'Sleeping')
        work = self._location('work', cohort.job, serial, cohort.status)
        state.update(identity=person, home=home, work=work, home_coord=home, work_coord=work,
                     home_entrance=tuple(self.layout.home(serial, cohort.status)),
                     work_entrance=tuple(self.layout.worksite(cohort.job, serial, cohort.status)))
        assignment = next((row for first, end, row in self._active(seconds)
                           if first <= serial < end), None)
        if assignment:
            coord = assignment['coord']
            state.update(activity=assignment['activity'], place=assignment['place'], coord=coord,
                         walking=assignment['walking'], outside=coord is None, assignment=assignment['assignment_id'],
                         origin=assignment['origin'],destination=assignment['destination'],
                         route=assignment['route'],progress=assignment['progress'])
            state['from'],state['to'] = assignment['origin'],assignment['destination']
            return state
        phase = self._phase(_archetype(cohort, self.population.day), serial % WHEEL, seconds)
        coord, origin, destination = self._position(cohort.job, cohort.status, serial, phase)
        route = self._motion_route(cohort.job, cohort.status, serial, phase)
        walking = phase['walking'] and len(set(route)) > 1
        activity = phase['destination_activity'] if phase['task'] or not walking else phase['activity']
        state.update(activity=activity,
                     place=self._place(phase['kind'], cohort.job, cohort.status), coord=coord,
                     walking=walking, outside=False, assignment=None, origin=origin,
                     destination=destination, progress=phase['progress'] if walking else 1.0,
                     route=route if walking else (), moving=walking,
                     motion='task' if phase['task'] else 'commute' if walking else None,
                     exact_coord=self._route_position(route, phase['progress']) if walking else coord)
        state['from'], state['to'] = origin, destination
        return state

    def _position(self, job, status, serial, phase):
        destination = self._location(phase['kind'], job, serial, status, phase['destination_activity'])
        origin = self._location(phase['from_kind'], job, serial, status, phase['from_activity'])
        route = self._motion_route(job, status, serial, phase)
        if phase['walking'] and len(set(route)) > 1:
            position = self._route_position(route, phase['progress'])
            coord = tuple(int(round(value)) for value in position)
        else:
            coord = destination
        return coord, origin, destination

    def _motion_route(self, job, status, serial, phase):
        if not phase['walking']:
            return ()
        # Staggered commuters follow the same physical route at different
        # progress values.  Reusing its topology avoids rebuilding furnished
        # interior paths for every one of the 24 time streams.
        key = (job, status, serial, phase['task'], phase['from_kind'], phase['kind'],
               phase['from_activity'], phase['destination_activity'])
        route = self._route_cache.get(key)
        if route is None:
            if phase['task']:
                route = self._task_route(phase['kind'], job, serial, status, phase['destination_activity'])
            else:
                origin = self._location(phase['from_kind'], job, serial, status, phase['from_activity'])
                destination = self._location(phase['kind'], job, serial, status, phase['destination_activity'])
                route = tuple(self.layout.route(origin, destination))
            if len(self._route_cache) >= 8192:
                self._route_cache.clear()
            self._route_cache[key] = route
        return route

    def summary(self, seconds):
        """Exact counts, including households, walkers and real absences."""
        seconds = self._seconds(seconds)
        self._refresh()
        if self._summary_cache and self._summary_cache[0] == seconds:
            return self._summary_cache[1]
        activities, places = Counter(), Counter()
        outside = walking = 0
        active = self._active(seconds)
        for archetype, spans in self._groups:
            job, status = archetype[:2]
            for residue, step, phase in self._phase_streams(archetype, seconds):
                count = sum(_count(a, b, residue, step) for first, end in spans
                            for a, b in self._subtract(first, end, active))
                if not count:
                    continue
                activities[phase['activity']] += count
                places[self._place(phase['kind'], job, status)] += count
                walking += count if phase['walking'] else 0
        for first, end, row in active:
            count = sum(max(0, min(end, c.first+c.count)-max(first, c.first)) for c in self._cohorts)
            activities[row['activity']] += count
            places[row['place']] += count
            outside += count if row['coord'] is None else 0
            walking += count if row['walking'] else 0
        result = dict(total=self.population.total, inside=self.population.total-outside,
                      outside=outside, walking=walking, activities=dict(activities),
                      places=dict(places), revision=self.population.revision, seconds=seconds)
        self._summary_cache = seconds, result
        return result

    def _kind_bounds(self, kind, job, status, first, end):
        # All 24 schedule streams cover the same small block of household IDs.
        # Reuse one conservative topology bound instead of decoding Morton bits
        # separately for every shift and every age/job cohort.
        first = first//WHEEL*WHEEL
        end = (end+WHEEL-1)//WHEEL*WHEEL
        role = {'market': 'Market Place', 'meal': 'Local Inn',
                'school': 'Academy student', 'leisure': 'Clan Hall'}.get(kind, job)
        key = 'home' if kind == 'home' else role, status, first, end
        cached = self._bounds_cache.get(key)
        if cached is not None:
            return cached
        if kind == 'home':
            bounds = self.layout.home_bounds(first, end, status)
        else:
            bounds = self.layout.work_bounds(role, first, end, status)
        # Address ranks refer to door anchors.  Every interior/working path is
        # contained in its 12 by 24 plot, so this also encloses the route to it.
        if bounds is not None:
            bounds = bounds[0]-16, bounds[1]-24, bounds[2]+16, bounds[3]+24
        if len(self._bounds_cache) >= 65_536:
            self._bounds_cache.clear()
        self._bounds_cache[key] = bounds
        return bounds

    def _position_bounds(self, job, status, first, end, phase):
        destination = self._kind_bounds(phase['kind'], job, status, first, end)
        if not phase['walking']:
            return destination
        origin = self._kind_bounds(phase['from_kind'], job, status, first, end)
        bounds = _union(origin, destination)
        # Layout routes use an axis-aligned corner inside the two endpoint
        # boxes; no invisible central spine draws distant residents here.
        return bounds

    def _spatial_counter(self, job, status, phase):
        """Layout's exact Morton rectangle rank, when this phase supports it."""
        key = (job, status, phase['kind'], phase['from_kind'], phase['from_activity'],
               phase['destination_activity'], phase['progress'], phase['walking'], phase['task'])
        if key not in self._spatial_counters:
            self._spatial_counters[key] = self._build_spatial_counter(job, status, phase)
        return self._spatial_counters[key]

    def _build_spatial_counter(self, job, status, phase):
        # The same addressed neighborhood pattern applies to beds, desks and
        # moving work tasks.  Ranking whole neighborhoods once is considerably
        # cheaper than six separate masked household ranks for every bed/bin.
        neighborhood_counter = self._walking_counter(job, status, phase)
        if neighborhood_counter is not None:
            return neighborhood_counter
        if phase['walking']:
            return None
        kind = phase['kind']
        role = {'market': 'Market Place', 'meal': 'Local Inn',
                'school': 'Academy student', 'leisure': 'Clan Hall'}.get(kind, job)
        method = getattr(self.layout, 'count_home' if kind == 'home' else 'count_work', None)
        if method is None:
            return None
        offsets = []
        for serial in range(WHEEL):
            anchor = (self.layout.home(serial, status) if kind == 'home'
                      else self.layout.worksite(role, serial, status))
            point = self._location(kind, job, serial, status, phase['destination_activity'])
            offsets.append((point[0]-anchor[0], point[1]-anchor[1]))
        period = next(d for d in (1, 2, 3, 4, 6, 8, 12, 24)
                      if all(value == offsets[index % d] for index, value in enumerate(offsets)))

        def count(first, end, bounds, step, residue):
            stride = math.lcm(step, period)
            total = 0
            for pattern in range(residue % step, stride, step):
                dr, dc = offsets[pattern % period]
                shifted = bounds[0]-dr, bounds[1]-dc, bounds[2]-dr, bounds[3]-dc
                if kind == 'home':
                    total += method(first, end, shifted, status, step=stride, residue=pattern)
                else:
                    total += method(role, first, end, shifted, status, step=stride, residue=pattern)
            return total
        return count

    def _walking_counter(self, job, status, phase):
        """Count exact lane positions using one repeating neighborhood pattern.

        The address scheme repeats after 192 resident IDs, translated to the
        next Morton neighborhood.  Even while everyone walks, only those local
        offsets and rectangle ranks are needed; no boundary scan across homes.
        Central officeholders are a handful of real IDs and use normal paths.
        """
        if job in BY_ROLE:
            return None
        period = getattr(self.layout, 'address_period', None)
        pitch = getattr(self.layout, 'neighborhood_pitch', None)
        if not period or not pitch:
            return None
        from village_layout import count_morton_rectangle, _morton_squares, _encode
        origin_method = getattr(self.layout, 'neighborhood_origin', None)
        rank_method = getattr(self.layout, 'count_neighborhoods', None)
        key = (job, status, phase['from_kind'], phase['kind'], phase['from_activity'],
               phase['destination_activity'], phase['progress'], phase['task'])
        offsets = self._motion_cache.get(key)
        if offsets is None:
            # A representative status may have no occupied house in the first
            # neighborhood.  Its absent house has no physical floor plan, so
            # using those IDs would omit interior obstacles from real walks in
            # later neighborhoods.  Reuse a living, identically addressed ID
            # for each local pattern, without materializing any identities.
            representatives = self._pattern_residents.get((status, period))
            if representatives is None:
                representatives = []
                spans = tuple((c.first, c.first+c.count) for c in self._cohorts if c.status == status)
                for pattern in range(period):
                    representative = next((start for first, end in spans
                                           if (start := _first(first, pattern, period)) < end), pattern)
                    representatives.append(representative)
                representatives = tuple(representatives)
                self._pattern_residents[status, period] = representatives
            base = origin_method(0) if origin_method else (0, 0)
            normalized = []
            for serial in representatives:
                point = self._position(job, status, serial, phase)[0]
                if origin_method:
                    origin = origin_method(serial//period)
                    point = point[0]-origin[0]+base[0], point[1]-origin[1]+base[1]
                normalized.append(point)
            offsets = tuple(normalized)
            if len(self._motion_cache) >= 512:
                self._motion_cache.clear()
            self._motion_cache[key] = offsets
        grouped_cache = {}
        rectangle_cache = {}
        edge_bounds = (min(point[0] for point in offsets), min(point[1] for point in offsets),
                       max(point[0] for point in offsets)+1, max(point[1] for point in offsets)+1)
        translation_cache = {}
        coverage_cache = self._coverage_cache

        def coverage(first, end):
            """Small, disjoint-quarter cover of the addressed neighborhood set.

            A single enclosing rectangle spans the empty center between the
            four folded quarters, even for a tiny distant cohort.  Splitting
            its Morton squares by axis parity keeps query work proportional to
            occupied screen bins, rather than the distance from the center.
            """
            first_block, end_block = first//period, (end+period-1)//period
            key = first_block, end_block
            cached = coverage_cache.get(key)
            if cached is not None:
                return cached
            boxes = []
            folded = getattr(self.layout, 'layout_version', 1) == 2
            for raw_row, raw_col, side in _morton_squares(first_block, end_block):
                for rp in ((0, 1) if folded else (None,)):
                    a = raw_row if rp is None else raw_row+(rp-raw_row) % 2
                    b = raw_row+side-1
                    if rp is not None:
                        b -= (b-rp) % 2
                    if a > b:
                        continue
                    for cp in ((0, 1) if folded else (None,)):
                        c = raw_col if cp is None else raw_col+(cp-raw_col) % 2
                        d = raw_col+side-1
                        if cp is not None:
                            d -= (d-cp) % 2
                        if c > d:
                            continue
                        origins = (origin_method(_encode(a, c)), origin_method(_encode(b, d)))
                        # Every ordinary home/work walk stays inside its local
                        # neighborhood.  This conservative cover is shared by
                        # all jobs and 24 shifts in the same demographic span.
                        boxes.append((min(p[0] for p in origins), min(p[1] for p in origins),
                                      max(p[0] for p in origins)+pitch[0],
                                      max(p[1] for p in origins)+pitch[1]))
            result = tuple(boxes)
            if len(coverage_cache) >= 2048:
                coverage_cache.clear()
            coverage_cache[key] = result
            return result

        def translated_offset(index):
            cached = translation_cache.get(index)
            if cached is not None:
                return cached
            if origin_method:
                base = origin_method(0)
                origin = origin_method(index)
                result = origin[0]-base[0], origin[1]-base[1]
            else:
                row = col = bit = 0
                value = index
                while value:
                    col |= (value & 1) << bit
                    row |= ((value >> 1) & 1) << bit
                    value >>= 2
                    bit += 1
                result = row*pitch[0], col*pitch[1]
            if len(translation_cache) >= 4096:
                translation_cache.clear()
            translation_cache[index] = result
            return result

        def canonical_neighborhood_box(bounds):
            """Same origin set, with a shared key for subcell-shifted boxes.

            Whole-neighborhood origins occupy two regular axis lattices around
            the civic reservation.  Quantizing their *exclusive query edges*
            merges equivalent rectangles; it never estimates resident counts.
            """
            if getattr(self.layout, 'layout_version', 1) != 2:
                base = origin_method(0)
                return tuple(base[index % 2]+math.ceil((value-base[index % 2])/pitch[index % 2])*pitch[index % 2]
                             for index, value in enumerate(bounds))
            result = []
            for low, high, core, spacing in ((bounds[0], bounds[2], 144, pitch[0]),
                                              (bounds[1], bounds[3], 240, pitch[1])):
                negative = (math.ceil(low/spacing)*spacing, min(0, math.ceil(high/spacing)*spacing))
                positive = (core+max(0, math.ceil((low-core)/spacing))*spacing,
                            core+max(0, math.ceil((high-core)/spacing))*spacing)
                parts = [part for part in (negative, positive) if part[0] < part[1]]
                if not parts:
                    return None
                result.append((min(part[0] for part in parts), max(part[1] for part in parts)))
            return result[0][0], result[1][0], result[0][1], result[1][1]

        def count(first, end, bounds, step, residue):
            if end <= first:
                return 0
            groups = grouped_cache.get((step, residue))
            if groups is None:
                rows = defaultdict(list)
                for pattern in range(residue % step, period, step):
                    rows[offsets[pattern]].append(pattern)
                groups = tuple((coord, tuple(patterns)) for coord, patterns in rows.items())
                grouped_cache[step, residue] = groups
            whole_first, whole_end = (first+period-1)//period, end//period
            total = 0
            if whole_first < whole_end:
                rectangle_key = bounds, step, residue
                rectangles = rectangle_cache.get(rectangle_key)
                if rectangles is None:
                    rectangles = Counter()
                    for coord, patterns in groups:
                        if rank_method:
                            base = origin_method(0)
                            local = (bounds[0]-coord[0]+base[0], bounds[1]-coord[1]+base[1],
                                     bounds[2]-coord[0]+base[0], bounds[3]-coord[1]+base[1])
                            local = canonical_neighborhood_box(local)
                            if local is None:
                                continue
                        else:
                            local = (math.ceil((bounds[0]-coord[0])/pitch[0]),
                                     math.ceil((bounds[1]-coord[1])/pitch[1]),
                                     math.ceil((bounds[2]-coord[0])/pitch[0]),
                                     math.ceil((bounds[3]-coord[1])/pitch[1]))
                        if local[0] < local[2] and local[1] < local[3]:
                            rectangles[local] += len(patterns)
                    rectangles = tuple(rectangles.items())
                    if len(rectangle_cache) >= 2048:
                        rectangle_cache.clear()
                    rectangle_cache[rectangle_key] = rectangles
                # At a distant zoom many lane offsets clip the same set of
                # complete neighborhoods.  Count that rectangle once, with its
                # exact number of local residents as an integer weight.
                total += sum(weight*(rank_method(whole_first, whole_end, local) if rank_method
                                     else count_morton_rectangle(whole_first, whole_end, local))
                             for local, weight in rectangles)
            # At most two incomplete neighborhoods, regardless of population.
            edges = {first//period, (end-1)//period}
            for block in edges:
                if whole_first <= block < whole_end:
                    continue
                dr, dc = translated_offset(block)
                edge_box = (edge_bounds[0]+dr, edge_bounds[1]+dc,
                            edge_bounds[2]+dr, edge_bounds[3]+dc)
                if not _intersects(edge_box, bounds):
                    continue
                if _contains(bounds, edge_box):
                    total += _count(max(first, block*period), min(end, (block+1)*period), residue, step)
                    continue
                for coord, patterns in groups:
                    if _inside((coord[0]+dr, coord[1]+dc), bounds):
                        total += sum(first <= block*period+pattern < end for pattern in patterns)
            return total
        if origin_method:
            count.coverage = coverage
        return count

    @staticmethod
    def _first_spatial(counter, first, end, bounds, step, residue):
        """First matching real ID, selected by interval rank, not a scan."""
        low, high = first, end-1
        while low < high:
            middle = (low+high)//2
            if counter(first, middle+1, bounds, step, residue):
                high = middle
            else:
                low = middle+1
        return low

    def _streams(self, seconds):
        if self._counter_time != seconds:
            self._spatial_counters.clear()
            self._counter_time = seconds
        active = self._active(seconds)
        for archetype, spans in self._groups:
            job, status = archetype[:2]
            for residue, step, phase in self._phase_streams(archetype, seconds):
                for first, end in spans:
                    for a, b in self._subtract(first, end, active):
                        start = _first(a, residue, step)
                        if start < b:
                            yield start, b, residue, step, job, status, phase, None
        for a, b, row in active:
            for cohort in self._cohorts:
                first, end = max(a, cohort.first), min(b, cohort.first+cohort.count)
                if first < end:
                    yield first, end, None, 1, cohort.job, cohort.status, None, row

    @staticmethod
    def _grid(bounds, width, height, limit):
        rows, cols = bounds[2]-bounds[0], bounds[3]-bounds[1]
        if rows <= 0 or cols <= 0:
            raise ValueError('Spatial bounds must have positive height and width.')
        if type(limit) is not int or limit < 1:
            raise ValueError('Spatial query limit must be a positive integer.')
        if width is None:
            width = min(int(math.ceil(cols)), max(1, int(math.sqrt(limit*cols/rows))))
        if height is None:
            height = min(int(math.ceil(rows)), max(1, limit//max(1, int(width))))
        if int(width) < 1 or int(height) < 1:
            raise ValueError('Spatial grid must be positive.')
        width, height = int(width), int(height)
        # Keep every visible person by merging bins, rather than truncating
        # people/occupancy entries when the requested display is crowded.
        if width*height > limit:
            factor = math.sqrt(width*height/limit)
            width, height = max(1, int(width/factor)), max(1, int(height/factor))
            if width*height > limit:
                if width >= height:
                    width = max(1, limit//height)
                else:
                    height = max(1, limit//width)
        return width, height

    def query(self, bounds, seconds, *, limit=2048, width=None, height=None, checkpoint=None):
        """Exact visible occupancy, merged into at most ``limit`` spatial bins.

        Coordinates and bounds are ``(row,col)`` and ``(r0,c0,r1,c1)``.  Entries
        contain a representative *real* position/IDs and the complete bin count;
        ``residents_in(entry['bounds'], ...)`` pages all people in that bin.
        ``hidden`` includes people elsewhere on the local map; ``outside`` means
        a real mission/caravan absence.  Neither is silently dropped.
        """
        seconds = self._seconds(seconds)
        self._refresh()
        bounds = tuple(float(value) for value in bounds)
        if len(bounds) != 4 or not all(math.isfinite(value) for value in bounds):
            raise ValueError('Invalid spatial bounds.')
        width, height = self._grid(bounds, width, height, limit)
        token = bounds, seconds, limit, width, height, self._token
        if self._query_cache and self._query_cache[0] == token:
            return self._query_cache[1]
        r0, c0, r1, c1 = bounds
        row_scale, col_scale = height/(r1-r0), width/(c1-c0)
        bins = {}
        visited = 0

        def bin_key(coord):
            return min(height-1, max(0, int((coord[0]-r0)*row_scale))), min(width-1, max(0, int((coord[1]-c0)*col_scale)))

        def add(coord, count, first, activity, place, walking, phase=None, job=None, status=None):
            key = bin_key(coord)
            if key not in bins:
                by, bx = key
                bins[key] = dict(coord=coord, count=0, activities=Counter(), places=Counter(),
                                 serials=[], walking=0, bin=key,
                                 bounds=(r0+by/row_scale, c0+bx/col_scale,
                                         r0+(by+1)/row_scale, c0+(bx+1)/col_scale))
                row = bins[key]
                row['exact_coord'], row['route'], row['progress'], row['motion'] = coord, (), 1., None
                if phase is not None and first is not None and walking:
                    route = self._motion_route(job, status, first, phase)
                    exact = self._route_position(route, phase['progress'])
                    # Counts use exact addressed cells.  The unrounded path is
                    # safe for drawing only while it remains in that same bin.
                    if _inside(exact, row['bounds']):
                        row['exact_coord'] = exact
                    row['route'], row['progress'] = route, phase['progress']
                    row['motion'] = 'task' if phase['task'] else 'commute'
            row = bins[key]
            row['count'] += count
            row['activities'][activity] += count
            row['places'][place] += count
            row['walking'] += count if walking else 0
            if first is not None and len(row['serials']) < 3 and first not in row['serials']:
                row['serials'].append(first)

        for first, end, residue, step, job, status, phase, assignment in self._streams(seconds):
            if checkpoint:
                checkpoint()
            if assignment:
                coord = assignment['coord']
                if _inside(coord, bounds):
                    add(coord, end-first, first, assignment['activity'], assignment['place'], assignment['walking'])
                continue
            activity, place = phase['activity'], self._place(phase['kind'], job, status)
            initial_box = self._position_bounds(job, status, first, end, phase)
            if not _intersects(bounds, initial_box):
                visited += 1
                continue
            counter = self._spatial_counter(job, status, phase)
            if counter:
                visited += 1
                coverage = getattr(counter, 'coverage', None)
                boxes = coverage(first, end) if coverage else (initial_box,)
                candidates = set()
                for box in boxes:
                    if not _intersects(bounds, box):
                        continue
                    low_key = bin_key((box[0], box[1]))
                    high_key = bin_key((math.nextafter(box[2], -math.inf), math.nextafter(box[3], -math.inf)))
                    candidates.update((by, bx) for by in range(low_key[0], high_key[0]+1)
                                      for bx in range(low_key[1], high_key[1]+1))
                for by, bx in sorted(candidates):
                    if checkpoint:
                        checkpoint()
                    clipped = (r0+by/row_scale, c0+bx/col_scale,
                               r0+(by+1)/row_scale, c0+(bx+1)/col_scale)
                    count = counter(first, end, clipped, step, residue)
                    if not count:
                        continue
                    previous = bins.get((by, bx))
                    if previous:
                        representative, coord = None, previous['coord']
                    else:
                        representative = self._first_spatial(counter, first, end, clipped, step, residue)
                        coord = self._position(job, status, representative, phase)[0]
                    add(coord, count, representative, activity, place, phase['walking'], phase, job, status)
                continue
            stack = [(first, _count(first, end, residue, step))]
            while stack:
                if checkpoint:
                    checkpoint()
                start, count = stack.pop()
                if count <= 0:
                    continue
                visited += 1
                stop = start+(count-1)*step+1
                box = self._position_bounds(job, status, start, stop, phase)
                if not _intersects(bounds, box):
                    continue
                if count == 1:
                    coord, origin, destination = self._position(job, status, start, phase)
                    if _inside(coord, bounds):
                        moving = phase['walking'] and origin != destination
                        add(coord, 1, start, activity if moving else phase['destination_activity'],
                            place, moving, phase, job, status)
                    continue
                # Conservative boxes include their final integer position via
                # exclusive upper edges, so nextafter avoids crossing a bin.
                low_key = bin_key((box[0], box[1]))
                high_key = bin_key((math.nextafter(box[2], -math.inf), math.nextafter(box[3], -math.inf)))
                if _contains(bounds, box) and low_key == high_key:
                    coord, origin, destination = self._position(job, status, start, phase)
                    moving = phase['walking'] and origin != destination
                    add(coord, count, start, activity if moving else phase['destination_activity'],
                        place, moving, phase, job, status)
                else:
                    half = count//2
                    stack.append((start+half*step, count-half))
                    stack.append((start, half))
        occupancy = []
        for key in sorted(bins):
            row = bins[key]
            row['activities'], row['places'] = dict(row['activities']), dict(row['places'])
            row['activity'] = max(row['activities'], key=row['activities'].get)
            row['place'] = max(row['places'], key=row['places'].get)
            row['serials'] = tuple(row['serials'])
            occupancy.append(row)
        summary = self.summary(seconds)
        visible = sum(row['count'] for row in occupancy)
        result = dict(occupancy=tuple(occupancy), visible=visible, represented=visible,
                      total=summary['total'], outside=summary['outside'],
                      hidden=summary['inside']-visible, bounds=bounds,
                      width=width, height=height, seconds=seconds,
                      revision=self.population.revision, nodes=visited)
        self._query_cache = token, result
        return result

    def residents_at(self, coord, seconds, *, offset=0, limit=50, checkpoint=None):
        row, col = coord
        return self.residents_in((row, col, row+1, col+1), seconds, offset=offset, limit=limit, checkpoint=checkpoint)

    def residents_in(self, bounds, seconds, *, offset=0, limit=50, checkpoint=None):
        """Exact, serial-sorted resident pages for a tile or aggregate bin."""
        if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 200:
            raise ValueError('Invalid resident page.')
        seconds = self._seconds(seconds)
        self._refresh()
        bounds = tuple(float(value) for value in bounds)
        self._grid(bounds, 1, 1, 1)
        accepted = []
        spatial = []
        for first, end, residue, step, job, status, phase, assignment in self._streams(seconds):
            if checkpoint:
                checkpoint()
            if assignment:
                if _inside(assignment['coord'], bounds):
                    accepted.append((first, end-first, 1))
                continue
            initial_box = self._position_bounds(job, status, first, end, phase)
            if not _intersects(bounds, initial_box):
                continue
            counter = self._spatial_counter(job, status, phase)
            if counter:
                box = initial_box
                count = _count(first, end, residue, step)
                if _contains(bounds, box):
                    accepted.append((first, count, step))
                else:
                    count = counter(first, end, bounds, step, residue)
                    if count:
                        spatial.append((first, end, step, residue, counter, count))
                continue
            stack = [(first, _count(first, end, residue, step))]
            while stack:
                if checkpoint:
                    checkpoint()
                start, count = stack.pop()
                if not count:
                    continue
                stop = start+(count-1)*step+1
                box = self._position_bounds(job, status, start, stop, phase)
                if not _intersects(bounds, box):
                    continue
                if _contains(bounds, box):
                    accepted.append((start, count, step))
                elif count == 1:
                    if _inside(self._position(job, status, start, phase)[0], bounds):
                        accepted.append((start, 1, step))
                else:
                    half = count//2
                    stack.append((start+half*step, count-half))
                    stack.append((start, half))
        total = sum(count for _, count, _ in accepted)+sum(row[5] for row in spatial)
        # Rank selection in disjoint arithmetic intervals avoids iterating a
        # billion preceding IDs when a caller opens a late page.
        def preceding(serial):
            return (sum(min(count, max(0, (serial-first+step-1)//step)) for first, count, step in accepted)
                    + sum(counter(first, min(end, serial), bounds, step, residue)
                          for first, end, step, residue, counter, _ in spatial if serial > first))
        residents = []
        if offset < total:
            starts = [row[0] for row in accepted]+[row[0] for row in spatial]
            ends = [first+(count-1)*step for first, count, step in accepted]+[row[1]-1 for row in spatial]
            low, high = min(starts), max(ends)
            while low < high:
                middle = (low+high)//2
                if preceding(middle+1) > offset:
                    high = middle
                else:
                    low = middle+1
            generators = [range(first+max(0, (low-first+step-1)//step)*step,
                                first+count*step, step) for first, count, step in accepted]
            def matching_ids(first, end, step, residue, counter):
                cursor = max(first, low)
                while cursor < end and counter(cursor, end, bounds, step, residue):
                    serial = self._first_spatial(counter, cursor, end, bounds, step, residue)
                    yield serial
                    cursor = serial+1
            generators.extend(matching_ids(first, end, step, residue, counter)
                              for first, end, step, residue, counter, _ in spatial)
            for serial in merge(*generators):
                residents.append(self.resident_state(serial, seconds))
                if len(residents) >= limit:
                    break
        return dict(total=total, offset=offset, limit=limit, residents=tuple(residents),
                    bounds=bounds, seconds=seconds, revision=self.population.revision)
