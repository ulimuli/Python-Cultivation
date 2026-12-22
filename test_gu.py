import copy
import json
import tkinter as tk
import unittest
from unittest.mock import patch

from academy import begin, ceremony
from aperture import action, drawing
from cultivation import sync, add_progress, barrier
from economy import DAY, resource, RARITIES, GROUPS
from gu_catalogue import CATALOGUE_PATH, CatalogueError, check
from main import Game
from saves import capture, validate, SaveError
from test_worldplay import small_world, money, freeze_legacy_world, compact_startup


class CatalogueTests(unittest.TestCase):
    def test_editable_data_references_and_mechanics_are_validated(self):
        raw = json.loads(CATALOGUE_PATH.read_text())
        parsed = check(raw)
        self.assertGreaterEqual(len(raw['worms']),199)
        self.assertTrue({'moonlight','liquor_worm','jade_skin','black_boar',
                         'white_boar','white_jade','four_flavours'} <= set(parsed['worms']))
        self.assertGreater(len(parsed['worms']),len(raw['worms']))
        self.assertEqual({w['rarity'] for w in parsed['worms'].values()},set(RARITIES))
        for edit in (lambda d:d['worms'][0].update(feed_hours=0),
                     lambda d:d['worms'][0].update(combat_buff=-1),
                     lambda d:d['recipes'][0].update(output='missing'),
                     lambda d:d['worms'][0].update(path='Unknown'),
                     lambda d:d['worms'][0].update(rarity='Legendary'),
                     lambda d:d['recipes'][0].update(resources=[dict(path='Earth path',rank=1,rarity='Rare',amount=1)]),
                     lambda d:d['worms'].append(copy.deepcopy(d['worms'][0]))):
            bad = copy.deepcopy(raw); edit(bad)
            with self.assertRaises(CatalogueError): check(bad)

    def test_named_gu_cover_playable_habitats_and_affordable_academy_activation(self):
        raw = json.loads(CATALOGUE_PATH.read_text())
        habitats = {(w['path'],w['rank'],w['rarity']) for w in raw['worms']}
        for path in GROUPS:
            for rank in (1,2,3):
                for rarity in RARITIES:
                    self.assertIn((path,rank,rarity),habitats)
        parsed = check(raw)['worms']
        for row in raw['worms']:
            spec = parsed[row['id']]
            if row['rank'] == 1:
                self.assertLessEqual(spec['use']['essence'],10)
            if 'combat_multiplier' in row:
                self.assertEqual(spec['slot'],'support')


