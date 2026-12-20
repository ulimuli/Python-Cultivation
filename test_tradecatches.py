"""Continental trade serves nearby village clusters before distant city links."""
from collections import Counter
from types import SimpleNamespace
import unittest

from benchmark_npc_performance import world
from clans import clan_key
from geography import Geography


class TradeCatchmentTests(unittest.TestCase):
    def test_thousand_settlements_have_local_deterministic_cluster_ids(self):
        points = []
        for index in range(333):
            row,col = 400+(index//17)*400,400+(index%17)*400
            points.extend(((row,col-8),(row,col),(row,col+8)))
        points.append((15000,15000))
        geo = Geography.__new__(Geography)
        geo.layout = SimpleNamespace(region=lambda point:'southern_border')
        geo.settlements = tuple(points)
        first = geo._cluster_districts()
        geo.settlements = tuple(reversed(points))
        self.assertEqual(first,geo._cluster_districts())
        self.assertEqual(Counter(Counter(first.values()).values()),{3:333,1:1})
        for index in range(333):
            cluster = points[index*3:index*3+3]
            self.assertEqual(len({first[p] for p in cluster}),1)
            self.assertLessEqual(max(abs(a[0]-b[0])+abs(a[1]-b[1])
                                     for a in cluster for b in cluster),16)

    def test_clusters_stop_at_regional_borders(self):
        geo = Geography.__new__(Geography)
        geo.settlements = ((100,498),(100,502))
        geo.layout = SimpleNamespace(region=lambda point:'western_desert' if point[1] < 500 else 'central_continent')
        districts = geo._cluster_districts()
        self.assertNotEqual(districts[(100,498)],districts[(100,502)])

    def test_home_and_sister_villages_use_the_same_nearby_market_city(self):
        local = world(settlements=15,width=16000,height=16000,generation=7)
        home = local.place_coord
        geo = local.world_economy.geography
        district = geo.region(home)['id']
        siblings = [point for point in geo.settlements if geo.region(point)['id'] == district]
        self.assertGreaterEqual(len(siblings),2)
        network = local.caravans
        self.assertNotIn(home,local.world_economy.hubs)
        keys = [clan_key(coord,local.tiles_col[coord][0]['name']) for coord in siblings]
        cities = {network.assignments[key] for key in keys}
        self.assertEqual(len(cities),1)
        city = cities.pop()
        ordinary = [r for r in network.routes.values() if city in (r['a'],r['b'])
                    and not (r['a'] in network.hubs and r['b'] in network.hubs)]
        self.assertEqual(len(ordinary),len(siblings)-1)
        self.assertTrue(all(r['days'] < 40 for r in ordinary))


if __name__ == '__main__':
    unittest.main()
