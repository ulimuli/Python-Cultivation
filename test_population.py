import copy
import json
import unittest

from economy import DAY, TribeMarket, resource
from naming import clan_identity
from population import VillagePopulation, YEAR


class PopulationTests(unittest.TestCase):
    def village(self, total=6000):
        return VillagePopulation('world:tile:clan', total, clan_identity(345))

    def market(self, total=6000, specialty='Wood path', rank=3):
        market = TribeMarket(specialty, rank, 'Rare', seed=42)
        market.population = self.village(total)
        return market

    def test_every_resident_is_counted_once_and_has_stable_identity(self):
        population = self.village()
        summary = population.summary()
        people = [person for offset in range(0, 6000, 200) for person in population.page(offset, 200)]
        self.assertEqual(len(people), 6000)
        self.assertEqual(len({p['id'] for p in people}), 6000)
        self.assertEqual(sum(summary['jobs'].values()), 6000)
        self.assertEqual(sum(summary['ranks'].values()), 6000)
        self.assertAlmostEqual(summary['awakened_clansmen']/summary['eligible_clansmen'], .5, delta=.01)
        self.assertGreater(summary['statuses']['Enslaved'], 0)
        for person in people:
            self.assertEqual(person, population.resident(person['serial']))
            if person['age'] < 15:
                self.assertEqual((person['job'], person['rank']), ('Child', 0))
        before = population.resident(0)
        population.advance(3*YEAR)
        self.assertEqual(population.resident(0)['name'], before['name'])
        self.assertEqual(population.resident(0)['age'], before['age'] + 3)

    def test_billions_use_bounded_cohorts_and_random_access(self):
        population = self.village(2_000_000_000)
        self.assertEqual(population.total, 2_000_000_000)
        self.assertLess(len(population.cohorts), 2000)
        people = population.page(1_999_999_950)
        self.assertEqual(len(people), 50)
        self.assertEqual(people[-1]['serial'], 1_999_999_999)
        self.assertLess(len(json.dumps(population.to_state())), 240_000)
        population.advance(10*YEAR)
        self.assertEqual(population.total, 2_000_000_000 + population.births - population.deaths)
        self.assertLess(len(population.cohorts), 1500)

    def test_awakening_share_survives_aging_without_awakening_children_or_slaves(self):
        population = self.village(1_000_000)
        for year in (0, 1, 16, 50):
            population.advance(year * YEAR)
            summary = population.summary()
            self.assertAlmostEqual(summary['awakened_clansmen'] / summary['eligible_clansmen'], .5, delta=.01)
            for cohort in population.cohorts:
                if cohort.status == 'Enslaved' or population.day - cohort.born < 15 * YEAR:
                    self.assertEqual(cohort.rank, 0)
            self.assertGreater(summary['harvest'], summary['consumption'])
            for job in ('Gu farmer', 'Gu artisan', 'Gu guard', 'Resource keeper'):
                self.assertGreater(summary['jobs'].get(job, 0), 0)
            # Awakening does not create hundreds of additional officeholders.
            self.assertEqual(sum(c.count for c in population.cohorts if c.job == 'Academy elder'), 1)

    def test_batch_daily_and_saved_continuation_match_including_famine(self):
        for famine in (False, True):
            with self.subTest(famine=famine):
                big, daily = self.market(), self.market()
                if famine:
                    big.population.farmland = daily.population.farmland = 500
                big.advance((2*YEAR + 19)*DAY)
                for day in range(1, 2*YEAR + 20):
                    daily.advance(day*DAY)
                    if day == 377:
                        daily.bind_population(VillagePopulation.from_state(json.loads(json.dumps(daily.population.to_state())),daily.population.identity),
                                              state=json.loads(json.dumps(daily.resident_gu.to_state())),seed_stock=False)
                self.assertEqual(big.population.to_state(), daily.population.to_state())
                self.assertEqual(big.goods, daily.goods)
                self.assertEqual(big.coins, daily.coins)
                self.assertEqual(big.production_progress, daily.production_progress)

    def test_births_deaths_retirement_and_office_succession_are_real_residents(self):
        population = self.village()
        population.advance(100*YEAR)
        self.assertGreater(population.births, 0)
        self.assertGreater(population.deaths, 0)
        self.assertEqual(population.total, 6000 + population.births - population.deaths)
        self.assertIsNone(population.resident(0))
        heads = [c for c in population.cohorts if c.job == 'Clan head']
        self.assertEqual(sum(c.count for c in heads), 1)
        self.assertNotEqual(heads[0].first, 0)
        self.assertEqual(VillagePopulation.from_state(population.to_state(), population.identity).to_state(), population.to_state())

    def test_hunger_costs_lives_and_pauses_ranked_exports(self):
        fed, hungry = self.market(), self.market()
        hungry.population.food = 0
        hungry.population.farmland = 0
        name = hungry.product['item']
        stock = hungry.goods[name]['amount']
        hungry.advance(YEAR*DAY)
        fed.advance(YEAR*DAY)
        self.assertLess(hungry.population.total, fed.population.total)
        self.assertGreater(hungry.population.last_year['unfed'], 0)
        self.assertEqual(hungry.goods[name]['amount']+hungry.resident_gu.consumed[name],stock)
        self.assertIn('food deficit', hungry.actual_production_label())

    def test_food_reserved_before_exports_and_money_not_created(self):
        market = self.market(specialty='Food path')
        initial_money = market.coins + market.population.household_stones
        name = resource('Food path')['item']
        stock = market.goods[name]['amount']
        market.advance(DAY)
        self.assertEqual(market.goods[name]['amount'], stock)
        market.advance(200*DAY)
        self.assertGreater(market.goods[name]['amount'], stock)
        self.assertEqual(market.coins + market.population.household_stones, initial_money)
        self.assertLessEqual(market.population.food, market.population.total * 90)

    def test_site_output_not_multiplied_by_population_and_requires_rank(self):
        small, huge = self.market(), self.market(2_000_000_000)
        name = small.product['item']
        initial = small.goods[name]['amount']
        small.advance(28*DAY); huge.advance(28*DAY)
        self.assertEqual(small.goods[name]['amount']+small.resident_gu.consumed[name],initial+250)
        self.assertEqual(huge.goods[name]['amount']+huge.resident_gu.consumed[name],initial+250)
        for c in small.population.cohorts:
            c.rank = min(c.rank, 2)
        small.advance(56*DAY)
        self.assertEqual(small.goods[name]['amount']+small.resident_gu.consumed[name],initial+250)
        self.assertIn('no qualified', small.actual_production_label())

    def test_reject_overlapping_ids_invalid_status_and_counter_corruption(self):
        population = self.village()
        mutations = [lambda s: s['cohorts'][1].update(first=0),
                     lambda s: s['cohorts'][0].update(count=-1),
                     lambda s: s['cohorts'][0].update(status='unknown'),
                     lambda s: s['cohorts'][0].update(rank=9),
                     lambda s: s.update(deaths=123),
                     lambda s: s.update(food=-1),
                     lambda s: s['named'].update({'9999999': 'Ghost'})]
        for mutate in mutations:
            state = copy.deepcopy(population.to_state()); mutate(state)
            with self.assertRaises(ValueError):
                VillagePopulation.from_state(state, population.identity)

    def test_empty_and_tiny_villages_do_not_create_extra_people(self):
        for count in (0, 1, 4, 5, 10, 100):
            population = self.village(count)
            self.assertEqual(population.total, count)
            population.advance(110*YEAR)
            self.assertEqual(population.total, count + population.births - population.deaths)
            VillagePopulation.from_state(population.to_state(), population.identity)

    def test_individual_changes_preserve_neighbors_ids_and_names(self):
        population = self.village(2_000_000_000)
        cohort = next(c for c in population.cohorts if c.status == 'Enslaved' and c.job == 'Farmer' and c.count > 3)
        serial = cohort.first + 1
        before = [population.resident(i) for i in (serial-1, serial, serial+1)]
        count = len(population.cohorts)
        population.change_resident(serial, status='Clansman', job='Merchant')
        after = [population.resident(i) for i in (serial-1, serial, serial+1)]
        self.assertEqual(before[0], after[0]); self.assertEqual(before[2], after[2])
        self.assertEqual(before[1]['id'], after[1]['id'])
        self.assertEqual(before[1]['name'], after[1]['name'])
        self.assertEqual((after[1]['status'], after[1]['job']), ('Clansman', 'Merchant'))
        self.assertEqual(population.total, 2_000_000_000)
        self.assertLessEqual(len(population.cohorts), count+2)
        restored = VillagePopulation.from_state(population.to_state(), population.identity)
        self.assertEqual(restored.resident(serial), after[1])
        with self.assertRaises(ValueError): population.change_resident(-1, job='Merchant')


