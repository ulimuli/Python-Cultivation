"""Interactive previews retain real features while reusing bounded world tiles."""
from concurrent.futures import CancelledError
import copy
import importlib.util
import random
from threading import Event
import unittest
from unittest.mock import patch

from chunk_world import ChunkTerrain
from map_modes import MODES, WorldEconomy
from map_rendering import FrameCancelled, FrameRequest, LatestMapRenderer, fast_render_frame, render_frame, render_source
from map_tiles import TerrainTileCache


class MapTileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.terrain = ChunkTerrain(184, settlements=15)
        cls.economy = WorldEconomy(184, generation=7)
        cls.economy.attach(cls.terrain)
        cls.economy.hubs = dict.fromkeys(cls.terrain.settlements[::3])

    def request(self, mode='Terrain', group='All goods', **changes):
        values = dict(bounds=(0,0,16000,16000),width=300,height=90,mode=mode,group=group)
        values.update(changes)
        return FrameRequest(**values)

    def assert_bins(self, cells, request):
        top,left,bottom,right = request.bounds
        rows,columns = bottom-top,right-left
        self.assertEqual(len(cells), request.height)
        for y,line in enumerate(cells):
            self.assertEqual(len(line),request.width)
            for x,(_,_,(r,c)) in enumerate(line):
                self.assertLessEqual(top+y*rows//request.height,r)
                self.assertLess(r,top+(y+1)*rows//request.height)
                self.assertLessEqual(left+x*columns//request.width,c)
                self.assertLess(c,left+(x+1)*columns//request.width)

    @staticmethod
    def cell(coord, request):
        top,left,bottom,right = request.bounds
        return (((coord[0]-top+1)*request.height-1)//(bottom-top),
                ((coord[1]-left+1)*request.width-1)//(right-left))

    def test_all_layers_keep_real_towns_cities_and_frontiers(self):
        cache = TerrainTileCache()
        before = render_source(self.economy,self.terrain)
        for mode in MODES:
            request = self.request(mode)
            cells = fast_render_frame(self.economy,self.terrain,request,cache=cache)
            self.assert_bins(cells,request)
            glyphs = {cell[0] for line in cells for cell in line}
            self.assertTrue(set('CNSEW') <= glyphs,(mode,glyphs))
            if mode == 'Regions': self.assertTrue(set('nswec') <= glyphs)
            if mode == 'Terrain': self.assertTrue(set('0135dsoa') <= glyphs)
            town_bins,city_bins = {},{}
            for coord in self.terrain.settlements: town_bins.setdefault(self.cell(coord,request),set()).add(coord)
            for coord in self.economy.hubs: city_bins.setdefault(self.cell(coord,request),set()).add(coord)
            for (y,x),coords in town_bins.items():
                glyph,color,coord = cells[y][x]
                self.assertIn(coord,city_bins.get((y,x),coords))
                if (y,x) in city_bins: self.assertEqual((glyph,color),('@','#ffc76b'))
                elif mode == 'Regions': self.assertEqual((glyph,color),('V','#d6b76d'))
            for line in cells:
                for glyph,_,coord in line:
                    if glyph in 'CNSEW' and coord not in self.terrain._settlement_set:
                        self.assertEqual(self.terrain.sample_tile(*coord),glyph)
        self.assertEqual(render_source(self.economy,self.terrain),before)

    def test_cold_ground_budget_and_pan_layer_reuse(self):
        cache = TerrainTileCache()
        first = self.request('Terrain',width=762,height=212)
        fast_render_frame(self.economy,self.terrain,first,cache=cache)
        cold = cache.stats()
        self.assertLess(cold['sample_misses'],5000)
        self.assertGreater(cold['sample_misses'],1000)
        for mode in ('Regions','Production','Danger'):
            request = self.request(mode,width=762,height=212,bounds=(0,16,16000,15999))
            fast_render_frame(self.economy,self.terrain,request,cache=cache)
        warm = cache.stats()
        self.assertEqual(warm['tile_misses'],cold['tile_misses'])
        self.assertEqual(warm['sample_misses'],cold['sample_misses'])
        self.assertGreaterEqual(warm['tile_hits'],3*cold['tile_misses'])

    def test_local_maps_and_small_frames_are_reference_exact(self):
        cache = TerrainTileCache()
        for mode in MODES:
            for group in ('All goods','Wood path'):
                request = self.request(mode,group,width=96,height=60,bounds=(7940,7960,8000,8056))
                actual = fast_render_frame(self.economy,self.terrain,request,cache=cache)
                self.assertEqual(actual,render_frame(self.economy,self.terrain,request))
                small = self.request(mode,group,width=52,height=28)
                self.assertEqual(fast_render_frame(self.economy,self.terrain,small,cache=cache),
                                 render_frame(self.economy,self.terrain,small))

    def test_local_frontier_regions_and_scalar_fallback_remain_exact(self):
        request = self.request('Regions',width=96,height=60,bounds=(5140,7960,5200,8056))
        expected = render_frame(self.economy,self.terrain,request)
        self.assertEqual(fast_render_frame(self.economy,self.terrain,request,cache=TerrainTileCache()),expected)
        with patch('map_terrain_numpy.sample_tiles',return_value=None), \
                patch('map_terrain_numpy.region_grid',return_value=None):
            self.assertEqual(fast_render_frame(self.economy,self.terrain,request,cache=TerrainTileCache()),expected)

    def test_filter_prefers_matching_village_in_a_shared_display_bin(self):
        request = self.request('Production','Wood path',width=120,height=50)
        bins = {}
        for coord in self.terrain.settlements:
            if coord not in self.economy.hubs: bins.setdefault(self.cell(coord,request),[]).append(coord)
        pair = next(coords[:2] for coords in bins.values() if len(coords)>=2)
        economy = WorldEconomy(184,generation=7)
        economy.attach(self.terrain)
        economy.hubs = {}
        economy.specs = lambda coord,tile: (('Wood path',1,'Common'),) if coord==pair[1] else (('Metal path',1,'Common'),)
        cells = fast_render_frame(economy,self.terrain,request,cache=TerrainTileCache())
        y,x = self.cell(pair[1],request)
        self.assertEqual(cells[y][x][2],pair[1])
        self.assertEqual(cells[y][x][0],economy.symbol(pair[1],'2','Production','Wood path'))

    def test_cache_limits_eviction_and_different_world_isolation(self):
        cache = TerrainTileCache(max_tiles=17,max_samples=100,max_regions=31)
        request = self.request('Terrain',width=120,height=50)
        first = fast_render_frame(self.economy,self.terrain,request,cache=cache)
        stats = cache.stats()
        self.assertLessEqual(stats['tiles'],17)
        self.assertLessEqual(stats['samples'],100)
        self.assertLessEqual(stats['regions'],31)
        self.assertLessEqual(stats['styles'],17)
        self.assertEqual(first,fast_render_frame(self.economy,self.terrain,request,cache=cache))
        other_terrain = ChunkTerrain(71,settlements=15)
        other_economy = WorldEconomy(71,generation=7);other_economy.attach(other_terrain)
        actual = fast_render_frame(other_economy,other_terrain,request,cache=cache)
        expected = fast_render_frame(other_economy,other_terrain,request,cache=TerrainTileCache())
        self.assertEqual(actual,expected)
        self.assertNotEqual(actual,first)

    def test_rectangular_world_and_uneven_cropped_bounds(self):
        terrain = ChunkTerrain(33,96,80,settlements=15)
        economy = WorldEconomy(33,generation=7);economy.attach(terrain)
        for bounds in ((0,0,80,96),(3,7,80,96)):
            request = self.request('Regions',width=73,height=61,bounds=bounds)
            self.assert_bins(fast_render_frame(economy,terrain,request,cache=TerrainTileCache()),request)

    def test_sync_cache_entry_point_and_worker_capture_match(self):
        request = self.request('Regions')
        source = render_source(self.economy,self.terrain)
        original = copy.deepcopy(source)
        renderer = LatestMapRenderer(source,fast=True)
        try:
            actual_request,actual = renderer.submit(request).result(timeout=10)
            expected = TerrainTileCache().render(self.economy,self.terrain,request)
            self.assertEqual((actual_request,actual),(request,expected))
            self.assertEqual(source,original)
            self.assertIsNot(renderer.context[1],self.terrain)
            self.assertGreater(renderer.tile_cache.stats()['tile_misses'],0)
        finally:
            renderer.close().result(timeout=2)

    def test_cancelled_large_frame_never_becomes_previous(self):
        renderer = LatestMapRenderer(render_source(self.economy,self.terrain),fast=True)
        entered,release = Event(),Event()
        original = fast_render_frame
        def paused(*args,**kwargs):
            entered.set();release.wait(5)
            return original(*args,**kwargs)
        try:
            with patch('map_rendering.fast_render_frame',side_effect=paused):
                future = renderer.submit(self.request())
                self.assertTrue(entered.wait(2))
                renderer.cancel();release.set()
                with self.assertRaises((FrameCancelled,CancelledError)):future.result(timeout=5)
            self.assertIsNone(renderer.previous)
        finally:
            release.set();renderer.close().result(timeout=2)


@unittest.skipUnless(importlib.util.find_spec('numpy'),'NumPy is optional for scalar rendering')
class BatchTerrainTests(unittest.TestCase):
    def test_vector_noise_matches_original_arithmetic(self):
        import numpy as np
        from map_terrain_numpy import _value,_fractal
        from regions import CoherentNoise
        rng = random.Random(15)
        coords = [(-.00001,-.5),(-1,-1),(0,0),(2.5,100.125)]
        coords += [(rng.uniform(-10000,10000),rng.uniform(-10000,10000)) for _ in range(1000)]
        x,y = np.asarray(coords).T
        salts = np.asarray([rng.randrange(-10000,10000) for _ in coords])
        for seed in (0,2**63-1,'world-noise'):
            noise = CoherentNoise(seed)
            values = _value(np,noise.seed,x,y,salts)
            fractals = _fractal(np,noise.seed,x,y,salts)
            self.assertEqual(values.tolist(),[noise.value(a,b,int(s)) for (a,b),s in zip(coords,salts)])
            self.assertEqual(fractals.tolist(),[noise.fractal(a,b,int(s)) for (a,b),s in zip(coords,salts)])

    def test_vector_tiles_match_exact_recipe_all_regions_walls_and_overrides(self):
        from map_terrain_numpy import sample_tiles
        rng = random.Random(615)
        observed = set()
        for seed,width,height in ((13,160,160),(184,16000,16000),(71,96,80)):
            terrain = ChunkTerrain(seed,width,height,settlements=15)
            points = [(r,c) for r in range(0,height,max(1,height//80))
                      for c in range(0,width,max(1,width//80))]
            points += [(rng.randrange(height),rng.randrange(width)) for _ in range(1000)]
            points += list(terrain.settlements)
            row,col = terrain.start_position
            altered = row+1,col+1
            while altered in terrain._settlement_set: altered = altered[0]+1,altered[1]
            terrain.set_tile(*altered,'5');points.append(altered)
            expected = [terrain.sample_tile(*coord) for coord in points]
            self.assertEqual(sample_tiles(terrain,points),expected)
            observed.update(expected)
        self.assertTrue(set('013dsoCNSEW') <= observed,observed)

    def test_vector_wall_shortcut_matches_every_tile_of_small_rectangular_worlds(self):
        from map_terrain_numpy import sample_tiles
        for seed,width,height in ((29,160,160),(77,97,137),(819,160,160)):
            terrain = ChunkTerrain(seed,width,height,settlements=15)
            points = [(r,c) for r in range(height) for c in range(width)]
            self.assertEqual(sample_tiles(terrain,points),
                             [terrain.sample_tile(*coord) for coord in points])


if __name__ == '__main__':
    unittest.main()
