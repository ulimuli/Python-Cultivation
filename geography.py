"""Physical routes shared by world generation, caravans and player travel."""
from functools import lru_cache
from collections import Counter, deque
import heapq

from naming import given_name, stable_number
from regions import NEW_TILES, REGION_INFO, WALL_REGIONS, region_layout

TERRAIN_NAMES = {'0': 'Plains', '1': 'Forest', '2': 'Settlement', '3': 'Mountains',
                 '5': 'River', '6': 'Plains', '7': 'Mountains', '8': 'River',
                 'd': 'Desert dunes', 's': 'Snow and ice', 'o': 'Open sea', 'a': 'Oasis',
                 **{info['wall_code']: info['wall_name'] for info in REGION_INFO.values()}}
# Geography and travel rules have separate versions. Existing freight contracts
# can retain their original times while the same terrain uses simpler movement.
BASE_TRAVEL_HOURS = 12
TERRAIN_SPEED = {'0': 1, '1': 2/3, '2': 1, '3': .5, '5': .5,
                 '6': 1, '7': .5, '8': .5, 'd': .6, 's': .5,
                 'o': .5, 'a': 1,
                 **{info['wall_code']: 12/64 for info in REGION_INFO.values()}}
TRAVEL_HOURS = {tile: round(BASE_TRAVEL_HOURS/speed)
                for tile, speed in TERRAIN_SPEED.items()}
LEGACY_TRAVEL_HOURS = {'0': 12, '1': 18, '2': 6, '6': 4, '7': 24, '8': 6,
                       'd': 20, 's': 24, 'o': 16, 'a': 12, 'C': 64, 'N': 64,
                       'S': 64, 'E': 64, 'W': 64}
REGIONS = (('Bamboo hills', 'Wood path', 180), ('Iron ridges', 'Metal path', 90),
           ('River terraces', 'Water path', 190), ('Red earth uplands', 'Earth path', 130),
           ('Fertile valleys', 'Food path', 200), ('Windward slopes', 'Wind path', 110))


