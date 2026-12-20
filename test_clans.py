import copy
import tkinter as tk
import unittest
from character import make_character, APPEARANCE
from clans import ensure_clans, perform, buy_multiplier, clan_key
from economy import resource, DAY
from main import Game
from saves import capture
from test_worldplay import compact_startup

class ClanTests(unittest.TestCase):
    def setUp(self):
        compact_startup(self)
        self.g=Game()
        self.g.character=make_character('River',16,'Woman',{k:v[0] for k,v in APPEARANCE.items()},"Gu Master's family")
        self.g.nm='River'; self.g.gs='Woman'
        self.g.window(False); self.g.root.withdraw()
        from academy import ceremony, legacy
        for _ in range(4): ceremony(self.g)
        self.g.academy = legacy()  # These checks exercise established adult clan service.
        self.g.gu.state['school']['required'] = False
        self.g.close_overlay()
        self.state=ensure_clans(self.g); self.key=self.state['member']; self.entry=self.state['records'][self.key]
    def tearDown(self): self.g.root.destroy()

    def test_character_and_clan_panels_are_embedded_and_block_travel(self):
        g=self.g; g.show_character(); g.root.update()
        self.assertEqual(g.overlay.master,g.root)
        self.assertFalse(any(isinstance(w,tk.Toplevel) for w in g.root.winfo_children()))
        pos=g.current_map.player_pos; g.travel(1,'right'); self.assertEqual(g.current_map.player_pos,pos)
        g.sects(); g.root.update()
        self.assertTrue(g.clan_tree.exists(self.key))
        g.close_overlay(); self.assertFalse(g.overlay.winfo_exists())

    def test_duty_cost_time_cooldown_and_no_double_work_or_cultivation(self):
        g=self.g; g.loc_sys.working=True
        now=g.loc_sys.economy_time; cue=g.cue; coins=g.loc_sys.user_coins
        original_plan=g.hours
        perform(g,self.key,'duty')
        self.assertEqual(g.loc_sys.economy_time,now+6*3600)
        self.assertEqual(g.loc_sys.user_coins,coins+6)
        self.assertEqual(g.cue,cue)
        self.assertEqual(self.entry['relation'],13)
        self.assertEqual(self.entry['contribution'],8)
        self.assertIs(g.hours,original_plan)
        self.assertTrue(g.loc_sys.working)
        before=copy.deepcopy(self.entry)
        self.assertIn('available again',perform(g,self.key,'duty'))
        self.assertEqual(self.entry,before)

    def test_donation_consumes_materials_and_separates_merit_from_spending(self):
        from economy import unit_scale
        g=self.g; market=g.loc_sys.active_market()
        cheap = resource(market.specialty,amount=10)
        g.user_items[:] = [cheap]
        self.assertIn('Donation needs',perform(g,self.key,'donate'))
        self.assertEqual((cheap['amount'],self.entry['contribution'],self.entry['merit']),(10,0,0))
        item=resource(market.specialty,amount=10*unit_scale(market.specialty))
        g.user_items[:]=[item]
        perform(g,self.key,'donate')
        self.assertEqual(item['amount'],0)
        self.assertEqual(self.entry['merit'],5)
        self.assertEqual(self.entry['contribution'],5)
        self.entry.update(rank=2,relation=20,merit=50,contribution=20)
        g.loc_sys.cur_plc='Clan Academy'
        cue=g.cue; perform(g,self.key,'training')
        self.assertEqual(g.cue,cue+40)
        self.assertEqual(self.entry['merit'],50)
        self.assertEqual(self.entry['contribution'],0)

    def test_promotions_and_remote_actions(self):
        g=self.g
        self.assertIn('needs',perform(g,self.key,'promote'))
        self.entry.update(merit=50,contribution=50,relation=15)
        self.assertIn('Promoted',perform(g,self.key,'promote'))
        self.assertEqual(g.sr,2)
        self.entry.update(merit=150,relation=35)
        self.assertIn('needs',perform(g,self.key,'promote'))
        g.rea=10
        self.assertIn('Promoted',perform(g,self.key,'promote'))
        self.assertEqual(self.entry['rank'],3)
        g.loc_sys.cur_col=None
        self.assertIn('Travel',perform(g,self.key,'duty'))

    def test_leaving_relations_rejoining_and_prices(self):
        g=self.g; market=g.loc_sys.active_market(); name=market.product['item']
        self.entry.update(relation=65,contribution=10,merit=10)
        self.assertEqual(buy_multiplier(g,self.key),.9)
        self.assertLessEqual(market.price(name,True,buy_multiplier=.9),market.price(name,True))
        perform(g,self.key,'leave')
        self.assertEqual(self.entry['relation'],45)
        self.assertEqual(self.entry['contribution'],0)
        self.assertIsNone(g.psc)
        self.assertIn('Accepted',perform(g,self.key,'join'))
        self.assertEqual(g.sr,1)
        self.entry['relation']=-30
        self.assertEqual(buy_multiplier(g,self.key),1.2)

    def test_clan_state_round_trip_preserves_duty_cooldown(self):
        g=self.g; perform(g,self.key,'duty'); data=capture(g)
        other=Game(); other.window(False,snapshot=data); other.root.withdraw()
        try:
            self.assertEqual(other.clans,g.clans)
            self.assertIn('available again',perform(other,self.key,'duty'))
        finally: other.root.destroy()

    def test_same_name_in_different_villages_has_separate_relationships(self):
        self.assertNotEqual(clan_key((1,1),'River Clan'),clan_key((2,2),'River Clan'))
        g=self.g
        coord, other = next((coord, t) for coord, tribes in g.loc_sys.tiles_col.items()
                            for t in tribes if t['name'] != g.psc)
        g.cur_loc = coord; g.current_map.player_pos = coord
        g.loc_sys.col_list_update(coord)
        key=clan_key(g.cur_loc,other['name'])
        g.loc_sys.cur_col=other['name']; before=self.entry['relation']
        perform(g,key,'diplomacy')
        self.assertEqual(self.state['records'][key]['relation'],4)
        self.assertEqual(self.entry['relation'],before)

if __name__=='__main__': unittest.main()
