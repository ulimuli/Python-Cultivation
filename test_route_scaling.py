"""Large-world routing remains physical, directed and bounded in memory."""
import heapq
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from geography import Geography
from hub_trade import HubTrade
from economy import DAY


def plain_world(width, height):
    return ([list('3'*width)]+[list('3'+'0'*(width-2)+'3') for _ in range(height-2)]
            +[list('3'*width)])


def minimum_hours(geo, start, end):
    """Independent Dijkstra oracle using public movement costs."""
    queue, best = [(0,start)], {start:0}
    while queue:
        hours, here = heapq.heappop(queue)
        if best[here] != hours:
            continue
        if here == end:
            return max(4,hours)
        r,c = here
        for point in ((r-1,c),(r+1,c),(r,c-1),(r,c+1)):
            step = geo.step_hours(here,point)
            if step is not None and hours+step < best.get(point,float('inf')):
                best[point] = hours+step
                heapq.heappush(queue,(hours+step,point))
    return None


class RouteScalingTests(unittest.TestCase):
    def test_chunk_duration_uses_exact_directed_cost_without_reversing_path(self):
        from chunk_world import ChunkTerrain
        geo = Geography(ChunkTerrain(184,64000,64000,settlements=20),184,generation=7)
        start,end = geo.settlements[0],geo.settlements[-1]
        expected = [geo.route(start,end)['hours'],geo.route(end,start)['hours']]
        with patch.object(geo,'_chunk_route',side_effect=AssertionError('Duration built a full path')):
            self.assertEqual(geo.route_hours(start,end),expected[0])
            self.assertEqual(geo.route_hours(end,start),expected[1])
        geo.route.cache_clear()
        self.assertEqual(geo.route_hours(end,start),expected[1])

    def test_modern_routes_have_minimum_directed_time_through_every_biome(self):
        terrain = plain_world(28,22)
        tiles = '0135dsoCaENW'
        for r in range(1,21):
            for c in range(1,27):
                terrain[r][c] = tiles[(r*13+c*7)%len(tiles)]
        terrain[2][2] = terrain[18][24] = '2'
        geo = Geography(terrain,184,generation=6)
        for start,end in (((2,2),(18,24)),((18,24),(2,2)),((4,3),(15,11))):
            with self.subTest(start=start,end=end):
                route = geo.route(start,end)
                self.assertEqual(route['hours'],minimum_hours(geo,start,end))
                self.assertEqual(route['hours'],sum(geo.step_hours(a,b)
                    for a,b in zip(route['path'],route['path'][1:])))
                self.assertEqual(route['path'][0],start)
                self.assertEqual(route['path'][-1],end)
                self.assertTrue(all(abs(a[0]-b[0])+abs(a[1]-b[1]) == 1
                    for a,b in zip(route['path'],route['path'][1:])))
        self.assertEqual(len(geo._entry_costs),28*22)
        wall = next((r,c) for r,row in enumerate(terrain) for c,tile in enumerate(row) if tile == 'N')
        self.assertLess(geo.step_hours((2,2),wall,1),geo.step_hours((2,2),wall,5))

    def test_known_modern_world_is_connected_without_per_tile_speed_calls(self):
        terrain = plain_world(600,600)
        for r,c in ((20,20),(20,580),(580,20),(580,580)):
            terrain[r][c] = '2'
        for r in range(1,599):
            terrain[r][300] = '5'
            terrain[r][301] = '3'
        geo = Geography(terrain,1,generation=4)
        with patch.object(geo,'step_hours',side_effect=AssertionError('Connectivity does not need movement times.')):
            components,count = geo.settlement_components()
        self.assertEqual(count,1)
        self.assertEqual(set(components),set(geo.settlements))
        self.assertEqual(set(components.values()),{0})

    def test_imported_unknown_barriers_and_legacy_mountains_keep_components(self):
        for travel_version,barrier in ((2,'?'),(1,'3')):
            with self.subTest(travel_version=travel_version):
                terrain = plain_world(20,12)
                for r in range(1,11):
                    terrain[r][10] = barrier
                for r,c in ((2,2),(8,2),(2,17),(8,17)):
                    terrain[r][c] = '2'
                geo = Geography(terrain,1,generation=4,travel_version=travel_version)
                components,count = geo.settlement_components()
                self.assertEqual(count,2)
                self.assertEqual(components[(2,2)],components[(8,2)])
                self.assertEqual(components[(2,17)],components[(8,17)])
                self.assertNotEqual(components[(2,2)],components[(2,17)])
                self.assertIsNone(geo.route((2,2),(2,17)))

    def test_clearing_routes_invalidates_changed_terrain_costs(self):
        terrain = [list('33333'),list('32023'),list('33333')]
        geo = Geography(terrain,1,generation=4)
        self.assertEqual(geo.route((1,1),(1,3))['hours'],24)
        terrain[1][2] = '5'
        self.assertEqual(geo.step_hours((1,1),(1,2)),24)
        geo.route.cache_clear()
        self.assertEqual(geo.route((1,1),(1,3))['hours'],36)
        terrain[1][2] = '?'; geo.route.cache_clear()
        self.assertIsNone(geo.route((1,1),(1,3)))

    def test_route_cache_holds_both_legs_of_large_network(self):
        terrain = plain_world(202,3)
        for c in range(1,201):
            terrain[1][c] = '2'
        geo = Geography(terrain,1,generation=4)
        journeys = [((1,c),(1,c+1)) for c in range(1,200)]
        journeys += [(b,a) for a,b in journeys]
        for start,end in journeys:
            geo.route(start,end)
        first = geo.route.cache_info()
        for start,end in journeys:
            geo.route(start,end)
        second = geo.route.cache_info()
        self.assertEqual(second.misses,first.misses)
        self.assertEqual(second.hits-first.hits,len(journeys))

    def test_city_tree_preserves_old_edge_order_and_bounds_distance_checks(self):
        network = HubTrade()
        network.hubs = {key:{'coord':coord} for key,coord in
                        zip(('a','b','c','d'),((1,1),(1,2),(2,1),(2,2)))}
        edges = []
        network._hub_route = lambda a,b,start,end,owner: edges.append((a,b,owner))
        with patch.object(network,'_city_distance',wraps=network._city_distance) as distance:
            network._connect_cities(list(network.hubs))
        self.assertEqual(edges,[('a','b','a'),('a','c','a'),('b','d','b')])
        self.assertEqual(distance.call_count,6)

    def test_indexed_caravan_position_keeps_weighted_wall_and_water_transit(self):
        path = [(1,c) for c in range(1,6)]
        physical = dict(path=path,hours=108,cumulative_hours=(0,12,72,96,108))
        geo = SimpleNamespace(route=lambda *args:physical,
            wall=lambda point: {'name':'Test wall'} if point == (1,3) else None,
            tile=lambda point: 'o' if point == (1,4) else '0',
            step_hours=lambda *args,**kwargs: self.fail('Indexed position must not rescan its path.'))
        network = HubTrade()
        network.local = SimpleNamespace(economy_time=0,world_economy=SimpleNamespace(geography=geo,generation=7))
        network.routes = {'test':dict(a='home',b='away',start=[1,1],end=[1,5])}
        shipment = dict(route='test',source='home',stage='Traveling',depart_day=1,arrival_day=50,guard_rank=3)
        for hours,expected in ((0,(1,1)),(11,(1,1)),(12,(1,2)),(23,(1,2)),
                               (24,(1,3)),(71,(1,3)),(72,(1,3)),(95,(1,3)),(96,(1,4))):
            days,remainder = divmod(hours,12)
            now = (1+days)*DAY+remainder*3600
            self.assertEqual(network.position(shipment,now),expected)
        now = (1+96//12)*DAY
        self.assertEqual(network.transit(shipment,now),'Sailing Eastern Sea')


if __name__ == '__main__':
    unittest.main()
