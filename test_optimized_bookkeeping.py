"""Reuse retains exact ownership clocks, including splits and overflow."""
import copy
from types import SimpleNamespace
import unittest

import economy
from population import Cohort,YEAR
from resident_gu import _Band,_Schedule


@unittest.skipUnless(hasattr(economy._native,'intersect_gu_ranges'),'Native ownership intersections not built')
class OwnershipReuseTests(unittest.TestCase):
    def band(self):
        owner=SimpleNamespace(_edited=lambda key:None)
        band=_Band(dict(first=0,count=10,rank=1,path='Light path',rarity='Common',
                        template='attack',slot=0,next_feed=1,missed_since=0,dead=False),owner)
        clock=_Schedule(band,'food');clock.next_feed=37;clock.missed_since=19
        band._clock=clock
        return band

    def test_single_surviving_range_keeps_live_shared_clock_and_identity(self):
        band=self.band();cohorts=[Cohort(2,6,-20*YEAR,'Clansman','Gu guard',1)]
        expected=economy._native.intersect_gu_ranges([band],cohorts)
        result=economy._native.intersect_gu_ranges([band],cohorts,True)
        self.assertEqual(result,expected);self.assertIs(result[0],band)
        self.assertEqual((band['first'],band['count'],band['next_feed'],band['missed_since']),(2,6,37,19))
        self.assertIsNotNone(band._clock)

    def test_split_ranges_materialize_independent_current_clock_values(self):
        band=self.band();before=copy.deepcopy(band)
        cohorts=[Cohort(0,3,-20*YEAR,'Clansman','Gu guard',1),
                 Cohort(3,4,-20*YEAR,'Mortal','Farmer',0),
                 Cohort(7,3,-20*YEAR,'Clansman','Gu guard',1)]
        result=economy._native.intersect_gu_ranges([band],cohorts,True)
        self.assertEqual([(b['first'],b['count']) for b in result],[(0,3),(7,3)])
        self.assertTrue(all(b is not band and b['next_feed']==37 and b['missed_since']==19 for b in result))
        self.assertEqual(band,before)

    def test_overflow_preflight_does_not_partially_edit_earlier_ranges(self):
        band=self.band();before=copy.deepcopy(band)
        cohorts=[Cohort(2,6,-20*YEAR,'Clansman','Gu guard',1),
                 Cohort(10**30,1,-20*YEAR,'Clansman','Gu guard',1)]
        self.assertIs(economy._native.intersect_gu_ranges([band],cohorts,True),NotImplemented)
        self.assertEqual(band,before)


if __name__=='__main__':unittest.main()
