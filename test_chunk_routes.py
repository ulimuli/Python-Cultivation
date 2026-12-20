"""Physical journeys must remain valid without materializing continents."""
import unittest

from chunk_world import ChunkTerrain
from geography import Geography


class ChunkRouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.terrain = ChunkTerrain(143,16000,16000,settlements=15)
        cls.geo = Geography(cls.terrain,143)

    def check_route(self,start,end):
        route = self.geo.route(start,end)
        self.assertEqual((route['path'][0],route['path'][-1]),(start,end))
        self.assertTrue(all(abs(a[0]-b[0])+abs(a[1]-b[1]) == 1
                            for a,b in zip(route['path'],route['path'][1:])))
        self.assertEqual(route['hours'],sum(self.geo.step_hours(a,b)
                            for a,b in zip(route['path'],route['path'][1:])))
        return route

    def test_local_routes_and_live_travel_costs(self):
        start = self.terrain.start_position
        end = (start[0],start[1]+8)
        self.check_route(start,end)
        self.terrain[end[0]][end[1]] = '5'
        self.assertEqual(self.geo.step_hours(start,end),24)
        self.geo.route.cache_clear()
        forward = self.check_route(start,end)
        misses = self.geo._canonical_chunk_route.cache_info().misses
        backward = self.check_route(end,start)
        self.assertEqual(self.geo._canonical_chunk_route.cache_info().misses,misses)
        self.assertEqual(backward['path'],list(reversed(forward['path'])))
        self.assertEqual(backward['hours'],forward['hours']-12)
        for route in (forward,backward):
            self.assertEqual(route['cumulative_hours'][0],0)
            self.assertEqual(route['cumulative_hours'][-1],route['hours'])

    def test_distant_routes_cross_actual_regional_walls(self):
        by_region = {}
        for coord in self.terrain.settlements:
            by_region.setdefault(self.terrain.layout.region(coord),coord)
        route = self.check_route(by_region['northern_plains'],by_region['southern_border'])
        self.assertGreater(len(route['path']),100)
        self.assertTrue(route['walls'])
        # Route and regional-color queries use point samples, never chunk grids.
        before = len(self.terrain._chunks)
        self.geo.region(by_region['northern_plains'])
        self.assertEqual(len(self.terrain._chunks),before)
        self.check_route(by_region['southern_border'],by_region['northern_plains'])

    def test_indexed_connectivity_and_large_market_catchments(self):
        components,count = self.geo.settlement_components()
        self.assertEqual(count,1)
        self.assertEqual(set(components),set(self.terrain.settlements))
        self.assertIsNone(self.geo.route((0,0),self.terrain.start_position))
        start = self.terrain.start_position
        district = self.geo.region(start)['id']
        local = [p for p in self.terrain.settlements if self.geo.region(p)['id'] == district]
        self.assertGreaterEqual(len(local),2)
        self.assertLessEqual(max(abs(p[0]-start[0])+abs(p[1]-start[1]) for p in local),160)
