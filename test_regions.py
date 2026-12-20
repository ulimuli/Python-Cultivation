"""Physical five-region boundaries, terrain identities and shared travel costs."""
from collections import Counter, defaultdict, deque
import unittest

from geography import Geography
from mao_generator import Map_generator
from regions import REGION_INFO


class FiveRegionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.generator = Map_generator(seed=12,generation=5)
        cls.world = cls.generator.generate()
        cls.start = cls.generator.start_position
        cls.terrain = [row[:] for row in cls.world]
        cls.terrain[cls.start[0]][cls.start[1]] = '2'
        cls.geo = Geography(cls.terrain,12,generation=5)

    def test_seeded_world_and_ordinary_southern_start(self):
        other = Map_generator(seed=12,generation=5)
        self.assertEqual(self.world,other.generate())
        self.assertEqual(self.start,other.start_position)
        self.assertEqual(self.geo.region(self.start)['major_region'],'southern_border')
        self.assertEqual(sum(row.count('9') for row in self.world),1)
        self.assertNotIn('6',{tile for row in self.world for tile in row})
        self.assertFalse(any(tile in '78' for row in self.world for tile in row))
        self.assertGreaterEqual(len(self.geo.settlements),30)
        self.assertLessEqual(len(self.geo.settlements),40)
        regions = {self.geo.region(coord)['major_region'] for coord in self.geo.settlements}
        self.assertEqual(regions,set(REGION_INFO))
        for region in regions:
            districts = {self.geo.region(coord)['id'] for coord in self.geo.settlements
                         if self.geo.region(coord)['major_region'] == region}
            self.assertEqual(len(districts),2)
        snowy = [coord for coord in self.geo.settlements
                 if self.geo.region(coord)['major_region'] == 'northern_plains'
                 and self.geo.region(coord)['terrain'] == 's']
        self.assertTrue(snowy)

    def test_regions_have_distinct_landscapes(self):
        counts = defaultdict(Counter)
        for r,row in enumerate(self.terrain):
            for c,tile in enumerate(row):
                if 0 < r < len(self.terrain)-1 and 0 < c < len(row)-1:
                    counts[self.geo.layout.region((r,c))][tile] += 1
        share = lambda region,tiles: sum(counts[region][tile] for tile in tiles)/counts[region].total()
        self.assertGreater(share('northern_plains','0'),.5)
        self.assertGreater(share('northern_plains','s'),.15)
        self.assertGreater(share('western_desert','d'),.7)
        self.assertGreater(share('western_desert','a'),0)
        self.assertLess(share('western_desert','a'),.15)
        self.assertGreater(share('eastern_sea','o'),.65)
        self.assertGreater(share('southern_border','13'),.65)
        self.assertGreater(share('central_continent','0'),.4)

    def test_major_regions_are_connected_landmasses(self):
        layout = self.geo.layout
        for region in REGION_INFO:
            cells = {(r,c) for r in range(layout.height) for c in range(layout.width)
                     if layout.region((r,c)) == region}
            start = min(cells)
            pending,seen = deque([start]),{start}
            while pending:
                r,c = pending.popleft()
                for point in ((r-1,c),(r+1,c),(r,c-1),(r,c+1)):
                    if point in cells and point not in seen:
                        seen.add(point)
                        pending.append(point)
            self.assertEqual(seen,cells,region)

    def test_every_border_retains_both_regional_walls(self):
        layout = self.geo.layout
        boundaries = 0
        for r in range(1,self.geo.height-1):
            for c in range(1,self.geo.width-1):
                for nr,nc in ((r+1,c),(r,c+1)):
                    if nr >= self.geo.height-1 or nc >= self.geo.width-1:
                        continue
                    left,right = layout.region((r,c)),layout.region((nr,nc))
                    if left != right:
                        boundaries += 1
                        self.assertEqual(self.terrain[r][c],REGION_INFO[left]['wall_code'])
                        self.assertEqual(self.terrain[nr][nc],REGION_INFO[right]['wall_code'])
        self.assertGreater(boundaries,200)

    def test_all_settlements_reachable_with_shared_rank_three_time(self):
        crossed = set()
        for town in self.geo.settlements:
            route = self.geo.route(self.start,town)
            self.assertIsNotNone(route)
            elapsed = sum(self.geo.step_hours(a,b,rank=3)
                          for a,b in zip(route['path'],route['path'][1:]))
            self.assertEqual(route['hours'],max(4,elapsed))
            crossed.update(wall['region'] for wall in route['walls'])
        self.assertEqual(crossed,set(REGION_INFO))

    def test_walls_suppress_higher_ranks_and_weak_sections_are_not_holes(self):
        costs = []
        for coord in self.geo.layout.wall_cells:
            wall = self.geo.wall(coord)
            if wall:
                low = self.geo.step_hours(coord,coord,rank=1)
                high = self.geo.step_hours(coord,coord,rank=5)
                self.assertGreater(high,low)
                costs.append((wall['strength'],self.geo.step_hours(coord,coord),wall['weak']))
        weak,strong = min(costs),max(costs)
        self.assertTrue(weak[2])
        self.assertLess(weak[1],strong[1])
        self.assertGreater(weak[1],12)

    def test_sea_passage_and_two_sided_boundary_route(self):
        terrain = [list('333333333'),list('32CCSSo23'),list('333333333')]
        geo = Geography(terrain,7,generation=5)
        route = geo.route((1,1),(1,7))
        self.assertIsNotNone(route)
        self.assertEqual({wall['region'] for wall in route['walls']},
                         {'central_continent','southern_border'})
        self.assertEqual([terrain[r][c] for r,c in route['path']],list('2CCSSo2'))

    def test_legacy_generation_and_routes_remain_explicit(self):
        generator = Map_generator(60,50,cities=4,seed=1,generation=4,travel_version=1)
        terrain = generator.generate()
        self.assertEqual(generator.start_position,(25,30))
        self.assertEqual(terrain[25][30],'9')
        self.assertFalse(any(tile in 'dsoaCNSEW' for row in terrain for tile in row))
        terrain = [list('3333333'),list('3268233'),list('3333333')]
        geo = Geography(terrain,1,generation=4,travel_version=1)
        self.assertEqual(geo.route((1,1),(1,4)),
                         {'path':[(1,1),(1,2),(1,3),(1,4)],'hours':16,'risk':6})
        self.assertIsNone(geo.wall((1,2)))
        self.assertNotIn('major_region',geo.region((1,2)))


if __name__ == '__main__':
    unittest.main()
