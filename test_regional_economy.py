"""Five-region geography changes recipes, while historic worlds keep theirs."""
from collections import Counter
import random
from types import SimpleNamespace
import unittest

from economy import GROUPS
from map_modes import WorldEconomy, MODES, REGION_SYMBOLS, STAPLE_PATHS


def habitat_world(seed, region, tiles, size=62):
    """Many actual gathering habitats, with settlement markers replacing ground."""
    terrain = [[tiles[(r//5+c//5) % len(tiles)] for c in range(size)] for r in range(size)]
    settlements = tuple((r, c) for r in range(3, size-3, 3) for c in range(3, size-3, 3))
    for r, c in settlements:
        terrain[r][c] = '2'
    economy = WorldEconomy(seed, 5)
    economy.geography = SimpleNamespace(terrain=terrain, height=size, width=size,
        tile=lambda coord:terrain[coord[0]][coord[1]],
        settlements=settlements, region=lambda coord: {'major_region': region, 'terrain': tiles[0]})
    economy.staple_sites = economy._staple_sites()
    return economy


class RegionalEconomyTests(unittest.TestCase):
    def test_regional_habitats_bias_real_production_across_seeds(self):
        habitats = {'northern_plains': 'ss00', 'southern_border': '1113',
                    'western_desert': 'ddda3', 'eastern_sea': 'ooo013',
                    'central_continent': '001135'}
        paths = {region: Counter() for region in habitats}
        ranks, rarities = Counter(), Counter()
        for seed in range(10):
            for region, tiles in habitats.items():
                world = habitat_world(seed, region, tiles)
                for coord in world.geography.settlements:
                    ((path, rank, rarity),) = world.specs(coord, '2')
                    paths[region][path] += 1
                    ranks[rank] += 1
                    rarities[rarity] += 1
        share = lambda region, path: paths[region][path]/sum(paths[region].values())
        northern_ice = share('northern_plains', 'Ice and snow path')
        self.assertGreater(northern_ice, .2)
        self.assertGreater(northern_ice, 5*max(share(region, 'Ice and snow path')
                                             for region in habitats if region != 'northern_plains'))
        self.assertGreater(share('northern_plains', 'Strength path')+share('northern_plains', 'Wind path'), .25)
        self.assertGreater(sum(share('southern_border', path) for path in
                               ('Wood path', 'Poison path', 'Earth path')), .6)
        self.assertGreater(sum(share('western_desert', path) for path in
                               ('Metal path', 'Fire path', 'Earth path')), .6)
        self.assertGreater(share('eastern_sea', 'Water path'), .4)
        self.assertEqual(paths['eastern_sea'].most_common(1)[0][0], 'Water path')
        total = sum(ranks.values())
        self.assertEqual(set(ranks), {1, 2, 3})
        self.assertGreater(ranks[1]/total, .92)
        self.assertLess(ranks[3]/total, .015)
        self.assertGreater(rarities['Rare'], 0)
        self.assertLess(rarities['Rare']/total, .0035)

    def test_cold_ground_and_local_vegetation_matter_within_same_region(self):
        snowy = habitat_world(71, 'northern_plains', 's')
        grassland = habitat_world(71, 'northern_plains', '0')
        forest = habitat_world(71, 'southern_border', '1')
        desert = habitat_world(71, 'southern_border', 'd')
        coord = (30, 30)
        self.assertGreater(snowy.habitat_weights(coord)['Ice and snow path'], 0)
        self.assertEqual(grassland.habitat_weights(coord)['Ice and snow path'], 0)
        self.assertGreater(grassland.habitat_weights(coord)['Strength path'],
                           grassland.habitat_weights(coord)['Wood path'])
        self.assertGreater(forest.habitat_weights(coord)['Wood path'], 0)
        self.assertEqual(desert.habitat_weights(coord)['Wood path'], 0)
        self.assertEqual(desert.habitat_weights(coord)['Water path'], 0)

    def test_staple_producers_use_supported_habitats_and_cannot_fabricate_deposits(self):
        mixed = habitat_world(17, 'central_continent', '0135')
        self.assertEqual(set(mixed.staple_sites.values()), set(STAPLE_PATHS))
        for coord, path in mixed.staple_sites.items():
            self.assertGreater(mixed.habitat_weights(coord)[path], 0)
            self.assertEqual(mixed.specs(coord, '2'), ((path, 1, 'Common'),))
        forest = habitat_world(17, 'southern_border', '1')
        self.assertNotIn('Metal path', forest.staple_sites.values())
        self.assertNotIn('Fire path', forest.staple_sites.values())
        self.assertTrue(all(spec[0] not in ('Metal path', 'Fire path') for coord in
                            forest.geography.settlements for spec in forest.specs(coord, '2')))

    def test_preview_profiles_are_deterministic_and_do_not_advance_randomness(self):
        first = habitat_world(318, 'northern_plains', 's003')
        second = habitat_world(318, 'northern_plains', 's003')
        state = random.getstate()
        self.assertEqual(first.staple_sites, second.staple_sites)
        for coord in first.geography.settlements:
            self.assertEqual(first.specs(coord, '2'), second.specs(coord, '2'))
            path, rank, rarity = first.specs(coord, '2')[0]
            self.assertIn(path, GROUPS)
            self.assertEqual(first.symbol(coord, '2', 'Resource rank'), str(rank))
            self.assertEqual(first.symbol(coord, '2', 'Rarity'), {'Common':'C', 'Uncommon':'U', 'Rare':'R'}[rarity])
        self.assertEqual(random.getstate(), state)
        for tile in '0135dsoaCNSEW':
            self.assertEqual(first.specs((30, 30), tile), ())

    def test_regions_layer_and_walls_survive_all_production_filters(self):
        world = habitat_world(44, 'northern_plains', 's0')
        self.assertIn('Regions', MODES)
        for coord in ((3, 3), (4, 4)):
            self.assertEqual(world.symbol(coord, '2', 'Regions'), REGION_SYMBOLS['northern_plains'])
        for wall in 'CNSEW':
            for mode in MODES:
                for path in ('All goods',)+GROUPS:
                    self.assertEqual(world.symbol((2, 2), wall, mode, path), wall)

    def test_generated_world_has_physically_suitable_staples_and_northern_ice(self):
        from mao_generator import Map_generator
        for seed in (1, 3, 8, 20, 71, 318, 711, 927):
            terrain = Map_generator(width=200, height=200, seed=seed, generation=5).generate()
            terrain = [[('2' if tile == '9' else tile) for tile in row] for row in terrain]
            world = WorldEconomy(seed, 5)
            world.attach(terrain)
            paths = set()
            northern = Counter()
            for coord in world.geography.settlements:
                ((path, rank, rarity),) = world.specs(coord, '2')
                paths.add(path)
                self.assertGreater(world.habitat_weights(coord)[path], 0)
                if world.geography.region(coord)['major_region'] == 'northern_plains':
                    northern[path] += 1
            self.assertTrue(set(STAPLE_PATHS).issubset(paths), (seed, paths))
            self.assertGreater(northern['Ice and snow path'], 0, (seed, northern))
            self.assertGreater(northern['Strength path']+northern['Wind path'], 0)

    def test_generation_four_recipe_snapshot_is_preserved(self):
        terrain = [list('33333333')] + [list('32222223') for _ in range(6)] + [list('33333333')]
        old = WorldEconomy(711, 4)
        old.attach(terrain)
        expected = {(1,1): 'Wood path', (1,2): 'Metal path', (1,3): 'Earth path',
                    (1,4): 'Water path', (1,5): 'Fire path', (3,5): 'Earth path',
                    (4,4): 'Earth path', (6,6): 'Water path'}
        for coord, path in expected.items():
            self.assertEqual(old.specs(coord, '2'), ((path, 1, 'Common'),))
        self.assertEqual(old.symbol((1,1), '2', 'Regions'), '.')
        self.assertEqual(old.symbol((0,0), '3', 'Regions'), '#')


if __name__ == '__main__':
    unittest.main()
