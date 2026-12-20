"""Local geography contracts, including addressability at billion-person scale."""
import random
import unittest

from village_layout import VillageLayout, PLACES, count_morton_rectangle, _decode


def contains(box, coord):
    return box[0] <= coord[0] < box[2] and box[1] <= coord[1] < box[3]


class VillageLayoutTests(unittest.TestCase):
    def test_civic_square_is_reserved_and_neighborhoods_surround_it(self):
        layout = VillageLayout('center', 1200, residency=((0, 1200, 'Clansman'),))
        for site in layout.landmarks:
            self.assertTrue(contains(layout.civic_bounds, site.center))
            self.assertTrue(layout.inside_walls(site.center))
            for other in layout.landmarks:
                if site != other:
                    self.assertFalse(site.contains(other.center))
                    self.assertGreaterEqual(abs(site.center[0]-other.center[0])
                                            +abs(site.center[1]-other.center[1]), 36)
        quadrants = set()
        for serial in range(0, 1200, 6):
            point = layout.home(serial)
            self.assertFalse(contains(layout.civic_bounds, point))
            self.assertTrue(layout.inside_walls(point))
            quadrants.add((point[0] >= 144, point[1] >= 240))
            self.assertEqual(layout.raw_to_world(layout.world_to_raw(point)), point)
        self.assertEqual(len(quadrants), 4)

    def test_defensive_perimeter_encloses_homes_and_only_gate_crossings_are_used(self):
        layout = VillageLayout('walls', 9000)
        huge = VillageLayout('walls', 2_000_000_000)
        targets = [site.entrance for site in layout.landmarks]
        targets += [layout.home(i, status) for i in (0, 192, 384, 576, 8999)
                    for status in ('Clansman', 'Enslaved')]
        targets += [layout.worksite(job, i) for i in (0, 576, 8999)
                    for job in ('Farmer', 'Academy student', 'Artisan')]
        for point in targets:
            self.assertTrue(layout.inside_walls(point), point)
        mission = layout.mission_anchor('patrol', 'western notch')
        self.assertFalse(layout.inside_walls(mission))
        self.assertFalse(huge.inside_walls(mission))
        for start in targets:
            for end in (targets[0], targets[-1], mission):
                for a, b in zip(layout.route(start, end), layout.route(start, end)[1:]):
                    distance = int(abs(b[0]-a[0])+abs(b[1]-a[1]))
                    for step in range(distance+1):
                        point = (a[0]+(b[0]-a[0])*step/max(1, distance),
                                 a[1]+(b[1]-a[1])*step/max(1, distance))
                        if layout.wall_at(point):
                            self.assertEqual(layout.tile(*point)[0], '+', (start, end, point))
        cells = layout.render(width=80, height=40)
        self.assertTrue(any(glyph in '#H' for row in cells for glyph, _, _ in row))
        self.assertTrue(set(layout.gates) <= {coord for row in cells for glyph, _, coord in row if glyph == '+'})

    def test_neighborhood_rank_and_visible_worksites_are_exact_with_sparse_living_ids(self):
        layout = VillageLayout('blocks', 2_000_000_000)
        rng = random.Random(481)
        for _ in range(120):
            first = rng.randrange(10_000_000)
            end = first+rng.randrange(1, 120)
            r, c = layout.neighborhood_origin(rng.randrange(first, end))
            bounds = (r-541.37, c-1379.37, r+755.37, c+943.37)
            expected = sum(contains(bounds, layout.neighborhood_origin(i)) for i in range(first, end))
            self.assertEqual(layout.count_neighborhoods(first, end, bounds), expected)
        for serial in (0, 192, 384, 576, 1_999_999_999):
            for job in ('Academy student', 'Gu guard', 'Artisan', 'Servant', 'Laborer',
                        'Resource keeper', 'Farmer', 'Merchant'):
                site = layout.site_at(layout.worksite(job, serial))
                self.assertIn(site, list(layout.worksites(site.bounds, 96)))
        sparse = VillageLayout('sparse services', 2_000_000_000,
                               residency=((1_999_999_994, 2_000_000_000, 'Clansman'),))
        sites = list(sparse.worksites(sparse.bounds, 96))
        self.assertEqual(len(sites), 8)
        self.assertEqual(len(list(layout.worksites(layout.bounds, 3))), 3)
        self.assertEqual(list(layout.worksites(layout.bounds, 0)), [])

    def test_old_geography_version_preserves_canonical_anchors(self):
        old = VillageLayout('legacy', 5000, layout_version=1)
        self.assertEqual(old.home(0), (155, 24))
        self.assertEqual(old.center, (71, 120))
        self.assertEqual(old.entry, (131, 120))
        self.assertEqual(old.bounds[0:2], (0, 0))
        self.assertEqual(old.wall_segments, ())
        for site in old.landmarks:
            self.assertLess(site.bounds[2], 90)
        self.assertEqual(old.mission_anchor('discovery', 'legacy'),
                         VillageLayout('legacy', 0, layout_version=1).mission_anchor('discovery', 'legacy'))

    def test_residents_have_real_beds_and_floor_paths_to_active_workstations(self):
        layout = VillageLayout('interiors', 1200, residency=((0, 1200, 'Clansman'),))
        jobs = ('Farmer', 'Resource keeper', 'Gu guard', 'Artisan', 'Servant', 'Laborer', 'Merchant')
        for serial in (0, 5, 6, 23, 576, 1199):
            bed = layout.resident_home(serial)
            self.assertEqual(layout.tile(*bed)[0], '=')
            self.assertTrue(layout.site_at(layout.home(serial)).contains(bed))
            for job in jobs:
                work = layout.resident_worksite(job, serial)
                site = layout.site_at(layout.worksite(job, serial))
                self.assertTrue(site.contains(work))
                task = layout.task_route(job, serial)
                self.assertEqual(task[0], work)
                self.assertEqual(task[-1], work)
                self.assertGreater(len(set(task)), 1)
                self.assertTrue(all(site.contains(point) for point in task))
                path = layout.route(bed, work)
                self.assertEqual(path[0], bed)
                self.assertEqual(path[-1], work)
        central = layout.site_task_route(layout.landmark('Workplace'))
        self.assertGreater(len(set(central)), 1)
        self.assertEqual(central[0], central[-1])
        self.assertTrue(all(layout.landmark('Workplace').contains(point) for point in central))

    def test_offices_clickable_and_all_destinations_exist(self):
        layout = VillageLayout('clan', 9000)
        self.assertEqual(set(layout.buildings), set(PLACES))
        for place in PLACES:
            site = layout.landmark(place)
            self.assertEqual(layout.site_at(site.center), site)
            self.assertEqual(layout.site_at(site.entrance), site)
            self.assertEqual(layout.tile(*site.entrance)[0], '.')
        self.assertIsNone(layout.landmark('missing'))
        other = VillageLayout('different clan', 9000)
        self.assertNotEqual(layout.landmarks, other.landmarks)

    def test_growth_never_moves_any_resident_or_office(self):
        small, huge = VillageLayout(123, 9000), VillageLayout(123, 2_000_000_000)
        for serial in (0, 1, 5, 6, 71, 766, 8999):
            for status in ('Clansman', 'Enslaved'):
                self.assertEqual(small.home(serial, status), huge.home(serial, status))
                self.assertEqual(small.worksite('Farmer', serial, status),
                                 huge.worksite('Farmer', serial, status))
        self.assertEqual(small.landmarks, huge.landmarks)
        self.assertGreater(huge.width, small.width)
        self.assertLess(len(huge.__dict__), 25)
        for status in ('Clansman', 'Enslaved'):
            coord = huge.home(1_999_999_999, status)
            self.assertTrue(contains(huge.bounds, coord))
            self.assertIsNotNone(huge.site_at(coord))

    def test_household_addresses_and_inverse_ranges(self):
        layout = VillageLayout(0, 237)
        homes = {}
        for serial in range(237):
            for status in ('Clansman', 'Enslaved'):
                coord = layout.home(serial, status)
                key = serial//6, status
                if key in homes:
                    self.assertEqual(homes[key], coord)
                homes[key] = coord
        self.assertEqual(len(set(homes.values())), len(homes))
        for (household, status), coord in homes.items():
            bounds = (coord[0], coord[1], coord[0]+1, coord[1]+1)
            self.assertEqual(list(layout.home_ranges(bounds)),
                             [(household*6, min(237, household*6+6), status, coord)])

    def test_all_neighborhood_work_is_near_homes(self):
        layout = VillageLayout(0, 2_000_000_000)
        for serial in (0, 4000, 182762, 1_999_999_999):
            for status in ('Clansman', 'Enslaved'):
                home = layout.home(serial, status)
                for job in ('Farmer', 'Gu farmer', 'Gu guard', 'Militia soldier',
                            'Academy student', 'Resource keeper', 'Market', 'Local Inn'):
                    work = layout.worksite(job, serial, status)
                    self.assertLessEqual(abs(home[0]-work[0]), 108)
                    self.assertLessEqual(abs(home[1]-work[1]), 216)
                    bounds = (*work, work[0]+1, work[1]+1)
                    self.assertTrue(any(a <= serial < b and st == status
                                        for a, b, st, _ in layout.work_ranges(job, bounds, status)))

    def test_interval_boxes_enclose_real_coordinates(self):
        layout = VillageLayout(0, 2_000_000_000)
        rng = random.Random(42)
        for _ in range(80):
            first = rng.randrange(layout.capacity-10000)
            end = first+rng.randrange(1, 10000)
            for status in ('Clansman', 'Enslaved'):
                box = layout.home_bounds(first, end, status)
                for serial in (first, end-1, (first+end)//2, rng.randrange(first, end)):
                    self.assertTrue(contains(box, layout.home(serial, status)))
                    for job in ('Farmer', 'Academy student', 'Clan head', 'Retired'):
                        self.assertTrue(contains(layout.work_bounds(job, first, end, status),
                                                 layout.worksite(job, serial, status)))

    def test_paths_use_lanes_and_never_enter_houses(self):
        layout = VillageLayout(3, 4000)
        destinations = [site.entrance for site in layout.landmarks]
        destinations += [layout.home(i, st) for i in (0, 50, 3999)
                         for st in ('Clansman', 'Enslaved')]
        for start in destinations:
            for end in destinations:
                path = layout.route(start, end)
                self.assertEqual(path[0], start)
                self.assertEqual(path[-1], end)
                self.assertEqual(layout.position(start, end, 0), start)
                self.assertEqual(layout.position(start, end, 1), end)
                for a, b in zip(path, path[1:]):
                    length = abs(a[0]-b[0])+abs(a[1]-b[1])
                    for step in range(int(length)+1):
                        coord = (a[0]+(b[0]-a[0])*step/max(1,length),
                                 a[1]+(b[1]-a[1])*step/max(1,length))
                        site = layout.site_at(coord)
                        self.assertFalse(site and site.contains(coord), (start, end, coord))

    def test_region_terrain_and_resources_follow_settings(self):
        north = VillageLayout('seed', 500, region='Northern Plains', specialty='Ice path')
        east = VillageLayout('seed', 500, region='Eastern Sea', specialty='Water path')
        self.assertNotEqual(north.tile(4, 4), east.tile(4, 4))
        resource_coord = north.worksite('Resource keeper', 0)
        site = north.site_at(resource_coord)
        self.assertIn('Ice path', site.name)
        self.assertEqual(north.tile(*site.center)[0], '*')
        self.assertEqual(east.tile(*east.site_at(east.worksite('Resource keeper', 0)).center)[0], '~')

    def test_actual_residency_only_builds_occupied_houses(self):
        residents = ((0, 6, 'Clansman'), (8, 12, 'Enslaved'),
                     (18, 19, 'Clansman'), (30, 36, 'Clansman'))
        layout = VillageLayout('residency', 36, residency=residents)
        reserved = VillageLayout('residency', 36)
        built = {'Clansman': 0, 'Enslaved': 0}
        for first in range(0, 36, 6):
            for status in ('Clansman', 'Enslaved'):
                home = layout.home(first, status)
                self.assertEqual(home, reserved.home(first, status))
                expected = any(st == status and start < first+6 and end > first
                               for start, end, st in residents)
                site = layout.site_at(home)
                self.assertEqual(site is not None, expected)
                if site:
                    built[status] += 1
                else:
                    reserved_site = reserved.site_at(home)
                    self.assertIsNone(layout.site_at(reserved_site.center))
                    self.assertEqual(layout.tile(*reserved_site.center)[0], ',')
        self.assertEqual(built, {'Clansman': 3, 'Enslaved': 1})
        visible = list(layout.home_ranges(layout.bounds))
        self.assertEqual(sum(end-start for start, end, _, _ in visible), 17)
        self.assertEqual({(start, end, status) for start, end, status, _ in visible}, set(residents))
        self.assertIsNone(VillageLayout('empty', 36, residency=()).site_at(layout.home(0)))

    def test_invalid_or_overlapping_residency_is_rejected(self):
        for residents in (((0, 8, 'Clansman'), (7, 10, 'Enslaved')),
                          ((0, 11, 'Clansman'),), ((0, 2, 'Missing'),)):
            with self.assertRaises(ValueError):
                VillageLayout('invalid', 10, residency=residents)

    def test_housing_accounts_for_every_living_id_without_inventing_families(self):
        # Multiple cohorts in the same six-bed court must count one building;
        # people of another status have their own physical address.
        residents = ((0, 2, 'Clansman'), (3, 4, 'Clansman'), (4, 6, 'Enslaved'),
                     (7, 13, 'Clansman'), (15, 16, 'Enslaved'), (20, 22, 'Clansman'))
        layout = VillageLayout('housing ledger', 30, residency=residents)
        expected = {(serial, status) for a, b, status in residents for serial in range(a, b)}
        buildings = {}
        actual = set()
        for serial, status in expected:
            coord = layout.home(serial, status)
            housing = layout.housing_at(coord)
            self.assertTrue(housing['assigned'])
            self.assertLessEqual(housing['occupants'], housing['capacity'])
            self.assertEqual(housing['capacity'], 6)
            self.assertEqual(housing, layout.housing_at(layout.site_at(coord).center))
            buildings[coord] = housing
            for first, end in housing['serial_spans']:
                actual.update((resident, housing['status']) for resident in range(first, end))
            self.assertTrue(all(layout.tile(*bed)[0] == '=' for bed in housing['beds']))
            self.assertEqual(len(set(housing['beds'])), 6)
            self.assertEqual({resident for resident in housing['bed_residents'] if resident is not None},
                             {resident for a, b in housing['serial_spans'] for resident in range(a, b)})
        summary = layout.housing_summary()
        self.assertEqual(actual, expected)
        self.assertEqual(summary['population'], len(expected))
        self.assertEqual(summary['dwellings'], len(buildings))
        self.assertEqual(summary['capacity'], 6*len(buildings))
        self.assertEqual(summary['vacant_beds'], 6*len(buildings)-len(expected))
        for status, totals in summary['statuses'].items():
            self.assertEqual(totals['occupants'], sum(st == status for _, st in expected))
        for coord, housing in buildings.items():
            self.assertEqual(housing['occupants'], sum(b-a for a, b in housing['serial_spans']))
        self.assertIsNone(layout.housing_at(layout.landmark('Clan Hall').center))

    def test_housing_handles_births_deaths_empty_villages_and_billion_scale(self):
        from unittest.mock import patch
        before = VillageLayout('stable', 20, residency=((0, 5, 'Clansman'), (12, 15, 'Enslaved')))
        after = VillageLayout('stable', 23, residency=((0, 2, 'Clansman'), (4, 6, 'Clansman'),
                                                     (13, 15, 'Enslaved'), (20, 23, 'Clansman')))
        for serial, status in ((0, 'Clansman'), (4, 'Clansman'), (13, 'Enslaved')):
            self.assertEqual(before.home(serial, status), after.home(serial, status))
        self.assertEqual(before.housing_summary()['population'], 8)
        self.assertEqual(after.housing_summary()['population'], 9)
        self.assertEqual(after.housing_at(after.home(0))['occupants'], 4)
        empty = VillageLayout('empty', 100, residency=()).housing_summary()
        self.assertEqual((empty['population'], empty['dwellings'], empty['capacity']), (0, 0, 0))
        preview = VillageLayout('unassigned', 100).housing_summary()
        self.assertFalse(preview['assigned'])
        self.assertIsNone(preview['population'])
        huge = VillageLayout('huge', 2_000_000_000,
                             residency=((0, 1_500_000_001, 'Clansman'),
                                        (1_500_000_007, 2_000_000_000, 'Enslaved')))
        # Totals use cohort intervals.  Visiting a billion courtyards is neither
        # necessary nor permitted by this contract.
        with patch.object(huge, '_home_site', side_effect=AssertionError('enumerated homes')):
            totals = huge.housing_summary()
        self.assertEqual(totals['population'], 1_999_999_994)
        self.assertGreaterEqual(totals['capacity'], totals['population'])
        self.assertLess(totals['capacity']-totals['population'], 12)

    def test_compounds_have_distinct_furnished_floorplans_and_lanes(self):
        layout = VillageLayout('architecture', 500, residency=((0, 500, 'Clansman'),))
        floorplans = set()
        for site in layout.landmarks:
            r0, c0, r1, c1 = site.bounds
            art = tuple(''.join(layout.tile(row, col)[0] for col in range(c0, c1))
                        for row in range(r0, r1))
            floorplans.add(art)
            self.assertEqual(len(art), 10)
            self.assertTrue(all(len(line) == 22 for line in art))
            self.assertIn('++', art[-1])
            self.assertEqual(layout.tile(*site.entrance)[0], '.')
        self.assertEqual(len(floorplans), len(PLACES))

    def test_countryside_missions_use_stable_walkable_trails_and_stream_bridge(self):
        layout = VillageLayout('local missions', 20, residency=((0, 20, 'Clansman'),))
        huge = VillageLayout('local missions', 2_000_000_000)
        for kind in ('patrol', 'discovery', 'repair'):
            for token in ('first', 'different', 32):
                destination = layout.mission_anchor(kind, token)
                self.assertEqual(destination, huge.mission_anchor(kind, token))
                self.assertLess(destination[1], 0)
                self.assertIn(layout.tile(*destination)[0], '.=')
                self.assertEqual(layout.route(destination, destination), (destination,))
                path = layout.route(layout.landmark('Mission Board').entrance, destination)
                self.assertIn((131, -72), path)
                self.assertEqual(path[-1], destination)
                for a, b in zip(path, path[1:]):
                    self.assertTrue(a[0] == b[0] or a[1] == b[1])
        for row in range(-300, 500):
            self.assertLessEqual(abs(layout.stream_center(row+1)-layout.stream_center(row)), 1)
            coord = row, layout.stream_center(row)
            if layout.wall_at(coord):
                self.assertIn(layout.tile(*coord)[0], '#H+')
            elif 6 < row < 138:
                self.assertEqual(layout.tile(*coord)[0], '=' if row == 131 else '~')
        self.assertTrue(any(layout.tile(131, col)[0] == '=' for col in range(-30, 0)))

    def test_logarithmic_morton_rectangle_count_matches_enumeration(self):
        rng = random.Random(478)
        for _ in range(300):
            first = rng.randrange(1200)
            end = first+rng.randrange(1200)
            r0, c0 = rng.randrange(-4, 48), rng.randrange(-4, 48)
            bounds = (r0, c0, r0+rng.randrange(1, 60), c0+rng.randrange(1, 60))
            expected = sum(contains(bounds, _decode(value)) for value in range(first, end))
            self.assertEqual(count_morton_rectangle(first, end, bounds), expected)
            float_bounds = tuple(value+.49 for value in bounds)
            expected = sum(contains(float_bounds, _decode(value)) for value in range(first, end))
            actual = count_morton_rectangle(first, end, float_bounds)
            self.assertEqual(actual, expected)
            self.assertIs(type(actual), int)

    def test_exact_spatial_stream_counts_match_every_resident(self):
        rng = random.Random(575)
        layout = VillageLayout('counting', 3500)
        for _ in range(120):
            first = rng.randrange(3000)
            end = min(3500, first+rng.randrange(1, 500))
            row, col = layout.home(rng.randrange(3500), rng.choice(('Clansman', 'Enslaved')))
            bounds = (row-rng.randrange(60), col-rng.randrange(120),
                      row+rng.randrange(1, 180), col+rng.randrange(1, 300))
            if rng.randrange(2):
                bounds = tuple(value+.37 for value in bounds)
            for status in ('Clansman', 'Enslaved'):
                for step in (1, 3, 6, 8, 12, 24):
                    residue = rng.randrange(step)
                    serials = range(first+(residue-first) % step, end, step)
                    expected = sum(contains(bounds, layout.home(serial, status)) for serial in serials)
                    actual = layout.count_home(first, end, bounds, status, step=step, residue=residue)
                    self.assertIs(type(actual), int)
                    self.assertEqual(actual, expected, (first, end, bounds, status, step, residue))
                    for job in ('Farmer', 'Gu guard', 'Academy student', 'Clan head', 'Retired'):
                        expected = sum(contains(bounds, layout.worksite(job, serial, status)) for serial in serials)
                        self.assertEqual(layout.count_work(job, first, end, bounds, status, step=step, residue=residue),
                                         expected, (job, first, end, bounds, status, step, residue))

    def test_counts_clip_to_living_cohorts_and_neighborhood_walking_affinity(self):
        intervals = ((2, 53, 'Clansman'), (61, 164, 'Enslaved'), (199, 315, 'Clansman'))
        layout = VillageLayout('living counts', 400, residency=intervals)
        for status in ('Clansman', 'Enslaved'):
            for step in (1, 3, 24):
                expected = sum(sum(serial % step == 0 for serial in range(a, b))
                               for a, b, st in intervals if st == status)
                self.assertEqual(layout.count_home(0, 400, layout.bounds, status, step=step), expected)
                self.assertEqual(layout.count_work('Farmer', 0, 400, layout.bounds, status, step=step), expected)
        layout = VillageLayout('affine', 2_000_000_000)
        for pattern in (0, 5, 11, 43, 150, 191):
            for neighborhood in (0, 1, 6, 123, 1_000_000):
                base_origin, origin = layout.neighborhood_origin(0), layout.neighborhood_origin(neighborhood)
                offset = origin[0]-base_origin[0], origin[1]-base_origin[1]
                for status in ('Clansman', 'Enslaved'):
                    serial = pattern+layout.address_period*neighborhood
                    for job in ('Farmer', 'Gu guard', 'Market', 'Academy student'):
                        base = layout.position(layout.home(pattern, status), layout.worksite(job, pattern, status), .47)
                        actual = layout.position(layout.home(serial, status), layout.worksite(job, serial, status), .47)
                        self.assertAlmostEqual(actual[0], base[0]+offset[0])
                        self.assertAlmostEqual(actual[1], base[1]+offset[1])

    def test_render_small_exact_and_coarse_office_coordinates(self):
        layout = VillageLayout('x', 2_000_000_000)
        bounds = (32, 48, 56, 96)
        cells = layout.render(bounds, 48, 24)
        for y, line in enumerate(cells):
            for x, (glyph, color, coord) in enumerate(line):
                self.assertEqual(coord, (32+y, 48+x))
                self.assertEqual((glyph, color), layout.tile(*coord))
        coarse = layout.render((0, 0, 144, 216), 72, 36)
        self.assertTrue(any(cell[2] == layout.landmark('Clan Hall').entrance
                            for line in coarse for cell in line))
        self.assertEqual(cells, VillageLayout('x', 2_000_000_000).render(bounds, 48, 24))

    def test_overview_shows_actual_homes_fields_resources_and_workplaces(self):
        layout = VillageLayout('overview', 5000, residency=((0, 5000, 'Clansman'),))
        cells = layout.render((0, 0, 40*32, 100*32), 100, 40)
        visible = {glyph for row in cells for glyph, _, _ in row}
        self.assertTrue({'h', '"', 'T', '#'} <= visible)
        represented = {layout.site_at(coord).kind for row in cells for _, _, coord in row
                       if layout.site_at(coord)}
        self.assertTrue({'home', 'farm', 'resource', 'workshop'} <= represented)
        self.assertNotIn('q', visible)
        for row in cells:
            for glyph, color, coord in row:
                if glyph == 'h':
                    site = layout.site_at(coord)
                    self.assertEqual(site.kind, 'home')
                    self.assertTrue(site.contains(coord))
                    self.assertEqual(color, site.color)
        # Nearby views retain their original tile detail and coordinates.
        bounds = (144, 24, 176, 88)
        detail = layout.render(bounds, 8, 4)
        for y, row in enumerate(detail):
            for x, (glyph, color, coord) in enumerate(row):
                self.assertEqual(coord, (148+y*8, 28+x*8))
                self.assertEqual((glyph, color), layout.tile(*coord))

    def test_overview_does_not_resurrect_vacant_or_dead_households(self):
        empty = VillageLayout('overview', 5000, residency=())
        sparse = VillageLayout('overview', 5000, residency=((0, 6, 'Enslaved'),))
        for layout in (empty, sparse):
            cells = layout.render((0, 0, 800, 1600), 100, 50)
            homes = [(glyph, coord) for row in cells for glyph, _, coord in row
                     if glyph in ('h', 'q')]
            if layout is empty:
                self.assertEqual(homes, [])
            for glyph, coord in homes:
                self.assertEqual(glyph, 'q')
                self.assertEqual(layout.site_at(coord).kind, 'quarters')
                self.assertEqual(layout.site_at(coord).name, 'Bondservant quarters 1')

    def test_overview_coordinates_stay_inside_their_bins_and_can_cancel(self):
        layout = VillageLayout('overview', 2_000_000_000)
        bounds, width, height = (137, 21, 1003, 2027), 71, 37
        cells = layout.render(bounds, width, height)
        for y, row in enumerate(cells):
            for x, (_, _, coord) in enumerate(row):
                # Office markers use their actual entrance by design.
                if coord in {site.entrance for site in layout.landmarks}:
                    continue
                self.assertTrue(contains((bounds[0]+y*(bounds[2]-bounds[0])/height,
                                          bounds[1]+x*(bounds[3]-bounds[1])/width,
                                          bounds[0]+(y+1)*(bounds[2]-bounds[0])/height,
                                          bounds[1]+(x+1)*(bounds[3]-bounds[1])/width), coord))
        checks = []
        def checkpoint():
            checks.append(None)
            if len(checks) == 2:
                raise InterruptedError('new camera')
        with self.assertRaises(InterruptedError):
            layout.render(layout.bounds, 71, 37, checkpoint=checkpoint)
        self.assertEqual(len(checks), 2)

    def test_camera_continues_into_countryside_without_extending_the_village(self):
        terrains = {'Southern Border': {'T', ',', '^'}, 'Northern Plains': {'*', ',', 'T'},
                    'Western Desert': {'^', '.', ':'}, 'Eastern Sea': {'~', ':', ',', 'T'},
                    'Central Continent': {'^', ',', 'T'}}
        for region, allowed in terrains.items():
            with self.subTest(region=region):
                layout = VillageLayout('outskirts', 5000, region=region,
                                       residency=((0, 5000, 'Clansman'),))
                before = (layout.bounds, layout.capacity, layout.landmarks,
                          tuple(layout.home(serial) for serial in (0, 2500, 4999)))
                # Each exterior strip is far enough away that no building can
                # share its output cell, even at a distant camera scale.
                strips = ((-800, -900, -400, -100),
                          (layout.height+100, -100, layout.height+500, layout.width+100),
                          (0, layout.width+100, layout.height, layout.width+900))
                for bounds in strips:
                    cells = layout.render(bounds, 40, 20)
                    for row in cells:
                        for glyph, color, coord in row:
                            self.assertIn(glyph, allowed | {'~', ':', '"'})
                            self.assertNotEqual(color, '#17201b')
                            self.assertIsNone(layout.site_at(coord))
                self.assertEqual(before, (layout.bounds, layout.capacity, layout.landmarks,
                                         tuple(layout.home(serial) for serial in (0, 2500, 4999))))
                # Countryside is deterministic on a wider camera as well as
                # when revisiting a region at the same map position.
                other = VillageLayout('outskirts', 5000, region=region)
                self.assertEqual(layout.tile(-100, layout.width+15),
                                 other.tile(-100, other.width+15))


if __name__ == '__main__':
    unittest.main()
