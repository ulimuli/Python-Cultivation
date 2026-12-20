"""Terrain optimizations retain historical noise, frontiers and tile results."""
import math
import random
import unittest
from unittest.mock import patch

from chunk_world import ChunkRegionLayout, ChunkTerrain
from regions import CoherentNoise, REGION_INFO


def historical_corner(seed, x, y, salt):
    number = (seed ^ (x * 374761393) ^ (y * 668265263) ^ (salt * 1442695041)) & 0xffffffff
    number = ((number ^ (number >> 13)) * 1274126177) & 0xffffffff
    number ^= number >> 16
    return number / 0xffffffff


def historical_value(noise, x, y, salt=0):
    ix, iy = math.floor(x), math.floor(y)
    tx, ty = x-ix, y-iy
    tx, ty = tx*tx*(3-2*tx), ty*ty*(3-2*ty)
    top = historical_corner(noise.seed, ix, iy, salt)*(1-tx)+historical_corner(noise.seed, ix+1, iy, salt)*tx
    bottom = historical_corner(noise.seed, ix, iy+1, salt)*(1-tx)+historical_corner(noise.seed, ix+1, iy+1, salt)*tx
    return top*(1-ty)+bottom*ty


def historical_region(layout, r, c):
    x, y = (c+.5)/layout.width*2-1, (r+.5)/layout.height*2-1
    x += (layout.noise.value(c/layout.width*3, r/layout.height*3, 91)-.5)*.12
    y += (layout.noise.value(c/layout.width*3, r/layout.height*3, 113)-.5)*.12
    if abs(x) < .35 and abs(y) < .35:
        return 'central_continent'
    if abs(y) >= abs(x):
        return 'northern_plains' if y < 0 else 'southern_border'
    return 'western_desert' if x < 0 else 'eastern_sea'


def historical_wall(layout, coord):
    r, c = coord
    if not 0 < r < layout.height-1 or not 0 < c < layout.width-1:
        return False

    def border(point):
        y, x = point
        if not 0 < y < layout.height-1 or not 0 < x < layout.width-1:
            return False
        region = historical_region(layout, y, x)
        return any(historical_region(layout, ny, nx) != region
                   for ny, nx in ((y-1, x), (y+1, x), (y, x-1), (y, x+1)))

    return (border(coord) or min(layout.width, layout.height) >= 120
            and layout.wall_strength(coord) > .46
            and any(border(point) for point in ((r-1, c), (r+1, c), (r, c-1), (r, c+1))))


def historical_tile(world, coord):
    """The original generation-seven tile recipe, including unused fields."""
    r, c = coord
    if r in (0, world.height-1) or c in (0, world.width-1):
        return '3'
    region = world.layout.region(coord)
    if world.layout.is_wall(coord):
        return REGION_INFO[region]['wall_code']
    salt = world._salts[region]
    scale = max(12, min(40, min(world.width, world.height)/5))
    elevation = world.noise.fractal(c/scale, r/scale, salt)
    moisture = world.noise.fractal(c/max(10, scale*.75), r/max(10, scale*.75), salt+103)
    if region == 'central_continent':
        tile = '3' if elevation > .73 else '1' if moisture > .57 else '0'
    elif region == 'northern_plains':
        tile = ('s' if r/world.height < .095 or elevation > .80 else
                '3' if elevation > .75 else '1' if moisture > .83 else '0')
    elif region == 'southern_border':
        tile = '3' if elevation > .57 else '1' if moisture > .32 else '0'
    elif region == 'western_desert':
        tile = '3' if elevation > .75 else 'a' if moisture > .74 else 'd'
    else:
        islands = world.noise.fractal(c/max(12, scale*.9), r/max(12, scale*.9), salt+307)
        return ('o' if islands < .60 else '3' if elevation > .73 else
                '1' if moisture > .52 else '0')
    if region in ('central_continent', 'northern_plains', 'southern_border'):
        channel = world.noise.value(c/220, r/220, 1703)
        drift = (world.noise.value(r/90, 0, 1709)-.5)*36
        if (.492 <= channel <= .508 or
                r > world.height*.12 and abs(c-(world.width*.49+drift)) <= 2):
            tile = '5'
    return tile


