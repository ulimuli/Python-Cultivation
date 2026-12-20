"""Huge terrain remains deterministic, bounded in memory, and saveable."""
import copy
import json
import unittest

from chunk_world import ChunkRegionLayout, ChunkTerrain, TILE_KM
from mao_generator import Map_generator
from regions import REGION_INFO, region_layout


class ChunkWorldTests(unittest.TestCase):
    def setUp(self):
        self.world = Map_generator(seed=12).generate()

    def test_default_indexes_one_thousand_settlements_without_allocating_terrain(self):
        world = self.world
        self.assertTrue(world.is_chunked)
        self.assertEqual((world.width, world.height), (16000, 16000))
        self.assertEqual((len(world), len(world[0])), (16000, 16000))
        self.assertEqual(TILE_KM, 10)
        self.assertEqual(len(world.settlements), 1000)
        self.assertEqual(len(world._chunks), 0)
        for region in REGION_INFO:
            self.assertEqual(sum(world.layout.region(point) == region for point in world.settlements), 200)
        self.assertEqual(world.layout.region(world.start_position), 'southern_border')
        self.assertEqual(world.preview_tile(world.start_position), '9')

    def test_every_village_has_a_nearby_cluster_partner_and_regions_have_broad_coverage(self):
        world = self.world
        for point in world.settlements:
            nearest = min(abs(point[0]-other[0])+abs(point[1]-other[1])
                          for other in world.settlements if other != point)
            self.assertLessEqual(nearest, 160)
        for region in REGION_INFO:
            points = [point for point in world.settlements if world.layout.region(point) == region]
            if region == 'central_continent':
                self.assertGreater(max(p[0] for p in points)-min(p[0] for p in points), 4000)
                self.assertGreater(max(p[1] for p in points)-min(p[1] for p in points), 4000)
            else:
                self.assertGreater(max(p[0] for p in points)-min(p[0] for p in points), 3500)
                self.assertGreater(max(p[1] for p in points)-min(p[1] for p in points), 3500)

    def test_seed_and_descriptor_reproduce_unvisited_terrain_without_creating_chunks(self):
        world = self.world
        other = Map_generator(seed=12).generate()
        self.assertEqual(world.settlements, other.settlements)
        self.assertEqual(world.start_position, other.start_position)
        restored = ChunkTerrain.from_descriptor(json.loads(json.dumps(world.descriptor())))
        for row in (0, 1, 800, 2700, 5600, 8000, 12000, 15000, 15999):
            for column in (0, 1, 700, 2800, 5900, 8000, 12500, 15000, 15999):
                expected = world.sample_tile(row, column)
                self.assertEqual(other.sample_tile(row, column), expected)
                self.assertEqual(restored.sample_tile(row, column), expected)
        self.assertEqual(len(world._chunks), 0)
        self.assertEqual(len(restored._chunks), 0)
        self.assertLess(len(json.dumps(world.descriptor())), 25000)

    def test_lazy_walls_match_dense_physical_boundaries_and_keep_both_sides(self):
        dense = region_layout(31, 160, 160)
        lazy = ChunkRegionLayout(31, 160, 160)
        for row in range(160):
            for column in range(160):
                point = row, column
                self.assertEqual(lazy.region(point), dense.region(point))
                self.assertEqual(lazy.is_wall(point), point in dense.wall_cells)
        for point in dense.wall_cells:
            self.assertIn(point, lazy.wall_cells)

    def test_visible_slices_generate_bounded_chunks_and_evicted_chunks_regenerate_identically(self):
        world = ChunkTerrain(19, 512, 512, settlements=30, chunk_size=8, max_chunks=2)
        points = [(row, column) for row, column in ((20, 20), (70, 70), (200, 200))
                  if (row, column) not in world.settlements]
        values = [world[row][column] for row, column in points]
        self.assertEqual(len(world._chunks), 2)
        self.assertEqual(world[points[0][0]][points[0][1]], values[0])
        self.assertEqual(len(world._chunks), 2)
        row, column = world.start_position
        visible = world[row][column-3:column+4]
        self.assertEqual(len(visible), 7)
        self.assertEqual(visible, [world.sample_tile(row, c) for c in range(column-3, column+4)])
        with self.assertRaises(TypeError):
            list(world)
        with self.assertRaises(TypeError):
            list(world[row])

    def test_saved_overrides_and_start_marker_survive_eviction_and_round_trip(self):
        world = self.world
        row, column = world.start_position
        world[row][column] = '2'
        point = (row+1, column+1)
        while point in world.settlements:
            point = point[0]+1, point[1]
        changed = '1' if world.preview_tile(point) != '1' else '0'
        world[point[0]][point[1]] = changed
        data = world.descriptor()
        restored = ChunkTerrain.from_descriptor(data)
        self.assertEqual(restored.descriptor(), data)
        self.assertEqual(restored.preview_tile(point), changed)
        self.assertEqual(restored.preview_tile(world.start_position), '2')
        self.assertEqual(restored.settlements, world.settlements)

    def test_malformed_descriptor_cannot_change_boundaries_or_settlement_index(self):
        original = self.world.descriptor()
        corruptions = [lambda d:d.update(width=True), lambda d:d.update(version=True),
                       lambda d:d.update(travel_version=1), lambda d:d.update(generation=6),
                       lambda d:d['settlements'].append(d['settlements'][0]),
                       lambda d:d['settlements'].__setitem__(0, [0, 0]),
                       lambda d:d['overrides'].append([1, 1, '7']),
                       lambda d:d['overrides'].append([1, 1, '2']),
                       lambda d:d.update(extra='unrecognized')]
        for corrupt in corruptions:
            data = copy.deepcopy(original)
            corrupt(data)
            with self.assertRaises(ValueError):
                ChunkTerrain.from_descriptor(data)
        self.assertEqual(self.world.descriptor(), original)


if __name__ == '__main__':
    unittest.main()
