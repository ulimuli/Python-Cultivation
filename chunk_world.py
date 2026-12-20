"""Deterministic terrain for huge worlds, without allocating the whole grid.

Every settlement is indexed up front. Only terrain is generated on demand;
population and market simulation remain the responsibility of WorldEconomy.
"""
from collections import OrderedDict
from functools import lru_cache
import random

from naming import stable_number
from regions import CoherentNoise, REGION_INFO, RegionLayout


DEFAULT_CHUNKED_WIDTH = 16000
DEFAULT_CHUNKED_HEIGHT = 16000
DEFAULT_CHUNKED_SETTLEMENTS = 1000
TILE_KM = 10
CHUNK_SIZE = 64
MAX_CHUNKS = 128
TILE_CODES = frozenset('01235dsoaCNSEW9')


def terrain_from_data(value):
    """Decode a saved terrain descriptor or copy a historical dense grid."""
    if isinstance(value, dict):
        return ChunkTerrain.from_descriptor(value)
    return [list(row) for row in value]


class _WallMembership:
    def __init__(self, layout):
        self.layout = layout

    def __contains__(self, coord):
        return self.layout.is_wall(tuple(coord))

    def __iter__(self):
        raise TypeError('Regional walls must be queried within a bounded view.')


class ChunkRegionLayout(RegionLayout):
    """The same five-region boundaries, evaluated only at requested coordinates."""
    def __init__(self, seed, width, height):
        self.seed, self.width, self.height = seed, width, height
        self.noise = CoherentNoise(f'{seed}:regional-geography')
        self.wall_cells = _WallMembership(self)

    @lru_cache(maxsize=65536)
    def region(self, coord):
        return self._region(*coord)

    @lru_cache(maxsize=32768)
    def _border(self, coord):
        r, c = coord
        if not 0 < r < self.height-1 or not 0 < c < self.width-1:
            return False
        region = self.region(coord)
        return any(self.region(point) != region
                   for point in ((r-1, c), (r+1, c), (r, c-1), (r, c+1)))

    @lru_cache(maxsize=32768)
    def is_wall(self, coord):
        r, c = coord
        if not 0 < r < self.height-1 or not 0 < c < self.width-1:
            return False
        # A two-tile margin covers both the frontier and its one-tile extension.
        # This uses the same conservative warp bounds as region membership.
        if self._interior_region(r, c, padding=2) is not None:
            return False
        if self._border(coord):
            return True
        # The strength field only matters beside an actual frontier. Most of a
        # continent is interior ground, so do not evaluate three noise octaves
        # there just to reject it after looking for a neighbouring border.
        return (min(self.width, self.height) >= 120
                and any(self._border(point)
                        for point in ((r-1, c), (r+1, c), (r, c-1), (r, c+1)))
                and self.wall_strength(coord) > .46)


class ChunkRow:
    def __init__(self, terrain, row):
        self.terrain, self.row = terrain, row

    def __len__(self):
        return self.terrain.width

    def __getitem__(self, column):
        if isinstance(column, slice):
            return [self.terrain.tile(self.row, c)
                    for c in range(*column.indices(self.terrain.width))]
        return self.terrain.tile(self.row, column)

    def __setitem__(self, column, value):
        self.terrain.set_tile(self.row, column, value)

    def __iter__(self):
        raise TypeError('Chunked rows require bounded column slices.')


