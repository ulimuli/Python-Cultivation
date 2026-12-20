"""Workshop inspection uses real jobs and preserves the economic ledger."""
import copy
from collections import Counter
import tkinter as tk
from tkinter import ttk
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from economy import TribeMarket
from naming import clan_identity
from population import VillagePopulation
from village_layout import VillageLayout
from village_life import VillageLife
from village_location_panels import VillageLocationPanels
from village_work import (employment_summary, populate_workplace, populate_worksite,
                          work_summary, worksite_summary)
import employment


def fixture(total=800):
    market = TribeMarket('Wood path', 1, seed=83)
    market.population = VillagePopulation('work village', total, clan_identity(743))
    tribe = {'name': 'Test clan', 'market': market}
    local = SimpleNamespace(active_tribe=lambda: tribe, active_market=Mock(side_effect=AssertionError('Inspection advanced economy')),
                            dtp=[0]*8+[1]*4+[2]+[1]*4+[0]*7, hour=9,
                            working=False, ct=1800, ttt=0,
                            cur_col=tribe['name'], cur_plc='Workplace')
    local.employment=employment.initial()
    local.game=SimpleNamespace(aperture={'awakened':False})
    return local, tribe


class WorkSummaryTests(unittest.TestCase):
    def test_job_counts_and_production_come_from_live_economic_summary(self):
        local, tribe = fixture()
        population = tribe['market'].population
        farmers = population.summary()['jobs']['Farmer']
        population.assigned_workers = lambda *args: {'Farmer': farmers}
        expected = population.summary()
        with patch.object(population, 'resident', side_effect=AssertionError('Scanned resident IDs')):
            result = work_summary(local)
        rows = {row['job']: row for row in result['roles']}
        self.assertEqual(rows['Farmer']['total'], farmers)
        self.assertEqual(rows['Farmer']['working'], 0)
        self.assertEqual(result['harvest'], expected['harvest'])
        self.assertEqual(result['normal_output'], expected['normal_output'])
        self.assertEqual(result['production'], tribe['market'].actual_production_label())
        self.assertNotIn('Child', rows)
        self.assertNotIn('Retired', rows)

    def test_inspection_never_advances_time_or_changes_goods_money_people_or_gu(self):
        local, tribe = fixture()
        market = tribe['market']
        before = copy.deepcopy((market.last_day, market.coins, market.goods,
                                market.population.to_state(), market.resident_gu.to_state()))
        for _ in range(3):
            work_summary(local)
            employment_summary(local)
        after = (market.last_day, market.coins, market.goods,
                 market.population.to_state(), market.resident_gu.to_state())
        self.assertEqual(before, after)
        local.active_market.assert_not_called()

    def test_employment_reports_the_actual_work_intervals_and_funding(self):
        local, tribe = fixture()
        state = employment_summary(local)
        self.assertEqual(state['scheduled_hours'], tuple(range(8, 12))+tuple(range(13, 17)))
        self.assertEqual(state['hours_text'], '08:00–12:00, 13:00–17:00')
        self.assertAlmostEqual(state['daily_wages'], 8/240)
        self.assertTrue(state['can_start'])
        local.working = True
        local.employment['job']=dict(monthly=1)
        self.assertTrue(employment_summary(local)['on_duty'])
        local.hour = 12
        self.assertFalse(employment_summary(local)['on_duty'])
        local.working = False
        local.employment['job']=None
        tribe['market'].coins = 1
        self.assertTrue(employment_summary(local)['can_start'])

    def test_travel_and_other_locations_cannot_offer_an_unfunded_remote_job(self):
        local, _ = fixture()
        local.working = True
        local.ttt = 1
        self.assertFalse(employment_summary(local)['on_duty'])
        local.working = False
        self.assertFalse(employment_summary(local)['can_start'])
        local.ttt = 0
        local.cur_plc = 'Local Inn'
        self.assertFalse(employment_summary(local)['can_start'])
        local.dtp = None
        self.assertEqual(employment_summary(local)['hours_text'], 'None assigned')

    def test_unselected_village_has_no_fabricated_production_or_job(self):
        local = SimpleNamespace()
        self.assertIsNone(work_summary(local))
        self.assertFalse(employment_summary(local)['can_start'])

    def test_worksite_assignment_and_present_counts_match_real_resident_states(self):
        _, tribe = fixture(250)
        population = tribe['market'].population
        layout = VillageLayout(population.seed, population.next_id,
                               residency=tuple((c.first, c.first+c.count, c.status)
                                               for c in population.cohorts))
        life = VillageLife(population, layout)
        cohort = next(cohort for cohort in population.cohorts if cohort.job == 'Artisan')
        site = layout.site_at(layout.worksite(cohort.job, cohort.first, cohort.status))
        seconds = 10*3600
        result = worksite_summary(life, site, seconds)
        expected_jobs = {}
        present = 0
        for cohort in population.cohorts:
            for serial in range(cohort.first, cohort.first+cohort.count):
                if layout.worksite(cohort.job, serial, cohort.status) == site.entrance:
                    expected_jobs[cohort.job] = expected_jobs.get(cohort.job, 0)+1
                point = life.resident_state(serial, seconds)['coord']
                top, left, bottom, right = result['bounds']
                if point is not None and top <= point[0] < bottom and left <= point[1] < right:
                    present += 1
        self.assertEqual(result['jobs'], expected_jobs)
        self.assertEqual(result['assigned'], sum(expected_jobs.values()))
        self.assertEqual(result['present'], present)
        # Production inspection at a large worksite stays on compressed cohorts.
        with patch.object(population, 'resident', side_effect=AssertionError('Scanned resident IDs')):
            self.assertEqual(worksite_summary(life, site, seconds), result)

    def test_district_assignment_counts_remain_exact_in_all_four_map_quadrants(self):
        _, tribe = fixture(4000)
        population = tribe['market'].population
        layout = VillageLayout(population.seed, population.next_id,
                               residency=tuple((c.first, c.first+c.count, c.status)
                                               for c in population.cohorts))
        life = VillageLife(population, layout)
        sites = {}
        for cohort in population.cohorts:
            if cohort.job == 'Artisan':
                point = layout.worksite(cohort.job, cohort.first, cohort.status)
                sites.setdefault((point[0] < 0, point[1] < 0), layout.site_at(point))
        self.assertEqual(len(sites), 4)
        expected = Counter()
        for cohort in population.cohorts:
            for serial in range(cohort.first, cohort.first+cohort.count):
                expected[layout.worksite(cohort.job, serial, cohort.status)] += 1
        for quadrant, site in sites.items():
            with self.subTest(quadrant=quadrant):
                summary = worksite_summary(life, site, 10*3600)
                self.assertEqual(summary['assigned'], expected[site.entrance])


