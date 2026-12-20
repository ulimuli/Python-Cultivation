import random
import unittest
from types import SimpleNamespace
from economy import GROUPS
from map_modes import WorldEconomy, MODES
from main import Game

class MapModeTests(unittest.TestCase):
    def test_deterministic_read_only_profiles(self):
        a=WorldEconomy(123); b=WorldEconomy(123)
        state=random.getstate()
        for coord in [(1,1),(10,10),(30,50)]:
            self.assertEqual(a.specs(coord,'1'),b.specs(coord,'1'))
        self.assertEqual(random.getstate(),state)
        self.assertEqual(a.specs((0,0),'3'),())

    def test_ordinary_production_distribution_and_rank_cap(self):
        from collections import Counter
        world=WorldEconomy(711)
        ranks=Counter(); rarities=Counter()
        for tile in range(10000):
            for group, rank, rarity in world.specs(divmod(tile,100), str(tile % 3)):
                ranks[rank]+=1; rarities[rarity]+=1
        total=sum(ranks.values())
        self.assertEqual(set(ranks), {1,2,3})
        self.assertGreater(ranks[1]/total, .92)
        self.assertLess(ranks[3]/total, .015)
        self.assertGreater(rarities['Rare'],0)
        self.assertLess(rarities['Rare']/total,.0035)

    def test_symbols_and_filters(self):
        world=WorldEconomy(8); coord=(3,3); specs=world.specs(coord,'1')
        self.assertEqual(world.symbol(coord,'1','Resource rank'),str(max(s[1] for s in specs)))
        for group in GROUPS:
            matching=[s for s in specs if s[0]==group]
            self.assertEqual(world.symbol(coord,'1','Tribes',group),str(len(matching)) if matching else '.')
        for mode in MODES[1:]: self.assertEqual(world.symbol((0,0),'3',mode),'#')

    def test_rivers_and_legacy_crossing_aliases_remain_visible_under_goods_filters(self):
        world = WorldEconomy(8,3)
        for mode in MODES:
            for group in ('All goods',)+GROUPS:
                self.assertEqual(world.symbol((1,1),'5',mode,group),'5' if mode == 'Terrain' else '~')
                self.assertEqual(world.symbol((1,2),'8',mode,group),'5' if mode == 'Terrain' else '~')
                self.assertEqual(world.symbol((1,3),'6',mode,group),'0' if mode == 'Terrain' else 'M' if mode == 'Danger' else '.')
        # Old coordinate recipes still agree with old markets on former roads.
        legacy = WorldEconomy(8,2)
        self.assertEqual(legacy.symbol((2,3),'6','Resource rank'),
                         str(max(s[1] for s in legacy.specs((2,3),'6'))))

    def test_gui_modes_movement_inspection_and_market_agreement(self):
        from test_worldplay import compact_startup
        compact_startup(self)
        g=Game(); g.window(False); g.root.withdraw()
        errors=[]; g.root.report_callback_exception=lambda *args: errors.append(args)
        try:
            g.root.update()
            g.current_map.terrain=[list('333333'),list('300153'),list('306283'),list('333333')]
            g.current_map.player_pos=(1,1); g.layer_cache.clear()
            before=(g.day,g.cue,g.loc_sys.economy_time)
            initial_shops=len(g.loc_sys.tiles_col)
            for mode in MODES:
                g.map_mode.set(mode); g.change_map_mode()
                lines=g.map.get('1.0','end-1c').splitlines()
                self.assertEqual(len(lines),4)
                self.assertTrue(all(len(line)==6 for line in lines))
                self.assertEqual(lines[1][1],'*')
                self.assertEqual(lines[1][4],'5' if mode == 'Terrain' else '~')
                river_colors = tuple(g.map.tag_cget(tag,'foreground') for tag in g.map.tag_names('2.4'))
                self.assertIn('#8cecff',river_colors)
                self.assertEqual(lines[2][4],'5' if mode == 'Terrain' else '~')
                self.assertNotIn('8',lines[2])
                self.assertNotIn('6', ''.join(lines))
                self.assertNotIn('=', ''.join(lines))
                old=g.current_map.player_pos
                g.current_map.move_player('right'); g.render_map(old)
                self.assertEqual(g.map.get('2.1','2.2'),g.layer_symbol(1,1))
                old=g.current_map.player_pos
                g.current_map.move_player('left'); g.render_map(old)
                for group in GROUPS:
                    g.map_goods.set(group); g.change_map_mode()
                    self.assertEqual(g.map.get('3.3','3.4'),g.layer_symbol(2,3))
                g.map_goods.set('All goods')
            original=g.map.index
            g.map.index=lambda value: '3.3'
            try: g.inspect_map_click(SimpleNamespace(x=0,y=0))
            finally: g.map.index=original
            self.assertIn('Settlement',g.map_details.get('1.0','end'))
            self.assertEqual(len(g.loc_sys.tiles_col),initial_shops)
            self.assertEqual((g.day,g.cue,g.loc_sys.economy_time),before)
            g.map_key(SimpleNamespace(widget=g.mode_picker),'right')
            self.assertEqual(g.current_map.player_pos,(1,1))
            specs=g.loc_sys.world_economy.specs((2,3),'2')
            coord=g.loc_sys.place_coord
            tribes=g.loc_sys.ensure_collections((2,3),'2')
            actual=tuple((t['market'].specialty,t['market'].rank,t['market'].product['rarity']) for t in tribes)
            self.assertEqual(specs,actual)
            self.assertEqual(g.loc_sys.place_coord,coord)
            self.assertFalse(errors)
        finally: g.root.destroy()

if __name__=='__main__': unittest.main()