class PopulationIntegrationTests(unittest.TestCase):
    def setUp(self):
        from test_worldplay import compact_startup
        compact_startup(self)

    def test_trade_updates_primeval_wallet_and_visible_balance_immediately(self):
        from main import Game
        from saves import capture
        game = Game(); game.window(False); game.root.withdraw()
        try:
            loc = game.loc_sys
            tribe = loc.ensure_collections()[0]
            loc.cur_col = tribe['name']
            loc.primeval_stones = 1000
            game.loc(); loc.create_marketplace()
            loc.cur_plc='Market Place';loc.place='Market Place'
            market = tribe['market']
            name = next(name for name, entry in market.goods.items() if entry['amount'] > 0)
            loc.trade_tree.focus(name)
            before = loc.primeval_stones + market.primeval_stones
            loc.count_item(1, True)
            game.player_planner.decision()
            game.refresh_stats()
            self.assertLess(loc.primeval_stones, 1000)
            self.assertEqual(game.primeval_stones, loc.primeval_stones)
            self.assertEqual(loc.primeval_stones + market.primeval_stones, before)
            self.assertEqual(game.wallet_label['text'], 'Primeval stones: '+f'{loc.primeval_stones:,.2f}'.rstrip('0').rstrip('.'))
            self.assertFalse(game.daily_schedule['orders'])
            self.assertEqual(capture(game)['local']['primeval_stones'], loc.primeval_stones)
        finally:
            game.root.destroy()

    def test_local_wages_and_lodging_transfer_existing_money(self):
        from main import Game
        game = Game(); game.window(False); game.root.withdraw()
        try:
            loc = game.loc_sys
            tribe = loc.ensure_collections()[0]
            loc.cur_col = tribe['name']
            market = tribe['market']; market.coins = 5
            loc.cur_plc = 'Workplace'
            import employment
            employment.hire(game)
            salary=loc.employment['job']['monthly']
            loc.working = True; loc.dtp = [1]*24
            before = market.coins + loc.user_coins + market.population.household_stones
            loc.work(3*3600)
            self.assertEqual(market.coins, 5)
            self.assertEqual(sum(row['seconds'] for row in loc.employment['claims'].values()),3*3600)
            loc.employment['next_payday']=loc.economy_time
            employment.settle(game)
            self.assertAlmostEqual(market.coins,5-salary*3/240)
            loc.renting = True; loc.rent(DAY)
            self.assertEqual(market.coins + loc.user_coins + market.population.household_stones, before)
        finally:
            game.root.destroy()

    def test_population_browser_and_discovery_order(self):
        from main import Game
        from saves import capture, validate, SaveError
        from map_modes import WorldEconomy
        from unittest.mock import patch
        from test_worldplay import compact_startup
        compact_startup(self)
        # This regression covers old lazy worlds, which remain loadable. New
        # worlds initialise all settlements instead (covered by test_hub_trade).
        with patch('location.WorldEconomy', side_effect=lambda seed,generation:WorldEconomy(seed,2)):
            game = Game(); game.window(False)
        game.root.withdraw()
        try:
            loc = game.loc_sys
            tribe = loc.ensure_collections()[0]
            game.show_population(tribe, 50); game.root.update()
            self.assertEqual(len(game.resident_tree.get_children()), 50)
            game.close_overlay()
            game.wild=None  # This legacy fixture has no frontier districts.
            early = loc.ensure_collections((10, 10), '0',activate=False)
            game.dtime(3*YEAR*DAY,stop_for_gu=False,stop_for_contract=False)
            expected = [(t['market'].population.to_state(), copy.deepcopy(t['market'].goods)) for t in loc.ensure_collections((10, 10), '0',activate=False)]
            del loc.tiles_col[(10, 10)]
            late = loc.ensure_collections((10, 10), '0',activate=False)
            self.assertEqual(expected, [(t['market'].population.to_state(), t['market'].goods) for t in late])
            data = capture(game)
            from saves import SAVE_VERSION
            self.assertEqual(validate(data)['version'], SAVE_VERSION)
            bad = copy.deepcopy(data); bad['tribes'][0]['entries'][0]['Population'] += 1
            with self.assertRaises(SaveError): validate(bad)
        finally:
            game.root.destroy()


if __name__ == '__main__':
    unittest.main()
