"""A compiled range sweep counts the same living, fed individual Gu owners."""
import copy
import random
import unittest
from unittest.mock import patch

import resident_gu
from test_native_market_flow import world


@unittest.skipUnless(hasattr(resident_gu._native,'active_jobs'), 'Native workforce is not built')
class NativeWorkforceTests(unittest.TestCase):
    def compare(self,market):
        gu=market.resident_gu
        gu._active_cache.clear()
        fast=[gu.active_jobs(rank) for rank in range(4)]
        self.assertEqual(set(gu._active_cache),set(range(4)))
        gu._active_cache.clear()
        with patch.object(resident_gu._native,'active_jobs',None):
            reference=[gu.active_jobs(rank) for rank in range(4)]
        self.assertEqual(fast,reference)
        self.assertEqual([list(jobs.items()) for jobs in fast],
                         [list(jobs.items()) for jobs in reference])

    def test_random_live_gu_states_match_all_thresholds_and_key_order(self):
        market=world(2_000_000_000)
        rng=random.Random(7315)
        for _ in range(40):
            for band in rng.sample(market.resident_gu.primary,20):
                band['dead']=rng.choice((True,False))
                band['missed_since']=None if band['dead'] or rng.randrange(2) else band['next_feed']
            self.compare(market)

    def test_demographic_edits_and_year_rebuild_geometry(self):
        market=world()
        self.compare(market)
        cohort=next(c for c in market.population.cohorts if c.rank and c.count>10)
        cohort.job='Resource keeper'
        market.population._sync_demographics()
        self.compare(market)
        market.advance(360*86400)
        self.compare(market)

    def test_unindexed_demographic_edit_uses_live_reference(self):
        market=world()
        gu=market.resident_gu
        cohort=next(c for c in market.population.cohorts if c.rank)
        cohort.job='Resource keeper'
        gu._active_cache.clear()
        actual=gu.active_jobs()
        gu._active_cache.clear()
        with patch.object(resident_gu._native,'active_jobs',None):
            expected=gu.active_jobs()
        self.assertEqual(actual,expected)

    def test_warmed_other_rank_cache_does_not_hide_direct_job_edit(self):
        fast,reference=world(),world()
        fast.resident_gu.active_jobs(1)
        with patch.object(resident_gu._native,'active_jobs',None):
            reference.resident_gu.active_jobs(1)
        for market in (fast,reference):
            next(c for c in market.population.cohorts if c.rank>=2).job='Review sentinel'
        actual=fast.resident_gu.active_jobs(2)
        with patch.object(resident_gu._native,'active_jobs',None):
            expected=reference.resident_gu.active_jobs(2)
        self.assertEqual(actual,expected)

    def test_packed_numeric_overflow_is_an_explicit_fallback(self):
        market=world()
        cohort=copy.copy(market.population.cohorts[0])
        cohort.count=10**30
        self.assertIs(resident_gu._native.pack_workforce_cohorts([cohort]),NotImplemented)

    def test_out_of_order_edited_primary_ranges_use_python_semantics(self):
        market=world()
        gu=market.resident_gu
        band=max((b for b in gu.primary if b['rank']==1),key=lambda b:b['first'])
        gu.primary.remove(band);gu.primary.insert(0,band)
        gu._active_cache.clear()
        packed=market.population._native_workforce_cohorts[1]
        self.assertIs(resident_gu._native.active_jobs(packed,gu.primary),NotImplemented)
        actual=gu.active_jobs(2)
        gu._active_cache.clear()
        with patch.object(resident_gu._native,'active_jobs',None):
            expected=gu.active_jobs(2)
        self.assertEqual(actual,expected)


if __name__=='__main__':
    unittest.main()
