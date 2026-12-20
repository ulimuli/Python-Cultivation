"""Exact spatial routines and preservation of the existing population model."""
from collections import Counter
import copy
import math
import unittest

from naming import clan_identity
from population import VillagePopulation, YEAR
from village_layout import VillageLayout
from village_life import VillageLife, DAY


class VillageLifeTests(unittest.TestCase):
    def village(self, total=6000, assignments=()):
        population = VillagePopulation('life-test', total, clan_identity(7632))
        layout = VillageLayout(population.seed, population.next_id)
        return population, layout, VillageLife(population, layout, assignments=assignments)

    @staticmethod
    def people(population, life, seconds):
        return [life.resident_state(serial, seconds) for cohort in population.cohorts
                for serial in range(cohort.first, cohort.first+cohort.count)]

    def test_every_person_has_a_real_home_workday_and_identity(self):
        population, layout, life = self.village(700)
        before = copy.deepcopy(population.to_state())
        for person in self.people(population, life, 9*3600):
            serial = person['serial']
            self.assertEqual(person['identity'], population.resident(serial))
            self.assertEqual(person['home'], layout.resident_home(serial, person['status'], 'Sleeping'))
            self.assertEqual(person['work'], layout.resident_worksite(person['job'], serial, person['status']))
            self.assertEqual(person['home_entrance'], layout.home(serial, person['status']))
            self.assertEqual(person['work_entrance'], layout.worksite(person['job'], serial, person['status']))
            self.assertIsNotNone(person['coord'])
            routine = life.routine(serial)
            self.assertEqual(sum(row['end']-row['start'] for row in routine), DAY)
            self.assertTrue(all(row['end'] > row['start'] for row in routine))
            self.assertTrue(all(row['route'][0] == row['origin'] and row['route'][-1] == row['destination']
                                for row in routine))
        self.assertEqual(before, population.to_state())

    def test_counts_match_each_real_person_at_sleep_work_walking_and_midnight(self):
        population, layout, life = self.village(850)
        for seconds in (0, 6*3600+120, 9*3600, 12*3600+180, 14*3600, 23*3600, DAY+125):
            with self.subTest(seconds=seconds):
                people = self.people(population, life, seconds)
                summary = life.summary(seconds)
                self.assertEqual(summary['activities'], dict(Counter(p['activity'] for p in people)))
                self.assertEqual(summary['places'], dict(Counter(p['place'] for p in people)))
                self.assertEqual(summary['walking'], sum(p['walking'] for p in people))
                self.assertEqual(sum(summary['activities'].values()), population.total)
                query = life.query(layout.bounds, seconds, limit=64, width=8, height=8)
                self.assertEqual(query['visible'], population.total)
                self.assertEqual(sum(row['count'] for row in query['occupancy']), population.total)
                self.assertLessEqual(len(query['occupancy']), 64)
                for row in query['occupancy']:
                    a, b, c, d = row['bounds']
                    expected = [p for p in people if a <= p['coord'][0] < c and b <= p['coord'][1] < d]
                    self.assertEqual(row['count'], len(expected))
                    self.assertEqual(row['activities'], dict(Counter(p['activity'] for p in expected)))

    def test_query_only_viewport_exactly_and_resident_pages_are_complete(self):
        population, layout, life = self.village(1600)
        for seconds in (9*3600, 6*3600+120):
            with self.subTest(seconds=seconds):
                bounds = (220.3, 20.7, 370.1, 450.8)
                people = [p for p in self.people(population, life, seconds)
                          if bounds[0] <= p['coord'][0] < bounds[2] and bounds[1] <= p['coord'][1] < bounds[3]]
                query = life.query(bounds, seconds, limit=40)
                self.assertEqual(query['visible'], len(people))
                self.assertEqual(query['visible']+query['hidden']+query['outside'], population.total)
                page = life.residents_in(bounds, seconds, limit=17)
                self.assertEqual(page['total'], len(people))
                self.assertEqual([p['serial'] for p in page['residents']], [p['serial'] for p in people[:17]])
                gathered = []
                for offset in range(0, len(people), 37):
                    gathered.extend(life.residents_in(bounds, seconds, offset=offset, limit=37)['residents'])
                self.assertEqual([p['serial'] for p in gathered], [p['serial'] for p in people])
                if people:
                    coord = people[0]['coord']
                    expected = [p['serial'] for p in people if p['coord'] == coord]
                    self.assertEqual([p['serial'] for p in life.residents_at(coord, seconds, limit=200)['residents']], expected)

    def test_funded_assignment_overrides_work_and_overlaps_never_duplicate(self):
        assignments = (dict(first=10, count=30, start=8*3600, end=15*3600,
                            activity='Mission', place='Hunting grounds'),
                       dict(first=25, count=20, start=9*3600, end=11*3600,
                            activity='Recovering', place='Infirmary', coord=(90, 90)))
        population, layout, life = self.village(500, assignments)
        before = copy.deepcopy(population.to_state())
        for seconds in (7*3600, 10*3600, 16*3600):
            people = self.people(population, life, seconds)
            summary = life.summary(seconds)
            self.assertEqual(summary['outside'], sum(p['coord'] is None for p in people))
            self.assertEqual(summary['activities'], dict(Counter(p['activity'] for p in people)))
            query = life.query(layout.bounds, seconds, limit=32)
            self.assertEqual(query['visible']+query['outside'], population.total)
        self.assertEqual(life.resident_state(14, 10*3600)['activity'], 'Mission')
        self.assertIsNone(life.resident_state(14, 10*3600)['coord'])
        self.assertEqual(life.resident_state(28, 10*3600)['activity'], 'Recovering')
        self.assertEqual(before, population.to_state())

    def test_guards_have_real_night_shifts_and_walks_follow_the_supplied_clock(self):
        population, layout, life = self.village()
        guards = [c for c in population.cohorts if c.job in ('Militia soldier', 'Gu guard')]
        serials = [serial for cohort in guards for serial in range(cohort.first, cohort.first+cohort.count)]
        self.assertTrue(any(life.resident_state(serial, 0)['activity'] == 'Guard duty' for serial in serials))
        farmers = [c for c in population.cohorts if c.job == 'Farmer']
        serial = farmers[0].first
        t0 = 6*3600+(serial % 24//3)*37
        start = life.resident_state(serial, t0)
        moving = life.resident_state(serial, t0+360)
        finish = life.resident_state(serial, t0+720)
        self.assertTrue(start['walking'])
        self.assertTrue(moving['walking'])
        self.assertNotEqual(start['coord'], moving['coord'])
        self.assertEqual(finish['activity'], 'Farming')
        self.assertEqual(finish['coord'], finish['work'])
        self.assertEqual(moving, life.resident_state(serial, t0+360))

    def test_sleeping_residents_occupy_their_own_beds_inside_the_home(self):
        population, layout, life = self.village(6000)
        sleeping = [p for p in self.people(population, life, 23*3600)
                    if p['activity'] == 'Sleeping']
        self.assertTrue(sleeping)
        beds = set()
        for person in sleeping:
            coord = person['coord']
            self.assertEqual(coord, person['home'])
            self.assertNotEqual(coord, person['home_entrance'])
            self.assertFalse(person['walking'])
            self.assertEqual(person['route'], ())
            site = layout.site_at(coord)
            self.assertIn(site.kind, ('home', 'quarters'))
            housing = layout.housing_at(coord)
            self.assertEqual(coord, housing['beds'][person['serial'] % 6])
            self.assertNotIn(coord, beds)
            beds.add(coord)

    def test_work_tasks_follow_real_closed_paths_inside_the_assigned_worksite(self):
        population, layout, life = self.village(6000)
        for job in ('Farmer', 'Artisan', 'Gu guard', 'Laborer', 'Servant', 'Merchant'):
            cohort = next((c for c in population.cohorts if c.job == job), None)
            if cohort is None:
                continue
            serial = cohort.first
            # Pick the middle of this resident's working watch, including the
            # guards whose watch starts at night.
            rows = [row for row in life.routine(serial) if len(set(row['task_route'])) > 1]
            self.assertTrue(rows, job)
            row = rows[0]
            cycle_start = math.ceil((row['start']+row['walking_seconds'])/(12*60))*(12*60)
            a = life.resident_state(serial, cycle_start)
            b = life.resident_state(serial, cycle_start+3*60)
            self.assertEqual(a['motion'], 'task')
            self.assertEqual(a['activity'], row['activity'])
            self.assertEqual(a['route'][0], a['route'][-1])
            self.assertNotEqual(a['exact_coord'], b['exact_coord'], job)
            worksite = layout.site_at(a['work_entrance'])
            self.assertIsNotNone(worksite)
            self.assertTrue(all(worksite.contains(point) for point in a['route']), job)
            for state, offset in ((a, 0), (b, 3*60)):
                self.assertTrue(worksite.contains(state['coord']))
                self.assertEqual(state, life.resident_state(serial, cycle_start+offset))

    def test_spatial_counts_match_all_residents_during_interior_and_task_motion(self):
        population, layout, life = self.village(6000)
        for seconds in (5*3600+75, 9*3600+211, 19*3600+93, 23*3600):
            people = self.people(population, life, seconds)
            query = life.query(layout.bounds, seconds, width=16, height=12, limit=192)
            self.assertEqual(query['visible'], population.total)
            self.assertEqual(sum(row['walking'] for row in query['occupancy']),
                             sum(person['walking'] for person in people))
            for row in query['occupancy']:
                a, b, c, d = row['bounds']
                expected = [person for person in people
                            if a <= person['coord'][0] < c and b <= person['coord'][1] < d]
                self.assertEqual(row['count'], len(expected))
                self.assertEqual(row['activities'], dict(Counter(p['activity'] for p in expected)))
                self.assertIn(row['coord'], [person['coord'] for person in expected])

    def test_snapshot_is_detached_and_live_model_reacts_to_new_revisions(self):
        population, layout, life = self.village()
        frozen = life.snapshot()
        old = frozen.resident_state(0, 9*3600)
        self.assertIsNot(frozen.population, population)
        self.assertFalse(hasattr(frozen.population, 'gu'))
        population.advance(30*YEAR)
        self.assertEqual(frozen.resident_state(0, 9*3600), old)
        self.assertEqual(life.summary(9*3600)['total'], population.total)
        self.assertIsNone(life.resident_state(0, 9*3600))
        living = population.page(population.total-1, 1)[0]
        self.assertIsNotNone(life.resident_state(living['serial'], 9*3600))

    def test_folded_residency_counts_remain_exact_at_fractional_bin_edges(self):
        # These view dimensions place a shifted interior bin just below zero
        # (-2.84e-14).  The negative residential quadrant must not wrap into an
        # entire extra neighborhood when no real person occupies that sliver.
        population = VillagePopulation('village-bench', 6000, clan_identity(7632))
        layout = VillageLayout(population.seed, population.next_id,
            residency=tuple((c.first, c.first+c.count, c.status) for c in population.cohorts))
        life = VillageLife(population, layout)
        for seconds, height in ((0, 16), (9*3600, 16), (6*3600+120, 32)):
            with self.subTest(seconds=seconds, height=height):
                people = self.people(population, life, seconds)
                query = life.query(layout.bounds, seconds, width=32, height=height, limit=32*height)
                self.assertEqual(query['visible'], population.total)
                expected = Counter()
                r0, c0, r1, c1 = query['bounds']
                row_scale, col_scale = height/(r1-r0), 32/(c1-c0)
                for person in people:
                    row, col = person['coord']
                    key = (min(height-1, max(0, int((row-r0)*row_scale))),
                           min(31, max(0, int((col-c0)*col_scale))))
                    expected[key] += 1
                self.assertEqual({row['bin']: row['count'] for row in query['occupancy']}, dict(expected))

    def test_billions_are_counted_without_instantiating_residents(self):
        population, layout, life = self.village(2_000_000_000)
        def forbidden(serial):
            self.fail('Aggregate map queries must not instantiate individual identities.')
        population.resident = forbidden
        summary = life.summary(9*3600)
        self.assertEqual(summary['total'], 2_000_000_000)
        self.assertEqual(sum(summary['activities'].values()), 2_000_000_000)
        query = life.query(layout.bounds, 9*3600, width=1, height=1, limit=1)
        self.assertEqual(query['visible'], 2_000_000_000)
        self.assertEqual(query['occupancy'][0]['count'], 2_000_000_000)
        self.assertLess(query['nodes'], 5000)
        self.assertLess(len(life._groups), 100)
        self.assertLess(len(life._bounds_cache), 65_537)
        # A real distant view keeps every person in exact spatial bins, even
        # during staggered commutes.  No representative estimate replaces them.
        for seconds in (9*3600, 6*3600+120):
            query = life.query(layout.bounds, seconds, width=32, height=16, limit=512)
            self.assertEqual(query['visible'], 2_000_000_000)
            self.assertEqual(sum(row['count'] for row in query['occupancy']), 2_000_000_000)
            self.assertTrue(all(type(row['count']) is int for row in query['occupancy']))
            self.assertEqual(sum(row['walking'] for row in query['occupancy']), life.summary(seconds)['walking'])
            self.assertLess(query['nodes'], 50_000)

    def test_obsolete_queries_cancel_and_empty_villages_are_valid(self):
        population, layout, life = self.village()
        def checkpoint():
            raise InterruptedError('Obsolete camera')
        with self.assertRaises(InterruptedError):
            life.query(layout.bounds, 6*3600+120, checkpoint=checkpoint)
        population, layout, life = self.village(0)
        self.assertEqual(life.summary(0)['total'], 0)
        self.assertEqual(life.query(layout.bounds, 0)['visible'], 0)
        self.assertEqual(life.residents_in(layout.bounds, 0)['residents'], ())
        self.assertIsNone(life.resident_state(0, 0))


if __name__ == '__main__':
    unittest.main()
