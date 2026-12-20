import copy
from pathlib import Path
import random
import tempfile
import time
import tkinter as tk
import unittest
from unittest.mock import patch
from character import APPEARANCE, ORIGINS, make_character
from start import Starting
from saves import capture, validate, write_save, read_save
from main import Game
from mao_generator import Map_generator
from world_loading import build_new_game

class CharacterTests(unittest.TestCase):
    def appearance(self): return {key:values[0] for key,values in APPEARANCE.items()}
    def test_random_origin_and_input_validation(self):
        rng=random.Random(71)
        profiles=[make_character('River',16,'Woman',self.appearance(),'Random',rng) for _ in range(100)]
        self.assertEqual({p['origin'] for p in profiles},set(ORIGINS[:2]))
        for name,age in [('',16),('A'*41,16),('River','bad'),('River',14),('River',61)]:
            with self.assertRaises(ValueError): make_character(name,age,'Woman',self.appearance(),'Random')

    def test_creator_back_validation_family_spawns_and_save(self):
        root=tk.Tk(); root.withdraw()
        with tempfile.TemporaryDirectory() as directory:
            app=Starting(root,Path(directory))
            def small_world(*args, **kwargs):
                from world_options import WorldOptions
                kwargs['options']=WorldOptions(15,1,60,60)
                return build_new_game(*args, **kwargs)
            loader_patch=patch('world_loading.build_new_game',small_world)
            loader_patch.start()
            try:
                for index,origin in enumerate(ORIGINS[:2],1):
                    app.starting_screen(); app.slot.set(index); app.new_game(); root.update()
                    self.assertIsNone(app.game)
                    self.assertFalse(app.path().exists())
                    app.name.set(''); app.begin_character()
                    self.assertIsNone(app.game)
                    self.assertIn('name',app.creator_error.cget('text'))
                    app.name.set('River'); app.creator_gender.set('Woman'); app.creator_origin.set(origin)
                    app.creator_age.set('19'); app.begin_character(); root.update()
                    deadline=time.monotonic()+15
                    while app.game is None and time.monotonic()<deadline:
                        root.update(); time.sleep(.01)
                    self.assertIsNotNone(app.game)
                    g=app.game; c=g.character
                    self.assertEqual(c['origin'],origin); self.assertEqual(g.gs,'Woman')
                    self.assertEqual(c['age_at_start'],19)
                    self.assertEqual(g.current_map.get_player_terrain(),'2')
                    self.assertEqual(g.psc,c['home_clan']); self.assertEqual(g.sr,1)
                    self.assertEqual(g.loc_sys.cur_col,c['home_clan'])
                    self.assertEqual(g.loc_sys.user_coins,30 if index==1 else 10)
                    self.assertEqual(g.rwsi,10 if index==1 else 0)
                    g.loc_sys.user_coins=7; g.rwsi=4
                    data=capture(g); write_save(app.path(),data)
                    app.launch(read_save(app.path()))
                    self.assertEqual(app.game.character,c)
                    self.assertEqual(app.game.loc_sys.user_coins,7)
                    self.assertEqual(app.game.rwsi,4)  # Background bonuses are never reapplied on load.
                    app.game.show_character(); root.update()
            finally:
                loader_patch.stop()
                app.cancel_world_loading(shutdown=True)
                root.destroy()


if __name__=='__main__': unittest.main()
