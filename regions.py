"""Seeded geography of the five regions; wall costs are game abstractions.

The names and colours belong to the novel's five regional walls. Weak sections
remain walls: crossing a border always traverses the walls of both regions.
"""
from functools import lru_cache
import math

from naming import stable_number


REGION_INFO = {
    'central_continent': {'name': 'Central Continent', 'wall_name': 'Saint regional wall',
        'wall_code': 'C', 'wall_color': '#eee0aa', 'specialty': 'Food path', 'farmland_percent': 195},
    'northern_plains': {'name': 'Northern Plains', 'wall_name': 'Licorice regional wall',
        'wall_code': 'N', 'wall_color': '#99c77d', 'specialty': 'Ice and snow path', 'farmland_percent': 110},
    'southern_border': {'name': 'Southern Border', 'wall_name': 'Miasma regional wall',
        'wall_code': 'S', 'wall_color': '#b687d3', 'specialty': 'Wood path', 'farmland_percent': 150},
    'eastern_sea': {'name': 'Eastern Sea', 'wall_name': 'Blue Water regional wall',
        'wall_code': 'E', 'wall_color': '#559bd7', 'specialty': 'Water path', 'farmland_percent': 80},
    'western_desert': {'name': 'Western Desert', 'wall_name': 'Raging Flame regional wall',
        'wall_code': 'W', 'wall_color': '#df795c', 'specialty': 'Fire path', 'farmland_percent': 45},
}
WALL_REGIONS = {info['wall_code']: region for region, info in REGION_INFO.items()}
NEW_TILES = frozenset('dsoaCNSEW')


class CoherentNoise:
    """Small deterministic value noise with independent octave fields."""
    def __init__(self, seed):
        self.seed = stable_number(str(seed))

    @lru_cache(maxsize=8192)
    def corner(self, x, y, salt):
        number = (self.seed ^ (x * 374761393) ^ (y * 668265263) ^ (salt * 1442695041)) & 0xffffffff
        number = ((number ^ (number >> 13)) * 1274126177) & 0xffffffff
        number ^= number >> 16
        return number / 0xffffffff

    @lru_cache(maxsize=8192)
    def _cell(self, x, y, salt):
        # Adjacent map letters usually interpolate the same lattice square.
        # Cache its four corners together to use one cache lookup per sample.
        return (self.corner(x, y, salt), self.corner(x+1, y, salt),
                self.corner(x, y+1, salt), self.corner(x+1, y+1, salt))

    def value(self, x, y, salt=0):
        ix, iy = math.floor(x), math.floor(y)
        tx, ty = x-ix, y-iy
        tx, ty = tx*tx*(3-2*tx), ty*ty*(3-2*ty)
        a, b, c, d = self._cell(ix, iy, salt)
        top = a*(1-tx)+b*tx
        bottom = c*(1-tx)+d*tx
        return top*(1-ty)+bottom*ty

    def fractal(self, x, y, salt=0, octaves=3):
        total, weight, denominator = 0.0, 1.0, 0.0
        for octave in range(octaves):
            total += weight*self.value(x, y, salt+octave*17)
            denominator += weight
            x, y, weight = x*2, y*2, weight*.5
        return total/denominator


class RegionLayout:
    """Contiguous cardinal regions around a central, softly warped continent."""
    def __init__(self, seed, width, height):
        self.seed, self.width, self.height = seed, width, height
        self.noise = CoherentNoise(f'{seed}:regional-geography')
        self.cells = [[self._region(r, c) for c in range(width)] for r in range(height)]
        # One or two cells on each side: the two neighbouring walls never merge
        # into an invented shared wall, and no passage erases either barrier.
        thickness = 2 if min(width, height) >= 120 else 1
        edge = set()
        for r in range(1, height-1):
            for c in range(1, width-1):
                if any(self.cells[nr][nc] != self.cells[r][c]
                       for nr, nc in ((r-1,c),(r+1,c),(r,c-1),(r,c+1))):
                    edge.add((r,c))
        self.wall_cells = set(edge)
        for _ in range(thickness-1):
            extended = set(self.wall_cells)
            for r,c in self.wall_cells:
                for nr,nc in ((r-1,c),(r+1,c),(r,c-1),(r,c+1)):
                    if (0 < nr < height-1 and 0 < nc < width-1
                            and self.wall_strength((nr,nc)) > .46):
                        extended.add((nr,nc))
            self.wall_cells = extended

    def _region(self, r, c):
        interior = self._interior_region(r, c)
        if interior is not None:
            return interior
        x, y = (c+.5)/self.width*2-1, (r+.5)/self.height*2-1
        # Coarse, bounded distortions preserve large connected landmasses while
        # avoiding square borders and making every seed's frontier distinct.
        x += (self.noise.value(c/self.width*3, r/self.height*3, 91)-.5)*.12
        y += (self.noise.value(c/self.width*3, r/self.height*3, 113)-.5)*.12
        if abs(x) < .35 and abs(y) < .35:
            return 'central_continent'
        if abs(y) >= abs(x):
            return 'northern_plains' if y < 0 else 'southern_border'
        return 'western_desert' if x < 0 else 'eastern_sea'

    def _interior_region(self, r, c, padding=0):
        """Region guaranteed by the warp bounds for this padded square."""
        x, y = (c+.5)/self.width*2-1, (r+.5)/self.height*2-1
        # Each warp is bounded by .06. Well inside a region neither noise
        # sample can change membership; only the frontier needs them. The
        # small extra margin keeps comparisons clear of floating-point edges.
        ax, ay = abs(x), abs(y)
        dx, dy = padding*2/self.width, padding*2/self.height
        if ax+dx < .289 and ay+dy < .289:
            return 'central_continent'
        if ay-dy > .411 and ay-ax-dx-dy > .121:
            return 'northern_plains' if y < 0 else 'southern_border'
        if ax-dx > .411 and ax-ay-dx-dy > .121:
            return 'western_desert' if x < 0 else 'eastern_sea'
        return None

    def region(self, coord):
        r,c = coord
        return self.cells[r][c]

    def wall_strength(self, coord):
        r,c = coord
        value = self.noise.fractal(c/max(7,self.width*.09), r/max(7,self.height*.09), 271)
        # Broad low-strength stretches attract mortal caravans naturally.
        return round(.18+.82*value, 3)

    def district(self, coord, generation=5):
        r,c = coord
        region = self.region(coord)
        if generation >= 7:
            # Continent-sized worlds retain village-to-city catchments rather
            # than promoting every sparse village to a separate market capital.
            return region, r//1600, c//1600
        if generation >= 6:
            # Local market catchments grow with the land rather than keeping
            # every village in an entire half-region tied to one distant city.
            return region, r//120, c//120
        axis = r/self.height if region in ('western_desert','eastern_sea') else c/self.width
        return region, int(axis >= .5)


@lru_cache(maxsize=12)
def region_layout(seed, width, height):
    return RegionLayout(seed, width, height)
