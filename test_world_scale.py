"""World density changes counts without allocating one object per resident."""
from unittest.mock import Mock
import unittest

from saves import capture, validate
from world_loading import build_new_game
from world_options import WorldOptions


class WorldScaleTests(unittest.TestCase):
    def test_settings_reject_invalid_counts_and_shapes(self):
        for values in ({'settlements':True},{'settlements':4},{'population_multiplier':0},
                {'population_multiplier':1001},{'width':23},{'settlements':100001},
                {'settlements':1000,'width':24,'height':24}):
            with self.subTest(values=values), self.assertRaises(ValueError): WorldOptions(**values)
        with self.assertRaises(ValueError): WorldOptions.from_state({'settlements':3000})
        self.assertEqual(WorldOptions.from_state(WorldOptions().to_state()),WorldOptions())

    def test_density_preserves_geography_and_compressed_identity_access(self):
        ordinary = build_new_game('Scale',seed=184,options=WorldOptions(15,1))
        large = build_new_game('Scale',seed=184,options=WorldOptions(15,1000))
        self.assertEqual(ordinary.current_map.terrain.descriptor(),large.current_map.terrain.descriptor())
        for coord,entries in ordinary.loc_sys.tiles_col.items():
            for small,big in zip(entries,large.loc_sys.tiles_col[coord]):
                a,b = small['market'].population,big['market'].population
                self.assertEqual(b.total,a.total*1000)
                self.assertLess(len(b.cohorts),3000)
                self.assertEqual(len(b.page(b.total-50)),50)
                self.assertEqual(b.resident(b.next_id-1)['serial'],b.next_id-1)
        large.loc_sys.economy_time = 86400
        large.loc_sys.caravans.advance(1)
        for entries in large.loc_sys.tiles_col.values():
            for tribe in entries:
                self.assertEqual(tribe['market'].population.day,1)
                self.assertEqual(tribe['market'].resident_gu.day,1)

    def test_world_settings_survive_save_and_loaded_continuation(self):
        game = build_new_game('Scale',seed=184,options=WorldOptions(15,100))
        game.map_mode = Mock(); game.map_mode.get.return_value = 'Terrain'
        game.map_goods = Mock(); game.map_goods.get.return_value = 'All goods'
        game.output = Mock(); game.output.get.return_value = ''
        saved = validate(capture(game))
        self.assertEqual(saved['world_options'],WorldOptions(15,100).to_state())
        from world_loading import _attach_systems
        from main import Game
        from saves import PLAYER_FIELDS, restore_world
        import copy
        clone = Game(); _attach_systems(clone,lambda:None)
        for field in PLAYER_FIELDS: setattr(clone,field,copy.deepcopy(saved['player'][field]))
        restore_world(clone,saved)
        self.assertEqual(clone.world_options,game.world_options)
        self.assertEqual(clone.loc_sys.population_multiplier,100)
        self.assertEqual(clone.loc_sys.caravans.to_state(),game.loc_sys.caravans.to_state())
        self.assertEqual(clone.gu.to_state(),game.gu.to_state())
        damaged = copy.deepcopy(saved); damaged['world_options']['settlements'] = 16
        from saves import SaveError
        with self.assertRaises(SaveError): validate(damaged)


if __name__ == '__main__': unittest.main()
