"""Validated native views must preserve edited descriptors and Python errors."""
import unittest
from unittest.mock import patch

import population
from clan_offices import BY_ROLE
from naming import clan_identity
from population import Cohort,CohortList,VillagePopulation,YEAR


@unittest.skipUnless(population._native is not None,'Native kernels not built')
class NativeSlotViewTests(unittest.TestCase):
    def test_reindex_reattaches_shared_rows_and_preserves_owner_descriptors(self):
        a=VillagePopulation('Owner A',1,clan_identity(345));b=VillagePopulation('Owner B',1,clan_identity(346))
        row=Cohort(0,10,-20*YEAR,'Clansman','Farmer')
        a.cohorts=[row];b.cohorts=[row]
        self.assertIs(row._owner(),b)
        a._index();self.assertIs(row._owner(),a)
        row.count+=1;self.assertTrue(a._cohorts_dirty)
        descriptor=Cohort._owner;calls=[]
        def read(row):return descriptor.__get__(row,Cohort)
        def write(row,value):calls.append(row);descriptor.__set__(row,value)
        with patch.object(Cohort,'_owner',property(read,write)):
            attached=CohortList(b,[row])
            self.assertEqual(calls,[row]);self.assertIs(attached[0]._owner(),b)

    def test_joint_indexes_match_separate_counters_and_numeric_geometries(self):
        native=population._native
        for total in (0,6000,2_000_000_000):
            with self.subTest(total=total):
                p=VillagePopulation('Joint',total,clan_identity(345))
                joint=native.population_indexes(p.cohorts,BY_ROLE,p.day)
                self.assertIsNot(joint,NotImplemented)
                self.assertEqual(joint[:11],native.population_index(p.cohorts,BY_ROLE,p.day))
                excluded=frozenset(BY_ROLE)|{'Child','Retired','Academy student'}
                roster=native.pack_roster_cohorts(p.cohorts,excluded)
                for gu in (False,True):
                    self.assertEqual(native.native_roster(joint[11],None,p.day,gu,excluded),
                                     native.native_roster(roster,None,p.day,gu,excluded))
                packed=native.pack_workforce_cohorts(p.cohorts)
                bands=[dict(first=c.first,count=c.count,rank=c.rank,dead=False,missed_since=None)
                       for c in p.cohorts if c.rank]
                self.assertEqual(native.active_jobs(joint[12],bands),native.active_jobs(packed,bands))
                self.assertEqual(native.payroll_jobs(joint[12],bands),native.payroll_jobs(packed,bands))

    def test_cohort_properties_remain_observable_in_every_numeric_index(self):
        p=VillagePopulation('Slots',6000,clan_identity(345))
        native=population._native;expected=native.population_index(p.cohorts,BY_ROLE,p.day)
        descriptor=Cohort.job;calls=[]
        def read(row):calls.append(row.first);return descriptor.__get__(row,Cohort)
        def write(row,value):descriptor.__set__(row,value)
        with patch.object(Cohort,'job',property(read,write)):
            self.assertIs(native.population_indexes(p.cohorts,BY_ROLE,p.day),NotImplemented)
            self.assertEqual(calls,[])
            self.assertEqual(native.population_index(p.cohorts,BY_ROLE,p.day),expected)
            self.assertEqual(len(calls),len(p.cohorts));calls.clear()
            native.pack_roster_cohorts(p.cohorts,frozenset())
            self.assertEqual(len(calls),len(p.cohorts));calls.clear()
            native.pack_workforce_cohorts(p.cohorts)
            self.assertEqual(len(calls),len(p.cohorts))

    def test_edited_slot_exceptions_propagate_without_native_abort(self):
        p=VillagePopulation('Slots',6000,clan_identity(345))
        descriptor=Cohort.rank
        def read(row):raise RuntimeError('cohort editor')
        with patch.object(Cohort,'rank',property(read,descriptor.__set__)):
            for callback in (lambda:population._native.population_index(p.cohorts,BY_ROLE,p.day),
                             lambda:population._native.pack_roster_cohorts(p.cohorts,frozenset()),
                             lambda:population._native.pack_workforce_cohorts(p.cohorts),
                             lambda:population._native.population_year(p,0)):
                with self.assertRaisesRegex(RuntimeError,'cohort editor'):callback()

    def test_annual_generic_member_updates_preserve_property_setters(self):
        p=VillagePopulation('Slots',6000,clan_identity(345))
        reference=VillagePopulation.from_state(p.to_state(),p.identity)
        p.day=reference.day=YEAR
        descriptor=Cohort.count;calls=[]
        def read(row):return descriptor.__get__(row,Cohort)
        def write(row,value):calls.append(value);descriptor.__set__(row,value)
        with patch.object(Cohort,'count',property(read,write)):
            actual=population._native.population_year(p,0)
            self.assertTrue(calls);expected=reference._annual_cohorts(0)
            self.assertEqual(actual,expected)
            self.assertEqual(p.to_state()['cohorts'],reference.to_state()['cohorts'])


if __name__=='__main__':unittest.main()
