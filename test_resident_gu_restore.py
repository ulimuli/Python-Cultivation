import copy
import unittest

from economy import TribeMarket
from naming import clan_identity
from population import Cohort, CohortList, VillagePopulation, YEAR


class CountedCohorts(CohortList):
    """Count reads, including scans, without relying on machine timings."""

    def __init__(self, values):
        self.reads = 0
        super().__init__(values.owner(), values)
        self.reads = 0

    def __getitem__(self, key):
        if isinstance(key, slice):
            self.reads += len(range(*key.indices(len(self))))
        else:
            self.reads += 1
        return super().__getitem__(key)

    def __iter__(self):
        for value in super().__iter__():
            self.reads += 1
            yield value


class ResidentGuRestoreTests(unittest.TestCase):
    def fixture(self, rows, first=None, count=None):
        market = TribeMarket('Light path', 2, 'Rare', seed=42)
        population = VillagePopulation('restore-test', 30, clan_identity(345))
        market.bind_population(population, seed_stock=False)
        gu = market.resident_gu
        population.cohorts = [Cohort(start, number, -20*YEAR, 'Clansman',
                                     'Gu guard', rank) for start, number, rank in rows]
        population.named = {}
        population.next_id = max(start+number for start, number, _ in rows)
        population._index()
        bands = [gu._band(start, number, 0, 'attack', 'Light path', rank,
                          'Common', True) for start, number, rank in rows if rank]
        if first is not None:
            bands = [dict(bands[0], first=first, count=count)]
        state = dict(version=gu.VERSION, day=population.day, bands=bands,
                     consumed={}, unmet={}, lost=0, replacements=0)
        return gu, population, state

    def test_large_restore_reads_overlapping_cohorts_without_prefix_scans(self):
        ranges, owners = 2048, 1_000_000
        gu, population, state = self.fixture(
            [(i*owners, owners, 1+i%2) for i in range(ranges)])
        population.cohorts = CountedCohorts(population.cohorts)
        before = copy.deepcopy(state)
        gu._restore(state)
        self.assertEqual(gu.bands, before['bands'])
        self.assertEqual(state, before)
        self.assertEqual(sum(b['count'] for b in gu.bands), 2_048_000_000)
        self.assertLessEqual(population.cohorts.reads, 2*ranges)

    def test_band_can_cross_qualified_cohorts_and_keep_its_existing_rank(self):
        gu, population, state = self.fixture(
            [(0, 10, 1), (10, 20, 2), (30, 10, 3)], first=5, count=30)
        state['bands'][0]['rank'] = 3
        gu._restore(state)
        self.assertEqual(gu.bands, state['bands'])

    def test_missing_owner_at_start_middle_and_end_is_rejected(self):
        cases = [
            ([(10, 10, 1)], 0, 10),
            ([(0, 10, 1), (20, 10, 1)], 5, 20),
            ([(0, 10, 1)], 5, 10),
        ]
        for rows, first, count in cases:
            with self.subTest(rows=rows, first=first, count=count):
                gu, population, state = self.fixture(rows, first, count)
                # A deceased owner may have an allocated ID but no living cohort.
                population.next_id = max(population.next_id, first+count)
                with self.assertRaises(ValueError):
                    gu._restore(state)

    def test_mortal_inside_or_at_start_of_owner_range_is_rejected(self):
        rows = [(0, 10, 1), (10, 10, 0), (20, 10, 2)]
        for first, count in [(5, 20), (10, 1), (10, 20)]:
            with self.subTest(first=first, count=count):
                gu, _, state = self.fixture(rows, first, count)
                with self.assertRaises(ValueError):
                    gu._restore(state)


if __name__ == '__main__':
    unittest.main()