class GuTests(unittest.TestCase):
    def setUp(self):
        compact_startup(self)
        self.game = Game(); self.game.window(False); self.game.root.withdraw()
        self.tribe,self.key = small_world(self.game)
        freeze_legacy_world(self)
        self.game.loc_sys.cur_plc = 'Clan Academy'
        self.game.loc_sys.primeval_stones = 10000
        self.gu = self.game.gu
        light = resource('Light path',1,amount=3000)
        self.tribe['market'].goods[light['item']] = light
        # Finite historical imports for tests of named Gu, independent of
        # this fixture village's native path production.
        self.gu.shop(self.key,self.tribe)['stock']['moonlight'] = 2
        self.errors = []
        self.game.root.report_callback_exception = lambda *args:self.errors.append(args)

    def tearDown(self):
        self.game.root.destroy()
        self.assertFalse(self.errors)

    def clone(self):
        g = Game(); g.window(False,snapshot=validate(capture(self.game))); g.root.withdraw()
        return g

    def worm(self, definition='moonlight', vital=False):
        uid = self.gu.acquire(definition,True)
        if vital: self.gu.state.update(vital=uid,vital_chosen=True)
        self.game.refresh_stats()
        return uid

    def material(self, path, rank, rarity='Common', amount=1):
        material = resource(path,rank,rarity,amount)
        old = next((i for i in self.game.user_items if i['item'] == material['item']),None)
        if old: old['amount'] += amount
        else: self.game.user_items.append(material)
        return material

    def provision(self, uid, amount=1):
        spec = self.gu.spec(uid)
        return self.material(spec['path'],spec['rank'],'Common',amount)

    def test_free_academy_choice_is_once_and_refinement_is_not_ownership(self):
        begin(self.game)
        self.assertIn('Awaken',self.gu.buy('moonlight',True))
        for _ in range(4): ceremony(self.game)
        self.game.loc_sys.cur_plc = 'Clan Academy'
        before = money(self.game)
        chosen = next(iter(self.gu.state['school']['choices']))
        self.assertIn('Obtained',self.gu.buy(chosen,True))
        self.assertEqual(money(self.game),before)
        uid = next(iter(self.gu.state['worms']))
        self.assertFalse(self.gu.usable(uid))
        self.assertIn('already',self.gu.buy(chosen,True))
        self.assertIn('Use requires',self.gu.use(uid))
        while self.gu.state['worms'][uid]['refinement'] < 100:
            if self.gu.energy() < 12: action(self.game,'rest')
            else: self.gu.refine(uid)
        self.assertEqual(self.gu.state['vital'],uid)
        self.assertIn('cannot be sold',self.gu.sell(uid))
        self.game.dtime(max(0,self.gu.state['worms'][uid]['next_feed']-self.gu.now))
        self.assertTrue(self.gu.state['school']['fed'])
        while self.gu.energy() < 10: action(self.game,'rest')
        self.assertIn('Practiced',self.gu.use(uid))
        self.assertTrue(all(self.gu.state['school'][k] for k in ('claimed','refined','fed','used')))
        validate(capture(self.game))

    def test_acquisition_transfers_money_and_exhausts_finite_stock(self):
        stock = self.gu.shop(self.key,self.tribe)
        stock['stock']['moonlight'] = 1
        wealth = money(self.game); coins = self.game.loc_sys.primeval_stones
        self.assertIn('Obtained',self.gu.buy('moonlight'))
        self.assertLess(self.game.loc_sys.primeval_stones,coins)
        self.assertEqual(money(self.game),wealth)
        self.assertIn('no specimen',self.gu.buy('moonlight'))
        self.assertIn('higher-rank',self.gu.buy('white_jade'))

    def test_feeding_requires_matching_path_rank_and_rarity_from_inventory(self):
        self.gu.state['auto_buy'] = False
        uid = self.worm()
        wrong = [self.material('Wood path',1),self.material('Light path',0),self.material('Light path',1,'Rare')]
        self.game.dtime(12*3600)
        self.assertIn('Needs 1 unit',self.gu.feed(uid))
        self.assertFalse(self.gu.usable(uid))
        proper = self.provision(uid)
        self.assertIn('Fed',self.gu.feed(uid))
        self.assertEqual(self.gu.resource_count(proper),0)
        self.assertNotIn('feed_remaining',self.gu.state['worms'][uid])
        self.provision(uid,2)
        self.game.dtime(DAY,stop_for_gu=False)
        self.assertEqual(self.gu.resource_count(proper),0)
        self.assertTrue(self.gu.usable(uid))
        self.assertTrue(all(self.gu.resource_count(item) == 1 for item in wrong))

    def test_time_skip_stops_on_first_missing_meal_then_manual_feeding_recovers(self):
        self.gu.state['auto_buy'] = False
        uid = self.worm(); self.gu.equip(uid)
        self.game.dtime(30*DAY)
        self.assertEqual(self.gu.now,12*3600)
        self.assertFalse(self.gu.usable(uid))
        self.gu.buy_resource(self.gu.food_resource(self.gu.spec(uid))['item'])
        self.assertIn('Fed',self.gu.feed(uid))
        self.assertTrue(self.gu.usable(uid))
        self.assertIn('still full',self.gu.feed(uid))

    def test_shared_food_is_not_duplicated_between_worms(self):
        self.gu.state.update(auto_buy=False)
        ids = [self.worm() for _ in range(3)]
        self.provision(ids[0])
        self.game.dtime(12*3600)
        self.assertEqual(self.gu.resource_count(self.gu.food_resource(self.gu.spec(ids[0]))),0)
        self.assertEqual(sum(self.gu.usable(uid) for uid in ids),1)
        self.assertIsNotNone(self.gu.state['worms'][ids[-1]]['missed_since'])

    def test_auto_buy_transfers_real_stones_and_is_disabled_on_world_journeys(self):
        uid = self.worm(); wealth = money(self.game)
        self.game.dtime(12*3600)
        self.assertTrue(self.gu.usable(uid)); self.assertEqual(money(self.game),wealth)
        coins = self.game.loc_sys.primeval_stones
        self.game.dtime(12*3600,stop_for_gu=False,trading=False)
        self.assertEqual(self.game.loc_sys.primeval_stones,coins)
        self.assertFalse(self.gu.usable(uid))

    def test_vital_starvation_causes_real_cultivation_backlash(self):
        uid = self.worm(vital=True)
        self.gu.equip(uid); self.gu.state.update(auto_feed=False,auto_buy=False)
        self.game.dtime(84*3600,stop_for_gu=False)
        self.assertNotIn(uid,self.gu.state['worms']); self.assertIsNone(self.gu.state['vital'])
        cue = self.game.cue
        self.assertEqual(add_progress(self.game,40),0)
        self.assertIn('backlash',barrier(self.game))
        from clans import perform
        self.game.clans['records'][self.key].update(rank=2,contribution=100,merit=100)
        coins = self.game.loc_sys.primeval_stones
        self.assertIn('backlash',perform(self.game,self.key,'training'))
        self.assertEqual(self.game.loc_sys.primeval_stones,coins)
        self.game.hours = [0]*24
        self.game.dtime(3*DAY,stop_for_gu=False)
        self.assertEqual(self.game.cue,cue)
        self.game.dtime(3600)
        self.assertGreater(self.game.cue,cue)
        validate(capture(self.game))

    def test_liquor_refines_ordinary_essence_without_a_damage_bonus(self):
        uid = self.worm('liquor_worm')
        attack = self.worm(); self.gu.equip(attack)
        power = self.gu.estimate_power()
        self.assertIn('outside',self.gu.equip(uid))
        self.assertEqual(self.gu.estimate_power(),power)
        self.assertIn('Practiced',self.gu.use(uid))
        self.assertEqual(self.game.rea,1)
        self.assertEqual(self.gu.state['enriched'],5)
        self.assertEqual(self.game.aperture['essence'],50)
        ready,message,activated = self.gu.activate_combat(required=True)
        self.assertTrue(ready); self.assertEqual(activated,power)
        self.assertEqual(self.game.aperture['essence'],50)
        self.assertEqual(self.gu.state['enriched'],0)
        self.game.rea = 5; sync(self.game)
        validate(capture(self.game))
        self.assertIn('matching rank',self.gu.use(uid))

    def test_multiplier_loadout_and_feeding_continue_identically_after_load(self):
        uid = self.worm('liquor_worm'); self.gu.use(uid); self.gu.equip(uid)
        self.provision(uid)
        self.game.hours = [0]*8+[2]*16; self.game.loc_sys.dtp = self.game.hours
        other = self.clone()
        try:
            self.game.dtime(5*DAY)
            for _ in range(20): other.dtime(6*3600)
            self.assertAlmostEqual(self.game.cue,other.cue)
            self.assertEqual(self.gu.to_state(),other.gu.to_state())
            self.assertEqual(self.game.aperture,other.aperture)
            self.assertEqual(self.game.loc_sys.primeval_stones,other.loc_sys.primeval_stones)
        finally: other.root.destroy()

    def test_combat_activations_cost_essence_and_duplicate_gu_do_not_stack(self):
        a = self.worm(); b = self.worm()
        self.gu.equip(a); first = self.gu.estimate_power(); self.gu.equip(b)
        self.assertEqual(first,self.gu.estimate_power())
        self.assertEqual(self.gu.activate_combat()[0],True)
        self.assertEqual(self.game.aperture['essence'],50)
        self.game.aperture['essence'] = 0
        before = self.gu.state['worms'][b]['uses']
        self.assertFalse(self.gu.activate_combat()[0])
        self.assertEqual(self.gu.state['worms'][b]['uses'],before)

    def test_boar_training_survives_loss_of_both_worms(self):
        a,b = self.worm('white_boar'),self.worm('black_boar')
        self.assertIn('outside',self.gu.equip(a))
        self.assertEqual(self.gu.estimate_power(),20)
        self.gu.use(a); self.gu.use(b)
        self.assertEqual(self.gu.state['strength'],10)
        self.gu.remove(a); self.gu.remove(b)
        self.assertEqual(self.gu.estimate_power(),25)
        self.game.refresh_stats()
        self.assertEqual(self.game.cp,25)
        validate(capture(self.game))

    def test_reading_gu_shop_does_not_create_specimens_from_imported_materials(self):
        shop = self.gu.shop(self.key,self.tribe)
        shop['stock']['moonlight'] = 0
        material = self.tribe['market'].goods[resource('Light path',1)['item']]
        lots = material['amount']; wealth = money(self.game)
        wages = self.tribe['market'].population.household_stones
        self.gu.shop(self.key,self.tribe)
        self.assertEqual(material['amount'],lots)
        self.assertEqual(self.tribe['market'].population.household_stones,wages)
        self.assertEqual(money(self.game),wealth)
        self.assertEqual(shop['stock']['moonlight'],0)
        self.gu.shop(self.key,self.tribe)
        self.assertEqual(shop['stock']['moonlight'],0)

    def test_academy_allowance_comes_from_the_clan_treasury(self):
        begin(self.game)
        for _ in range(4): ceremony(self.game)
        wealth = money(self.game)
        self.game.dtime(7*DAY)
        self.assertEqual(self.gu.state['school']['allowance_paid'],3)
        self.assertEqual(money(self.game),wealth)

    def test_patrol_requires_working_gu_and_pays_activation_before_assignment(self):
        for route in self.game.loc_sys.caravans.routes.values(): route['security'] = 25
        offer = next(m for m in self.game.missions.board() if m['kind'] == 'patrol')
        self.game.missions.accept(offer['id'])
        uid = self.worm(); self.gu.equip(uid)
        self.gu.remove(uid)
        self.assertIn('Ready a combat Gu',self.game.missions.complete())
        uid = self.worm(); self.gu.equip(uid)
        self.game.aperture['essence'] = 0
        before = self.gu.now,self.game.loc_sys.primeval_stones
        self.assertIn('Recover essence',self.game.missions.complete())
        self.assertEqual(before,(self.gu.now,self.game.loc_sys.primeval_stones))
        self.assertIsNotNone(self.game.missions.active)
        self.game.aperture['essence'] = 60
        self.assertIn('Patrol completed',self.game.missions.complete())
        self.assertEqual(self.gu.state['worms'][uid]['uses'],1)
        self.assertEqual(self.gu.now,8*3600)
        self.assertIsNone(self.game.missions.active)

    def fusion_inputs(self):
        self.game.rea = 5; sync(self.game)
        a = self.worm('white_boar',True); b = self.worm('jade_skin')
        self.material('Earth path',2,'Rare'); return a,b

    def test_fusion_failure_consumes_costs_and_preserves_vital_input_with_backlash(self):
        a,b = self.fusion_inputs(); coins = self.game.loc_sys.primeval_stones
        with patch('gu.stable_number',return_value=99): result = self.gu.fusion('white_jade_fusion')
        self.assertIn('failed',result)
        self.assertIn(a,self.gu.state['worms']); self.assertNotIn(b,self.gu.state['worms'])
        self.assertEqual(self.game.loc_sys.primeval_stones,coins-30)
        self.assertEqual(self.gu.state['vital'],a)
        self.assertEqual(self.gu.state['attempts'],1)
        self.assertEqual(self.gu.state['strain_until'],self.gu.now+3*DAY)
        validate(capture(self.game))

    def test_successful_fusion_transfers_vital_binding_and_changes_food(self):
        a,b = self.fusion_inputs(); self.gu.state['strength'] = 100
        with patch('gu.stable_number',return_value=0): result = self.gu.fusion('white_jade_fusion')
        self.assertIn('succeeded',result)
        self.assertNotIn(a,self.gu.state['worms']); self.assertNotIn(b,self.gu.state['worms'])
        uid = self.gu.state['vital']
        self.assertEqual(self.gu.state['worms'][uid]['definition'],'white_jade')
        self.assertEqual(self.gu.state['loadout']['defense'],uid)
        self.assertEqual(self.gu.state['strength'],100)
        self.assertEqual(self.gu.food_resource(self.gu.spec(uid)),resource('Earth path',2,'Common'))
        validate(capture(self.game))

    def test_four_flavours_fusion_consumes_two_worms_and_next_rank_food_resources(self):
        self.game.rea = 5; sync(self.game)
        a = self.worm('liquor_worm',True); b = self.worm('liquor_worm')
        material = self.material('Food path',2,'Rare')
        coins = self.game.loc_sys.primeval_stones
        with patch('gu.stable_number',return_value=0): result = self.gu.fusion('four_flavours_fusion')
        self.assertIn('succeeded',result)
        self.assertEqual(self.game.loc_sys.primeval_stones,coins-40)
        self.assertNotIn(a,self.gu.state['worms']); self.assertNotIn(b,self.gu.state['worms'])
        self.assertEqual(self.gu.resource_count(material),0)
        uid = self.gu.state['vital']
        self.assertEqual(self.gu.state['worms'][uid]['definition'],'four_flavours')
        self.assertIn('Practiced',self.gu.use(uid)); self.gu.equip(uid)
        self.assertEqual(self.game.rea,5); self.assertEqual(self.gu.state['enriched'],5)
        self.assertEqual(self.gu.estimate_power(),20)
        validate(capture(self.game))

    def test_upgrade_requires_exact_next_rank_resources_and_aperture(self):
        uid = self.worm(vital=True)
        self.material('Light path',2)
        before = self.gu.to_state(),self.game.loc_sys.primeval_stones
        self.assertIn('Reach the next',self.gu.upgrade(uid))
        self.assertEqual(before,(self.gu.to_state(),self.game.loc_sys.primeval_stones))
        self.game.rea = 5; sync(self.game)
        self.game.user_items.clear()
        wrong = [self.material('Light path',1),self.material('Wood path',2),self.material('Light path',2,'Rare')]
        before = self.gu.to_state(),self.game.loc_sys.primeval_stones
        self.assertIn('Rank 2 Common Light',self.gu.upgrade(uid))
        self.assertEqual(before,(self.gu.to_state(),self.game.loc_sys.primeval_stones))
        self.assertTrue(all(self.gu.resource_count(item) == 1 for item in wrong))

    def test_successful_upgrade_keeps_identity_vital_binding_and_practice(self):
        uid = self.worm(vital=True); self.gu.equip(uid)
        self.gu.state['worms'][uid].update(practice=40)
        self.game.rea = 5; sync(self.game)
        higher = self.material('Light path',2,amount=10)
        self.material('Light path',2,'Uncommon',3)
        self.material('Light path',2,'Rare',1)
        lower = self.material('Light path',1)
        power = self.gu.estimate_power(); coins = self.game.loc_sys.primeval_stones
        with patch('gu.stable_number',return_value=0): result = self.gu.upgrade(uid)
        self.assertIn('succeeded',result)
        self.assertEqual(self.gu.resource_count(higher),0)
        self.assertEqual(self.gu.resource_count(lower),1)
        self.assertEqual(self.game.loc_sys.primeval_stones,coins-30)
        self.assertEqual(self.gu.now,6*3600)
        self.assertEqual(self.gu.state['vital'],uid); self.assertEqual(self.gu.state['loadout']['attack'],uid)
        worm = self.gu.state['worms'][uid]
        self.assertEqual((worm['rank'],worm['practice']),(2,40))
        self.assertGreater(self.gu.estimate_power(),power)
        self.gu.state['auto_buy'] = False
        self.assertEqual(self.gu.spec(uid)['feeding']['interval_hours'],24)
        self.game.dtime(24*3600)
        self.assertIn('Rank 2 Common Light',self.gu.feed(uid))
        self.material('Light path',2)
        self.assertIn('Fed',self.gu.feed(uid))
        other = self.clone()
        try: self.assertEqual(self.gu.to_state(),other.gu.to_state())
        finally: other.root.destroy()

    def test_failed_upgrades_consume_resources_and_respect_vital_gu(self):
        vital = self.worm(vital=True); second = self.worm()
        self.game.rea = 5; sync(self.game)
        self.material('Light path',2,amount=20)
        self.material('Light path',2,'Uncommon',6)
        material = self.material('Light path',2,'Rare',2)
        with patch('gu.stable_number',return_value=99): result = self.gu.upgrade(second)
        self.assertIn('non-vital',result); self.assertNotIn(second,self.gu.state['worms'])
        self.assertEqual(self.gu.resource_count(material),1)
        with patch('gu.stable_number',return_value=99): result = self.gu.upgrade(vital)
        self.assertIn('backlash',result); self.assertIn(vital,self.gu.state['worms'])
        self.assertEqual(self.gu.state['worms'][vital]['rank'],1)
        self.assertEqual(self.gu.resource_count(material),0)
        self.assertEqual(self.gu.state['strain_until'],self.gu.now+3*DAY)
        validate(capture(self.game))

    def test_rank_five_gu_cannot_upgrade_into_immortal_system(self):
        uid = self.worm(); self.gu.state['worms'][uid]['rank'] = 5
        self.game.rea = 17; sync(self.game)
        before = self.gu.to_state(),self.game.loc_sys.primeval_stones
        self.assertIn('end at Rank 5',self.gu.upgrade(uid))
        self.assertEqual(before,(self.gu.to_state(),self.game.loc_sys.primeval_stones))



    def test_corrupt_gu_data_is_rejected_before_restore(self):
        uid = self.worm(); self.gu.equip(uid); data = capture(self.game)
        for edit in (lambda d:d['gu']['worms'][uid].update(definition='missing'),
                     lambda d:d['gu']['worms'][uid].update(refinement=101),
                     lambda d:d['gu'].update(enriched=61),
                     lambda d:d['gu']['loadout'].update(defense=uid),
                     lambda d:d['gu'].update(vital='999'),
                     lambda d:d['gu']['worms'][uid].update(rank=6),
                     lambda d:d['gu']['worms'][uid].update(last_fed=-1),
                     lambda d:d['gu']['worms'][uid].update(next_feed=-1)):
            bad = copy.deepcopy(data); edit(bad)
            with self.assertRaises(SaveError): validate(bad)

    def test_embedded_gu_panels_fit_minimum_window(self):
        self.game.root.geometry('760x680'); self.game.root.deiconify()
        uid = self.worm()
        from gu_ui import panel
        for status in ('Legacy','Student'):
            self.game.academy.update(status=status,home=self.key)
            panel(self.game,selected=uid); self.game.root.update()
            for tab in range(4):
                self.game.gu_tabs.select(tab); self.game.root.update()
                self.assertEqual(self.game.overlay.winfo_toplevel(),self.game.root)
                self.assertLessEqual(self.game.overlay.winfo_reqheight(),680)
                self.assertGreater(self.game.gu_tabs.winfo_height(),200)
        self.assertFalse(any(isinstance(w,tk.Toplevel) for w in self.game.root.winfo_children()))


if __name__ == '__main__': unittest.main()
