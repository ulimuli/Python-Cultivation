"""Floating viewport edges preserve exact integer resident address counts."""
import math
import random
import unittest
import gc
import weakref

from village_layout import VillageLayout


def contains(bounds, point):
    return bounds[0] <= point[0] < bounds[2] and bounds[1] <= point[1] < bounds[3]


class FoldBoundaryTests(unittest.TestCase):
    def test_floor_caches_do_not_keep_evicted_village_cohort_indexes_alive(self):
        references = []
        for version in (1, 2):
            for index in range(8):
                layout = VillageLayout(f'evicted {version} {index}', 6000,
                                       residency=((0, 6000, 'Clansman'),),
                                       layout_version=version)
                site = layout.landmark('Workplace')
                route = layout.site_task_route(site)
                self.assertGreater(len(route), 1)
                self.assertGreater(layout._floor_path.cache_info().currsize, 0)
                self.assertGreater(layout._office_floor_points.cache_info().currsize, 0)
                references.append(weakref.ref(layout))
        del layout
        gc.collect()
        self.assertTrue(all(reference() is None for reference in references))

    def test_tiny_negative_edge_does_not_invent_a_whole_northern_neighborhood(self):
        layout = VillageLayout('village-bench', 6000)
        bounds = (-2.842170943040401e-14, 239., 37.5, 302.)
        for residue in range(6):
            self.assertEqual(layout.count_home(347, 452, bounds, step=6, residue=residue), 0)

    def test_fold_boundaries_match_individual_addresses_one_float_apart(self):
        layout = VillageLayout('floating edges', 1600)
        rng = random.Random(10618)
        row_edges = (-216, -108, 0, 144, 252, 360)
        col_edges = (-432, -216, 0, 240, 456, 672)
        for _ in range(180):
            low_r, high_r = sorted(rng.sample(row_edges, 2))
            low_c, high_c = sorted(rng.sample(col_edges, 2))
            bounds = tuple(math.nextafter(edge, rng.choice((-math.inf, math.inf)))
                           for edge in (low_r, low_c, high_r, high_c))
            first, end = rng.randrange(600), rng.randrange(900, 1601)
            step, residue = rng.choice((1, 3, 6, 8, 12, 24)), rng.randrange(24)
            residue %= step
            for status in ('Clansman', 'Enslaved'):
                serials = range(first+(residue-first) % step, end, step)
                expected = sum(contains(bounds, layout.home(serial, status)) for serial in serials)
                self.assertEqual(layout.count_home(first, end, bounds, status,
                                                  step=step, residue=residue), expected,
                                 (bounds, first, end, status, step, residue))
                for job in ('Farmer', 'Artisan', 'Militia soldier'):
                    expected = sum(contains(bounds, layout.worksite(job, serial, status))
                                   for serial in serials)
                    self.assertEqual(layout.count_work(job, first, end, bounds, status,
                                                      step=step, residue=residue), expected,
                                     (job, bounds, first, end, status, step, residue))
            first_n, end_n = first//192, (end+191)//192
            expected = sum(contains(bounds, layout.neighborhood_origin(index))
                           for index in range(first_n, end_n))
            self.assertEqual(layout.count_neighborhoods(first_n, end_n, bounds), expected)


if __name__ == '__main__':
    unittest.main()
