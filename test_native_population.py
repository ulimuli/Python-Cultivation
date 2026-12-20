"""Demographic acceleration must preserve every resident range and carry."""
import copy
import unittest
from unittest.mock import patch

import population
from naming import clan_identity
from population import VillagePopulation,YEAR


@unittest.skipUnless(hasattr(population._native,'population_year'),'Native annual population is not built')
class NativePopulationTests(unittest.TestCase):
    def test_annual_ranges_match_reference_over_generations_and_famine(self):
        for size in (0,1,17,6000,2_000_000_000):
            with self.subTest(size=size):
                a=VillagePopulation('Annual',size,clan_identity(345))
                b=VillagePopulation.from_state(a.to_state(),a.identity)
                for year in range(1,102):
                    a.unfed=b.unfed=(a.total*YEAR//2 if year%7==0 else 0)
                    a.advance(year*YEAR)
                    with patch.object(population._native,'population_year',None),patch.object(population._native,'population_index',None):
                        b.advance(year*YEAR)
                    self.assertEqual(a.to_state(),b.to_state(),(size,year))
                    self.assertEqual(a.summary(),b.summary(),(size,year))

    def test_index_observes_edits_and_preserves_counter_insertion_order(self):
        a=VillagePopulation('Index',6_000_000,clan_identity(345))
        a.cohorts[20].job='Laborer';a.cohorts[20].count+=5
        a._index()
        fields=('_starts','_ends','_demographic_jobs','_demographic_ranks','_demographic_statuses',
                '_jobs_by_rank','_rank_jobs','_officeholders','_eligible_clansmen','_awakened_clansmen','_eligible_until')
        before=copy.deepcopy([getattr(a,name) for name in fields])
        with patch.object(population._native,'population_index',None):a._index()
        self.assertEqual(before,[getattr(a,name) for name in fields])
        for index,name in enumerate(fields):
            if isinstance(before[index],dict):self.assertEqual(list(before[index]),list(getattr(a,name)))

    def test_overflow_requests_reference_before_mutating_any_resident(self):
        p=VillagePopulation('Huge',10**22,clan_identity(345))
        p.day=YEAR;before=p.to_state()
        self.assertIs(population._native.population_year(p,0),NotImplemented)
        self.assertEqual(before,p.to_state())


if __name__=='__main__':unittest.main()