class ChunkTerrain:
    is_chunked = True
    generation = 7
    tile_km = TILE_KM

    def __init__(self, seed, width=DEFAULT_CHUNKED_WIDTH, height=DEFAULT_CHUNKED_HEIGHT,
                 settlements=DEFAULT_CHUNKED_SETTLEMENTS, travel_version=2,
                 *, settlement_coords=None, start_position=None, overrides=None,
                 chunk_size=CHUNK_SIZE, max_chunks=MAX_CHUNKS):
        if (isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed < 2**63
                or isinstance(width, bool) or isinstance(height, bool)
                or not isinstance(width, int) or not isinstance(height, int)
                or not 24 <= width <= 100000 or not 24 <= height <= 100000):
            raise ValueError('Chunked worlds need an integer seed and dimensions from 24 to 100000.')
        if type(travel_version) is not int or travel_version != 2:
            raise ValueError('Chunked worlds use travel rules version 2.')
        if type(chunk_size) is not int or chunk_size < 1 or type(max_chunks) is not int or max_chunks < 1:
            raise ValueError('Chunk cache dimensions must be positive integers.')
        self.seed, self.width, self.height = seed, width, height
        self.travel_version = travel_version
        self.chunk_size, self.max_chunks = chunk_size, max_chunks
        self.layout = ChunkRegionLayout(seed, width, height)
        self.noise = CoherentNoise(f'{seed}:chunk-regional-terrain')
        self._terrain_scale = max(12, min(40, min(width, height)/5))
        self._moisture_scale = max(10, self._terrain_scale*.75)
        self._island_scale = max(12, self._terrain_scale*.9)
        self._salts = {region: stable_number(region)%10000 for region in REGION_INFO}
        self._chunks = OrderedDict()
        self._overrides = {}
        if settlement_coords is None:
            if isinstance(settlements, bool) or not isinstance(settlements, int) or not 5 <= settlements <= 10000:
                raise ValueError('Settlement count must be from 5 to 10000.')
            points, home = self._place_settlements(settlements)
        else:
            points = tuple(self._coordinate(point) for point in settlement_coords)
            if not 5 <= len(points) <= 10000 or len(set(points)) != len(points):
                raise ValueError('Settlement coordinates must contain 5 to 10000 distinct locations.')
            if (any(self.native_tile(point) not in '01dsa3' for point in points)
                    or {self.layout.region(point) for point in points} != set(REGION_INFO)):
                raise ValueError('Indexed settlements must occupy natural land throughout all five regions.')
            home = self._coordinate(start_position)
            if home not in points:
                raise ValueError('The starting village must be an indexed settlement.')
        self.settlements = tuple(sorted(points))
        self._settlement_set = set(self.settlements)
        self.start_position = home
        if overrides is None:
            self._overrides[home] = '9'
        else:
            for override in overrides:
                if not isinstance(override, (list, tuple)) or len(override) != 3:
                    raise ValueError('Terrain overrides must be [row, column, tile].')
                coord = self._coordinate(override[:2])
                tile = override[2]
                if not isinstance(tile, str) or tile not in TILE_CODES:
                    raise ValueError('Unknown terrain override.')
                if coord in self._overrides:
                    raise ValueError('Duplicate terrain override.')
                if (tile in '29') != (coord in self._settlement_set):
                    raise ValueError('Settlement overrides must match the settlement index.')
                if tile == '9' and coord != home:
                    raise ValueError('The starting marker must belong to the starting village.')
                self._overrides[coord] = tile

    def _coordinate(self, point):
        if (not isinstance(point, (list, tuple)) or len(point) != 2
                or any(isinstance(value, bool) or not isinstance(value, int) for value in point)
                or not 0 < point[0] < self.height-1 or not 0 < point[1] < self.width-1):
            raise ValueError('World coordinates must be inside the playable boundary.')
        return tuple(point)

    def __len__(self):
        return self.height

    def __getitem__(self, row):
        if isinstance(row, slice):
            return [ChunkRow(self, r) for r in range(*row.indices(self.height))]
        if row < 0:
            row += self.height
        if not 0 <= row < self.height:
            raise IndexError('Terrain row outside world.')
        return ChunkRow(self, row)

    def __iter__(self):
        raise TypeError('Chunked terrain requires bounded views; iterate indexed settlements instead.')

    @lru_cache(maxsize=65536)
    def native_tile(self, coord):
        """Natural terrain without villages, player markers or saved alterations."""
        r, c = coord
        if not 0 <= r < self.height or not 0 <= c < self.width:
            raise IndexError('Terrain coordinate outside world.')
        if r in (0, self.height-1) or c in (0, self.width-1):
            return '3'
        region = self.layout.region(coord)
        if self.layout.is_wall(coord):
            return REGION_INFO[region]['wall_code']
        salt = self._salts[region]
        # Ocean and mountain classifications do not depend on moisture. Keep
        # the original fields and thresholds, but only sample fields that can
        # affect this tile's result.
        if region == 'eastern_sea':
            islands = self.noise.fractal(c/self._island_scale, r/self._island_scale, salt+307)
            if islands < .60:
                return 'o'
        elevation = self.noise.fractal(c/self._terrain_scale, r/self._terrain_scale, salt)
        mountain = ((region in ('central_continent', 'eastern_sea') and elevation > .73)
                    or (region in ('northern_plains', 'western_desert') and elevation > .75)
                    or (region == 'southern_border' and elevation > .57))
        frozen = region == 'northern_plains' and (r/self.height < .095 or elevation > .80)
        moisture = (0.0 if mountain or frozen else
                    self.noise.fractal(c/self._moisture_scale, r/self._moisture_scale, salt+103))
        if region == 'central_continent':
            tile = '3' if elevation > .73 else '1' if moisture > .57 else '0'
        elif region == 'northern_plains':
            tile = ('s' if r/self.height < .095 or elevation > .80 else
                    '3' if elevation > .75 else '1' if moisture > .83 else '0')
        elif region == 'southern_border':
            tile = '3' if elevation > .57 else '1' if moisture > .32 else '0'
        elif region == 'western_desert':
            tile = '3' if elevation > .75 else 'a' if moisture > .74 else 'd'
        else:
            return '3' if elevation > .73 else '1' if moisture > .52 else '0'
        if region in ('central_continent', 'northern_plains', 'southern_border'):
            # Contour bands form local, meandering branches throughout the land.
            # A main channel ties the northern and southern river systems together.
            channel = self.noise.value(c/220, r/220, 1703)
            drift = (self.noise.value(r/90, 0, 1709)-.5)*36
            if (.492 <= channel <= .508 or
                    r > self.height*.12 and abs(c-(self.width*.49+drift)) <= 2):
                tile = '5'
        return tile

    def preview_tile(self, coord):
        r, c = coord
        if not 0 <= r < self.height or not 0 <= c < self.width:
            raise IndexError('Terrain coordinate outside world.')
        coord = (r, c)
        if coord in self._overrides:
            return self._overrides[coord]
        return '2' if coord in self._settlement_set else self.native_tile(coord)

    def sample_tile(self, row, column):
        return self.preview_tile((row, column))

    def tile(self, row, column):
        if column < 0:
            column += self.width
        if not 0 <= row < self.height or not 0 <= column < self.width:
            raise IndexError('Terrain coordinate outside world.')
        coord = (row, column)
        if coord in self._overrides:
            return self._overrides[coord]
        if coord in self._settlement_set:
            return '2'
        key = row//self.chunk_size, column//self.chunk_size
        chunk = self._chunks.get(key)
        if chunk is None:
            top, left = key[0]*self.chunk_size, key[1]*self.chunk_size
            chunk = tuple(tuple(self.native_tile((r, c))
                          for c in range(left, min(self.width, left+self.chunk_size)))
                          for r in range(top, min(self.height, top+self.chunk_size)))
            self._chunks[key] = chunk
            if len(self._chunks) > self.max_chunks:
                self._chunks.popitem(last=False)
        else:
            self._chunks.move_to_end(key)
        return chunk[row%self.chunk_size][column%self.chunk_size]

    def set_tile(self, row, column, value):
        coord = self._coordinate((row, column))
        if not isinstance(value, str) or value not in TILE_CODES:
            raise ValueError('Unknown terrain code.')
        if (value in '29') != (coord in self._settlement_set):
            raise ValueError('Terrain changes cannot add or remove indexed settlements.')
        if value == '9' and coord != self.start_position:
            raise ValueError('The starting marker belongs to the starting village.')
        baseline = '2' if coord in self._settlement_set else self.native_tile(coord)
        if value == baseline:
            self._overrides.pop(coord, None)
        else:
            self._overrides[coord] = value

    def descriptor(self):
        return {'kind': 'chunked', 'version': 1, 'generation': self.generation,
                'seed': self.seed, 'width': self.width, 'height': self.height,
                'tile_km': self.tile_km, 'travel_version': self.travel_version,
                'settlements': [list(point) for point in self.settlements],
                'start_position': list(self.start_position),
                'overrides': [[r, c, tile] for (r, c), tile in sorted(self._overrides.items())]}

    @classmethod
    def from_descriptor(cls, data):
        required = {'kind', 'version', 'generation', 'seed', 'width', 'height',
                    'tile_km', 'travel_version', 'settlements', 'start_position', 'overrides'}
        if (not isinstance(data, dict) or set(data) != required or data['kind'] != 'chunked'
                or type(data['version']) is not int or data['version'] != 1
                or type(data['generation']) is not int or data['generation'] != 7
                or type(data['tile_km']) is not int or data['tile_km'] != TILE_KM
                or not isinstance(data['settlements'], list)
                or not isinstance(data['overrides'], list) or len(data['overrides']) > 100000):
            raise ValueError('Invalid chunked-world descriptor.')
        return cls(data['seed'], data['width'], data['height'], travel_version=data['travel_version'],
                   settlement_coords=data['settlements'], start_position=data['start_position'],
                   overrides=data['overrides'])

    def _place_settlements(self, count):
        """Fully index scattered clusters, with nearby partners at every village."""
        points, home = set(), None
        centers = {'central_continent':(.5, .5), 'northern_plains':(.18, .5),
                   'southern_border':(.79, .5), 'western_desert':(.5, .16),
                   'eastern_sea':(.5, .84)}
        per_region, extra = divmod(count, len(REGION_INFO))
        for index, region in enumerate(REGION_INFO):
            rng = random.Random(f'{self.seed}:chunk-settlements:{region}')
            target = per_region+(index < extra)
            placed, anchors = 0, []
            cy, cx = centers[region]

            def suitable(point, preferred=None):
                r, c = point
                return (0 < r < self.height-1 and 0 < c < self.width-1 and point not in points
                        and self.layout.region(point) == region
                        and self.native_tile(point) in (preferred or '01dsa3'))

            def choose(anchor=None, preferred=None):
                for attempt in range(4000):
                    if anchor is not None and attempt < 1000:
                        radius = max(8, min(80, 8+attempt//15))
                        point = (max(1, min(self.height-2, anchor[0]+rng.randint(-radius, radius))),
                                 max(1, min(self.width-2, anchor[1]+rng.randint(-radius, radius))))
                    else:
                        point = rng.randrange(1, self.height-1), rng.randrange(1, self.width-1)
                    if suitable(point, preferred):
                        return point
                # Extremely small/rare-habitat worlds can fall back to ordinary
                # natural ground, without placing a town at sea or in a wall.
                if preferred:
                    return choose(anchor)
                raise ValueError('World has insufficient land for the requested settlements.')

            # Seeded home/cold/oasis anchors still have nearby sister villages.
            first = choose((round(cy*self.height), round(cx*self.width)),
                           '01' if region == 'southern_border' else None)
            anchors.append(first)
            if region == 'southern_border':
                home = first
            while placed < target:
                if placed and placed%3 == 0:
                    preferred = 's' if region == 'northern_plains' and placed == 3 else (
                                'a' if region == 'western_desert' and placed == 3 else None)
                    anchor = ((round(self.height*.055), round(self.width*.5))
                              if preferred == 's' else None)
                    point = choose(anchor, preferred)
                    anchors.append(point)
                elif placed == 0:
                    point = first
                else:
                    point = choose(anchors[-1])
                points.add(point)
                placed += 1
        return tuple(points), home
