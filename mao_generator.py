"""Seedable, dependency-free terrain generation for the character map."""
import random
import math
import json
from pathlib import Path
from geography import Geography
from regions import CoherentNoise, REGION_INFO, region_layout
from naming import stable_number
from chunk_world import (ChunkTerrain, DEFAULT_CHUNKED_HEIGHT,
                         DEFAULT_CHUNKED_SETTLEMENTS, DEFAULT_CHUNKED_WIDTH)


DEFAULT_WORLD_WIDTH = 600
DEFAULT_WORLD_HEIGHT = 600
SETTLEMENT_AREA = 1200


def river_course(width, height, rng):
    """A broad, gently meandering channel near the central starting region."""
    if min(width, height) < 24:
        return
    half_width = 2 if min(width, height) >= 80 else 1
    anchor = width//2-min(12, width//6)
    x = anchor
    for y in range(1, height-1):
        x = max(max(2, anchor-6), min(min(width-3, anchor+6),
                                    x+rng.choice((-1, 0, 0, 1))))
        for bank in range(max(1, x-half_width), min(width-1, x+half_width+1)):
            yield y, bank


def restore_missing_river(terrain, seed, position, visited=(), routes=(), travel_version=1):
    """Add water to old riverless worlds without changing visited tiles or routes.

    Existing paths stay as natural land crossings. Only unvisited plains/forest
    become water, so no shorter paths, missing villages or changed freight times
    are introduced. Work on a copy; the on-disk save remains untouched.
    """
    if min(len(terrain), len(terrain[0])) < 24 or any(
            tile in ('5', '8') for row in terrain for tile in row):
        return terrain
    geo = Geography(terrain, seed, travel_version=travel_version)
    protected = set(visited) | {tuple(position)} | set(geo.settlements)
    for route in routes:
        path = geo.route(tuple(route['start']), tuple(route['end']))
        if path:
            protected.update(path['path'])
        # Funded journeys may still follow an older route after travel rules
        # change. Preserve both directions, not just today's preferred path.
        for journey in route.get('legacy_travel', {}).values():
            protected.update(tuple(point) for point in journey['path'])
    # Keep every previously reachable village accessible, including old worlds
    # whose trade network has not yet been activated.
    connected, remaining = {tuple(position)}, set(geo.settlements)-{tuple(position)}
    while remaining:
        start, end = min(((a,b) for a in connected for b in remaining),
                         key=lambda pair:(abs(pair[0][0]-pair[1][0])+abs(pair[0][1]-pair[1][1]),pair))
        path = geo.route(start,end)
        if path:
            protected.update(path['path'])
        connected.add(end); remaining.remove(end)
    restored = [row[:] for row in terrain]
    for r,c in river_course(geo.width,geo.height,random.Random(f'{seed}:restored-river')):
        if (r,c) not in protected and terrain[r][c] in ('0','1'):
            restored[r][c] = '5'
    return restored


