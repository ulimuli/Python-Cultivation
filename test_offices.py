import copy
import unittest
from unittest.mock import patch

from clan_offices import OFFICES, opinion, perform_office
from clans import clan_key, ensure_clans, perform
from economy import DAY, resource
from main import Game
from map_modes import WorldEconomy
from naming import clan_identity
from population import VillagePopulation, YEAR
from saves import capture, validate, SaveError
from test_worldplay import compact_startup, small_world, freeze_legacy_world


class RoleBalanceTests(unittest.TestCase):
    def test_military_balance_elder_labels_and_food_at_multiple_scales(self):
        for count in (1200, 6000, 9000, 2_000_000_000):
            with self.subTest(count=count):
                population = VillagePopulation('balance', count, clan_identity(345))
                summary = population.summary()
                jobs = summary['jobs']
                self.assertNotIn('Elder', jobs)
                self.assertEqual(jobs['Academy elder'], 1)
                self.assertGreater(jobs['Militia soldier'] + jobs['Gu guard'], count // 30)
                self.assertGreater(jobs['Gu guard'], jobs.get('Resource keeper', 0))
                self.assertGreaterEqual(summary['harvest'], count)
                self.assertEqual(sum(jobs.values()), count)
                for office in OFFICES:
                    host = population.officeholder(office.role)
                    self.assertGreaterEqual(host['rank'], office.rank)
                if count == 6000:
                    self.assertGreaterEqual(summary['ranks'][2], 10)
        self.assertLess(len(population.cohorts), 2000)

    def test_rank_advancement_preserves_military_occupation(self):
        population = VillagePopulation('military', 6000, clan_identity(345))
        candidate = next(c for c in population.cohorts if c.job == 'Gu guard' and c.rank == 1 and (population.day-c.born)//YEAR == 24)
        population.promotion_carry['1'] = 99
        serials = range(candidate.first, candidate.first + candidate.count)
        population.advance(YEAR)
        promoted = [population.resident(serial) for serial in serials if population.resident(serial) and population.resident(serial)['rank'] == 2]
        self.assertTrue(promoted)
        self.assertTrue(all(person['job'] == 'Gu guard' for person in promoted))

    def test_previous_population_rebalances_without_changing_identity_or_assets(self):
        population = VillagePopulation('migration', 6000, clan_identity(345))
        state = population.to_state()
        state['version'] = 1
        state.pop('worker_cursor'); state.pop('rank_cursor')
        for row in state['cohorts']:
            if row['job'] == 'Retired': row['job'] = 'Elder'
            if row['job'] == 'Militia soldier': row['job'] = 'Laborer'
            if row['job'] == 'Gu guard' and row['rank'] > 1: row['job'] = 'Resource keeper'
        before = [person for offset in range(0, 6000, 200) for person in population.page(offset, 200)]
        loaded = VillagePopulation.from_state(state, population.identity)
        after = [person for offset in range(0, 6000, 200) for person in loaded.page(offset, 200)]
        for original, restored in zip(before, after):
            for key in ('id', 'name', 'age', 'gender', 'status', 'rank'):
                self.assertEqual(original[key], restored[key], key)
        self.assertNotIn('Elder', loaded.summary()['jobs'])
        self.assertGreater(loaded.summary()['jobs']['Militia soldier'], 60)
        for key in ('food', 'farmland', 'household_stones', 'births', 'deaths', 'day', 'next_id'):
            self.assertEqual(getattr(population, key), getattr(loaded, key))
        self.assertEqual(state['version'], 1)
        self.assertEqual(VillagePopulation.from_state(loaded.to_state(), loaded.identity).to_state(), loaded.to_state())


class OfficeTests(unittest.TestCase):
    def setUp(self):
        compact_startup(self)
        generation = patch('location.WorldEconomy',side_effect=lambda seed,generation:WorldEconomy(seed,3))
        generation.start(); self.addCleanup(generation.stop)
        self.game = Game(); self.game.window(False); self.game.root.withdraw()
        self.errors = []
        self.game.root.report_callback_exception = lambda *args: self.errors.append(args)
        self.loc = self.game.loc_sys
        self.tribe = self.loc.ensure_collections()[0]
        self.loc.cur_col = self.tribe['name']
        self.key = clan_key(self.game.cur_loc, self.tribe['name'])
        self.state = ensure_clans(self.game)
        self.entry = self.state['records'][self.key]
        self.state['member'] = self.key
        self.entry.update(rank=2, relation=20, merit=100, contribution=100)
        self.loc.user_coins = 100

    def tearDown(self):
        self.assertFalse(self.errors)
        self.game.root.destroy()

    def test_every_office_can_be_visited_and_invoked_inside_location_panel(self):
        game = self.game; game.loc(); game.root.update()
        for office in OFFICES:
            self.assertIn(office.place, self.loc.village_view.buttons)
            self.loc.collection_list.selection_clear(0, 'end')
            self.loc.collection_list.selection_set(0)
            self.loc.village_view.buttons[office.place].invoke()
            game.root.update()
            self.assertEqual(self.loc.cur_plc, office.place)
            self.assertEqual(self.loc.ttt, 0)
            self.assertEqual(len(self.loc.office_buttons), len(office.actions))
            host = self.tribe['market'].population.officeholder(office.role)
            self.loc.office_buttons[0].invoke()
            game.dtime(3600)
            game.root.update()
            self.assertEqual(opinion(game, self.key, host['id']), 3)
        self.assertEqual(self.entry['relation'], 25)
        self.assertEqual(self.loc.acf.master, self.loc.activity_host)
        self.assertEqual(self.loc.acf.winfo_toplevel(), self.game.root)

    def test_audience_requires_arrival_has_cooldown_and_does_not_double_earn(self):
        game = self.game; self.loc.cur_plc = 'Clan Academy'
        host = self.tribe['market'].population.officeholder('Academy elder')
        self.loc.ttt = 1
        self.assertIn('Travel', perform_office(game, 'Clan Academy', 'audience'))
        self.loc.ttt = 0; self.loc.working = True
        cue, coins, plan = game.cue, self.loc.user_coins, game.hours
        self.assertIn('Audience completed', perform_office(game, 'Clan Academy', 'audience'))
        self.assertEqual(opinion(game, self.key, host['id']), 3)
        self.assertEqual((game.cue, self.loc.user_coins), (cue, coins))
        self.assertIs(game.hours, plan)
        before = copy.deepcopy(self.entry)
        self.assertIn('available again', perform_office(game, 'Clan Academy', 'audience'))
        self.assertEqual(self.entry, before)
        self.loc.working = False; game.dtime(2*DAY)
        self.assertIn('Audience completed', perform_office(game, 'Clan Academy', 'audience'))
        self.assertEqual(opinion(game, self.key, host['id']), 6)

    def test_training_uses_real_academy_elder_and_trust_discount(self):
        self.assertIn('Visit', perform(self.game, self.key, 'training'))
        self.loc.cur_plc = 'Clan Academy'
        host = self.tribe['market'].population.officeholder('Academy elder')
        self.entry['people'][host['id']] = 25
        cue, contribution = self.game.cue, self.entry['contribution']
        self.assertIn('training', perform_office(self.game, 'Clan Academy', 'training'))
        self.assertEqual(self.game.cue, cue + 50)
        self.assertEqual(self.entry['contribution'], contribution - 16)
        self.assertEqual(self.entry['people'][host['id']], 27)
        self.assertIn('available again', perform(self.game, self.key, 'training'))

    def test_duty_donations_and_provisions_use_shared_clan_and_economy_state(self):
        self.loc.cur_plc = 'Guard Barracks'
        self.assertIn('Duty completed', perform_office(self.game, 'Guard Barracks', 'duty'))
        contribution = self.entry['contribution']
        self.assertIn('available again', perform(self.game, self.key, 'duty'))
        market = self.tribe['market']
        self.game.user_items[:] = [resource(market.specialty,amount=2500),resource('Food path',amount=5000)]
        # Food-specialty villages may share a resource name: keep one stack.
        if market.specialty == 'Food path': self.game.user_items[:] = [resource('Food path',amount=15000)]
        self.loc.cur_plc = 'Clan Treasury'
        self.assertIn('Donated', perform_office(self.game, 'Clan Treasury', 'donate'))
        self.assertEqual(self.entry['contribution'], contribution + 5)
        self.loc.cur_plc = 'Caravan Hall'
        population = market.population
        food = population.food
        self.assertIn('Delivered', perform_office(self.game, 'Caravan Hall', 'provisions'))
        self.assertEqual(population.food, food + 5000)
        self.assertEqual(self.entry['contribution'], contribution + 8)
        self.assertIn('available again', perform_office(self.game, 'Caravan Hall', 'provisions'))

    def test_succession_and_vacancies_do_not_reuse_predecessor_relations(self):
        population = self.tribe['market'].population
        old = population.officeholder('Academy elder')
        self.entry['people'][old['id']] = 25
        population.change_resident(old['serial'], job='Resource keeper')
        self.loc.cur_plc = 'Clan Academy'
        before = copy.deepcopy(self.entry)
        self.assertIn('vacant', perform_office(self.game, 'Clan Academy', 'training'))
        self.assertEqual(self.entry, before)
        guard = next(c for c in population.cohorts if c.job == 'Gu guard')
        population.change_resident(guard.first, job='Academy elder', rank=3)
        new = population.officeholder('Academy elder')
        self.assertNotEqual(old['id'], new['id'])
        self.assertEqual(opinion(self.game, self.key, new['id']), 0)
        self.assertIn('Audience completed', perform_office(self.game, 'Clan Academy', 'audience'))
        self.assertEqual(opinion(self.game, self.key, old['id']), 25)
        self.assertEqual(opinion(self.game, self.key, new['id']), 3)

    def test_hostility_wrong_services_and_full_granary_have_no_side_effects(self):
        self.loc.cur_plc = 'Clan Academy'
        before = copy.deepcopy(self.entry)
        self.assertIn('does not offer', perform_office(self.game, 'Clan Academy', 'duty'))
        self.assertEqual(self.entry, before)
        host = self.tribe['market'].population.officeholder('Academy elder')
        self.entry['people'][host['id']] = -25
        self.assertIn('hostile', perform_office(self.game, 'Clan Academy', 'audience'))
        self.assertIn('hostile', perform(self.game, self.key, 'training'))
        self.loc.cur_plc = 'Caravan Hall'
        self.game.user_items[:] = [resource('Food path', amount=5000)]
        population = self.tribe['market'].population
        population.food = population.total * 90
        self.assertIn('no room', perform_office(self.game, 'Caravan Hall', 'provisions'))
        self.assertEqual(self.game.user_items[0]['amount'],5000)

    def test_save_load_preserves_contact_relations_cooldowns_and_pending_visit(self):
        # A version-six migration fixture must use historical dense terrain;
        # changing only the version on a modern chunk descriptor is invalid.
        self.tribe, self.key = small_world(self.game)
        freeze_legacy_world(self)
        self.state = ensure_clans(self.game)
        self.entry = self.state['records'][self.key]
        self.entry.update(rank=2, relation=20, merit=100, contribution=100)
        self.loc.cur_plc = 'Clan Academy'
        perform_office(self.game, 'Clan Academy', 'audience')
        self.game.visit_clan_office(self.tribe, 'Guard Barracks')
        self.game.root.update()
        data = capture(self.game)
        other = Game(); other.window(False, snapshot=data); other.root.withdraw()
        try:
            self.assertEqual(other.clans, self.game.clans)
            other.dtime(3600)
            self.assertEqual(other.loc_sys.cur_plc, 'Guard Barracks')
            other.loc_sys.cur_plc = 'Clan Academy'
            self.assertIn('available again', perform_office(other, 'Clan Academy', 'audience'))
        finally: other.root.destroy()
        for mutate in (lambda e: e['people'].update({'other-village/0': 5}),
                       lambda e: e['people'].update({next(iter(e['people'])): 101}),
                       lambda e: e['office_cooldowns'].update({'invented': 50})):
            broken = copy.deepcopy(data)
            mutate(broken['player']['clans']['records'][self.key])
            with self.assertRaises(SaveError): validate(broken)


if __name__ == '__main__': unittest.main()