class WorkDrawerFixture(VillageLocationPanels):
    def __init__(self, root):
        local, self.tribe = fixture()
        self.__dict__.update(local.__dict__)
        self.root = root
        self.acf = ttk.LabelFrame(root)
        self.acf.pack(fill='both', expand=True)
        self.logger = tk.Text(root, height=2)
        self.actions = []
        self.game = SimpleNamespace(aperture={'awakened':False},time_manager=lambda: self.actions.append('planner'),
            plan_action=lambda op,args,**kw:self.actions.append((op,args)) or 'Queued')
        self.choose_destination = lambda place: self.actions.append(('visit', place))

    def activity_panel(self, title):
        self.acf.destroy()
        self.acf = ttk.LabelFrame(self.root, text=title)
        self.acf.pack(fill='both', expand=True)

    def work(self, ntime=0, working=None):
        self.actions.append(('work', ntime, working))
        self.working = working


def descendants(widget):
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)


class WorkDrawerTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.local = WorkDrawerFixture(self.root)

    def tearDown(self):
        self.root.destroy()

    def button(self, label):
        return next(widget for widget in descendants(self.local.acf)
                    if isinstance(widget, ttk.Button) and widget.cget('text') == label)

    def text(self):
        return next(widget for widget in descendants(self.local.acf)
                    if isinstance(widget, tk.Text)).get('1.0', 'end')

    def test_job_buttons_delegate_to_existing_wages_and_show_employment_and_real_output(self):
        before = self.local.tribe['market'].coins
        populate_workplace(self.local)
        self.assertIn('08:00–12:00, 13:00–17:00', self.text())
        self.assertIn('Daily production:', self.text())
        self.assertIn('Farmer:', self.text())
        self.button('Apply for work').invoke()
        self.assertEqual(self.local.actions, [('hire', {})])
        self.local.employment['job']=dict(monthly=1)
        populate_workplace(self.local)
        self.assertTrue(self.button('Apply for work').instate(['disabled']))
        self.assertIn('On duty now.', self.text())
        self.button('Quit job').invoke()
        self.assertEqual(self.local.actions[-1], ('quit_job', {}))
        self.button('Schedule').invoke()
        self.assertEqual(self.local.actions[-1], 'planner')
        self.assertEqual(self.local.tribe['market'].coins, before)

    def test_empty_treasury_does_not_turn_earned_claims_into_instant_wages(self):
        populate_workplace(self.local)
        self.local.tribe['market'].coins = 1
        self.button('Apply for work').invoke()
        self.assertEqual(self.local.actions, [('hire',{})])
        self.assertEqual(self.local.tribe['market'].coins,1)

    def test_district_drawer_lists_real_assignments_and_routes_player_to_workshops(self):
        population = self.local.tribe['market'].population
        layout = VillageLayout(population.seed, population.next_id,
                               residency=tuple((c.first, c.first+c.count, c.status)
                                               for c in population.cohorts))
        life = VillageLife(population, layout)
        cohort = next(cohort for cohort in population.cohorts if cohort.job == 'Artisan')
        site = layout.site_at(layout.worksite(cohort.job, cohort.first, cohort.status))
        expected = worksite_summary(life, site, 10*3600)
        populate_worksite(self.local, life, site, 10*3600)
        content = self.text()
        self.assertIn(f"Assigned residents: {expected['assigned']:,}", content)
        self.assertIn(f"Physically here now: {expected['present']:,}", content)
        self.assertIn('Artisan:', content)
        self.assertIn('Wages require your presence there.', content)
        self.button('Visit Workshops').invoke()
        self.assertEqual(self.local.actions, [('visit', 'Workplace')])