class Map_generator:
    def __init__(self, width=None, height=None, resources=None, loc_locations=None,
                 cities=None, terrain_weights=None, seed=None, generation=7,
                 travel_version=2, settlements=None):
        width = (DEFAULT_CHUNKED_WIDTH if generation >= 7 else
                 DEFAULT_WORLD_WIDTH if generation >= 6 else 200) if width is None else width
        height = (DEFAULT_CHUNKED_HEIGHT if generation >= 7 else
                  DEFAULT_WORLD_HEIGHT if generation >= 6 else 200) if height is None else height
        if width < 3 or height < 3:
            raise ValueError('Map dimensions must be at least 3.')
        if settlements is not None and (isinstance(settlements, bool)
                or not isinstance(settlements, int) or settlements < 5):
            raise ValueError('Regional worlds need at least five settlements.')
        self.width, self.height = width, height
        self.cities = 12 if cities is None else cities
        self.settlement_target = (settlements if settlements is not None else
            min(DEFAULT_CHUNKED_SETTLEMENTS, max(15, round(width*height/SETTLEMENT_AREA)))
            if generation >= 7 and cities is None else
            max(15, round(width*height/SETTLEMENT_AREA)) if generation >= 6 and cities is None else
            max(15, 1+3*max(0, self.cities or 0)))
        self.seed = random.SystemRandom().getrandbits(63) if seed is None else seed
        self.rng = random.Random(self.seed)
        self.generation = generation
        if travel_version not in (1, 2):
            raise ValueError('Travel rules must be version 1 or 2.')
        self.travel_version = travel_version
        self.start_position = (height//2,width//2)

    def generate(self, filename=None):
        if self.generation >= 7 and min(self.width, self.height) >= 24:
            world = ChunkTerrain(self.seed, self.width, self.height,
                                 self.settlement_target, self.travel_version)
            self.start_position = world.start_position
            if filename is not None:
                Path(filename).write_text(json.dumps(world.descriptor()), encoding='utf-8')
            return world
        if self.generation <= 4 or min(self.width,self.height) < 24:
            return self._generate_legacy(filename)
        world = self._generate_large_regions() if self.generation >= 6 else self._generate_regions()
        if filename is not None:
            Path(filename).write_text('\n'.join(''.join(row) for row in world)+'\n',encoding='utf-8')
        return world

    def _generate_large_regions(self):
        """Keep terrain features at tile scale while filling the entire world.

        Older maps deliberately retain their original noise and placement rules.
        New worlds add settlements in spatial buckets, rather than growing a
        small spiral around each region's centre.
        """
        width, height = self.width, self.height
        layout = region_layout(self.seed, width, height)
        noise = CoherentNoise(f'{self.seed}:large-regional-terrain')
        salts = {region: stable_number(region)%10000 for region in REGION_INFO}
        world = [['0']*width for _ in range(height)]
        # A larger world contains more hills, forests and islands; their feature
        # sizes do not expand in proportion to the world's dimensions.
        terrain_scale = max(12, min(40, min(width, height)/5))
        moisture_scale = max(10, min(30, min(width, height)/6))
        island_scale = max(12, min(36, min(width, height)/4))
        for r in range(1, height-1):
            for c in range(1, width-1):
                region = layout.region((r, c))
                salt = salts[region]
                elevation = noise.fractal(c/terrain_scale, r/terrain_scale, salt)
                moisture = noise.fractal(c/moisture_scale, r/moisture_scale, salt+103)
                if region == 'central_continent':
                    tile = '3' if elevation > .73 else '1' if moisture > .57 else '0'
                elif region == 'northern_plains':
                    tile = ('s' if r/height < .095 or elevation > .80 else
                            '3' if elevation > .75 else '1' if moisture > .83 else '0')
                elif region == 'southern_border':
                    tile = '3' if elevation > .57 else '1' if moisture > .32 else '0'
                elif region == 'western_desert':
                    tile = '3' if elevation > .75 else 'a' if moisture > .74 else 'd'
                else:
                    islands = noise.fractal(c/island_scale, r/island_scale, salt+307)
                    tile = ('o' if islands < .60 else '3' if elevation > .73 else
                            '1' if moisture > .52 else '0')
                world[r][c] = tile
        self._large_rivers(world, layout, noise)
        for r, c in layout.wall_cells:
            world[r][c] = REGION_INFO[layout.region((r, c))]['wall_code']
        for row in world:
            row[0] = row[-1] = '3'
        world[0] = ['3']*width
        world[-1] = ['3']*width
        towns = self._spread_settlements(world, layout)
        if self.travel_version == 1:
            self._legacy_crossings(world, towns, self.start_position, generation=self.generation)
        r, c = self.start_position
        world[r][c] = '9'
        return world

    def _large_rivers(self, world, layout, noise):
        """Several visible meandering branches, without gaps in regional walls."""
        width, height = self.width, self.height
        half_width = 2 if min(width, height) >= 80 else 1
        land_regions = {'central_continent', 'southern_border', 'northern_plains'}

        def paint(r, c, vertical):
            for offset in range(-half_width, half_width+1):
                nr, nc = (r, c+offset) if vertical else (r+offset, c)
                if (0 < nr < height-1 and 0 < nc < width-1
                        and layout.region((nr, nc)) in land_regions):
                    world[nr][nc] = '5'

        # Tributaries meet the central channel instead of creating roads or
        # invented bridges. The northern frozen coast remains predominantly ice.
        for r in range(max(1, round(height*.12)), height-1):
            drift = (noise.value(r/max(18, height*.08), 0, 1703)-.5)*min(36, width*.07)
            paint(r, round(width*.49+drift), True)
        for index, level in enumerate((.19, .30, .50, .72, .84)):
            for c in range(max(1, round(width*.15)), min(width-1, round(width*.85))):
                drift = (noise.value(c/max(18, width*.08), index, 1729)-.5)*min(32, height*.065)
                paint(round(height*level+drift), c, False)

    def _spread_settlements(self, world, layout):
        """Choose bounded local samples across every inhabited regional district."""
        width, height = self.width, self.height
        candidates = {region: [] for region in REGION_INFO}
        for r in range(1, height-1):
            for c in range(1, width-1):
                if world[r][c] in '01dsa3':
                    candidates[layout.region((r, c))].append((r, c))
        centers = {'central_continent':(.5, .5), 'northern_plains':(.18, .5),
                   'southern_border':(.79, .5), 'western_desert':(.5, .16),
                   'eastern_sea':(.5, .84)}
        per_region, extra = divmod(self.settlement_target, len(REGION_INFO))
        minimum_distance = max(3, min(18, round(math.sqrt(width*height/self.settlement_target)*.34)))
        bucket_size = max(8, round(math.sqrt(width*height/self.settlement_target)))
        towns, occupied = set(), {}

        def nearby(point):
            r, c = point
            br, bc = r//minimum_distance, c//minimum_distance
            return any(abs(r-tr)+abs(c-tc) < minimum_distance
                       for y in range(br-1, br+2) for x in range(bc-1, bc+2)
                       for tr, tc in occupied.get((y, x), ()))

        def add(point, region, number):
            towns.add(point)
            occupied.setdefault((point[0]//minimum_distance, point[1]//minimum_distance), []).append(point)
            if region == 'southern_border' and number == 0:
                self.start_position = point
            world[point[0]][point[1]] = '2'

        for index, region in enumerate(REGION_INFO):
            rng = random.Random(f'{self.seed}:settlements:{region}')
            points = candidates[region]
            amount = per_region+(index < extra)
            cy, cx = centers[region]
            # Preserve a playable Southern Border home, a real northern snow
            # settlement, an oasis settlement, and coverage of both districts.
            for number in range(min(3, amount)):
                choices = [point for point in points if not nearby(point)]
                if not choices:
                    break
                target = round(cy*height), round(cx*width)
                if region == 'southern_border' and number == 0:
                    choices = [p for p in choices if world[p[0]][p[1]] in '01'] or choices
                elif region == 'northern_plains' and number == 1:
                    target = round(height*.055), round(width*.5)
                    choices = [p for p in choices if world[p[0]][p[1]] == 's'] or choices
                elif region == 'western_desert' and number == 1:
                    choices = [p for p in choices if world[p[0]][p[1]] == 'a'] or choices
                elif number == 2:
                    districts = {layout.district(p)[1] for p in towns if layout.region(p) == region}
                    choices = [p for p in choices if layout.district(p)[1] not in districts] or choices
                add(min(choices, key=lambda p:(abs(p[0]-target[0])+abs(p[1]-target[1]), p)), region, number)
            placed = sum(layout.region(p) == region for p in towns)
            buckets = {}
            for point in points:
                if point not in towns:
                    buckets.setdefault((point[0]//bucket_size, point[1]//bucket_size), []).append(point)
            keys = list(buckets)
            rng.shuffle(keys)
            for bucket in buckets.values():
                rng.shuffle(bucket)
            while placed < amount and keys:
                remaining = []
                for key in keys:
                    bucket = buckets[key]
                    # At most 48 candidates per bucket per round; preference for
                    # habitable ground still leaves distant desert/ice clans.
                    options = []
                    for _ in range(min(48, len(bucket))):
                        point = bucket.pop()
                        if not nearby(point):
                            options.append(point)
                    if options:
                        preferred = [p for p in options if world[p[0]][p[1]] in '01a']
                        add(rng.choice(preferred or options), region, placed)
                        placed += 1
                    if bucket:
                        remaining.append(key)
                    if placed == amount:
                        break
                keys = remaining
                rng.shuffle(keys)
        return towns

    def _generate_regions(self):
        width,height = self.width,self.height
        layout = region_layout(self.seed,width,height)
        noise = CoherentNoise(f'{self.seed}:regional-terrain')
        salts = {region: stable_number(region)%10000 for region in REGION_INFO}
        world = [['0']*width for _ in range(height)]
        for r in range(1,height-1):
            for c in range(1,width-1):
                region = layout.region((r,c))
                salt = salts[region]
                elevation = noise.fractal(c/width*9,r/height*9,salt)
                moisture = noise.fractal(c/width*12,r/height*12,salt+103)
                if region == 'central_continent':
                    tile = '3' if elevation > .73 else '1' if moisture > .57 else '0'
                elif region == 'northern_plains':
                    tile = ('s' if r/height < .09 or elevation > .78 else
                            '3' if elevation > .76 else '1' if moisture > .83 else '0')
                elif region == 'southern_border':
                    tile = '3' if elevation > .57 else '1' if moisture > .32 else '0'
                elif region == 'western_desert':
                    tile = '3' if elevation > .75 else 'a' if moisture > .75 else 'd'
                else:
                    islands = noise.fractal(c/width*7,r/height*7,salt+307)
                    tile = ('o' if islands < .62 else '3' if elevation > .73 else
                            '1' if moisture > .52 else '0')
                world[r][c] = tile
        # Rivers remain broad character channels. They stop at the regional
        # barriers rather than painting gaps through the walls.
        for r,c in river_course(width,height,random.Random(f'{self.seed}:river')):
            if layout.region((r,c)) in ('central_continent','southern_border','northern_plains') and r >= height*.16:
                world[r][c] = '5'
        for r,c in layout.wall_cells:
            world[r][c] = REGION_INFO[layout.region((r,c))]['wall_code']
        for row in world:
            row[0] = row[-1] = '3'
        world[0] = ['3']*width
        world[-1] = ['3']*width
        # The academy begins in a normal Southern Border clan village. Other
        # regions receive several settlements on both sides of their districts.
        centers = {'central_continent':(.5,.5),'northern_plains':(.18,.5),
                   'southern_border':(.79,.5),'western_desert':(.5,.16),
                   'eastern_sea':(.5,.84)}
        candidates = {region: [] for region in REGION_INFO}
        for r in range(1,height-1):
            for c in range(1,width-1):
                if world[r][c] in ('0','1','d','s','a','3'):
                    candidates[layout.region((r,c))].append((r,c))
        towns = set()
        targets = self.settlement_target
        per_region, extra = divmod(targets,5)
        for index,region in enumerate(REGION_INFO):
            cy,cx = centers[region]
            amount = per_region+(index < extra)
            for number in range(amount):
                if number == 0:
                    target = round(cy*height),round(cx*width)
                elif region == 'northern_plains' and number == 1:
                    target = round(height*.055),round(width*.5)
                else:
                    angle = number*2.3999632297
                    spread = min(width,height)*(.035+.018*number)
                    target = (round(cy*height+spread*math.sin(angle)),
                              round(cx*width+spread*math.cos(angle)))
                choices = [point for point in candidates[region] if point not in towns
                           and all(abs(point[0]-tr)+abs(point[1]-tc) >= 3 for tr,tc in towns)]
                if not choices:
                    continue
                # The player's home is ordinary forest/plains, not an icecap,
                # mountaintop, trading capital or artificial border passage.
                if region == 'southern_border' and number == 0:
                    lowlands = [point for point in choices if world[point[0]][point[1]] in ('0','1')]
                    choices = lowlands or choices
                elif region == 'northern_plains' and number == 1:
                    snowlands = [point for point in choices if world[point[0]][point[1]] == 's']
                    choices = snowlands or choices
                elif region == 'western_desert' and number == 1:
                    oases = [point for point in choices if world[point[0]][point[1]] == 'a']
                    choices = oases or choices
                if number == 2:
                    districts = {layout.district(point)[1] for point in towns
                                 if layout.region(point) == region}
                    if len(districts) == 1:
                        other_district = [point for point in choices
                                          if layout.district(point)[1] not in districts]
                        choices = other_district or choices
                point = min(choices,key=lambda p:(abs(p[0]-target[0])+abs(p[1]-target[1]),p))
                towns.add(point)
                if region == 'southern_border' and number == 0:
                    self.start_position = point
                world[point[0]][point[1]] = '2'
        if self.travel_version == 1:
            self._legacy_crossings(world, towns, self.start_position, generation=5)
        r,c = self.start_position
        world[r][c] = '9'
        return world

    def _generate_legacy(self, filename=None):
        rng = self.rng
        world = [[rng.choice('0011') for _ in range(self.width)] for _ in range(self.height)]
        # Smooth neighboring terrain to form wooded regions, retaining character tiles.
        for _ in range(2):
            world = [[('1' if sum(world[ny][nx] == '1'
                       for ny in range(max(0, y-1), min(self.height, y+2))
                       for nx in range(max(0, x-1), min(self.width, x+2))) >= 5 else '0')
                      for x in range(self.width)] for y in range(self.height)]
        width, height = self.width, self.height
        if min(width, height) >= 24:
            for x0 in range(width//5, width-1, max(12, width//4)):
                x = x0
                for y in range(1, height-1):
                    x = max(2, min(width-3, x+rng.choice((-1, 0, 0, 1))))
                    world[y][x] = world[y][x+1] = '3'
            for r,c in river_course(width,height,rng):
                world[r][c] = '5'
        for row in world:
            row[0] = row[-1] = '3'
        world[0] = ['3'] * width
        world[-1] = ['3'] * width
        center = (height//2, width//2)
        towns = {center}
        anchors = [center] + [(rng.randrange(1, height-1), rng.randrange(1, width-1))
                              for _ in range(self.cities or 0)]
        for r, c in anchors:
            towns.add((r, c))
            if min(width, height) >= 24:
                for _ in range(2):
                    towns.add((max(1, min(height-2, r+rng.choice((-6, -4, 4, 6)))),
                               max(1, min(width-2, c+rng.choice((-6, -4, 4, 6))))))
        suitable = {center}
        for r, c in towns-{center}:
            choices = [(nr, nc) for nr in range(max(1, r-5), min(height-1, r+6))
                       for nc in range(max(1, c-5), min(width-1, c+6)) if world[nr][nc] in ('0', '1')]
            if choices:
                suitable.add(min(choices, key=lambda p: (abs(p[0]-r)+abs(p[1]-c), p)))
        towns = suitable
        for r, c in towns:
            world[r][c] = '2'
        if self.travel_version == 1:
            self._legacy_crossings(world, towns, center, generation=4, seed=0)
        world[center[0]][center[1]] = '9'
        if filename is not None:
            Path(filename).write_text('\n'.join(''.join(row) for row in world) + '\n', encoding='utf-8')
        return world

    def _legacy_crossings(self, world, towns, start_position, generation, seed=None):
        """Reconstruct old maps only when explicitly requested for migration."""
        connected, remaining = {start_position}, towns-{start_position}
        geo = Geography(world, self.seed if seed is None else seed,
                        generation=generation, travel_version=1)
        while remaining:
            start, end = min(((a, b) for a in connected for b in remaining),
                             key=lambda pair: (abs(pair[0][0]-pair[1][0])+abs(pair[0][1]-pair[1][1]), pair))
            route = geo.route(start, end, True)
            if route:
                for r, c in route['path']:
                    if world[r][c] == '3':
                        world[r][c] = '7'
                    elif world[r][c] == '5':
                        world[r][c] = '8'
                geo.route.cache_clear()
            connected.add(end)
            remaining.remove(end)
