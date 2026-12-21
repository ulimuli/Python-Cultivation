import copy
import random
import time
import tkinter as tk
import unittest
from unittest.mock import patch

from character import APPEARANCE, make_character
from clan_exchange import offers, redeem, STONES
from clans import perform
from cultivation import STAGES, barrier, cost, grade,  rank_of, stage_of
from economy import DAY, resource
from main import Game
from map_modes import COLORS, WorldEconomy
from caravans import CaravanNetwork
from saves import capture, validate, SaveError
from test_worldplay import small_world, money, freeze_legacy_world, compact_startup


class CultivationTests(unittest.TestCase):

    def test_aptitude_generation_ranges_and_extreme_physiques_excluded(self):
        appearance = {key: values[0] for key, values in APPEARANCE.items()}
        rng = random.Random(71)
        profiles = [make_character('River', 16, 'Woman', appearance, 'Random', rng) for _ in range(1000)]
        self.assertEqual({grade(p['aptitude']) for p in profiles}, set('ABCD'))
        self.assertTrue(all(20 <= p['aptitude'] <= 99 for p in profiles))
        for label in ('A', 'B', 'C', 'D'):
            profile = make_character('River', 16, 'Woman', appearance, 'Mortal family', aptitude=label+' grade')
            self.assertEqual(grade(profile['aptitude']), label)
        for invalid in (True, 100, 0, 20.1, 'Extreme'):
            with self.assertRaises(ValueError):
                make_character('River', 16, 'Woman', appearance, 'Mortal family', aptitude=invalid)