class Geography:
    def __init__(self, terrain, seed, region_size=32, generation=None, travel_version=2):
        self.terrain, self.seed = terrain, seed
        self.region_size = region_size
        self.height, self.width = len(terrain), len(terrain[0])
        if travel_version not in (1, 2):
            raise ValueError('Travel rules must be version 1 or 2.')
        self.travel_version = travel_version
        self.chunked = bool(getattr(terrain, 'is_chunked', False))
        self.generation = (terrain.generation if self.chunked else
                           5 if any(tile in NEW_TILES for row in terrain for tile in row) else 4
                           ) if generation is None else generation
        self.layout = (terrain.layout if self.chunked else
                       region_layout(seed, self.width, self.height) if self.generation >= 5 else None)
        self._wall_cache = {}
        self.settlements = (terrain.settlements if self.chunked else
                            tuple((r, c) for r, row in enumerate(terrain)
                                  for c, tile in enumerate(row) if tile == '2'))
        self._settlement_districts = self._cluster_districts() if self.chunked else {}
        # A world has roughly one circuit per settlement, with a separately
        # priced return leg. Keep both legs instead of evicting most of a large
        # network whenever its caravan markers are drawn.
        self._entry_costs = None
        self._all_traversable = False
        self._canonical_chunk_route = lru_cache(maxsize=max(256,len(self.settlements)+16))(self._find_chunk_route)
        cached_route = lru_cache(maxsize=max(256, len(self.settlements)*2+16))(self._route)
        self.route = cached_route
        original_clear = cached_route.cache_clear

        def clear_routes():
            original_clear()
            self._entry_costs = None
            self._wall_cache.clear()
            self._canonical_chunk_route.cache_clear()

        self.route.cache_clear = clear_routes

    def tile(self, coord):
        tile = (self.terrain.preview_tile(coord) if self.chunked else
                self.terrain[coord[0]][coord[1]])
        return '2' if self.chunked and tile == '9' else tile

    def _cluster_districts(self):
        """Nearby village clusters trade locally before cities span continents.

        A fixed continent-sized catchment would make even a village's ordinary
        supplies travel for years. Spatial buckets index nearby settlements;
        each connected local cluster chooses its own market city at bootstrap.
        """
        parents = {point:point for point in self.settlements}
        def root(point):
            while parents[point] != point:
                parents[point] = parents[parents[point]]
                point = parents[point]
            return point
        buckets = {}
        regions = {point:self.layout.region(point) for point in self.settlements}
        for point in self.settlements:
            row,col = point
            br,bc = row//160,col//160
            for r in range(br-1,br+2):
                for c in range(bc-1,bc+2):
                    for other in buckets.get((r,c),()):
                        if regions[point] == regions[other] and abs(row-other[0])+abs(col-other[1]) <= 160:
                            a,b = root(point),root(other)
                            parents[max(a,b)] = min(a,b)
            buckets.setdefault((br,bc),[]).append(point)
        return {point:(regions[point],*root(point)) for point in self.settlements}

    def region(self, coord):
        r, c = coord
        if self.layout:
            major = WALL_REGIONS.get(self.tile(coord), self.layout.region(coord))
            info = REGION_INFO[major]
            tile = self.tile(coord)
            if tile == '2' or tile == '9' or tile in WALL_REGIONS:
                nearby = Counter(self.tile((nr,nc))
                    for nr in range(max(1,r-2),min(self.height-1,r+3))
                    for nc in range(max(1,c-2),min(self.width-1,c+3))
                    if self.tile((nr,nc)) in ('0','1','3','5','7','8','d','s','o','a'))
                tile = min(nearby, key=lambda value:(-nearby[value],value)) if nearby else '0'
            farmland = round(info['farmland_percent']*
                {'d': .35, 's': .5, 'o': .35, '3': .6, 'a': 2.4}.get(tile,1))
            specialty = {'s':'Ice and snow path','o':'Water path','a':'Water path',
                         '1':'Wood path','3':'Earth path','5':'Water path','8':'Water path'
                         }.get(tile, info['specialty'])
            return {'id': self._settlement_districts.get(coord,self.layout.district(coord, self.generation)), 'name': info['name'],
                    'major_region': major, 'biome': TERRAIN_NAMES.get(tile,'Plains'),
                    'terrain': tile, 'specialty': specialty,
                    'farmland_percent': max(20,min(250,farmland))}
        number = stable_number(f'{self.seed}:region:{r//self.region_size}:{c//self.region_size}')
        biome, specialty, farmland = REGIONS[number % len(REGIONS)]
        return {'id': (r//self.region_size, c//self.region_size),
                'name': given_name(number) + ' region', 'biome': biome,
                'specialty': specialty, 'farmland_percent': farmland}

    def wall(self, coord):
        r,c = coord
        tile = self.tile(coord)
        if not self.layout or tile not in WALL_REGIONS:
            return None
        if coord not in self._wall_cache:
            major = WALL_REGIONS[tile]
            info = REGION_INFO[major]
            strength = self.layout.wall_strength(coord)
            self._wall_cache[coord] = {'region': major, 'name': info['wall_name'],
                'color': info['wall_color'], 'strength': strength, 'weak': strength <= .46}
        return self._wall_cache[coord]

    def speed_factor(self, coord, rank=3):
        """Movement speed relative to plains, shared by people and caravans.

        Mountains and water halve speed; regional walls apply suppression that
        grows with cultivation rank. No built passages or crossing tiles are
        needed. Borders remain outside the playable world.
        """
        r,c = coord
        if not 0 < r < self.height-1 or not 0 < c < self.width-1:
            return None
        tile = self.tile(coord)
        hours = LEGACY_TRAVEL_HOURS if self.travel_version == 1 else TRAVEL_HOURS
        if tile not in hours:
            return None
        wall = self.wall((r,c))
        if wall:
            mortal_rank = max(1,min(5,int(rank)))
            delay = BASE_TRAVEL_HOURS+wall['strength']*(16+8*mortal_rank*mortal_rank)
            return BASE_TRAVEL_HOURS/round(delay)
        return (BASE_TRAVEL_HOURS/hours[tile] if self.travel_version == 1
                else TERRAIN_SPEED[tile])

    def step_hours(self, start, end, rank=3):
        """One tile always covers the same distance: time is base time / speed."""
        speed = self.speed_factor(end, rank)
        return round(BASE_TRAVEL_HOURS/speed) if speed is not None else None

    def _route(self, start, end, build=False):
        """Find a route using the shared movement speeds and wall suppression."""
        start, end = tuple(start), tuple(end)
        if self.chunked:
            return self._chunk_route(start,end)
        if self.travel_version == 2:
            return self._modern_route(start, end)
        # Keep the original Dijkstra order for old contracted routes. New large
        # maps use an admissible Manhattan bound to avoid exploring the world
        # for every local journey.
        lower_bound = 6 if self.travel_version == 1 else BASE_TRAVEL_HOURS
        heuristic = (lambda point: (abs(point[0]-end[0])+abs(point[1]-end[1]))*lower_bound
                     ) if self.layout or self.travel_version == 2 else (lambda point: 0)
        queue = [(heuristic(start), 0, start)]
        costs, previous = {start: 0}, {}
        while queue:
            _, cost, here = heapq.heappop(queue)
            if cost != costs[here]:
                continue
            if here == end:
                path = [here]
                while here != start:
                    here = previous[here]
                    path.append(here)
                path.reverse()
                risks = {'0': 12, '1': 35, '2': 2, '3': 45, '5': 15,
                            '6': 8, '7': 45, '8': 15,
                            'd':38,'s':30,'o':32,'a':12}
                if self.travel_version == 1:
                    risks.update({'3': 55, '5': 55})
                risk = sum(risks.get(self.terrain[r][c], 55)
                           for r, c in path) // max(1, len(path))
                route = {'path': path, 'hours': max(4, cost), 'risk': min(65, risk)}
                if self.layout:
                    walls = {}
                    for coord in path:
                        wall = self.wall(coord)
                        if wall:
                            walls.setdefault(wall['region'],dict(wall))
                    route['walls'] = list(walls.values())
                return route
            r, c = here
            for nr, nc in ((r-1, c), (r+1, c), (r, c-1), (r, c+1)):
                if not 0 < nr < self.height-1 or not 0 < nc < self.width-1:
                    continue
                tile = self.terrain[nr][nc]
                step = self.step_hours(here,(nr,nc))
                if step is None:
                    if not build or self.travel_version != 1:
                        continue
                    step = 60 if tile == '3' else 48
                candidate = cost + step
                if candidate < costs.get((nr, nc), float('inf')):
                    costs[nr, nc] = candidate
                    previous[nr, nc] = here
                    heapq.heappush(queue, (candidate+heuristic((nr,nc)),candidate, (nr, nc)))
        return None

    def _modern_costs(self):
        """Compact Rank 3 entry times; terrain is immutable between cache clears."""
        if self._entry_costs is not None:
            return self._entry_costs
        costs = bytearray(self.width*self.height)
        all_traversable = True
        for r in range(1, self.height-1):
            offset = r*self.width
            for c in range(1, self.width-1):
                tile = self.terrain[r][c]
                step = TRAVEL_HOURS.get(tile, 0)
                if self.layout and tile in WALL_REGIONS:
                    step = round(BASE_TRAVEL_HOURS+self.layout.wall_strength((r,c))*88)
                costs[offset+c] = step
                if not step:
                    all_traversable = False
        self._entry_costs = costs
        self._all_traversable = all_traversable
        return costs

    def settlement_components(self):
        """Find settlement connectivity without retaining a dictionary per tile.

        Every supported modern terrain is traversable, including mountains,
        water and regional walls. A valid rectangular interior is therefore
        connected by construction. Imported maps with unknown barriers still
        receive an exact flood fill, as do historical travel rules.
        """
        if not self.settlements:
            return {}, 0
        if self.chunked:
            # Procedural interiors contain only supported, traversable terrain.
            return dict.fromkeys(self.settlements,0),1
        if self.travel_version == 2:
            costs = self._modern_costs()
            if self._all_traversable and all(0 < r < self.height-1 and 0 < c < self.width-1
                                             for r,c in self.settlements):
                return dict.fromkeys(self.settlements, 0), 1
        else:
            costs = bytearray(self.width*self.height)
            for r in range(1, self.height-1):
                offset = r*self.width
                for c in range(1, self.width-1):
                    costs[offset+c] = self.terrain[r][c] in LEGACY_TRAVEL_HOURS
        towns = {r*self.width+c: (r,c) for r,c in self.settlements}
        visited = bytearray(len(costs))
        components, number = {}, 0
        for start in self.settlements:
            if start in components:
                continue
            index = start[0]*self.width+start[1]
            queue = deque([index]); visited[index] = 1
            components[start] = number
            while queue:
                here = queue.popleft()
                for point in (here-self.width, here+self.width, here-1, here+1):
                    if 0 <= point < len(costs) and costs[point] and not visited[point]:
                        visited[point] = 1; queue.append(point)
                        if point in towns:
                            components[towns[point]] = number
            number += 1
        return components, number

    def _modern_route(self, start, end):
        """A* over integer cell indices; entry times retain directed travel costs."""
        width, height = self.width, self.height
        if not all(0 <= r < height and 0 <= c < width for r,c in (start,end)):
            return None
        entry = self._modern_costs()
        origin, destination = start[0]*width+start[1], end[0]*width+end[1]
        end_r, end_c = end
        bound = (abs(start[0]-end_r)+abs(start[1]-end_c))*BASE_TRAVEL_HOURS
        queue = [(bound, 0, origin)]
        costs, previous = {origin: 0}, {}
        infinity = len(entry)*255+1
        while queue:
            _, cost, here = heapq.heappop(queue)
            if cost != costs[here]:
                continue
            if here == destination:
                path = [here]
                while here != origin:
                    here = previous[here]
                    path.append(here)
                path = [divmod(point,width) for point in reversed(path)]
                risks = {'0':12,'1':35,'2':2,'3':45,'5':15,'6':8,'7':45,'8':15,
                         'd':38,'s':30,'o':32,'a':12}
                risk = sum(risks.get(self.terrain[r][c],55) for r,c in path)//len(path)
                route = {'path':path,'hours':max(4,cost),'risk':min(65,risk)}
                if self.layout:
                    walls = {}
                    for coord in path:
                        wall = self.wall(coord)
                        if wall:
                            walls.setdefault(wall['region'],dict(wall))
                    route['walls'] = list(walls.values())
                return route
            for point in (here-width, here+width, here-1, here+1):
                if not 0 <= point < len(entry) or not entry[point]:
                    continue
                candidate = cost+entry[point]
                if candidate < costs.get(point,infinity):
                    costs[point] = candidate
                    previous[point] = here
                    r,c = divmod(point,width)
                    heuristic = (abs(r-end_r)+abs(c-end_c))*BASE_TRAVEL_HOURS
                    heapq.heappush(queue,(candidate+heuristic,candidate,point))
        return None

    def route_hours(self, start, end):
        """Directed duration without allocating a reversed physical path.

        Canonical paths include both endpoints' entry costs. A return journey
        pays the original source instead of the original destination; all
        interior terrain and wall costs are unchanged.
        """
        start, end = tuple(start), tuple(end)
        if not self.chunked:
            route = self.route(start, end)
            return None if route is None else route['hours']
        a, b = sorted((start, end))
        route = self._canonical_chunk_route(a, b)
        if route is None:
            return None
        if start == a:
            return route['hours']
        return max(4, route['cumulative_hours'][-1]+
                   route['entry_steps'][0]-route['entry_steps'][-1])

    def _chunk_route(self, start, end):
        # An entry-weighted path pays every tile except its source. Reversing
        # any candidate changes its price by the same endpoint difference, so
        # search a canonical direction once and reuse its actual return path.
        a,b = sorted((start,end))
        route = self._canonical_chunk_route(a,b)
        if route is None or start == a:
            return route
        steps = tuple(reversed(route['entry_steps']))
        cumulative = [0]
        for step in steps[1:]: cumulative.append(cumulative[-1]+step)
        return dict(route,path=list(reversed(route['path'])),
                    entry_steps=steps,cumulative_hours=tuple(cumulative),
                    hours=max(4,cumulative[-1]),walls=list(reversed(route['walls'])))

    def _find_chunk_route(self, start, end):
        """Exact local A*, bounded corridors for distant journeys on huge land.

        Long-distance candidates still walk every physical tile and pay its
        terrain/wall cost. Their search avoids allocating a continent-sized
        grid. Locally optimal paths use the same A* costs as dense worlds.
        """
        if not all(0 < r < self.height-1 and 0 < c < self.width-1 for r,c in (start,end)):
            return None
        distance = abs(start[0]-end[0])+abs(start[1]-end[1])
        if distance <= 100:
            margin = 16
            top,bottom = max(1,min(start[0],end[0])-margin),min(self.height-2,max(start[0],end[0])+margin)
            left,right = max(1,min(start[1],end[1])-margin),min(self.width-2,max(start[1],end[1])+margin)
            pending = [(distance*12,0,start)]
            best,previous = {start:0},{}
            while pending:
                _,cost,here = heapq.heappop(pending)
                if cost != best[here]: continue
                if here == end:
                    path = [here]
                    while here != start:
                        here = previous[here]; path.append(here)
                    path.reverse()
                    return self._chunk_path(path)
                r,c = here
                for point in ((r-1,c),(r+1,c),(r,c-1),(r,c+1)):
                    if not top <= point[0] <= bottom or not left <= point[1] <= right: continue
                    step = self._chunk_step(point)
                    candidate = cost+step
                    if candidate < best.get(point,float('inf')):
                        best[point] = candidate; previous[point] = here
                        bound = (abs(point[0]-end[0])+abs(point[1]-end[1]))*12
                        heapq.heappush(pending,(candidate+bound,candidate,point))
        def segment(a,b):
            r,c = a
            while r != b[0]:
                r += 1 if b[0] > r else -1
                yield r,c
            while c != b[1]:
                c += 1 if b[1] > c else -1
                yield r,c
        candidates = []
        # Two elbow paths and a central corridor offer distinct crossings and
        # are inexpensive to evaluate even across many thousands of tiles.
        for points in ((start,(start[0],end[1]),end),
                       (start,(end[0],start[1]),end),
                       (start,((start[0]+end[0])//2,start[1]),
                        ((start[0]+end[0])//2,end[1]),end)):
            path = [start]
            for a,b in zip(points,points[1:]): path.extend(segment(a,b))
            candidates.append(self._chunk_path(path))
        return min(candidates,key=lambda route:route['hours'])

    def _chunk_step(self, coord):
        tile = self.tile(coord)
        if tile in WALL_REGIONS:
            return round(12+self.layout.wall_strength(coord)*88)
        return TRAVEL_HOURS[tile]

    def _chunk_path(self,path):
        risks = {'0':12,'1':35,'2':2,'3':45,'5':15,'d':38,'s':30,'o':32,'a':12}
        walls, hours, risk = {}, 0, 0
        steps,cumulative = [],[0]
        for index,point in enumerate(path):
            tile = self.tile(point)
            risk += risks.get(tile,55)
            if tile in WALL_REGIONS:
                wall = self.wall(point)
                walls.setdefault(wall['region'],dict(wall))
                step = round(12+wall['strength']*88)
            else:
                step = TRAVEL_HOURS[tile]
            steps.append(step)
            if index:
                hours += step; cumulative.append(hours)
        return dict(path=path,hours=max(4,hours),risk=min(65,risk//len(path)),walls=list(walls.values()),
                    entry_steps=tuple(steps),cumulative_hours=tuple(cumulative))

    def neighbors(self, coord, count=2):
        candidates = sorted((p for p in self.settlements if p != coord),
                            key=lambda p: (abs(p[0]-coord[0])+abs(p[1]-coord[1]), p))
        nearby = [(p, route) for p in candidates[:count+2]
                  if (route := self.route(coord, p)) is not None][:count]
        # Three-village clusters must not form isolated trading triangles while
        # longer routes lead to other regions. Keep a local supplier and,
        # where reachable, reserve the other connection for a regional partner.
        distance = lambda p: abs(p[0]-coord[0])+abs(p[1]-coord[1])
        if count >= 2 and len(nearby) == count and all(distance(p) < 16 for p, _ in nearby):
            regional = [p for p in candidates if distance(p) >= 16]
            for partner in regional[:count+2]:
                if (route := self.route(coord, partner)) is not None:
                    nearby[-1] = (partner, route)
                    break
        return nearby
