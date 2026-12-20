"""Bounded, camera-independent terrain samples for interactive letter maps.

The display is a preview, never the simulation's terrain. Local one-tile views
remain exact. Distant ground reuses a power-of-two world grid, while settlements,
regional frontiers and the main river retain their real world coordinates.
"""
from collections import OrderedDict
import math


_WALLS = frozenset('CNSEW')
_GROUND = {'6': '0', '7': '3', '8': '5'}


class TerrainTileCache:
    """An LRU of immutable world samples shared by camera positions and layers.

    A cache belongs to one terrain/economy pair, and clears when either changes.
    The worker owns its cache; a synchronous caller must use its own instance.
    Neither cache size nor work depends on the world's population.
    """
    def __init__(self, max_tiles=32768, max_samples=262144, max_regions=65536):
        if (type(max_tiles) is not int or type(max_samples) is not int or type(max_regions) is not int
                or min(max_tiles, max_samples, max_regions) < 1):
            raise ValueError('Terrain cache limits must be positive integers.')
        self.max_tiles, self.max_samples = max_tiles, max_samples
        self.max_regions = max_regions
        self.tiles, self.samples, self.regions = OrderedDict(), OrderedDict(), OrderedDict()
        self.styles = OrderedDict()
        self.terrain = self.economy = None
        self.sample_misses = 0
        self.sample_hits = self.tile_hits = self.tile_misses = 0

    def clear(self):
        self.tiles.clear(); self.samples.clear(); self.regions.clear(); self.styles.clear()
        self.sample_misses = 0
        self.sample_hits = self.tile_hits = self.tile_misses = 0

    def stats(self):
        return {'tiles': len(self.tiles), 'tile_limit': self.max_tiles,
                'samples': len(self.samples), 'sample_limit': self.max_samples,
                'regions': len(self.regions), 'region_limit': self.max_regions, 'styles': len(self.styles),
                'sample_hits': self.sample_hits, 'sample_misses': self.sample_misses,
                'tile_hits': self.tile_hits, 'tile_misses': self.tile_misses}

    def bind(self, economy, terrain):
        if self.terrain is not terrain or self.economy is not economy:
            self.clear()
            self.economy, self.terrain = economy, terrain

    @staticmethod
    def _retain(cache, key, value, limit):
        cache[key] = value
        if len(cache) > limit:
            cache.popitem(last=False)
        return value

    def sample(self, coord):
        try:
            value = self.samples.pop(coord)
            self.sample_hits += 1
        except KeyError:
            value = self.terrain.sample_tile(*coord)
            self.sample_misses += 1
        return self._retain(self.samples, coord, value, self.max_samples)

    def region(self, coord):
        try:
            value = self.regions.pop(coord)
        except KeyError:
            value = self.terrain.layout.region(coord)
        return self._retain(self.regions, coord, value, self.max_regions)

    def prefetch(self, coordinates, checkpoint=None, *, unique=False):
        """Batch immutable noise when NumPy is installed; scalar fallback works."""
        missing = (coord for coord in coordinates if coord not in self.samples)
        coordinates = tuple(missing) if unique else tuple(dict.fromkeys(missing))
        if len(coordinates) < 64: return
        from map_terrain_numpy import sample_tiles
        # Bounded batches keep cancellation prompt even for Detailed previews.
        for offset in range(0, len(coordinates), 8192):
            if checkpoint: checkpoint()
            part = coordinates[offset:offset+8192]
            tiles = sample_tiles(self.terrain, part)
            if tiles is None: return
            for coord, tile in zip(part, tiles):
                self._retain(self.samples, coord, tile, self.max_samples)
                self.sample_misses += 1

    def node(self, stride, row, column):
        key = stride, row, column
        try:
            value = self.tiles.pop(key)
            self.tile_hits += 1
        except KeyError:
            self.tile_misses += 1
            terrain = self.terrain
            top, left = row*stride, column*stride
            bottom, right = min(terrain.height, top+stride), min(terrain.width, left+stride)
            coord = (top+bottom-1)//2, (left+right-1)//2
            tile = self.sample(coord)
            # Indexed villages are drawn independently, not stretched into a
            # large rectangle when a distant sample lands on a village.
            if coord in terrain._settlement_set:
                tile = terrain.native_tile(coord)
            # Neighboring grid tiles share corner lookups. The far edge may
            # belong to the next tile; including it also catches a frontier
            # falling exactly between two cached ground tiles.
            corner_bottom, corner_right = min(terrain.height-1, bottom), min(terrain.width-1, right)
            corners = ((top, left), (top, corner_right),
                       (corner_bottom, left), (corner_bottom, corner_right))
            regions = tuple(self.region(point) for point in corners)
            value = tile, coord, regions
        return self._retain(self.tiles, key, value, self.max_tiles)

    def style(self, key, coord, tile, mode, group):
        key = key, mode, group
        try:
            value = self.styles.pop(key)
        except KeyError:
            if mode == 'Regions' and tile not in _WALLS and tile != '5':
                from map_modes import REGION_SYMBOLS, REGION_COLORS
                glyph = REGION_SYMBOLS[self.region(coord)]
                color = REGION_COLORS[glyph]
            else:
                glyph = self.economy.symbol(coord, tile, mode, group)
                color = self.economy.color(coord, tile, mode, glyph)
            value = glyph, color
        return self._retain(self.styles, key, value, self.max_tiles)

    def render(self, economy, terrain, request, previous=None, checkpoint=None):
        """Synchronous entry point with the same frame shape as render_frame."""
        from map_rendering import fast_render_frame
        return fast_render_frame(economy, terrain, request, previous, checkpoint, cache=self)


