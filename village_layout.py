"""Stable, lazily generated settlement geography in local five-metre cells.

The world-map coordinate never changes.  This is a separate, derived interior:
homes are addressed by resident ID, not allocated or saved as Python objects.
Even a billion residents therefore cost only the cells the camera requests.
"""
from dataclasses import dataclass
from bisect import bisect_left, bisect_right
from functools import lru_cache
from collections import deque
from math import hypot
import hashlib
from math import ceil, gcd


PLACES = ('Clan Hall', 'Clan Academy', 'Clan Treasury', 'Guard Barracks',
          'Market Place', 'Caravan Hall', 'Local Inn', 'Workplace',
          'Mission Board', 'Info')
STATUSES = ('Clansman', 'Enslaved')
OFFICE_PLACES = {'Clan head': 'Clan Hall', 'Academy elder': 'Clan Academy',
                'Treasury steward': 'Clan Treasury', 'Guard captain': 'Guard Barracks',
                'Caravan merchant': 'Caravan Hall'}
HOME_ROW, HOME_COL = 144, 24
LOT_H, LOT_W, BLOCK = 12, 24, 9
HOUSEHOLD = 6

# The ground layer contains buildings and furnishings only.  Residents are drawn
# by the view's independent marker layer, never baked into these floor plans.
# Every compound fits between permanent lanes, including its front entrance.
_COMPOUNDS = {
    'Clan Hall': (
        '+--------------------+', '| /^^^^^^\\  /^^^^^^\\ |',
        '| |HALL  |  |SHRINE| |', '| +--++--+  +--++--+ |',
        '| :  ::  :  :  ::  : |', '| [] ::  o  :  :: [] |',
        '| :  +----------+  : |', '| :  |COUNCIL   |  : |',
        '| :  +----++----+  : |', '+---------++---------+'),
    'Clan Academy': (
        '+--------------------+', '| /^^^^^^\\ /^^^^^^\\ |',
        '| |LESSON| |LESSON| |', '| +--++--+ +--++--+ |',
        '| :   :     :    :  |', '| :  x x x x x   :  |',
        '| :  x TRAIN x   :  |', '| [] x x x x x []:  |',
        '| :  :  o  :    :   |', '+---------++---------+'),
    'Clan Treasury': (
        '+####################+', '# /^^^^^^^^^^^^^^^^\\#',
        '# |STORE | VAULT    |#', '# |[==]  | [==] [==]|#',
        '# +--++--+----++----+#', '# :  ::       ::   :#',
        '# [] :: [==]  :: [] #', '# :  +---------+   :#',
        '# :  | STEWARD |   :#', '+#########++#########+'),
    'Guard Barracks': (
        '+--------------------+', '| /^^^^^^\\ /^^^^^^\\ |',
        '| |======| |======| |', '| +--++--+ +--++--+ |',
        '| :   :     :    :  |', '| x x :  [] : x x   |',
        '| x x : YARD: x x   |', '| x x :  [] : x x   |',
        '| :   :     :    :  |', '+---------++---------+'),
    'Market Place': (
        '+--------------------+', '| /^\\  /^\\  /^\\  /^\\ |',
        '| [==] [==] [==] [==]|', '| :    :    :    :   |',
        '| :  []  ::  []  :   |', '| :      ::      :   |',
        '| [==] : o : [==]    |', '| /^^\\ :   : /^^^^\\ |',
        '| :    :   :     :   |', '+---------++---------+'),
    'Caravan Hall': (
        '+--------------------+', '| /^^^^^^\\ /^^^^^^\\ |',
        '| |STORE | |STABLE| |', '| +--++--+ +--++--+ |',
        '| : [==] :  U U  :  |', '| :      :       :  |',
        '| : O--O : O--O  :  |', '| : |==| : |==|  :  |',
        '| : O--O : O--O  :  |', '+---------++---------+'),
    'Local Inn': (
        '+--------------------+', '| /^^^^^^^^^^^^^^^^\\|',
        '| |==|==| INN |==|==||', '| +--+--+--++--+--+--|',
        '| : [] []  :: [] [] :|', '| :        ::      :|',
        '| : o []   :: [] o :|', '| :    /^^^^^^\\   :|',
        '| :    |KITCHEN|   :|', '+---------++---------+'),
    'Workplace': (
        '+--------------------+', '| /^^^^^^\\ /^^^^^^\\ |',
        '| |FORGE | |CRAFT | |', '| +--++--+ +--++--+ |',
        '| :  []  :  []   :  |', '| :  ##  :  ==   :  |',
        '| :      :       :  |', '| [==] /^^^^^^^^\\  |',
        '| :    | MATERIAL | :|', '+---------++---------+'),
    'Mission Board': (
        '+--------------------+', '| /^^^^^^^^^^^^^^^^\\|',
        '| | MISSION OFFICE ||', '| +-------++-------+|',
        '| : [] [] :: [] [] :|', '| :       ::       :|',
        '| :  +---------+   :|', '| :  | ! ! ! ! |   :|',
        '| :  +---------+   :|', '+---------++---------+'),
    'Info': (
        '+--------------------+', '| /^^^^^^^^^^^^^^^^\\|',
        '| |    REGISTRY    ||', '| +-------++-------+|',
        '| : [==]  :: [==]  :|', '| :       ::       :|',
        '| :  +---------+   :|', '| :  | RECORDS |   :|',
        '| :  +---------+   :|', '+---------++---------+'),
}