class DeeperGameTests(unittest.TestCase):
    def setUp(self):
        # These regression cases replace startup terrain with a dense legacy
        # fixture, so construct its compatible renderer from the beginning.
        compact_startup(self)
        generation = patch('location.WorldEconomy',side_effect=lambda seed,generation:WorldEconomy(seed,3))
        generation.start(); self.addCleanup(generation.stop)
        self.game = Game(); self.game.window(False); self.game.root.withdraw()
        self.tribe, self.key = small_world(self.game)
        freeze_legacy_world(self)
        self.local = self.game.loc_sys
        self.entry = self.game.clans['records'][self.key]

    def tearDown(self):
        self.game.root.destroy()

    def clone(self):
        other = Game(); other.window(False, snapshot=validate(capture(self.game))); other.root.withdraw()
        return other

    def test_four_stages_and_mortal_peak_cannot_purchase_immortality(self):
        game = self.game
        for level in range(1, 20):
            self.assertEqual(game.rea, level)
            self.assertEqual(game.rsn, stage_of(level)+1)
            self.assertEqual(STAGES[stage_of(level)], ('Initial stage','Middle stage','Upper stage','Peak stage')[(level-1)%4])
            if level % 4 == 0:
                game.aperture.update(essence=60,reserves={})
                game.loc_sys.primeval_stones = 2000
            game.cue = game.acr; game.realms()
            self.assertEqual(game.cue, 0)
        self.assertEqual((rank_of(game.rea), game.rsn), (5, 4))
        game.cue = 10**9; game.realms()
        self.assertEqual(game.rea, 20)
        self.assertIn('ascension', barrier(game))
        validate(capture(game))

    def test_grade_bottlenecks_and_legacy_unknown_talent(self):
        game = self.game
        for percent, level in ((30,8), (44,8), (55,9), (70,16)):
            game.character = {'aptitude':percent, 'aptitude_choice':grade(percent)+' grade'}
            game.rea = level
            self.assertIn('bottleneck', barrier(game))
            game.cue = 10**9; game.realms()
            self.assertEqual(game.rea, level)
        game.character = {'aptitude':60, 'aptitude_choice':'Legacy'}
        game.rea = 16
        from cultivation import sync
        sync(game)
        game.cue = game.acr
        game.loc_sys.primeval_stones = 0
        self.assertIn('1250',barrier(game))
        game.loc_sys.primeval_stones = 1250
        self.assertIsNone(barrier(game))

    def test_wall_nurturing_does_not_bank_future_stages_or_charge_useless_training(self):
        game = self.game
        game.dtime(365*DAY)
        self.assertEqual(game.cue, game.acr)
        game.realms()
        self.assertEqual(game.cue, 0)
        self.assertEqual(game.rea, 2)
        game.dtime(100*DAY)
        self.assertEqual(game.cue, game.acr)
        self.local.cur_plc = 'Clan Academy'
        self.entry.update(rank=2, relation=20, contribution=100, merit=100)
        before = (self.entry['contribution'], self.local.primeval_stones, self.local.economy_time)
        self.assertIn('fully nurtured', perform(game, self.key, 'training'))
        self.assertEqual(before, (self.entry['contribution'], self.local.primeval_stones, self.local.economy_time))



    def test_material_redemption_matches_split_units_and_preserves_merit(self):
        game = self.game; self.local.cur_plc = 'Clan Treasury'
        self.entry.update(contribution=10000, merit=10000)
        other = self.clone()
        try:
            item = resource('Wood path')['item']
            before = money(game)
            redeem(game, item, 10)
            for i in range(10): redeem(other, item)
            self.assertEqual(game.user_items, other.user_items)
            self.assertEqual(self.entry, other.clans['records'][self.key])
            self.assertEqual(capture(game)['tribes'], capture(other)['tribes'])
            self.assertEqual(self.entry['merit'], 10000)
            self.assertEqual(money(game), before)
            validate(capture(game))
        finally:
            other.root.destroy()

    def test_currency_rewards_are_finite_transfers_not_new_money(self):
        game = self.game; self.local.cur_plc = 'Clan Treasury'
        self.entry.update(contribution=100, merit=123)
        self.tribe['market'].coins = 15
        before = money(game); player = self.local.primeval_stones
        self.assertIn('Redeemed 15', redeem(game, STONES, None))
        self.assertEqual(self.local.primeval_stones, player+15)
        self.assertEqual(self.entry['contribution'], 70)
        self.assertEqual(self.entry['merit'], 123)
        self.assertEqual(money(game), before)
        self.assertIn('No redemption', redeem(game, STONES))
        self.assertEqual(self.tribe['market'].coins, 0)

    def test_rewards_protect_emergency_food_and_deny_hostile_outsiders(self):
        game = self.game; self.local.cur_plc = 'Clan Treasury'
        self.entry.update(contribution=1000, merit=1000)
        food = resource('Food path')['item']
        self.tribe['market'].population.food = 0
        stock = self.tribe['market'].goods[food]['amount']
        self.assertIn('No redemption', redeem(game, food))
        self.assertEqual(self.tribe['market'].goods[food]['amount'], stock)
        game.clans['member'] = None; self.entry['rank'] = 0
        self.assertIn('members', redeem(game, STONES))
        game.clans['member'] = self.key; self.entry['rank'] = 1
        self.entry['relation'] = -25
        self.assertIn('hostile', redeem(game, STONES))
        self.entry['relation'] = 20
        host = self.tribe['market'].population.officeholder('Treasury steward')
        self.tribe['market'].population.change_resident(host['serial'], job='Gu guard')
        self.assertIn('vacant', redeem(game, STONES))

    def test_outsider_admission_needs_sponsorship_and_returning_member_is_known(self):
        game = self.game; self.local.cur_plc = 'Clan Hall'
        game.clans['member'] = None; self.entry.update(rank=0, relation=30)
        self.assertIn('sponsorship', perform(game, self.key, 'join'))
        host = self.tribe['market'].population.officeholder('Clan head')
        self.entry['people'][host['id']] = 10
        self.assertIn('Accepted', perform(game, self.key, 'join'))
        perform(game, self.key, 'leave')
        self.entry['people'].clear()
        self.assertTrue(self.entry['former_member'])
        self.assertIn('Accepted', perform(game, self.key, 'join'))
        validate(capture(game))

    def test_clickable_buildings_fit_minimum_window_and_no_location_dropdown(self):
        game = self.game; game.root.geometry('760x680'); game.root.deiconify()
        game.loc(); game.root.update()
        local = self.local
        def widgets(parent):
            for child in parent.winfo_children():
                yield child
                yield from widgets(child)
        self.assertFalse(any(w.winfo_class() == 'TCombobox' for w in widgets(local.canvas)))
        self.assertEqual(len(local.village_view.buttons), 10)
        for button in local.village_view.buttons.values():
            self.assertTrue(button.winfo_ismapped())
        local.village_view.buttons['Clan Treasury'].invoke()
        self.assertEqual(local.ttt,0)
        self.assertEqual(local.cur_plc, 'Clan Treasury')
        game.show_clan_exchange(); game.root.update()
        self.assertTrue(game.exchange_tree.get_children())
        game.root.tk.call(game.exchange_tree.heading('points', 'command'))
        self.assertEqual(game.exchange_tree.winfo_toplevel(), game.root)
        self.assertFalse(any(isinstance(w, tk.Toplevel) for w in game.root.winfo_children()))

    def test_other_clan_building_journey_and_destination_survive_load(self):
        game = self.game; local = self.local
        local.tiles_col.clear(); local.world_economy = WorldEconomy(712, 2)
        game.teams.villages.clear(); game.teams.cache.clear()
        local.world_economy.attach(game.current_map.terrain)
        local.caravans = CaravanNetwork(local)
        game.clans = None; game.psc = None
        clans = local.ensure_collections(); local.cur_col = clans[0]['name']; local.cur_plc = None
        game.loc(); game.root.update()
        local.collection_list.selection_clear(0,'end'); local.collection_list.selection_set(1)
        local.village_view.buttons['Clan Academy'].invoke()
        self.assertEqual(local.ttt, 6*3600)
        game.dtime(3600)
        self.assertEqual(local.cur_col, clans[0]['name'])
        other = self.clone()
        try:
            other.loc(); other.root.update(); other.dtime(5*3600)
            self.assertEqual(other.loc_sys.cur_col, clans[1]['name'])
            self.assertEqual(other.loc_sys.cur_plc, 'Clan Academy')
            self.assertEqual(other.loc_sys.ttt, 0)
            validate(capture(other))
        finally:
            other.root.destroy()

    def test_local_travel_occupies_cultivation_until_arrival_across_reload(self):
        game = self.game; local = self.local
        game.hours = [0]*24; local.dtp = game.hours
        game.loc(); game.root.update()
        from village_missions import place_for_site
        local.cur_plc = place_for_site('trail',(500,500),'trail','Ridge')
        local.choose_destination('Clan Treasury')
        other = self.clone()
        try:
            before = game.cue
            game.dtime(2*3600)
            other.dtime(1800)
            self.assertEqual(other.cue, before)
            data = capture(other); other.root.destroy()
            other = Game(); other.window(False, snapshot=validate(data)); other.root.withdraw()
            other.loc(); other.root.update(); other.dtime(1800)
            self.assertEqual(other.loc_sys.cur_plc, 'Clan Treasury')
            self.assertEqual(other.cue, before)
            other.dtime(3600)
            self.assertAlmostEqual(game.cue-before, game.bls/100)
            self.assertAlmostEqual(game.cue, other.cue)
            self.assertEqual(capture(game)['tribes'], capture(other)['tribes'])
        finally:
            other.root.destroy()

    def test_cancelled_visit_and_wilderness_do_not_create_fake_buildings(self):
        game = self.game; game.loc(); game.root.update()
        self.local.choose_destination('Market Place'); game.dtime(1800)
        before = self.local.economy_time
        self.local.cancel_travel()
        self.assertEqual(self.local.economy_time, before)
        self.assertEqual(self.local.ttt, 0)
        self.local.close_inv(); game.travel(1,'right'); game.loc(); game.root.update()
        self.assertTrue(all(str(b['state']) == 'disabled' for b in self.local.village_view.buttons.values()))
        self.assertEqual(self.local.ensure_collections(), [])
        self.assertEqual(COLORS['5'], COLORS['~'])
        self.assertEqual(self.game.map.tag_cget('5','foreground'), '#8cecff')