def _stride(request):
    top, left, bottom, right = request.bounds
    # Display quality controls distinct ground evaluations, not the number of
    # letters. Even a 4K window can retain every letter without 90k noise calls.
    budget = max(256, (request.preview_limit or 24000)//6)
    size = math.sqrt((bottom-top)*(right-left)/budget)
    return 1 << max(0, math.ceil(math.log2(max(1, size))))


def preview_frame(economy, terrain, request, cache, checkpoint=None):
    """Assemble cached ground and exact features without touching live markets."""
    from regions import REGION_INFO
    top, left, bottom, right = request.bounds
    rows, columns = bottom-top, right-left
    width, height, mode, group = request.width, request.height, request.mode, request.group
    stride = _stride(request)
    cache.bind(economy, terrain)
    row_bounds = [(top+y*rows//height, top+(y+1)*rows//height) for y in range(height)]
    column_bounds = [(left+x*columns//width, left+(x+1)*columns//width) for x in range(width)]
    row_centers = [(a+b-1)//2 for a, b in row_bounds]
    column_centers = [(a+b-1)//2 for a, b in column_bounds]
    row_nodes = [r//stride for r in row_centers]
    column_nodes = [c//stride for c in column_centers]
    node_rows, node_columns = tuple(dict.fromkeys(row_nodes)), tuple(dict.fromkeys(column_nodes))
    centers = []
    for node_row in node_rows:
        for node_column in node_columns:
            if (stride, node_row, node_column) not in cache.tiles:
                a, c = node_row*stride, node_column*stride
                b, d = min(terrain.height, a+stride), min(terrain.width, c+stride)
                centers.append(((a+b-1)//2, (c+d-1)//2))
    cache.prefetch(centers, checkpoint, unique=True)
    nodes, styled, mixed = {}, {}, set()
    for node_row in node_rows:
        if checkpoint: checkpoint()
        for node_column in node_columns:
            key = node_row, node_column
            tile, coord, regions = cache.node(stride, *key)
            nodes[key] = tile, coord, regions
            if len(set(regions)) > 1: mixed.add(key)
            # A center on a frontier must not stretch that wall across a whole
            # ground tile. The frontier pass below draws its actual location.
            if tile in _WALLS:
                region = cache.region(coord)
                tile = {'central_continent': '0', 'northern_plains': '0',
                        'southern_border': '1', 'western_desert': 'd', 'eastern_sea': 'o'}[region]
            styled[key] = cache.style((stride, *key), coord, _GROUND.get(tile, tile), mode, group)
    result = []
    for y, (a, b) in enumerate(row_bounds):
        if checkpoint: checkpoint()
        node_row, center_row = row_nodes[y], row_centers[y]
        line = []
        for x, (c, d) in enumerate(column_bounds):
            key = node_row, column_nodes[x]
            coord = nodes[key][1]
            if not (a <= coord[0] < b and c <= coord[1] < d):
                coord = center_row, column_centers[x]
            glyph, color = styled[key]
            if key in mixed and mode == 'Regions' and glyph != '~':
                from map_modes import REGION_SYMBOLS, REGION_COLORS
                glyph = REGION_SYMBOLS[cache.region(coord)]
                color = REGION_COLORS[glyph]
            line.append((glyph, color, coord))
        result.append(line)

    def index(coord):
        r, c = coord
        if top <= r < bottom and left <= c < right:
            return ((r-top+1)*height-1)//rows, ((c-left+1)*width-1)//columns
        return None

    def feature(coord, glyph=None, tile=None):
        cell = index(coord)
        if cell is None: return
        y, x = cell
        if tile is None: tile = cache.sample(coord)
        if glyph is None: glyph = economy.symbol(coord, tile, mode, group)
        color = economy.color(coord, tile, mode, glyph)
        if glyph in ('@', 'V'):
            color = {'@': '#ffc76b', 'V': '#d6b76d'}[glyph]
        result[y][x] = glyph, color, coord

    # Preserve the narrow north-south river at every zoom. Its existing terrain
    # recipe gives an exact coordinate without searching every ground tile.
    for row in row_centers:
        if checkpoint: checkpoint()
        if row <= terrain.height*.12: continue
        drift = (terrain.noise.value(row/90, 0, 1709)-.5)*36
        column = round(terrain.width*.49+drift)
        coord = row, column
        if (index(coord) is not None
                and cache.region(coord) in ('central_continent', 'northern_plains', 'southern_border')
                and cache.sample(coord) == '5'):
            feature(coord, tile='5')

    # Mixed corner regions identify the few grid tiles crossing a frontier.
    # Trace those tiles at display precision, using actual adjacent world tiles
    # on both sides of each wall. Noise for all the interior ground is skipped.
    wall_candidates = {}
    def boundary(start, end):
        major = cache.region(start)
        if cache.region(end) == major: return
        a, b = start, end
        while max(abs(a[0]-b[0]), abs(a[1]-b[1])) > 1:
            middle = (a[0]+b[0])//2, (a[1]+b[1])//2
            if cache.region(middle) == major: a = middle
            else: b = middle
        for coord in (a, b):
            cell = index(coord)
            if cell is None or not (0 < coord[0] < terrain.height-1 and 0 < coord[1] < terrain.width-1):
                continue
            tile = terrain._overrides.get(coord, REGION_INFO[cache.region(coord)]['wall_code'])
            if tile in _WALLS:
                wall_candidates.setdefault(cell, {})[coord] = tile

    for (node_row, node_column), (_, _, regions) in nodes.items():
        if len(set(regions)) < 2: continue
        if checkpoint: checkpoint()
        a, c = node_row*stride, node_column*stride
        b, d = min(terrain.height, a+stride)-1, min(terrain.width, c+stride)-1
        y0, y1 = index((max(top, a), max(left, c))), index((min(bottom-1, b), min(right-1, d)))
        if y0 is None or y1 is None: continue
        for y in range(y0[0], y1[0]+1):
            r = row_centers[y]
            if a <= r <= b: boundary((r, c), (r, d))
        for x in range(y0[1], y1[1]+1):
            col = column_centers[x]
            if c <= col <= d: boundary((a, col), (b, col))
    for (y, x), candidates in wall_candidates.items():
        center = row_centers[y], column_centers[x]
        coord = min(candidates, key=lambda point: (abs(point[0]-center[0])+abs(point[1]-center[1]), point))
        feature(coord, tile=candidates[coord])

    towns, matching = {}, {}
    for coord in economy.geography.settlements:
        cell = index(coord)
        if cell is None: continue
        if cell not in towns or coord < towns[cell]: towns[cell] = coord
        if group != 'All goods' and mode not in ('Terrain', 'Regions', 'Routes', 'Danger'):
            if any(spec[0] == group for spec in economy.specs(coord, '2')):
                if cell not in matching or coord < matching[cell]: matching[cell] = coord
    towns.update(matching)
    for coord in towns.values():
        feature(coord, glyph='V' if mode == 'Regions' else None, tile='2')
    for coord in economy.hubs:
        feature(coord, glyph='@', tile='2')
    return result
