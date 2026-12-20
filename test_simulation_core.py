"""Mutation-driven demographics and exact bounded native price arithmetic."""
import random
import unittest
from unittest.mock import patch

import economy
from economy import TribeMarket, dynamic_quote_terms
from naming import clan_identity
from population import Cohort, CohortList, VillagePopulation, YEAR


class DemographicIndexTests(unittest.TestCase):
    def test_clean_population_advance_does_not_rescan_cohorts(self):
        population = VillagePopulation('tracked-world', 2_000_000_000, clan_identity(345))

        class NoScan(CohortList):
            blocked = False

            def __iter__(self):
                if self.blocked:
                    raise AssertionError('Unchanged demographic ranges were scanned')
                return super().__iter__()

        rows = NoScan(population, population.cohorts)
        population.cohorts = rows
        population._index()
        # _index produces its own normalized tracked list. Instrument the
        # already normalized contents without invalidating their numeric index.
        population._cohorts = rows
        population._cohorts_dirty = False
        rows.blocked = True
        population.advance(17)
        self.assertEqual(population.total, 2_000_000_000)

    def test_field_edits_and_list_mutations_refresh_workforce(self):
        population = VillagePopulation('edits', 100, clan_identity(345))
        population.cohorts = [Cohort(0, 100, -20*YEAR, 'Clansman', 'Farmer')]
        population._index()
        before = population.revision
        population.cohorts[0].job = 'Laborer'
        self.assertEqual(population.summary()['jobs'], {'Laborer': 100})
        self.assertGreater(population.revision, before)
        population.cohorts[0].count = 90
        population.cohorts.append(Cohort(100, 10, -20*YEAR, 'Clansman', 'Artisan'))
        population.next_id = 110
        self.assertEqual(population.summary()['jobs'], {'Laborer': 90, 'Artisan': 10})
        self.assertEqual(population.simulation_resident(105)['job'], 'Artisan')
        del population.cohorts[1]
        self.assertIsNone(population.simulation_resident(105))

    def test_eligibility_refreshes_at_actual_adult_birthday(self):
        population = VillagePopulation('birthday', 10, clan_identity(345))
        population.cohorts = [Cohort(0, 10, 12-15*YEAR, 'Clansman', 'Child')]
        population._index()
        population.day = 11
        self.assertEqual(population.summary()['eligible_clansmen'], 0)
        population.day = 12
        self.assertEqual(population.summary()['eligible_clansmen'], 10)


@unittest.skipIf(economy._native is None, 'Optional native kernels are not built')
class NativePriceTests(unittest.TestCase):
    def test_signed_floor_sum_matches_direct_integer_reference(self):
        rng = random.Random(78123)
        for _ in range(3000):
            n, m = rng.randrange(100), rng.randrange(1, 1000)
            a, b = rng.randrange(-10000, 10000), rng.randrange(-10000, 10000)
            self.assertEqual(economy._native.floor_sum(n, m, a, b),
                             sum((a*i+b)//m for i in range(n)))

    def test_quotes_and_affordable_quantity_match_python(self):
        rng = random.Random(923)
        native = economy._native
        for _ in range(1500):
            target = rng.randrange(25, 10**9)
            terms = dynamic_quote_terms(rng.randrange(1, 1000000), rng.choice((9, 11)),
                                        True, '1.0', target)
            buying = bool(rng.randrange(2))
            stock = rng.randrange(10**9)
            limit = rng.randrange(min(stock, 100000)+1)
            with patch.object(economy, '_native', None):
                expected = economy.dynamic_quote(limit, stock, buying, terms)
            result = native.dynamic_quote(limit, stock, buying, terms)
            if result is not NotImplemented:
                self.assertEqual(result, expected)
            budget = rng.randrange(max(1, expected*2))
            result = native.affordable(limit, stock, budget, buying, terms)
            if result is NotImplemented:
                continue
            count, cost = result
            with patch.object(economy, '_native', None):
                self.assertEqual(cost, economy.dynamic_quote(count, stock, buying, terms))
                self.assertLessEqual(cost, budget)
                if count < limit:
                    self.assertGreater(economy.dynamic_quote(count+1, stock, buying, terms), budget)

    def test_large_integers_fall_back_without_wrapping(self):
        native = economy._native
        self.assertIs(native.floor_sum(10**30, 19, -10**30, 7), NotImplemented)
        with patch.object(economy, '_native', None):
            expected = economy.floor_sum(10**30, 19, -10**30, 7)
        self.assertEqual(economy.floor_sum(10**30, 19, -10**30, 7), expected)
        self.assertIs(native.floor_sum(10**10, 1, 10**10, 1), NotImplemented)


if __name__ == '__main__':
    unittest.main()
