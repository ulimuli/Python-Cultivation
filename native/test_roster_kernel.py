"""Independent individual-ID oracle for the native range roster kernel."""
from bisect import bisect_right
import math
import copy
from pathlib import Path
import random
import sys
import time
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
sys.path.insert(0,str(Path(__file__).resolve().parent))
try:
    from _roster_probe import native_roster, pack_roster_cohorts, native_group, native_group_ready, mission_copy
except ImportError:
    native_roster = None
from clan_offices import BY_ROLE
from population import ADULT, Cohort, YEAR
from teams import Roster
import teams
from mission_hall import MissionHall
from types import SimpleNamespace

EXCLUDED = frozenset(BY_ROLE)|{'Child','Retired','Academy student'}


def individual_reference(cohorts,primary,day,is_gu):
    buckets = set()
    expires = math.inf
    starts = [band['first'] for band in primary] if primary is not None else None
    for cohort in cohorts:
        ranked = cohort.rank > 0 if is_gu else cohort.rank == 0 and cohort.job != 'Servant'
        if cohort.job in EXCLUDED or not ranked: continue
        expires = min(expires,cohort.born+((day-cohort.born)//YEAR+1)*YEAR)
        if max(0,(day-cohort.born)//YEAR) < ADULT: continue
        for serial in range(cohort.first,cohort.first+cohort.count):
            if is_gu and primary is not None:
                index = bisect_right(starts,serial)-1
                if index < 0: continue
                band = primary[index]
                if serial >= band['first']+band['count'] or band['dead'] or band['missed_since'] is not None or band['rank'] > cohort.rank:
                    continue
            buckets.add(serial//5)
    intervals = []
    for bucket in sorted(buckets):
        if intervals and bucket == intervals[-1][1]+1:
            intervals[-1] = intervals[-1][0],bucket
        else: intervals.append((bucket,bucket))
    ends = []
    count = 0
    for first,last in intervals:
        count += last-first+1
        ends.append(count)
    return intervals,ends,count,expires


@unittest.skipIf(native_roster is None,'Build with python native/build_roster_probe.py')
class NativeRosterTests(unittest.TestCase):
    def test_randomized_individual_reference_with_id_gaps_hunger_and_rank_limits(self):
        rng = random.Random(783148)
        jobs = ('Farmer','Gu guard','Gu artisan','Servant','Child','Retired','Academy student',*BY_ROLE)
        for case in range(700):
            day = rng.randrange(-360,10000)
            cohorts = []
            first = rng.randrange(0,10)
            for _ in range(rng.randrange(0,45)):
                count = rng.randrange(1,70)
                cohorts.append(Cohort(first,count,day-rng.randrange(-1000,90*YEAR),
                                      'Clansman',rng.choice(jobs),rng.randrange(0,4)))
                first += count+rng.randrange(0,8)
            primary = []
            first_band = rng.randrange(0,10)
            while first_band < first:
                count = rng.randrange(1,100)
                primary.append(dict(first=first_band,count=count,rank=rng.randrange(1,4),
                                    dead=rng.random()<.2,missed_since=day if rng.random()<.2 else None))
                first_band += count+rng.randrange(0,25)
            for is_gu in (False,True):
                for owned in (None,primary):
                    with self.subTest(case=case,gu=is_gu,owned=owned is not None):
                        self.assertEqual(native_roster(cohorts,owned,day,is_gu,EXCLUDED),
                                         individual_reference(cohorts,owned,day,is_gu))

    def test_live_shared_feeding_state_is_used_instead_of_stale_base_dict_values(self):
        import test_resident_gu as fixtures
        market = fixtures.ResidentEconomyTests().guards(20)
        gu = market.resident_gu
        gu.advance_day(1)
        self.assertIsNone(dict.__getitem__(gu.primary[0],'missed_since'))
        self.assertIsNotNone(gu.primary[0]['missed_since'])
        self.assertEqual(native_roster(market.population.cohorts,gu.primary,0,True,EXCLUDED),
                         individual_reference(market.population.cohorts,gu.primary,0,True))
        for entry in market.goods.values(): entry['amount'] = 2
        # Exercise the plain-range reference too; the current optimized partial
        # feeder can retain shared clocks instead of materializing every band.
        import resident_gu
        with patch.object(resident_gu,'_native',None):
            gu.advance_day(2)
        self.assertFalse(gu._shared_clocks)
        self.assertEqual(native_roster(market.population.cohorts,gu.primary,0,True,EXCLUDED),
                         individual_reference(market.population.cohorts,gu.primary,0,True))

    def test_big_population_ranges_do_not_enumerate_individual_ids(self):
        cohorts = [Cohort(0,7_000_000_000,-20*YEAR,'Clansman','Gu guard',1)]
        bands = [dict(first=0,count=7_000_000_000,rank=1,dead=False,missed_since=None)]
        self.assertEqual(native_roster(cohorts,bands,0,True,EXCLUDED),
                         ([(0,1_399_999_999)],[1_400_000_000],1_400_000_000,YEAR))

    def test_packed_geometry_reuses_ranges_and_keeps_calendar_and_live_gu_current(self):
        cohorts = [Cohort(0,20,12-15*YEAR,'Clansman','Gu guard',1),
                   Cohort(25,20,-20*YEAR,'Clansman','Farmer')]
        bands = [dict(first=0,count=20,rank=1,dead=False,missed_since=None)]
        packed = pack_roster_cohorts(cohorts,EXCLUDED)
        for day in (0,11,12,360,400):
            for kind in (False,True):
                self.assertEqual(native_roster(packed,bands,day,kind,EXCLUDED),
                                 individual_reference(cohorts,bands,day,kind))
        bands[0]['missed_since'] = 400
        self.assertEqual(native_roster(packed,bands,400,True,EXCLUDED),([],[],0,732))

    def test_overflow_requests_arbitrary_precision_python_fallback(self):
        normal = Cohort(0,20,-20*YEAR,'Clansman','Gu guard',1)
        for cohort,day in ((Cohort(10**30,20,-20*YEAR,'Clansman','Gu guard',1),0),
                           (Cohort(0,20,-10**30,'Clansman','Gu guard',1),0),
                           (normal,10**30),
                           (Cohort(0,20,2**63-2-20*YEAR,'Clansman','Gu guard',1),2**63-2)):
            self.assertIs(native_roster([cohort],None,day,True,EXCLUDED),NotImplemented)

    def test_unknown_mapping_subclasses_keep_custom_item_semantics(self):
        class DeadBand(dict):
            def __getitem__(self,key): return True if key == 'dead' else super().__getitem__(key)
        cohorts = [Cohort(0,20,-20*YEAR,'Clansman','Gu guard',1)]
        bands = [DeadBand(first=0,count=20,rank=1,dead=False,missed_since=None)]
        self.assertEqual(native_roster(cohorts,bands,0,True,EXCLUDED),([],[],0,YEAR))

    def test_numeric_groups_and_readiness_match_python_for_every_boundary_and_hunger(self):
        import test_resident_gu as fixtures
        rng = random.Random(934525)
        market = fixtures.ResidentEconomyTests().market(6000)
        pop = market.population
        gu = market.resident_gu
        buckets = {max(0,(c.first+offset)//5) for c in pop.cohorts
                   for offset in (0,c.count-1,c.count)}
        buckets.update(rng.randrange(0,pop.next_id//5+2) for _ in range(100))
        for day in (0,1,4,15,35):
            if day:
                gu.advance_day(day)
            packed = pack_roster_cohorts(pop.cohorts,EXCLUDED)
            for kind in ('Gu','Mortal'):
                with patch.object(teams,'_native',None): roster=Roster(pop,kind)
                for bucket in buckets:
                    with patch.object(teams,'_native',None): expected=roster.group(bucket,detailed=False)
                    actual=native_group(packed,pop.cohorts,gu._resident_slots,bucket,pop.day,kind=='Gu')
                    self.assertEqual(actual,expected,(day,kind,bucket))
                    compact=native_group(packed,None,gu._resident_slots,bucket,pop.day,kind=='Gu',True)
                    if expected is None:
                        self.assertIsNone(compact)
                    else:
                        self.assertEqual(compact,{**expected,'members':[{'serial':p['serial']} for p in expected['members']]})
                    if expected is None: continue
                    task=dict(kind=kind,members=[p['serial'] for p in expected['members']],
                              roles=expected['roles'],offer={'rank':rng.randrange(1,4)})
                    with patch.object(teams,'_native',None): ready=MissionHall._group_ready(None,pop,task)
                    self.assertEqual(native_group_ready(packed,gu._resident_slots,pop.day,
                        task['members'],kind=='Gu',task['roles'],task['offer']['rank']),ready)

    def test_numeric_groups_without_gu_and_dead_ids_match_python(self):
        from population import VillagePopulation
        from naming import clan_identity
        pop=VillagePopulation('native-bare',1000,clan_identity(345))
        packed=pack_roster_cohorts(pop.cohorts,EXCLUDED)
        for kind in ('Gu','Mortal'):
            with patch.object(teams,'_native',None): roster=Roster(pop,kind)
            for bucket in range(205):
                with patch.object(teams,'_native',None): expected=roster.group(bucket,detailed=False)
                self.assertEqual(native_group(packed,pop.cohorts,None,bucket,pop.day,kind=='Gu'),expected)

    def test_mission_copy_preserves_nested_independence_aliases_and_supported_cycles(self):
        from mission_hall import _Offer
        shared=[1,2]
        original=_Offer(dict(coord=shared,other=shared,materials={'wood':20},kind='repair',
                             optional=None,rank=1,reward=3.5,points=(1,2)))
        result=mission_copy(original)
        self.assertEqual(result,copy.deepcopy(original))
        self.assertIs(type(result),dict)
        self.assertIs(result['coord'],result['other'])
        self.assertIsNot(result['coord'],original['coord'])
        result['coord'].append(3)
        self.assertEqual(original['coord'],[1,2])
        original={}; original['self']=original
        result=mission_copy(original)
        self.assertIs(result,result['self'])
        self.assertIsNot(result,original)
        class Custom:
            def __deepcopy__(self,memo): return Custom()
        self.assertIs(mission_copy({'custom':Custom()}),NotImplemented)
        self.assertIs(mission_copy((Custom(),)),NotImplemented)


if __name__ == '__main__': unittest.main()