class AptitudeIntegrationTests(unittest.TestCase):
    def setUp(self):
        compact_startup(self)

    def test_aptitude_cultivation_matches_daily_batched_and_reloaded_steps(self):
        profile = make_character('River',16,'Woman',{k:v[0] for k,v in APPEARANCE.items()},
                                 "Gu Master's family", aptitude=44)
        game = Game(); game.character = profile; game.nm = profile['name']; game.gs = profile['gender']
        game.window(False); game.root.withdraw()
        from academy import ceremony
        for _ in range(4): ceremony(game)
        other = Game(); other.window(False, snapshot=capture(game)); other.root.withdraw()
        try:
            game.dtime(3*DAY)
            for hour in range(72):
                other.dtime(3600)
                if hour == 36:
                    data = capture(other); other.root.destroy()
                    other = Game(); other.window(False, snapshot=data); other.root.withdraw()
            # The academy routine schedules seven hours of cultivation per day.
            self.assertAlmostEqual(game.cue, 3*7*44/60)
            self.assertAlmostEqual(game.cue, other.cue)
            self.assertEqual(game.character, other.character)
            self.assertEqual(capture(game)['tribes'], capture(other)['tribes'])
        finally:
            game.root.destroy(); other.root.destroy()


if __name__ == '__main__':
    unittest.main()
