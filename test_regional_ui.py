import copy
import unittest
import tkinter as tk
from unittest.mock import patch

from main import Game
from map_modes import MODES, WorldEconomy
from mao_generator import Map_generator
from saves import SaveError, capture, validate
from world_view import overview


class WorldOverviewTests(unittest.TestCase):
    def test_whole_world_preserves_five_regions_walls_and_player(self):
        generator = Map_generator(80,80,cities=6,seed=143,generation=5)
        terrain = generator.generate()
        r,c = generator.start_position; terrain[r][c] = '2'
        economy = WorldEconomy(143,5); economy.attach(terrain)
        cells = overview(economy,terrain,(r,c),width=60,height=30)
        glyphs = ''.join(cell[0] for line in cells for cell in line)
        self.assertEqual(len(cells),30)
        self.assertTrue(all(len(line)==60 for line in cells))
        self.assertEqual(glyphs.count('*'),1)
        self.assertTrue(set('nsewcCNSEW') <= set(glyphs))
        for line in cells:
            for glyph,color,coord in line:
                self.assertEqual(len(color),7)
                self.assertTrue(0 <= coord[0] < 80 and 0 <= coord[1] < 80)

class RegionalUIIntegrationTests(unittest.TestCase):
    def setUp(self):
        # Exercise the actual GUI/save stack with a compact five-region world.
        factory = lambda **kwargs: Map_generator(60,60,cities=5,**kwargs)
        with patch('location.WorldEconomy',side_effect=lambda seed,generation:WorldEconomy(143,6)), \
                patch('main.Map_generator',side_effect=factory):
            self.game = Game(); self.game.window(False); self.game.root.withdraw()
        self.errors = []
        self.game.root.report_callback_exception = lambda *args:self.errors.append(args)

    def tearDown(self):
        self.game.root.destroy()
        self.assertFalse(self.errors)

    def test_new_world_layers_wall_colors_and_embedded_overview(self):
        g = self.game; g.root.geometry('760x680'); g.root.deiconify(); g.root.update()
        geo = g.loc_sys.world_economy.geography
        self.assertEqual(geo.region(g.cur_loc)['major_region'],'southern_border')
        self.assertEqual(g.current_map.get_player_terrain(),'2')
        wall = next((r,c) for r,row in enumerate(g.current_map.terrain)
                    for c,tile in enumerate(row) if tile == 'S')
        for mode in MODES:
            g.map_mode.set(mode); g.change_map_mode()
            r,c = wall
            self.assertEqual(g.map.get(f'{r+1}.{c}',f'{r+1}.{c+1}'),'S')
            self.assertIn('wall_S',g.map.tag_names(f'{r+1}.{c}'))
            self.assertEqual(g.map.tag_cget('wall_S','foreground'),geo.wall(wall)['color'])
        g.show_world_overview(); g.root.update()
        self.assertTrue(g.overlay.winfo_exists())
        self.assertLessEqual(g.overlay.winfo_height(),g.root.winfo_height())
        frame = next(child for child in g.overlay.winfo_children()
                     if any(hasattr(widget,'_world_overview_cells') for widget in child.winfo_children()))
        text = next(child for child in frame.winfo_children()
                    if hasattr(child,'_world_overview_cells'))
        last = text.index('end-2c')
        self.assertIsNotNone(text.bbox(last))
        self.assertEqual(text._map_zoom_controller.size,12)
        position,clock = g.cur_loc,g.loc_sys.economy_time
        text.event_generate('<Control-MouseWheel>',delta=120,x=50,y=50)
        g.root.update()
        self.assertEqual(text._map_zoom_controller.size,13)
        glyphs = text.get('1.0','end')
        self.assertEqual(glyphs.count('*'),1)
        self.assertTrue(set('nsewcCNSEW') <= set(glyphs))
        self.assertEqual((g.cur_loc,g.loc_sys.economy_time),(position,clock))
        g.close_overlay()

    def test_zoom_preserves_layer_player_clock_and_survives_redraw(self):
        g = self.game; g.root.deiconify(); g.root.update()
        position, clock = g.cur_loc, g.loc_sys.economy_time
        g.map_mode.set('Production'); g.change_map_mode()
        content = g.map.get('1.0','end')
        g.map.event_generate('<Control-MouseWheel>',delta=240,x=80,y=50)
        g.root.update()
        self.assertEqual(g.map_zoom.size,14)
        self.assertEqual(g.map.get('1.0','end'),content)
        self.assertEqual((g.cur_loc,g.loc_sys.economy_time),(position,clock))
        g.change_map_mode()
        self.assertEqual(g.map_zoom.size,14)
        g.zoom_reset.invoke()
        self.assertEqual(g.map_zoom.size,12)

    def test_mountains_and_water_need_only_time_and_can_be_saved(self):
        g = self.game
        g.loc_sys.primeval_stones = 0; g.primeval_stones = 0
        for tile in ('3','5','o'):
            target = next((r,c) for r,row in enumerate(g.current_map.terrain)
                          for c,value in enumerate(row)
                          if value == tile and 1 < r < 59 and 1 < c < 59)
            r,c = target
            g.current_map.player_pos = (r,c-1); g.cur_loc = (r,c-1)
            g.render_map()
            with patch.object(g,'dtime') as advance:
                g.travel(1,'right')
            self.assertEqual(g.cur_loc,target)
            self.assertEqual(advance.call_args.args[0],24*3600)
            self.assertEqual(g.loc_sys.primeval_stones,0)
            self.assertEqual(validate(capture(g))['position'],[r,c])

    def test_new_world_roundtrip_and_unknown_tiles_rejected(self):
        g = self.game
        snapshot = validate(capture(g))
        self.assertEqual(snapshot['world_generation'],6)
        clone = Game(); clone.window(False,snapshot=snapshot); clone.root.withdraw()
        try:
            self.assertEqual(clone.current_map.terrain,g.current_map.terrain)
            self.assertEqual(clone.loc_sys.caravans.to_state(),g.loc_sys.caravans.to_state())
            self.assertEqual(clone.loc_sys.world_economy.specs(g.cur_loc,'2'),
                             g.loc_sys.world_economy.specs(g.cur_loc,'2'))
            self.assertEqual(clone.gu.to_state(),g.gu.to_state())
        finally:
            clone.root.destroy()
        broken = copy.deepcopy(snapshot)
        broken['terrain'][1] = 'x'+broken['terrain'][1][1:]
        with self.assertRaises(SaveError): validate(broken)
        broken = copy.deepcopy(snapshot); broken['world_generation'] = 4
        with self.assertRaises(SaveError): validate(broken)

    def test_player_crossing_charges_rank_dependent_time_and_survives_save(self):
        g = self.game; geo = g.loc_sys.world_economy.geography
        wall = next((r,c) for r,row in enumerate(g.current_map.terrain)
                    for c,tile in enumerate(row) if tile == 'S' and c>1)
        r,c = wall
        g.current_map.player_pos = (r,c-1)
        g.cur_loc = (r,c-1)
        g.render_map()
        before = g.loc_sys.economy_time
        expected = geo.step_hours((r,c-1),wall,1)*3600
        g.travel(1,'right')
        self.assertEqual(g.cur_loc,wall)
        self.assertEqual(g.loc_sys.economy_time-before,expected)
        self.assertIn('Miasma',g.place)
        self.assertEqual(validate(capture(g))['position'],[r,c])


if __name__ == '__main__':
    unittest.main()