class TerrainPerformanceTests(unittest.TestCase):
    def test_noise_matches_original_arithmetic_including_negative_coordinates(self):
        rng = random.Random(804)
        for seed in ('old-world:geography', 0, 2**63-1):
            noise = CoherentNoise(seed)
            coordinates = [(0, 0), (-1, -1), (-.000001, -.25), (12.5, -7.25)]
            coordinates += [(rng.uniform(-2000, 2000), rng.uniform(-2000, 2000)) for _ in range(200)]
            for x, y in coordinates:
                salt = rng.randrange(-10000, 10000)
                self.assertEqual(noise.value(x, y, salt), historical_value(noise, x, y, salt))
                total, weight, denominator = 0.0, 1.0, 0.0
                for octave in range(3):
                    total += weight*historical_value(noise, x, y, salt+octave*17)
                    denominator += weight
                    x, y, weight = x*2, y*2, weight*.5
                self.assertEqual(noise.fractal(x/8, y/8, salt), total/denominator)

    def test_lattice_caches_have_finite_limits_and_survive_eviction(self):
        noise = CoherentNoise('bounded noise')
        expected = noise.value(-.25, -18.125, 96)
        for index in range(9000):
            noise.value(index*2+.1, index*3+.2, index%5)
        for cache in (noise.corner, noise._cell):
            self.assertEqual(cache.cache_info().maxsize, 8192)
            self.assertLessEqual(cache.cache_info().currsize, 8192)
        self.assertEqual(noise.value(-.25, -18.125, 96), expected)

    def test_region_and_wall_shortcuts_match_historical_frontiers(self):
        rng = random.Random(195)
        for seed, width, height in ((12, 160, 160), (1, 97, 137), (184, 16000, 16000)):
            layout = ChunkRegionLayout(seed, width, height)
            points = [(r, c) for r in range(0, height, max(1, height//31))
                      for c in range(0, width, max(1, width//31))]
            points += [(rng.randrange(height), rng.randrange(width)) for _ in range(1000)]
            for coord in points:
                self.assertEqual(layout.region(coord), historical_region(layout, *coord), coord)
                self.assertEqual(layout.is_wall(coord), historical_wall(layout, coord), coord)

    def test_continent_interior_does_not_sample_warp_or_wall_noise(self):
        layout = ChunkRegionLayout(189, 16000, 16000)
        with patch.object(layout.noise, 'value', side_effect=AssertionError('Unneeded warp')):
            with patch.object(layout, 'wall_strength', side_effect=AssertionError('Unneeded strength')):
                self.assertEqual(layout.region((8000, 8000)), 'central_continent')
                self.assertFalse(layout.is_wall((8000, 8000)))

    def test_all_tile_classifications_and_saved_descriptor_are_preserved(self):
        rng = random.Random(416)
        for seed, size in ((12, 160), (184, 16000)):
            world = ChunkTerrain(seed, size, size, settlements=15)
            original_descriptor = world.descriptor()
            points = [(r, c) for r in range(0, size, max(1, size//100))
                      for c in range(0, size, max(1, size//100))]
            points += [(rng.randrange(size), rng.randrange(size)) for _ in range(2000)]
            observed = set()
            for coord in points:
                actual = world.native_tile(coord)
                self.assertEqual(actual, historical_tile(world, coord), coord)
                observed.add(actual)
            self.assertTrue({'0', '1', '3', '5', 'd', 's', 'o'} <= observed)
            self.assertEqual(world.descriptor(), original_descriptor)
            self.assertEqual(world._chunks, {})


if __name__ == '__main__':
    unittest.main()