@dataclass(frozen=True, slots=True)
class Site:
    name: str
    kind: str
    bounds: tuple
    entrance: tuple
    place: str = ''
    color: str = '#b6b39b'

    @property
    def center(self):
        r0, c0, r1, c1 = self.bounds
        return ((r0+r1-1)//2, (c0+c1-1)//2)

    def contains(self, coord):
        r, c = coord
        r0, c0, r1, c1 = self.bounds
        return r0 <= r < r1 and c0 <= c < c1


def _decode(value):
    row = col = bit = 0
    while value:
        col |= (value & 1) << bit
        row |= ((value >> 1) & 1) << bit
        value >>= 2
        bit += 1
    return row, col


def _encode(row, col):
    result = bit = 0
    while row or col:
        result |= (col & 1) << (2*bit)
        result |= (row & 1) << (2*bit+1)
        row >>= 1
        col >>= 1
        bit += 1
    return result


def _morton_bounds(first, end):
    """Enclose a Morton interval using O(log n) aligned quadtree squares."""
    if end <= first:
        return None
    low_r = low_c = None
    high_r = high_c = 0
    while first < end:
        size, side = 1, 1
        while first % (size*4) == 0 and first+size*4 <= end:
            size *= 4
            side *= 2
        r, c = _decode(first)
        low_r = r if low_r is None else min(low_r, r)
        low_c = c if low_c is None else min(low_c, c)
        high_r, high_c = max(high_r, r+side), max(high_c, c+side)
        first += size
    return low_r, low_c, high_r, high_c




def _congruent_count(first, end, modulus=1, residue=0):
    """Integers in [first,end) congruent to residue, including negative bounds."""
    if end <= first:
        return 0
    return (end-1-residue)//modulus-(first-1-residue)//modulus


@lru_cache(maxsize=2048)
def _morton_squares(first, end):
    """Bounded pure-geometry cache reused by adjacent visible crowd bins."""
    result = []
    while first < end:
        remaining = end-first
        if first:
            trailing_zeros = (first & -first).bit_length()-1
            exponent = min(trailing_zeros//2, (remaining.bit_length()-1)//2)
        else:
            exponent = (remaining.bit_length()-1)//2
        size, side = 1 << (2*exponent), 1 << exponent
        row, col = _decode(first)
        result.append((row, col, side))
        first += size
    return tuple(result)


def _count_morton_interval(first, end, bounds, low_bits=0, low_value=0):
    """Clip O(log n) complete Morton quadrants, with optional low-bit mask.

    A complete Morton quadrant contains every integer coordinate in its square;
    its rectangle intersection is an area, not a boundary traversal.  Fixed low
    Morton bits are independent row/column congruences inside that square.
    """
    first = max(0, first)
    if end <= first:
        return 0
    r0, c0, r1, c1 = (ceil(value) for value in bounds)
    if r1 <= r0 or c1 <= c0:
        return 0
    row_residue, col_residue = _decode(low_value)
    row_modulus, col_modulus = 1 << (low_bits//2), 1 << ((low_bits+1)//2)
    total = 0
    for row, col, side in _morton_squares(first, end):
        a, b, c, d = max(r0, row), max(c0, col), min(r1, row+side), min(c1, col+side)
        if a < c and b < d:
            total += (_congruent_count(a, c, row_modulus, row_residue)
                      * _congruent_count(b, d, col_modulus, col_residue))
    return total


def count_morton_rectangle(first, end, bounds):
    """Count Morton-addressed points in an exclusive (row,col) rectangle."""
    return _count_morton_interval(first, end, bounds)


class _LegacyVillageLayout:
    """An immutable address scheme; capacity growth never moves a home or office.

    Bounds and all coordinates use (row, column), with exclusive upper bounds.
    Each six consecutive resident IDs reserve a six-bed courtyard in each status
    district; living cohort membership determines occupancy, including holes left
    by deaths.  These are address groups, not invented genealogical families.
    Nine-by-nine plot neighborhoods contain 64 dwellings plus local services and
    productive land.  The service roads remain connected across neighborhoods.
    """
    metres_per_cell = 5
    address_period = 192
    neighborhood_pitch = (BLOCK*LOT_H, BLOCK*LOT_W)

    def __init__(self, seed, capacity, *, region='southern_border', city=False,
                 specialty='Wood path', residency=None):
        if type(capacity) is not int or capacity < 0:
            raise ValueError('Capacity must be a nonnegative integer.')
        self.seed = str(seed)
        self.capacity = capacity
        self.region = str(region)
        self.city = bool(city)
        self.specialty = str(specialty)
        self._residency = self._index_residency(residency)
        self._salt = int.from_bytes(hashlib.blake2b(self.seed.encode(), digest_size=8).digest(), 'little')
        self._region_key = self.region.lower().replace(' ', '_')
        self._households = (capacity+HOUSEHOLD-1)//HOUSEHOLD
        box = _morton_bounds(0, max(1, self._households*2))
        max_row, max_col = box[2]-1, box[3]-1
        self.height = max(276, HOME_ROW+(max_row//8+1)*BLOCK*LOT_H+36)
        self.width = max(276, HOME_COL+(max_col//8+1)*BLOCK*LOT_W+36)
        self.bounds = (0, 0, self.height, self.width)
        self.center = (71, 120)
        self.entry = (131, 120)
        self._office_positions = sorted(range(10), key=lambda index: self._mix(index+73))
        self.landmarks = tuple(self._office(index, place) for index, place in enumerate(PLACES))
        self.buildings = {site.place: site for site in self.landmarks}
        self._office_grid = {divmod(self._office_positions[index], 5): site
                             for index, site in enumerate(self.landmarks)}

    def _index_residency(self, residency):
        if residency is None:
            return None
        intervals = []
        for first, end, status in residency:
            if (type(first) is not int or type(end) is not int or status not in STATUSES
                    or not 0 <= first <= end <= self.capacity):
                raise ValueError('Residency must contain valid living resident intervals.')
            if first != end:
                intervals.append((first, end, status))
        intervals.sort()
        previous_end = 0
        merged = {status: [] for status in STATUSES}
        for first, end, status in intervals:
            if first < previous_end:
                raise ValueError('Living resident intervals cannot overlap.')
            previous_end = end
            ranges = merged[status]
            if ranges and ranges[-1][1] == first:
                ranges[-1] = ranges[-1][0], end
            else:
                ranges.append((first, end))
        return {status: (tuple(a for a, _ in ranges), tuple(b for _, b in ranges))
                for status, ranges in merged.items()}

    def _resident_spans(self, first, end, status):
        if self._residency is None:
            if first < end:
                yield first, end
            return
        starts, ends = self._residency[status]
        index = bisect_right(ends, first)
        while index < len(starts) and starts[index] < end:
            yield max(first, starts[index]), min(end, ends[index])
            index += 1

    def _occupied(self, first, end, status):
        if self._residency is None:
            return first < end
        starts, ends = self._residency[status]
        index = bisect_left(starts, end)-1
        return index >= 0 and ends[index] > first

    def _mix(self, number):
        number = (number ^ self._salt)*0x9E3779B97F4A7C15 & ((1 << 64)-1)
        number ^= number >> 30
        number = number*0xBF58476D1CE4E5B9 & ((1 << 64)-1)
        return number ^ (number >> 27)

    def _office(self, index, place):
        row, col = divmod(self._office_positions[index], 5)
        top, left = 36+row*36, 48+col*24
        name = {'Info': 'Village Registry', 'Workplace': 'Workshops',
                'Market Place': 'City Bazaar' if self.city else 'Market Place'}.get(place, place)
        colors = ('#d6b76d', '#91c9bb', '#d6b76d', '#bdced8', '#c5b39b')
        return Site(name, 'office', (top+1, left+1, top+11, left+23),
                    (top+11, left), place, colors[index % 5])

    def landmark(self, place):
        return self.buildings.get(place)

    @property
    def surroundings_bounds(self):
        """Finite useful countryside, independent of unbounded camera panning."""
        return 0, -204, max(348, self.height), max(216, self.width)

    def mission_anchor(self, kind, token):
        """Stable countryside destinations on the western public trail network.

        No future resident address can occupy a negative column.  A mission's
        existing identity, rather than generation order or population, chooses
        its location; reopening or growing the settlement cannot move the job.
        """
        digest = hashlib.blake2b(f'{self.seed}:{kind}:{token}'.encode(), digest_size=8).digest()
        value = int.from_bytes(digest, 'little')
        if kind == 'repair':
            return 131, -96-24*(value % 4)
        return 35+24*(value % 13), -72-24*((value//13) % 5)

    @staticmethod
    def _plot_index(value):
        return value//8*BLOCK+value % 8

    @staticmethod
    def _plot_origin(row, col):
        return HOME_ROW+row*LOT_H, HOME_COL+col*LOT_W

    def _home_plot(self, serial, status):
        if type(serial) is not int or serial < 0:
            raise ValueError('Resident serial must be a nonnegative integer.')
        if status not in STATUSES:
            raise ValueError('Unknown resident status.')
        r, c = _decode((serial//HOUSEHOLD)*2+(status == 'Enslaved'))
        return self._plot_index(r), self._plot_index(c)

    def home(self, serial, status='Clansman'):
        r, c = self._plot_origin(*self._home_plot(serial, status))
        return r+11, c

    home_coord = home

    def _home_site(self, plot_r, plot_c):
        if plot_r < 0 or plot_c < 0 or plot_r % BLOCK == 8 or plot_c % BLOCK == 8:
            return None
        r, c = plot_r//BLOCK*8+plot_r % BLOCK, plot_c//BLOCK*8+plot_c % BLOCK
        slot = _encode(r, c)
        household, status = slot//2, STATUSES[slot % 2]
        if household >= self._households:
            return None
        if not self._occupied(household*HOUSEHOLD,
                              min(self.capacity, (household+1)*HOUSEHOLD), status):
            return None
        top, left = self._plot_origin(plot_r, plot_c)
        name = ('Clan courtyard' if status == 'Clansman' else 'Bondservant quarters')+f' {household+1}'
        house_color = ('#bfae86', '#c6b395', '#ada487', '#c0b997')[self._mix(household) % 4]
        return Site(name, 'home' if status == 'Clansman' else 'quarters',
                    (top+2, left+3, top+10, left+21),
                    (top+11, left), color=house_color if status == 'Clansman' else '#9e9e8a')

    def housing_summary(self):
        """Exact physical housing totals in O(number of living cohorts).

        Six beds are constructed per occupied address; vacant/dead ID groups do
        not create ghost buildings.  Address previews without a residency index
        explicitly report an unknown population, rather than counting both
        possible statuses as two real people.
        """
        if self._residency is None:
            return {'assigned': False, 'population': None, 'occupants': None,
                    'dwellings': None, 'capacity': None, 'vacant_beds': None,
                    'beds_per_dwelling': HOUSEHOLD,
                    'reserved_addresses': self._households*len(STATUSES),
                    'statuses': {}}
        statuses = {}
        for status, (starts, ends) in self._residency.items():
            occupants = sum(b-a for a, b in zip(starts, ends))
            dwellings = 0
            previous_end = 0
            for a, b in zip(starts, ends):
                first_house, end_house = a//HOUSEHOLD, (b+HOUSEHOLD-1)//HOUSEHOLD
                dwellings += max(0, end_house-max(previous_end, first_house))
                previous_end = max(previous_end, end_house)
            capacity = dwellings*HOUSEHOLD
            statuses[status] = {'occupants': occupants, 'dwellings': dwellings,
                                'capacity': capacity, 'vacant_beds': capacity-occupants}
        population = sum(value['occupants'] for value in statuses.values())
        capacity = sum(value['capacity'] for value in statuses.values())
        return {'assigned': True, 'population': population, 'occupants': population,
                'dwellings': sum(value['dwellings'] for value in statuses.values()),
                'capacity': capacity, 'vacant_beds': capacity-population,
                'beds_per_dwelling': HOUSEHOLD, 'statuses': statuses}

    def housing_at(self, coord):
        """Inspect a real courtyard and all of its living ID spans, at any scale.

        The six returned bed coordinates are part of the generated floor plan.
        Empty beds remain empty; this does not create residents or family ties.
        """
        site = self.site_at(coord)
        if site is None or site.kind not in ('home', 'quarters'):
            return None
        pr = int((site.entrance[0]-HOME_ROW-11)//LOT_H)
        pc = int((site.entrance[1]-HOME_COL)//LOT_W)
        raw_r, raw_c = pr//BLOCK*8+pr % BLOCK, pc//BLOCK*8+pc % BLOCK
        slot = _encode(raw_r, raw_c)
        household, status = slot//2, STATUSES[slot % 2]
        first, end = household*HOUSEHOLD, min(self.capacity, (household+1)*HOUSEHOLD)
        spans = tuple(self._resident_spans(first, end, status)) if self._residency is not None else ()
        occupants = sum(b-a for a, b in spans) if self._residency is not None else None
        top, left, _, _ = site.bounds
        beds = tuple((top+row, left+col) for row in (2, 4) for col in (2, 8, 14))
        bed_residents = tuple(serial if self._residency is not None and serial < end
                              and self._occupied(serial, serial+1, status) else None
                              for serial in range(first, first+HOUSEHOLD))
        return {'name': site.name, 'status': status, 'address': household+1,
                'assigned': self._residency is not None, 'entrance': site.entrance,
                'capacity': HOUSEHOLD, 'occupants': occupants,
                'vacant_beds': HOUSEHOLD-occupants if occupants is not None else None,
                'serial_spans': spans, 'beds': beds, 'bed_residents': bed_residents}

    @staticmethod
    def _service(job):
        # Distributed branch schools, guard posts and markets prevent commuting
        # billions of people into one central office.  Officeholders remain central.
        if job in ('Child', 'Retired', 'Home', 'Sleep', 'Rest'):
            return None
        if job in ('Academy student', 'Clan Academy', 'Academy', 'School'):
            return 0, 'Neighborhood school', 'school', '#91c9bb'
        if job in ('Gu guard', 'Militia soldier', 'Guard Barracks', 'Training', 'Patrol'):
            return 1, 'Guard post and training yard', 'training', '#bdced8'
        if job in ('Artisan', 'Gu artisan', 'Workplace', 'Workshops'):
            return 2, 'Craft workshops', 'workshop', '#c6ad8c'
        if job in ('Servant', 'Local Inn', 'Inn', 'Meal', 'Meals'):
            return 3, 'Service court and mealhouse', 'inn', '#91c9bb'
        if job in ('Laborer', 'Mine', 'Quarry'):
            return 4, 'Quarry and timber yard', 'quarry', '#a9a7a5'
        if job in ('Resource keeper', 'Resource', 'Resources'):
            return 5, 'Resource cultivation enclosure', 'resource', '#b6c8a0'
        if job in ('Farmer', 'Gu farmer', 'Fields', 'Farm'):
            return 6, 'Cultivation fields', 'farm', '#a5b566'
        if job in ('Merchant', 'Market', 'Market Place', 'Caravan Hall'):
            return 7, 'Neighborhood market', 'market', '#d6b76d'
        return 3, 'Neighborhood courtyard', 'court', '#b5b19c'

    def worksite(self, job, serial=0, status='Clansman'):
        office = OFFICE_PLACES.get(job)
        if office:
            return self.buildings[office].entrance
        service = self._service(job)
        if service is None:
            return self.home(serial, status)
        pr, pc = self._home_plot(serial, status)
        br, bc = pr//BLOCK, pc//BLOCK
        row, col = self._plot_origin(br*BLOCK+8, bc*BLOCK+service[0])
        return row+11, col

    work_coord = worksite

    def _service_site(self, pr, pc):
        if pr < 0 or pc < 0 or pr % BLOCK != 8 or pc % BLOCK >= 8:
            return None
        if not self._block_exists(pr//BLOCK, pc//BLOCK):
            return None
        jobs = ('Academy', 'Training', 'Artisan', 'Servant', 'Laborer',
                'Resource keeper', 'Farmer', 'Merchant')
        index, name, kind, color = self._service(jobs[pc % BLOCK])
        top, left = self._plot_origin(pr, pc)
        if kind == 'resource':
            name = f'{self.specialty} resource enclosure'
        return Site(name, kind, (top+3, left+4, top+10, left+20), (top+11, left), color=color)

    def _block_exists(self, br, bc):
        first = _encode(br*8, bc*8)//2*HOUSEHOLD
        end = min(self.capacity, first+32*HOUSEHOLD)
        return any(self._occupied(first, end, status) for status in STATUSES)

    def site_at(self, coord):
        r, c = coord
        office_row, office_col = int(r//36)-1, int(c//LOT_W)-2
        if 0 <= office_row < 2 and 0 <= office_col < 5:
            site = self._office_grid[office_row, office_col]
            if site.contains(coord) or coord == site.entrance:
                return site
        if r < HOME_ROW or c < HOME_COL:
            return None
        dy, dx = (r-HOME_ROW) % LOT_H, (c-HOME_COL) % LOT_W
        if not (2 <= dy < 10 and 3 <= dx < 21 or (dy == 11 and dx == 0)):
            return None
        pr, pc = int((r-HOME_ROW)//LOT_H), int((c-HOME_COL)//LOT_W)
        site = self._home_site(pr, pc) or self._service_site(pr, pc)
        return site if site and (site.contains(coord) or coord == site.entrance) else None

    def home_bounds(self, first, end, status='Clansman'):
        if end <= first:
            return None
        bit = int(status == 'Enslaved')
        box = _morton_bounds(first//HOUSEHOLD*2+bit, (end-1)//HOUSEHOLD*2+bit+1)
        r0, c0, r1, c1 = box
        top, left = self._plot_origin(self._plot_index(r0), self._plot_index(c0))
        bottom, right = self._plot_origin(self._plot_index(r1-1), self._plot_index(c1-1))
        return top+11, left, bottom+12, right+1

    def work_bounds(self, job, first, end, status='Clansman'):
        if end <= first:
            return None
        office = OFFICE_PLACES.get(job)
        if office:
            r, c = self.buildings[office].entrance
            return r, c, r+1, c+1
        service = self._service(job)
        if service is None:
            return self.home_bounds(first, end, status)
        box = self.home_bounds(first, end, status)
        br0, bc0 = (box[0]-HOME_ROW)//(BLOCK*LOT_H), (box[1]-HOME_COL)//(BLOCK*LOT_W)
        br1, bc1 = (box[2]-1-HOME_ROW)//(BLOCK*LOT_H), (box[3]-1-HOME_COL)//(BLOCK*LOT_W)
        r0, c0 = self._plot_origin(br0*BLOCK+8, bc0*BLOCK+service[0])
        r1, c1 = self._plot_origin(br1*BLOCK+8, bc1*BLOCK+service[0])
        return r0+11, c0, r1+12, c1+1

    @staticmethod
    def _raw_home_bound(value, origin, pitch):
        plot = int(-((origin-value)//pitch))
        return max(0, plot//BLOCK*8+min(8, plot % BLOCK))

    def _raw_home_rectangle(self, bounds):
        r0, c0, r1, c1 = bounds
        return (self._raw_home_bound(r0, HOME_ROW+11, LOT_H),
                self._raw_home_bound(c0, HOME_COL, LOT_W),
                self._raw_home_bound(r1, HOME_ROW+11, LOT_H),
                self._raw_home_bound(c1, HOME_COL, LOT_W))

    @staticmethod
    def _raw_work_rectangle(bounds, service_index):
        r0, c0, r1, c1 = bounds
        row_origin, col_origin = HOME_ROW+8*LOT_H+11, HOME_COL+service_index*LOT_W
        br0, br1 = int(-((row_origin-r0)//(BLOCK*LOT_H))), int(-((row_origin-r1)//(BLOCK*LOT_H)))
        bc0, bc1 = int(-((col_origin-c0)//(BLOCK*LOT_W))), int(-((col_origin-c1)//(BLOCK*LOT_W)))
        return max(0, br0)*8, max(0, bc0)*8, max(0, br1)*8, max(0, bc1)*8

    def _count_addressed(self, first, end, rectangle, status, step, residue):
        """Count serial arithmetic streams through six-person house addresses."""
        if type(step) is not int or step < 1:
            raise ValueError('Resident stride must be a positive integer.')
        if status not in STATUSES:
            raise ValueError('Unknown resident status.')
        first, end = max(0, first), min(self.capacity, end)
        if first >= end:
            return 0
        residue %= step
        status_bit = int(status == 'Enslaved')
        full_first, full_end = (first+HOUSEHOLD-1)//HOUSEHOLD, end//HOUSEHOLD
        total = 0
        # At most two partial households need explicit serial arithmetic.
        edges = ((first, min(end, full_first*HOUSEHOLD)),
                 (max(first, full_end*HOUSEHOLD), end))
        previous_end = first
        for a, b in edges:
            a = max(a, previous_end)
            if a < b:
                raw = _decode((a//HOUSEHOLD)*2+status_bit)
                if rectangle[0] <= raw[0] < rectangle[2] and rectangle[1] <= raw[1] < rectangle[3]:
                    total += _congruent_count(a, b, step, residue)
                previous_end = b
        if full_first >= full_end:
            return total
        if HOUSEHOLD % step == 0:
            return total+(HOUSEHOLD//step)*_count_morton_interval(
                full_first*2, full_end*2, rectangle, 1, status_bit)
        divisor = gcd(HOUSEHOLD, step)
        modulus = step//divisor
        if modulus & (modulus-1):
            raise ValueError('Spatial resident strides must divide six times a power of two.')
        low_bits = modulus.bit_length()
        inverse = pow(HOUSEHOLD//divisor, -1, modulus) if modulus > 1 else 0
        for offset in range(HOUSEHOLD):
            difference = residue-offset
            if difference % divisor:
                continue
            house_residue = (difference//divisor*inverse) % modulus
            total += _count_morton_interval(full_first*2, full_end*2, rectangle,
                                            low_bits, house_residue*2+status_bit)
        return total

    def count_home(self, first, end, bounds, status='Clansman', *, step=1, residue=0):
        """Exact visible living IDs, logarithmic even for billion-person ranges."""
        rectangle = self._raw_home_rectangle(bounds)
        return sum(self._count_addressed(a, b, rectangle, status, step, residue)
                   for a, b in self._resident_spans(max(0, first), min(self.capacity, end), status))

    def count_work(self, job, first, end, bounds, status='Clansman', *, step=1, residue=0):
        office = OFFICE_PLACES.get(job)
        if office:
            r, c = self.buildings[office].entrance
            if bounds[0] <= r < bounds[2] and bounds[1] <= c < bounds[3]:
                return sum(_congruent_count(a, b, step, residue)
                           for a, b in self._resident_spans(max(0, first), min(self.capacity, end), status))
            return 0
        service = self._service(job)
        if service is None:
            return self.count_home(first, end, bounds, status, step=step, residue=residue)
        rectangle = self._raw_work_rectangle(bounds, service[0])
        return sum(self._count_addressed(a, b, rectangle, status, step, residue)
                   for a, b in self._resident_spans(max(0, first), min(self.capacity, end), status))

    def home_ranges(self, bounds, status=None):
        """Visible household ID spans; no scan of off-screen resident IDs."""
        r0, c0, r1, c1 = bounds
        pr0, pr1 = max(0, (r0-HOME_ROW-11)//LOT_H), max(0, (r1-HOME_ROW+LOT_H-1)//LOT_H)
        pc0, pc1 = max(0, (c0-HOME_COL)//LOT_W), max(0, (c1-HOME_COL+LOT_W-1)//LOT_W)
        for pr in range(pr0, pr1+1):
            if pr % BLOCK == 8:
                continue
            for pc in range(pc0, pc1+1):
                if pc % BLOCK == 8:
                    continue
                slot = _encode(pr//BLOCK*8+pr % BLOCK, pc//BLOCK*8+pc % BLOCK)
                household, resident_status = slot//2, STATUSES[slot % 2]
                coord = self.home(household*HOUSEHOLD, resident_status)
                if (household < self._households and (status is None or status == resident_status)
                        and r0 <= coord[0] < r1 and c0 <= coord[1] < c1):
                    for first, end in self._resident_spans(household*HOUSEHOLD,
                            min(self.capacity, (household+1)*HOUSEHOLD), resident_status):
                        yield first, end, resident_status, coord

    def work_ranges(self, job, bounds, status=None):
        """Inverse workplace addresses, still proportional only to visible blocks."""
        r0, c0, r1, c1 = bounds
        office = OFFICE_PLACES.get(job)
        if office:
            coord = self.buildings[office].entrance
            if r0 <= coord[0] < r1 and c0 <= coord[1] < c1:
                for st in STATUSES if status is None else (status,):
                    for first, end in self._resident_spans(0, self.capacity, st):
                        yield first, end, st, coord
            return
        service = self._service(job)
        if service is None:
            yield from self.home_ranges(bounds, status)
            return
        br0, bc0 = max(0, (r0-HOME_ROW)//(BLOCK*LOT_H)), max(0, (c0-HOME_COL)//(BLOCK*LOT_W))
        br1, bc1 = max(0, (r1-HOME_ROW)//(BLOCK*LOT_H)), max(0, (c1-HOME_COL)//(BLOCK*LOT_W))
        for br in range(br0, br1+1):
            for bc in range(bc0, bc1+1):
                r, c = self._plot_origin(br*BLOCK+8, bc*BLOCK+service[0])
                coord = r+11, c
                if not (r0 <= coord[0] < r1 and c0 <= coord[1] < c1):
                    continue
                for row in range(br*8, br*8+8):
                    for col in range(bc*8, bc*8+8):
                        slot = _encode(row, col)
                        household, st = slot//2, STATUSES[slot % 2]
                        if household < self._households and (status is None or status == st):
                            for first, end in self._resident_spans(household*HOUSEHOLD,
                                    min(self.capacity, (household+1)*HOUSEHOLD), st):
                                yield first, end, st, coord

    def route(self, start, end):
        """Compact connected-lane path, independent of settlement dimensions."""
        def entrance(coord):
            coord = tuple(coord)
            site = self.site_at(coord)
            return site.entrance if site else coord
        start, end = entrance(start), entrance(end)
        if start == end:
            return (start,)
        if start[1] < HOME_COL or end[1] < HOME_COL:
            # Western missions use the actual gate, stream bridge and main
            # trail.  Ordinary home/work commutes retain their translation-
            # invariant lane path for the exact crowd arithmetic.
            def approach(coord):
                if coord[1] < HOME_COL:
                    return (coord, (coord[0], -72), (131, -72))
                return (coord, (131, coord[1]), (131, -72))
            raw = approach(start)+tuple(reversed(approach(end)))
            points = []
            for point in raw:
                if not points or point != points[-1]:
                    points.append(point)
            return tuple(points)
        points = [start]
        # All destination entrances sit at intersections of the same permanent
        # lane grid, so horizontal then vertical never crosses a building.
        corner = start[0], end[1]
        if corner != start and corner != end:
            points.append(corner)
        if end != start:
            points.append(end)
        return tuple(points)

    def position(self, start, end, progress):
        points = self.route(start, end)
        progress = max(0.0, min(1.0, float(progress)))
        lengths = [hypot(b[0]-a[0], b[1]-a[1]) for a, b in zip(points, points[1:])]
        remaining = sum(lengths)*progress
        for a, b, length in zip(points, points[1:], lengths):
            if remaining <= length and length:
                fraction = remaining/length
                return a[0]+(b[0]-a[0])*fraction, a[1]+(b[1]-a[1])*fraction
            remaining -= length
        return points[-1]

    path_between = route

    def _building_tile(self, site, r, c):
        r0, c0, r1, c1 = site.bounds
        if site.kind == 'office':
            row = _COMPOUNDS[site.place][int(r-r0)]
            width = c1-c0
            row = row[0]+row[1:-1][:width-2].center(width-2)+row[-1]
            glyph = row[int(c-c0)]
            if 4 <= int(r-r0) <= 8 and int(c-c0) in (10, 11):
                glyph = ':'  # A continuous front aisle joins the compound gate.
            if glyph in (':', ' '):
                return glyph, '#8d907b'
            if glyph in ('^', '/', '\\'):
                return glyph, '#b3a58b'
            return glyph, site.color
        if site.kind in ('home', 'quarters'):
            return self._housing_tile(site, r, c)
        if site.kind in ('farm', 'quarry', 'resource', 'training', 'market'):
            return self._productive_tile(site, r, c)
        if r == r0:
            glyph = '/' if c == c0 else '\\' if c == c1-1 else '^'
        elif r == r1-1:
            glyph = '+' if c == (c0+c1)//2 else '-'
        elif c in (c0, c1-1):
            glyph = '|'
        else:
            symbol = {'home': '.', 'quarters': '.', 'school': 'a', 'training': 'x',
                      'workshop': '#', 'inn': 'i', 'quarry': '*', 'farm': '"',
                      'resource': '*', 'market': '$', 'office': '='}.get(site.kind, '.')
            if site.kind == 'resource':
                symbol = {'wood': 'T', 'water': '~', 'ice': '*', 'snow': '*',
                          'metal': '*', 'earth': '^', 'food': '"', 'fire': '!',
                          'lightning': 'Z', 'wind': '~', 'poison': '%', 'blood': 'o'}.get(
                              self.specialty.split()[0].lower(), '*')
            glyph = symbol if r == (r0+r1)//2 else ' '
        return glyph, site.color

    def _housing_tile(self, site, row, col):
        """Six sleeping places, shared court, stove, water jar and kitchen plot."""
        r0, c0, r1, c1 = site.bounds
        y, x, width = int(row-r0), int(col-c0), c1-c0
        raw = self.world_to_raw(site.entrance) if hasattr(self, 'world_to_raw') else site.entrance
        local_row = int((raw[0]-HOME_ROW)//LOT_H) % BLOCK
        local_col = int((raw[1]-HOME_COL)//LOT_W) % BLOCK
        variant = self._mix(local_row*257+local_col) % 3
        if y == 0:
            return ('/' if x == 0 else '\\' if x == width-1 else
                    '=' if variant == 1 and 6 <= x <= 11 else '^'), site.color
        if y == r1-r0-1:
            return ('+' if x in (8, 9) else '-'), site.color
        if x in (0, width-1):
            return '|', site.color
        if y in (2, 4) and x in (2, 8, 14):
            return '=', '#d6c7a3'  # Exactly six real beds in each occupied court.
        if y in (1, 3, 5) and x in (5, 11):
            return '|', site.color
        if y == 3 and variant == 2:
            return ('+' if x in (3, 9, 15) else '-'), site.color
        if y == 5 and x in (2, 14):
            return ('o' if x == 2 else '#'), '#a8aa91'
        if y == 6:
            return (':' if 7 <= x <= 10 else '"' if x in (2, 4, 13, 15) else ','), '#8a9d67'
        return ' ', site.color

    def _resource_glyph(self):
        return {'wood': 'T', 'water': '~', 'ice': '*', 'snow': '*',
                'metal': '*', 'earth': '^', 'food': '"', 'fire': '!',
                'lightning': 'Z', 'wind': '~', 'poison': '%', 'blood': 'o'}.get(
                    self.specialty.split()[0].lower(), '*')

    def _productive_tile(self, site, row, col):
        r0, c0, r1, c1 = site.bounds
        y, x = int(row-r0), int(col-c0)
        if y in (0, r1-r0-1) or x in (0, c1-c0-1):
            return ('+' if y == r1-r0-1 and x == (c1-c0)//2 else
                    '|' if x in (0, c1-c0-1) else '-'), site.color
        if site.kind == 'farm':
            glyph = '~' if x == 1 else '"' if y % 2 else '='
        elif site.kind == 'resource':
            glyph = self._resource_glyph() if y % 2 or x % 3 == 1 else ':'
            if (row, col) == site.center:
                glyph = self._resource_glyph()
        elif site.kind == 'quarry':
            glyph = '*' if (x+y) % 5 == 0 else '^' if (x-y) % 4 == 0 else ':'
        elif site.kind == 'training':
            glyph = 'x' if y in (2, 4) and x % 3 == 0 else ':'
        else:
            glyph = '=' if y in (2, 4) and x % 5 in (1, 2, 3) else ':'
        return glyph, site.color

    def tile(self, row, col):
        if not (0 <= row < self.height and 0 <= col < self.width):
            return self._wilderness_tile(row, col)
        site = self.site_at((row, col))
        if site and site.contains((row, col)):
            return self._building_tile(site, row, col)
        residential = (row >= HOME_ROW and col >= HOME_COL
                       and self._block_exists((row-HOME_ROW)//(BLOCK*LOT_H),
                                              (col-HOME_COL)//(BLOCK*LOT_W)))
        core = 12 <= row <= 132 and 24 <= col <= 192
        if (core or residential) and (row % LOT_H == 11 or col % LOT_W == 0):
            return '.', '#777963'
        if core and (row in (12, 130) or col in (25, 191)):
            return '#', '#a6a79a'
        if row == 131 and col in (119, 120, 121):
            return '+', '#d6b76d'
        if 132 < row < HOME_ROW and 24 <= col <= 192 and col % LOT_W == 0:
            return '.', '#777963'
        if core:
            # The gaps between public compounds form gardens and paved squares,
            # not another repeated line of roofs.  These never cover lane nodes.
            if 58 <= row <= 68 and 78 <= col <= 162:
                if row in (59, 67) or col in (79, 161):
                    return '=', '#9a9b83'
                if abs(row-63)+abs(col-120)//3 < 3:
                    return ('~' if row != 63 else 'o'), '#78bed0'
                return ':', '#929480'
            if row % 6 == 2 and col % 6 == 3 and (row//6+col//6) % 3 != 0:
                return ('T' if 'north' not in self._region_key else '*'), '#698c5c'
            return ',', '#687b55'
        if residential:
            pr, pc = (row-HOME_ROW)//LOT_H, (col-HOME_COL)//LOT_W
            if pc % BLOCK == 8:
                # Each neighborhood reserves a continuous strip for fields,
                # irrigation and orchards, next to its real work destinations.
                if col % LOT_W in (9, 10):
                    return '~', '#6fb9c6'
                if (row-HOME_ROW) % LOT_H == 1:
                    return '=', '#8f9577'
                orchard = self._mix(pr//BLOCK*257+pc//BLOCK) % 3 == 0
                if orchard and row % 4 == 0 and col % 4 == 1:
                    return 'T', '#639160'
                return '"' if row % 3 else '=', '#8fa05d'
            # Six-bed houses leave small kitchen gardens and drying yards in
            # their lots.  Entirely vacant address slots remain unbuilt grass.
            if self._home_site(pr, pc):
                dy, dx = (row-HOME_ROW) % LOT_H, (col-HOME_COL) % LOT_W
                if dy in (0, 1) and 5 <= dx <= 18:
                    return ('"' if dx % 3 else ':'), '#8d9f67'
                if dy == 10 and 5 <= dx <= 20:
                    return (':' if 10 <= dx <= 12 else '.'), '#8e9078'
            return ',', '#617a52'
        return self._wilderness_tile(row, col)

    def stream_center(self, row):
        """A continuous meandering local stream, clear of all future homes."""
        phase = (int(row)+(self._salt % 96)) % 192
        return -18+abs(phase-96)//8

    @staticmethod
    def _western_trail(row, col):
        return ((row == 131 and -204 <= col <= 120)
                or (col == -72 and 23 <= row <= 347)
                or (35 <= row <= 323 and (row-35) % 24 == 0 and -168 <= col <= -72))

    def _wilderness_tile(self, row, col):
        # The occupied village has finite bounds, but the same map continues
        # into regional countryside when its camera is wider or panned away.
        row, col = int(row), int(col)
        noise = ((row*73856093) ^ (col*19349663) ^ self._salt) & 0xffff
        stream = self.stream_center(row)
        if self._western_trail(row, col):
            return ('=' if abs(col-stream) <= 3 else '.'), '#b0a88b'
        if abs(col-stream) <= 2:
            return '~', '#79ccdf'
        if abs(col-stream) <= 4:
            return (':' if noise % 3 else '"'), '#83a881'
        # Productive countryside has coherent parcels and access tracks.  It is
        # decorative terrain around existing economic workplaces, not an extra
        # resource source or a second production ledger.
        if 163 <= row <= 271 and -192 <= col <= -96:
            if row % 24 == 11 or col % 24 == 0:
                return '.', '#999676'
            if 'west' in self._region_key:
                return ('T' if row % 6 == 0 and col % 5 == 0 else '.'), '#a6a477'
            return ('"' if row % 3 else '='), '#8caa68'
        if -84 <= row < 0 and 48 <= col <= 192:
            if row % 12 == 11:
                return '.', '#8b9677'
            if row % 6 == 0 and col % 6 == 0:
                return ('*' if 'north' in self._region_key else 'T'), '#6c9a65'
            return ',', '#78905d'
        patch = ((row//48*73856093) ^ (col//64*19349663) ^ self._salt) & 0xffff
        ridge = abs((row+col//3+int(self._salt % 120)) % 120-60)
        if 'north' in self._region_key:
            if patch % 7 == 0 and noise % 4 == 0:
                return 'T', '#728d7d'
            return ('*', '#b6d0d4') if noise % 9 == 0 else (',', '#8b9b80')
        if 'west' in self._region_key:
            if ridge < 3:
                return '^', '#b2a382'
            return (':', '#9f8b64') if patch % 5 == 0 else ('.', '#b4a16e')
        if 'east' in self._region_key:
            if col < 12 or row < 8:
                return '~', '#68b6cc'
            return ('T', '#64936c') if patch % 3 == 0 and noise % 4 == 0 else (',', '#729865')
        if 'central' in self._region_key:
            if ridge < 4 and patch % 3 != 0:
                return '^', '#919985'
            return ('T', '#5d8b64') if patch % 4 == 0 and noise % 5 == 0 else (',', '#74845d')
        if ridge < 3 and patch % 3 == 0:
            return '^', '#849180'
        return ('T', '#4d8b5e') if patch % 5 < 3 and noise % 4 == 0 else (',', '#638351')

    def _overview_cell(self, row, col, bounds):
        """Represent a real site, rather than a random roof pixel, when distant.

        The probe is one addressed plot per output cell, independent of the
        settlement's population.  Empty household slots still stay empty, and
        the returned coordinate always belongs to the real visible structure.
        """
        if not (HOME_ROW <= row < self.height and HOME_COL <= col < self.width):
            return None
        pr, pc = (row-HOME_ROW)//LOT_H, (col-HOME_COL)//LOT_W
        site = self._home_site(pr, pc) or self._service_site(pr, pc)
        if site is None:
            return None
        r0, c0, r1, c1 = bounds
        top, left = ceil(max(r0, site.bounds[0])), ceil(max(c0, site.bounds[1]))
        bottom, right = ceil(min(r1, site.bounds[2])), ceil(min(c1, site.bounds[3]))
        if top >= bottom or left >= right:
            return None
        coord = (top+bottom-1)//2, (left+right-1)//2
        if site.kind == 'resource':
            glyph, _ = self._building_tile(site, *site.center)
        else:
            glyph = {'home': 'h', 'quarters': 'q', 'school': 'a', 'training': 'x',
                     'workshop': '#', 'inn': 'i', 'quarry': '^', 'farm': '"',
                     'market': '$', 'court': '+'}.get(site.kind, '=')
        return glyph, site.color, coord

    def render(self, bounds=None, width=80, height=36, checkpoint=None):
        bounds = self.bounds if bounds is None else bounds
        if width < 1 or height < 1:
            raise ValueError('Render dimensions must be positive.')
        r0, c0, r1, c1 = bounds
        overview = (r1-r0)/height > 8 or (c1-c0)/width > 8
        rows = []
        for y in range(height):
            if checkpoint:
                checkpoint()
            r = min(r1-1, r0+(2*y+1)*(r1-r0)//(2*height))
            line = []
            for x in range(width):
                c = min(c1-1, c0+(2*x+1)*(c1-c0)//(2*width))
                if overview:
                    cell_bounds = (r0+y*(r1-r0)/height, c0+x*(c1-c0)/width,
                                   r0+(y+1)*(r1-r0)/height, c0+(x+1)*(c1-c0)/width)
                    feature = self._overview_cell(r, c, cell_bounds)
                    if feature is not None:
                        line.append(feature)
                        continue
                glyph, color = self.tile(r, c)
                line.append((glyph, color, (r, c)))
            rows.append(line)
        # Coarse zoom preserves clickable offices rather than losing them between
        # samples; their inspection coordinate remains their actual entrance.
        if r1 > r0 and c1 > c0:
            for site in self.landmarks:
                r, c = site.center
                if r0 <= r < r1 and c0 <= c < c1:
                    y, x = min(height-1, (r-r0)*height//(r1-r0)), min(width-1, (c-c0)*width//(c1-c0))
                    if (r1-r0 > height*2 or c1-c0 > width*2):
                        rows[y][x] = ('H' if site.place == 'Clan Hall' else '@', site.color, site.entrance)
        return rows


def _fixed_bits_before(limit, mask, value):
    """Count nonnegative integers below limit matching arbitrary fixed bits."""
    if limit <= 0:
        return 0
    total = 0
    for bit in range(max(limit.bit_length(), mask.bit_length())-1, -1, -1):
        flag = 1 << bit
        fixed = bool(mask & flag)
        wanted = bool(value & flag)
        if limit & flag:
            if not fixed or not wanted:
                free = bit-(mask & (flag-1)).bit_count()
                total += 1 << free
            if fixed and not wanted:
                return total
        elif fixed and wanted:
            return total
    return total


def _masked_morton_count(first, end, bounds, low_bits=0, low_value=0,
                         row_mask=0, row_value=0, col_mask=0, col_value=0):
    """Clip Morton quadrants with independent arbitrary row/column bit masks."""
    row_low, col_low = _decode(low_value)
    rm, cm = (1 << (low_bits//2))-1, (1 << ((low_bits+1)//2))-1
    if ((row_low ^ row_value) & rm & row_mask
            or (col_low ^ col_value) & cm & col_mask):
        return 0
    row_mask, col_mask = row_mask | rm, col_mask | cm
    row_value, col_value = row_value | row_low, col_value | col_low
    r0, c0, r1, c1 = (ceil(v) for v in bounds)
    total = 0
    for row, col, side in _morton_squares(max(0, first), max(0, end)):
        a, b, c, d = max(row, r0), max(col, c0), min(row+side, r1), min(col+side, c1)
        if a < c and b < d:
            total += ((_fixed_bits_before(c, row_mask, row_value)-_fixed_bits_before(a, row_mask, row_value))
                      * (_fixed_bits_before(d, col_mask, col_value)-_fixed_bits_before(b, col_mask, col_value)))
    return total


class VillageLayout(_LegacyVillageLayout):
    """Growth-stable residential quarters around a permanent civic square.

    Version two translates whole addressed neighborhoods into four quadrants.
    The central reservation, individual six-bed addresses and local walks never
    move when population grows.  Version one remains available for old saves.
    """
    civic_bounds = (0, 0, 144, 240)
    _civic_slots = ((24, 24), (24, 72), (24, 144), (24, 192),
                    (60, 24), (60, 192),
                    (96, 24), (96, 72), (96, 144), (96, 192))

    def __init__(self, seed, capacity, *, region='southern_border', city=False,
                 specialty='Wood path', residency=None, layout_version=2):
        if layout_version not in (1, 2):
            raise ValueError('Unknown local geography version.')
        self.layout_version = layout_version
        super().__init__(seed, capacity, region=region, city=city,
                         specialty=specialty, residency=residency)
        # A class-level cache would keep its ``self`` keys (and every living
        # cohort interval) after the scene cache evicts a visited village.
        # Limit each scene independently; its bound-method cycle is ordinary
        # collectable Python data and contains no GUI objects.
        self._floor_path = lru_cache(maxsize=2048)(self._floor_path)
        self._office_floor_points = lru_cache(maxsize=64)(self._office_floor_points)
        if layout_version == 2:
            blocks = max(1, (capacity+self.address_period-1)//self.address_period)
            box = _morton_bounds(0, blocks)
            rb, cb = self._axis_extent(box[2], 144, 108), self._axis_extent(box[3], 240, 216)
            self.bounds = (rb[0]-12, cb[0]-24, rb[1]+12, cb[1]+24)
            self.height, self.width = self.bounds[2]-self.bounds[0], self.bounds[3]-self.bounds[1]
            self.center, self.entry = (71, 120), (131, 12)

    @staticmethod
    def _axis_extent(raw_end, core, pitch):
        return -(raw_end//2)*pitch, core+((raw_end+1)//2)*pitch

    @staticmethod
    def _fold_axis(value, old_origin, core, pitch):
        block, inside = divmod(value-old_origin, pitch)
        if block < 0:
            raise ValueError('Only residential coordinates can be folded.')
        origin = core+(block//2)*pitch if block % 2 == 0 else -(block//2+1)*pitch
        return origin+inside

    @staticmethod
    def _unfold_axis(value, old_origin, core, pitch):
        if value >= core:
            block, inside = divmod(value-core, pitch)
            return old_origin+2*block*pitch+inside
        if value < 0:
            block = int((-value-1)//pitch)
            inside = value+(block+1)*pitch
            return old_origin+(2*block+1)*pitch+inside
        return None

    def raw_to_world(self, coord):
        if self.layout_version == 1:
            return tuple(coord)
        return (self._fold_axis(coord[0], HOME_ROW, 144, 108),
                self._fold_axis(coord[1], HOME_COL, 240, 216))

    def world_to_raw(self, coord):
        if self.layout_version == 1:
            return tuple(coord)
        r = self._unfold_axis(coord[0], HOME_ROW, 144, 108)
        c = self._unfold_axis(coord[1], HOME_COL, 240, 216)
        return None if r is None or c is None else (r, c)

    def _plot_origin(self, row, col):
        return self.raw_to_world((HOME_ROW+row*LOT_H, HOME_COL+col*LOT_W))

    def neighborhood_origin(self, index):
        if type(index) is not int or index < 0:
            raise ValueError('Neighborhood index must be a nonnegative integer.')
        br, bc = _decode(index)
        return self._plot_origin(br*BLOCK, bc*BLOCK)

    def _office(self, index, place):
        if self.layout_version == 1:
            return super()._office(index, place)
        top, left = self._civic_slots[self._office_positions[index]]
        name = {'Info': 'Village Registry', 'Workplace': 'Workshops',
                'Market Place': 'City Bazaar' if self.city else 'Market Place'}.get(place, place)
        colors = ('#d6b76d', '#91c9bb', '#d6b76d', '#bdced8', '#c5b39b')
        return Site(name, 'office', (top+1, left+1, top+11, left+23),
                    (top+11, left), place, colors[index % 5])

    @property
    def surroundings_bounds(self):
        if self.layout_version == 1:
            return super().surroundings_bounds
        r0, c0, r1, c1 = self.bounds
        return min(-84, r0-24), min(-204, c0-48), r1+24, c1+48

    def mission_anchor(self, kind, token):
        if self.layout_version == 1:
            return super().mission_anchor(kind, token)
        digest = hashlib.blake2b(f'{self.seed}:{kind}:{token}'.encode(), digest_size=8).digest()
        value = int.from_bytes(digest, 'little')
        if kind == 'repair':
            return 131, -96-24*(value % 4)
        return 35+24*(value % 5), -72-24*((value//5) % 5)

    def site_at(self, coord):
        if self.layout_version == 1:
            return super().site_at(coord)
        for site in self.landmarks:
            if site.contains(coord) or coord == site.entrance:
                return site
        raw = self.world_to_raw(coord)
        if raw is None:
            return None
        r, c = raw
        dy, dx = (r-HOME_ROW) % LOT_H, (c-HOME_COL) % LOT_W
        if not (2 <= dy < 10 and 3 <= dx < 21 or (dy == 11 and dx == 0)):
            return None
        pr, pc = int((r-HOME_ROW)//LOT_H), int((c-HOME_COL)//LOT_W)
        site = self._home_site(pr, pc) or self._service_site(pr, pc)
        return site if site and (site.contains(coord) or tuple(coord) == site.entrance) else None

    def housing_at(self, coord):
        if self.layout_version == 1:
            return super().housing_at(coord)
        site = self.site_at(coord)
        if site is None or site.kind not in ('home', 'quarters'):
            return None
        raw = self.world_to_raw(site.entrance)
        pr, pc = int((raw[0]-HOME_ROW-11)//LOT_H), int((raw[1]-HOME_COL)//LOT_W)
        slot = _encode(pr//BLOCK*8+pr % BLOCK, pc//BLOCK*8+pc % BLOCK)
        household, status = slot//2, STATUSES[slot % 2]
        first, end = household*HOUSEHOLD, min(self.capacity, (household+1)*HOUSEHOLD)
        spans = tuple(self._resident_spans(first, end, status)) if self._residency is not None else ()
        occupants = sum(b-a for a, b in spans) if self._residency is not None else None
        top, left, _, _ = site.bounds
        beds = tuple((top+row, left+col) for row in (2, 4) for col in (2, 8, 14))
        bed_residents = tuple(serial if self._residency is not None and serial < end
                              and self._occupied(serial, serial+1, status) else None
                              for serial in range(first, first+HOUSEHOLD))
        return {'name': site.name, 'status': status, 'address': household+1,
                'assigned': self._residency is not None, 'entrance': site.entrance,
                'capacity': HOUSEHOLD, 'occupants': occupants,
                'vacant_beds': HOUSEHOLD-occupants if occupants is not None else None,
                'serial_spans': spans, 'beds': beds, 'bed_residents': bed_residents}

    def _folded_box(self, box):
        """Conservatively enclose a raw coordinate rectangle without enumeration."""
        if self.layout_version == 1 or box is None:
            return box
        axes = []
        for low, high, old, core, pitch in ((box[0], box[2], HOME_ROW, 144, 108),
                                            (box[1], box[3], HOME_COL, 240, 216)):
            first, last = int((low-old)//pitch), int((high-1-old)//pitch)
            candidates = [low, high-1]
            for parity in (0, 1):
                a, b = first+(parity-first) % 2, last-(last-parity) % 2
                if a <= b:
                    candidates += [old+a*pitch, old+(a+1)*pitch-1,
                                   old+b*pitch, old+(b+1)*pitch-1]
            mapped = [self._fold_axis(x, old, core, pitch) for x in candidates]
            axes.append((min(mapped), max(mapped)+1))
        return axes[0][0], axes[1][0], axes[0][1], axes[1][1]

    def home_bounds(self, first, end, status='Clansman'):
        if self.layout_version == 1 or end <= first:
            return super().home_bounds(first, end, status)
        bit = int(status == 'Enslaved')
        r0, c0, r1, c1 = _morton_bounds(first//6*2+bit, (end-1)//6*2+bit+1)
        a, b = HOME_ROW+self._plot_index(r0)*LOT_H+11, HOME_COL+self._plot_index(c0)*LOT_W
        c, d = HOME_ROW+self._plot_index(r1-1)*LOT_H+12, HOME_COL+self._plot_index(c1-1)*LOT_W+1
        return self._folded_box((a, b, c, d))

    def work_bounds(self, job, first, end, status='Clansman'):
        if self.layout_version == 1 or end <= first:
            return super().work_bounds(job, first, end, status)
        if job in OFFICE_PLACES:
            r, c = self.worksite(job, first, status)
            return r, c, r+1, c+1
        service = self._service(job)
        if service is None:
            return self.home_bounds(first, end, status)
        bit = int(status == 'Enslaved')
        r0, c0, r1, c1 = _morton_bounds(first//6*2+bit, (end-1)//6*2+bit+1)
        top, bottom = HOME_ROW+(r0//8*BLOCK+8)*LOT_H+11, HOME_ROW+((r1-1)//8*BLOCK+8)*LOT_H+12
        left, right = HOME_COL+(c0//8*BLOCK+service[0])*LOT_W, HOME_COL+((c1-1)//8*BLOCK+service[0])*LOT_W+1
        return self._folded_box((top, left, bottom, right))

    @staticmethod
    def _inverse_axis_intervals(low, high, old, core, pitch):
        """Each side maps monotonically within its parity-selected raw blocks."""
        # Addressed door coordinates occupy integer cells.  Convert the two
        # exclusive rectangle edges to that lattice before unfolding them.
        # A floating camera edge just below zero must not invent a negative
        # neighborhood; epsilon probes could turn its last block into -1.
        low, high = ceil(low), ceil(high)
        result = []
        for parity, a, b in ((0, max(low, core), high), (1, low, min(high, 0))):
            if a >= b:
                continue
            def inverse(value, upper=False):
                # Negative coordinates are split at exact neighborhood borders;
                # an exclusive upper endpoint belongs to its preceding block.
                probe = value-1 if upper else value
                if parity == 0:
                    block = int((probe-core)//pitch)
                    inside = value-core-block*pitch
                else:
                    block = (-probe-1)//pitch
                    inside = value+(block+1)*pitch
                return old+(2*block+parity)*pitch+inside
            # The negative half reverses block order, while each block retains
            # its internal orientation.  Enclosing endpoints plus a parity mask
            # includes exactly the requested fragments at the two edges.
            if parity == 0:
                result.append((inverse(a), inverse(b, True), parity))
            else:
                first_block = int((-b)//pitch)
                last_block = (-a-1)//pitch
                if first_block == last_block:
                    result.append((inverse(a), inverse(b, True), parity))
                else:
                    # Reversed block order needs two edge pieces and one full
                    # interior interval, all independent of population size.
                    raw_a = old+(2*last_block+1)*pitch
                    raw_b = old+(2*first_block+1)*pitch
                    result.append((inverse(a), raw_a+pitch, parity))
                    result.append((raw_b, inverse(b, True), parity))
                    if first_block+1 < last_block:
                        result.append((raw_b+2*pitch, raw_a-pitch, parity))
        return result

    def _raw_rectangles(self, bounds, service=None):
        if self.layout_version == 1:
            yield (self._raw_home_rectangle(bounds) if service is None else self._raw_work_rectangle(bounds, service)), None
            return
        rows = self._inverse_axis_intervals(bounds[0], bounds[2], HOME_ROW, 144, 108)
        cols = self._inverse_axis_intervals(bounds[1], bounds[3], HOME_COL, 240, 216)
        for r0, r1, rp in rows:
            for c0, c1, cp in cols:
                raw_box = (r0, c0, r1, c1)
                rectangle = (self._raw_home_rectangle(raw_box) if service is None
                             else self._raw_work_rectangle(raw_box, service))
                yield rectangle, (rp, cp)

    def _count_addressed_masked(self, first, end, rectangle, status, step, residue, parities):
        if parities is None:
            return super()._count_addressed(first, end, rectangle, status, step, residue)
        if type(step) is not int or step < 1 or status not in STATUSES:
            raise ValueError('Invalid spatial resident stream.')
        first, end = max(0, first), min(self.capacity, end)
        if first >= end:
            return 0
        residue %= step
        rp, cp = parities
        status_bit = int(status == 'Enslaved')
        def count(a, b, low_bits=0, low_value=0):
            return _masked_morton_count(a, b, rectangle, low_bits, low_value,
                                        8, rp*8, 8, cp*8)
        full_first, full_end = (first+5)//6, end//6
        total, previous_end = 0, first
        for a, b in ((first, min(end, full_first*6)), (max(first, full_end*6), end)):
            a = max(a, previous_end)
            if a < b:
                raw = _decode((a//6)*2+status_bit)
                if (rectangle[0] <= raw[0] < rectangle[2] and rectangle[1] <= raw[1] < rectangle[3]
                        and (raw[0] >> 3) & 1 == rp and (raw[1] >> 3) & 1 == cp):
                    total += _congruent_count(a, b, step, residue)
                previous_end = b
        if full_first >= full_end:
            return total
        if 6 % step == 0:
            return total+(6//step)*count(full_first*2, full_end*2, 1, status_bit)
        divisor, modulus = gcd(6, step), step//gcd(6, step)
        if modulus & (modulus-1):
            raise ValueError('Spatial resident strides must divide six times a power of two.')
        inverse = pow(6//divisor, -1, modulus) if modulus > 1 else 0
        for offset in range(6):
            if (residue-offset) % divisor == 0:
                house_residue = ((residue-offset)//divisor*inverse) % modulus
                total += count(full_first*2, full_end*2, modulus.bit_length(), house_residue*2+status_bit)
        return total

    def count_home(self, first, end, bounds, status='Clansman', *, step=1, residue=0):
        if self.layout_version == 1:
            return super().count_home(first, end, bounds, status, step=step, residue=residue)
        return sum(self._count_addressed_masked(a, b, rectangle, status, step, residue, parities)
                   for rectangle, parities in self._raw_rectangles(bounds)
                   for a, b in self._resident_spans(max(0, first), min(self.capacity, end), status))

    def count_work(self, job, first, end, bounds, status='Clansman', *, step=1, residue=0):
        if self.layout_version == 1 or job in OFFICE_PLACES:
            return super().count_work(job, first, end, bounds, status, step=step, residue=residue)
        service = self._service(job)
        if service is None:
            return self.count_home(first, end, bounds, status, step=step, residue=residue)
        return sum(self._count_addressed_masked(a, b, rectangle, status, step, residue, parities)
                   for rectangle, parities in self._raw_rectangles(bounds, service[0])
                   for a, b in self._resident_spans(max(0, first), min(self.capacity, end), status))

    def count_neighborhoods(self, first, end, bounds):
        if self.layout_version == 1:
            rectangle = ((bounds[0]-HOME_ROW)/108, (bounds[1]-HOME_COL)/216,
                         (bounds[2]-HOME_ROW)/108, (bounds[3]-HOME_COL)/216)
            return count_morton_rectangle(first, end, rectangle)
        total = 0
        def origin_intervals(low, high, core, pitch):
            result = []
            a, b = max(0, ceil((low-core)/pitch)), max(0, ceil((high-core)/pitch))
            if a < b:
                result.append((2*a, 2*b, 0))
            a, b = ceil(low/pitch), min(0, ceil(high/pitch))
            if a < b:
                result.append((-2*b+1, -2*a+1, 1))
            return result
        rows = origin_intervals(bounds[0], bounds[2], 144, 108)
        cols = origin_intervals(bounds[1], bounds[3], 240, 216)
        for r0, r1, rp in rows:
            for c0, c1, cp in cols:
                total += _count_morton_interval(first, end, (r0, c0, r1, c1), 2, rp*2+cp)
        return total

    def home_ranges(self, bounds, status=None):
        if self.layout_version == 1:
            yield from super().home_ranges(bounds, status)
            return
        r0, c0, r1, c1 = bounds
        for rectangle, parities in self._raw_rectangles(bounds):
            rp, cp = parities
            for r in range(max(0, ceil(rectangle[0])), max(0, ceil(rectangle[2]))):
                if (r >> 3) & 1 != rp:
                    continue
                for c in range(max(0, ceil(rectangle[1])), max(0, ceil(rectangle[3]))):
                    if (c >> 3) & 1 != cp:
                        continue
                    slot = _encode(r, c)
                    household, st = slot//2, STATUSES[slot % 2]
                    if household >= self._households or status is not None and status != st:
                        continue
                    coord = self.home(household*6, st)
                    if r0 <= coord[0] < r1 and c0 <= coord[1] < c1:
                        for a, b in self._resident_spans(household*6, min(self.capacity, household*6+6), st):
                            yield a, b, st, coord

    def work_ranges(self, job, bounds, status=None):
        if self.layout_version == 1 or job in OFFICE_PLACES or self._service(job) is None:
            yield from super().work_ranges(job, bounds, status)
            return
        service = self._service(job)
        for rectangle, parities in self._raw_rectangles(bounds, service[0]):
            rp, cp = parities
            for br in range(max(0, ceil(rectangle[0]/8)), max(0, ceil(rectangle[2]/8))):
                if br % 2 != rp:
                    continue
                for bc in range(max(0, ceil(rectangle[1]/8)), max(0, ceil(rectangle[3]/8))):
                    if bc % 2 != cp:
                        continue
                    coord0 = self._plot_origin(br*BLOCK+8, bc*BLOCK+service[0])
                    coord = coord0[0]+11, coord0[1]
                    for r in range(br*8, br*8+8):
                        for c in range(bc*8, bc*8+8):
                            slot = _encode(r, c)
                            house, st = slot//2, STATUSES[slot % 2]
                            if house < self._households and (status is None or status == st):
                                for a, b in self._resident_spans(house*6, min(self.capacity, house*6+6), st):
                                    yield a, b, st, coord

    def worksites(self, bounds, limit=96):
        """Bounded visible service sites, visiting no resident or home objects.

        Living cohort intervals are first reduced to occupied neighborhood
        intervals.  Their Morton squares clip directly to the requested view.
        """
        if type(limit) is not int or limit < 0:
            raise ValueError('Worksite limit must be a nonnegative integer.')
        if limit == 0:
            return
        intervals = []
        if self._residency is None:
            intervals.append((0, (self.capacity+191)//192))
        else:
            for starts, ends in self._residency.values():
                intervals.extend((a//192, (b+191)//192) for a, b in zip(starts, ends))
        merged = []
        for a, b in sorted(intervals):
            if merged and a <= merged[-1][1]:
                merged[-1] = merged[-1][0], max(b, merged[-1][1])
            elif a < b:
                merged.append((a, b))
        r0, c0, r1, c1 = bounds
        expanded = (r0-12, c0-192, r1+12, c1+24)
        seen, produced = set(), 0
        for rectangle, parities in self._raw_rectangles(expanded, 0):
            br0, bc0, br1, bc1 = (ceil(value/8) for value in rectangle)
            for first, end in merged:
                for sr, sc, side in _morton_squares(first, end):
                    a, b, c, d = max(0, br0, sr), max(0, bc0, sc), min(br1, sr+side), min(bc1, sc+side)
                    if parities is not None:
                        a += (parities[0]-a) % 2
                        b += (parities[1]-b) % 2
                    stride = 2 if parities is not None else 1
                    for br in range(a, c, stride):
                        for bc in range(b, d, stride):
                            if (br, bc) in seen:
                                continue
                            seen.add((br, bc))
                            for index in range(8):
                                site = self._service_site(br*BLOCK+8, bc*BLOCK+index)
                                if site and (site.bounds[0] < r1 and site.bounds[2] > r0
                                             and site.bounds[1] < c1 and site.bounds[3] > c0):
                                    yield site
                                    produced += 1
                                    if produced >= limit:
                                        return

    @property
    def wall_segments(self):
        if self.layout_version == 1:
            return ()
        r0, c0, r1, c1 = self.bounds
        r1, c1 = r1-1, c1-1
        vertices = ((r0, c0), (r0, c1), (r1, c1), (r1, c0),
                    (138, c0), (138, 12), (6, 12), (6, c0), (r0, c0))
        return tuple(zip(vertices, vertices[1:]))

    @property
    def gates(self):
        if self.layout_version == 1:
            return (self.entry,)
        r0, c0, r1, c1 = self.bounds
        return self.entry, (r0, 240), (r1-1, 240), (131, c1-1)

    def wall_at(self, coord):
        if self.layout_version == 1:
            return False
        r, c = coord
        return any((a[0] == b[0] == r and min(a[1], b[1]) <= c <= max(a[1], b[1]))
                   or (a[1] == b[1] == c and min(a[0], b[0]) <= r <= max(a[0], b[0]))
                   for a, b in self.wall_segments)

    def inside_walls(self, coord):
        if self.layout_version == 1:
            return 0 <= coord[0] < self.height and 0 <= coord[1] < self.width
        r, c = coord
        r0, c0, r1, c1 = self.bounds
        return r0 < r < r1-1 and c0 < c < c1-1 and not (6 < r < 138 and c < 12)

    def _wall_tile(self, row, col):
        for gr, gc in self.gates:
            if ((row == gr and abs(col-gc) <= 1) or (col == gc and abs(row-gr) <= 1)) and self.wall_at((row, col)):
                return '+', '#d6b76d'
        if self.wall_at((row, col)):
            stone = self.city or 'central' in self._region_key or 'west' in self._region_key
            return ('#' if stone else 'H'), '#b9b6a1' if stone else '#a39473'
        return None

    def route(self, start, end):
        start, end = tuple(start), tuple(end)
        if start == end:
            return (start,)
        start_site, end_site = self.site_at(start), self.site_at(end)
        if start_site and start_site == end_site and start_site.contains(start) and start_site.contains(end):
            return self._floor_path(start_site, start, end)
        a, b = start_site.entrance if start_site else start, end_site.entrance if end_site else end
        def approach(coord):
            if not self.inside_walls(coord) and not self.wall_at(coord):
                return (coord, (coord[0], -72), (131, -72), self.entry, (131, 240))
            return (coord, (coord[0], 240))
        raw_a, raw_b = self.world_to_raw(a), self.world_to_raw(b)
        same_block = (raw_a is not None and raw_b is not None
                      and int((raw_a[0]-HOME_ROW)//108) == int((raw_b[0]-HOME_ROW)//108)
                      and int((raw_a[1]-HOME_COL)//216) == int((raw_b[1]-HOME_COL)//216))
        if self.layout_version == 1:
            raw = super().route(a, b)
        elif same_block or (start_site and end_site and start_site.kind == end_site.kind == 'office'):
            raw = (a, (a[0], b[1]), b)
        else:
            raw = approach(a)+tuple(reversed(approach(b)))
        points = []
        if start_site and start != a:
            points.extend(self._inside_route(start, start_site))
        for point in raw:
            if not points or point != points[-1]:
                points.append(point)
        if end_site and end != b:
            for point in reversed(self._inside_route(end, end_site)):
                if point != points[-1]:
                    points.append(point)
        return tuple(points)

    path_between = route

    def _inside_route(self, coord, site):
        """Clear courtyard aisle to the real opening, then the public entrance."""
        r0, c0, r1, c1 = site.bounds
        opening = c0+(8 if site.kind in ('home', 'quarters') else 10 if site.kind == 'office' else (c1-c0)//2)
        threshold = r1-1, opening
        return self._floor_path(site, tuple(coord), threshold)+((site.entrance[0], opening), site.entrance)

    def _floor_walkable(self, site, coord, endpoints=()):
        if not site.contains(coord):
            return False
        if coord in endpoints:
            return True
        glyph = self._building_tile(site, *coord)[0]
        if site.kind in ('home', 'quarters') and glyph == '+':
            return True  # The furnished sleeping bays have explicit small doors.
        if site.kind in ('farm', 'quarry', 'resource', 'training', 'market'):
            r0, c0, r1, c1 = site.bounds
            return r0 < coord[0] < r1-1 and c0 < coord[1] < c1-1
        return glyph in (' ', ':', ',', '.', '"')

    def _floor_path(self, site, start, end):
        """Small furnished floorplans use a bounded actual-floor search."""
        if start == end:
            return (start,)
        pending, previous = deque((start,)), {start: None}
        while pending:
            row, col = pending.popleft()
            for point in ((row-1, col), (row+1, col), (row, col-1), (row, col+1)):
                if point in previous or not self._floor_walkable(site, point, (start, end)):
                    continue
                previous[point] = row, col
                if point == end:
                    path = [end]
                    while previous[path[-1]] is not None:
                        path.append(previous[path[-1]])
                    path.reverse()
                    # Retain only bends; world-scale routes stay compact.
                    result = [path[0]]
                    for i in range(1, len(path)-1):
                        if ((path[i][0]-path[i-1][0], path[i][1]-path[i-1][1])
                                != (path[i+1][0]-path[i][0], path[i+1][1]-path[i][1])):
                            result.append(path[i])
                    result.append(path[-1])
                    return tuple(result)
                pending.append(point)
        # Furnished work cells can be separated by a bench.  Their nearest
        # public aisle is still explicit and never requires a global search.
        return (start, (end[0], start[1]), end)

    def _office_floor_points(self, site):
        r0, c0, r1, c1 = site.bounds
        threshold = r1-1, c0+10
        pending, visited = deque((threshold,)), {threshold}
        while pending:
            r, c = pending.popleft()
            for point in ((r-1, c), (r+1, c), (r, c-1), (r, c+1)):
                if point not in visited and self._floor_walkable(site, point):
                    visited.add(point)
                    pending.append(point)
        return tuple(sorted(p for p in visited if r0 < p[0] < r1-1 and c0 < p[1] < c1-1))

    def resident_home(self, serial, status='Clansman', activity='Sleeping'):
        door = self.home(serial, status)
        if activity in ('Sleeping', 'Sleep', 'Rest'):
            bed = serial % 6
            return door[0]-7+(bed//3)*2, door[1]+5+(bed % 3)*6
        return door[0]-3, door[1]+7+(serial % 3)*3

    def resident_worksite(self, job, serial=0, status='Clansman', activity=None):
        if self._service(job) is None and job not in OFFICE_PLACES:
            return self.resident_home(serial, status, activity or 'Home')
        door = self.worksite(job, serial, status)
        if job in OFFICE_PLACES:
            site = self.buildings[OFFICE_PLACES[job]]
            points = self._office_floor_points(site)
            return points[serial % len(points)] if points else (door[0]-2, door[1]+11)
        return door[0]-5+(serial % 2)*2, door[1]+7+(serial % 3)*4

    def site_task_route(self, site, activity='Crafting'):
        """A visible player can use an actual civic workshop's public aisles."""
        if site.kind != 'office':
            r0, c0, r1, c1 = site.bounds
            return ((r0+1, c0+1), (r1-2, c0+1), (r1-2, c1-2),
                    (r0+1, c1-2), (r0+1, c0+1))
        points = self._office_floor_points(site)
        if not points:
            return (site.entrance,)
        selected = (points[len(points)//2], points[0], points[-1], points[len(points)//2])
        route = []
        for a, b in zip(selected, selected[1:]):
            for point in self._floor_path(site, a, b):
                if not route or point != route[-1]:
                    route.append(point)
        return tuple(route)

    def task_route(self, job, serial=0, status='Clansman', activity=None):
        start = self.resident_worksite(job, serial, status, activity)
        if job in OFFICE_PLACES or self._service(job) is None or self._service(job)[2] == 'school':
            return (start,)
        door = self.worksite(job, serial, status)
        r, c = door
        points = (start, (r-3, start[1]), (r-3, c+17), (r-7, c+17),
                  (r-7, c+7), (start[0], c+7), start)
        site = self.site_at(door)
        route = []
        for a, b in zip(points, points[1:]):
            for point in self._floor_path(site, a, b) if site else (a, b):
                if not route or route[-1] != point:
                    route.append(point)
        return tuple(route)

    def tile(self, row, col):
        if self.layout_version == 1:
            return super().tile(row, col)
        wall = self._wall_tile(row, col)
        if wall:
            return wall
        site = self.site_at((row, col))
        if site and site.contains((row, col)):
            return self._building_tile(site, row, col)
        raw = self.world_to_raw((row, col))
        if raw is not None:
            pr, pc = int((raw[0]-HOME_ROW)//LOT_H), int((raw[1]-HOME_COL)//LOT_W)
            if self._block_exists(pr//BLOCK, pc//BLOCK):
                if raw[0] % LOT_H == 11 or raw[1] % LOT_W == 0:
                    return '.', '#777963'
                if pc % BLOCK == 8:
                    if raw[1] % LOT_W in (9, 10):
                        return '~', '#6fb9c6'
                    return ('"' if int(raw[0]) % 3 else '='), '#8fa05d'
                if self._home_site(pr, pc):
                    dy, dx = (raw[0]-HOME_ROW) % LOT_H, (raw[1]-HOME_COL) % LOT_W
                    if dy in (0, 1) and 5 <= dx <= 18:
                        return ('"' if dx % 3 else ':'), '#8d9f67'
                    if dy == 10 and 5 <= dx <= 20:
                        return (':' if 10 <= dx <= 12 else '.'), '#8e9078'
                return ',', '#617a52'
        if 6 < row < 138 and 12 < col < 240:
            if row % LOT_H == 11 or col % LOT_W == 0:
                return '.', '#777963'
            if 59 <= row <= 94 and 85 <= col <= 155:
                if row in (60, 93) or col in (86, 154):
                    return '=', '#9a9b83'
                if abs(row-77)+abs(col-120)//3 < 4:
                    return ('~' if row != 77 else 'o'), '#78bed0'
                return ':', '#929480'
            if row % 6 == 2 and col % 6 == 3 and (row//6+col//6) % 3:
                return ('T' if 'north' not in self._region_key else '*'), '#698c5c'
            return ',', '#687b55'
        if self.inside_walls((row, col)) and (row % LOT_H == 11 or col % LOT_W == 0):
            return '.', '#777963'
        return self._wilderness_tile(row, col)

    def _overview_cell(self, row, col, bounds):
        if self.layout_version == 1:
            return super()._overview_cell(row, col, bounds)
        raw = self.world_to_raw((row, col))
        if raw is None:
            return None
        pr, pc = int((raw[0]-HOME_ROW)//LOT_H), int((raw[1]-HOME_COL)//LOT_W)
        site = self._home_site(pr, pc) or self._service_site(pr, pc)
        if site is None:
            return None
        r0, c0, r1, c1 = bounds
        top, left = ceil(max(r0, site.bounds[0])), ceil(max(c0, site.bounds[1]))
        bottom, right = ceil(min(r1, site.bounds[2])), ceil(min(c1, site.bounds[3]))
        if top >= bottom or left >= right:
            return None
        coord = (top+bottom-1)//2, (left+right-1)//2
        glyph = self._resource_glyph() if site.kind == 'resource' else {
            'home': 'h', 'quarters': 'q', 'school': 'a', 'training': 'x',
            'workshop': '#', 'inn': 'i', 'quarry': '^', 'farm': '"', 'market': '$'}.get(site.kind, '=')
        return glyph, site.color, coord

    def render(self, bounds=None, width=80, height=36, checkpoint=None):
        rows = super().render(bounds, width, height, checkpoint)
        if self.layout_version == 1:
            return rows
        bounds = self.bounds if bounds is None else bounds
        r0, c0, r1, c1 = bounds
        if r1-r0 <= height*2 and c1-c0 <= width*2:
            return rows
        for a, b in self.wall_segments:
            if a[0] == b[0] and r0 <= a[0] < r1:
                y = min(height-1, int((a[0]-r0)*height/(r1-r0)))
                for x in range(width):
                    left, right = c0+x*(c1-c0)/width, c0+(x+1)*(c1-c0)/width
                    lo, hi = max(left, min(a[1], b[1])), min(right, max(a[1], b[1])+1)
                    if lo < hi:
                        col = max(ceil(lo), min(int((lo+hi)/2), ceil(hi)-1))
                        rows[y][x] = (*self._wall_tile(a[0], col), (a[0], col))
            elif a[1] == b[1] and c0 <= a[1] < c1:
                x = min(width-1, int((a[1]-c0)*width/(c1-c0)))
                for y in range(height):
                    top, bottom = r0+y*(r1-r0)/height, r0+(y+1)*(r1-r0)/height
                    lo, hi = max(top, min(a[0], b[0])), min(bottom, max(a[0], b[0])+1)
                    if lo < hi:
                        row = max(ceil(lo), min(int((lo+hi)/2), ceil(hi)-1))
                        rows[y][x] = (*self._wall_tile(row, a[1]), (row, a[1]))
        for gate in self.gates:
            r, c = gate
            if r0 <= r < r1 and c0 <= c < c1:
                y, x = int((r-r0)*height/(r1-r0)), int((c-c0)*width/(c1-c0))
                rows[y][x] = ('+', '#d6b76d', gate)
        return rows