class WorkWageIntegrationTests(unittest.TestCase):
    def local(self):
        from test_monthly_life import game
        g,market=game();local=g.loc_sys
        local.dtp=[0]*8+[1]*4+[2]+[1]*4+[0]*7;local.hour=9
        employment.hire(g)
        local.minute = local.second = 0
        local.ct = 0
        local.logger = Mock()
        local.user_coins = 11
        local.working = True
        return local, market

    def test_onsite_scheduled_work_accrues_without_immediate_payment(self):
        local, market = self.local()
        market.coins = 5
        wealth = local.user_coins+market.coins
        local.work(3*3600)
        self.assertEqual(local.user_coins, 11)
        self.assertEqual(market.coins, 5)
        self.assertEqual(local.user_coins+market.coins, wealth)
        self.assertTrue(local.working)
        self.assertEqual(local.ct,3*3600)

    def test_remote_and_traveling_work_neither_pays_nor_accrues_an_hour(self):
        for place, traveling in [('Local Inn', 0), ('Workplace', 3600)]:
            with self.subTest(place=place, traveling=traveling):
                local, market = self.local()
                local.cur_plc, local.ttt = place, traveling
                before = local.user_coins, market.coins
                local.work(3600)
                self.assertEqual((local.user_coins, market.coins), before)
                self.assertEqual(local.ct, 0)

    def test_onsite_time_outside_planned_work_hours_has_no_wage(self):
        local, market = self.local()
        local.hour = 12
        before = local.user_coins, market.coins
        local.work(3600)
        self.assertEqual((local.user_coins, market.coins), before)
        self.assertEqual(local.ct, 0)

    def test_direct_job_application_requires_physical_presence(self):
        for place, traveling in [('Local Inn', 0), ('Workplace', 3600)]:
            with self.subTest(place=place, traveling=traveling):
                local, market = self.local()
                local.cur_plc, local.ttt, local.working = place, traveling, False
                before = local.user_coins, market.coins
                local.work(ntime=None, working=True)
                self.assertFalse(local.working)
                self.assertEqual((local.user_coins, market.coins), before)


if __name__ == '__main__':
    unittest.main()
