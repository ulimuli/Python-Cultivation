"""Camera reuse cannot hide same-clock convoy changes or mutate the economy."""
import copy
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from chunk_world import ChunkTerrain
from geography import Geography
from hub_trade import HubTrade
from map_markers import CameraMarkerCache


def network_fixture():
    terrain = ChunkTerrain(142,256,256,settlements=15)
    geography = Geography(terrain,142,generation=7)
    network = HubTrade()
    network.local = SimpleNamespace(economy_time=2*86400,
        world_economy=SimpleNamespace(generation=7,geography=geography))
    start = terrain.start_position
    end = max(1,start[0]-8),max(1,start[1]-10)
    network.routes = {'r':dict(a='a',b='b',start=list(start),end=list(end))}
    network.shipments = {'s':dict(id='s',route='r',source='a',target='b',stage='Traveling',
                                depart_day=1,arrival_day=99,guard_rank=3,cargo={'wood':10})}
    return network,terrain


class CameraMarkerTests(unittest.TestCase):
    def setUp(self):
        self.network,self.terrain = network_fixture()
        self.cache = CameraMarkerCache()

    def test_many_unchanged_camera_reads_calculate_positions_once(self):
        network = self.network
        original = copy.deepcopy(network.shipments)
        before_time = network.local.economy_time
        with patch.object(network,'position',wraps=network.position) as positions:
            first = self.cache.markers(network)
            for _ in range(30):
                self.assertIs(self.cache.markers(network),first)
            positions.assert_called_once()
        self.assertEqual(self.cache.stats()['hits'],30)
        self.assertEqual(network.shipments,original)
        self.assertEqual(network.local.economy_time,before_time)
        with self.assertRaises(TypeError): first[(0,0)] = ()
        self.assertIsInstance(next(iter(first.values())),tuple)

    def test_exact_position_fields_invalidate_at_the_same_clock(self):
        network = self.network
        with patch.object(network,'position',wraps=network.position) as positions:
            self.cache.markers(network)
            changes = (('stage','Returning'),('source','b'),('depart_day',0),
                       ('arrival_day',2),('guard_rank',2),('stage','Preparing'),('route','other'))
            network.routes['other'] = dict(network.routes['r'])
            for field,value in changes:
                previous = positions.call_count
                network.shipments['s'][field] = value
                actual = self.cache.markers(network)
                self.assertEqual(positions.call_count,previous+1,field)
                expected = network.markers()
                self.assertEqual({coord:list(rows) for coord,rows in actual.items()},expected,field)

    def test_add_remove_replace_shipments_and_restore_dictionary_invalidate(self):
        network = self.network
        with patch.object(network,'position',wraps=network.position) as positions:
            self.cache.markers(network)
            network.shipments['new'] = dict(network.shipments['s'],id='new',stage='Preparing')
            self.cache.markers(network);self.assertEqual(positions.call_count,3)
            del network.shipments['new']
            self.cache.markers(network);self.assertEqual(positions.call_count,4)
            network.shipments['s'] = dict(network.shipments['s'])
            self.cache.markers(network);self.assertEqual(positions.call_count,5)
            network.shipments = copy.deepcopy(network.shipments)
            self.cache.markers(network);self.assertEqual(positions.call_count,6)

    def test_route_geometry_identity_direction_and_terrain_edits_invalidate(self):
        network = self.network
        with patch.object(network,'position',wraps=network.position) as positions:
            self.cache.markers(network)
            changes = (lambda: network.routes['r']['start'].__setitem__(0,network.routes['r']['start'][0]-1),
                       lambda: network.routes['r']['end'].__setitem__(1,network.routes['r']['end'][1]-1),
                       lambda: network.routes['r'].__setitem__('a','replacement'),
                       lambda: network.routes.__setitem__('r',dict(network.routes['r'])),
                       lambda: setattr(network,'routes',copy.deepcopy(network.routes)),
                       lambda: self.terrain.set_tile(2,2,'5'))
            for change in changes:
                previous = positions.call_count
                change();self.cache.markers(network)
                self.assertEqual(positions.call_count,previous+1)

    def test_clock_and_geography_replacement_invalidate(self):
        network = self.network
        with patch.object(network,'position',wraps=network.position) as positions:
            self.cache.markers(network)
            network.local.economy_time += 3600
            self.cache.markers(network);self.assertEqual(positions.call_count,2)
            network.local.world_economy.geography = Geography(self.terrain,142,generation=7)
            self.cache.markers(network);self.assertEqual(positions.call_count,3)
            self.cache.clear();self.cache.markers(network);self.assertEqual(positions.call_count,4)

    def test_cargo_remains_live_without_recalculating_positions(self):
        network = self.network
        with patch.object(network,'position',wraps=network.position) as positions:
            first = self.cache.markers(network)
            network.shipments['s']['cargo']['wood'] = 2
            second = self.cache.markers(network)
            self.assertIs(first,second)
            self.assertEqual(next(iter(second.values()))[0]['cargo']['wood'],2)
            positions.assert_called_once()

    def test_legacy_paths_and_custom_readers_use_uncached_fallback(self):
        network = self.network
        route = network.routes['r']
        forward = network.local.world_economy.geography.route(tuple(route['start']),tuple(route['end']))
        reverse = network.local.world_economy.geography.route(tuple(route['end']),tuple(route['start']))
        route['legacy_travel'] = {'forward':forward,'reverse':reverse}
        with patch.object(network,'position',wraps=network.position) as positions:
            self.cache.markers(network);self.cache.markers(network)
            self.assertEqual(positions.call_count,2)
        with patch.object(network,'markers',side_effect=({(1,2):[]},{(1,3):[]})):
            self.assertEqual(set(self.cache.markers(network)),{(1,2)})
            self.assertEqual(set(self.cache.markers(network)),{(1,3)})
        self.assertEqual(self.cache.stats()['fallbacks'],4)

    def test_historical_dense_world_uses_uncached_fallback(self):
        terrain = [list('33333333'),list('32000023'),list('33333333')]
        network = self.network
        network.local.world_economy.generation = 4
        network.local.world_economy.geography = Geography(terrain,15,generation=4)
        network.routes['r'].update(start=[1,1],end=[1,6])
        with patch.object(network,'position',wraps=network.position) as positions:
            self.cache.markers(network);self.cache.markers(network)
            self.assertEqual(positions.call_count,2)
        self.assertEqual(self.cache.stats()['hits'],0)


if __name__ == '__main__':
    unittest.main()
