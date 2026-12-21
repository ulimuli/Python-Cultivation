"""Calendar plans, actual attendance, finite monthly pay and household budgets."""
import copy
import unittest
from unittest.mock import Mock,patch

import employment
import payroll
from player_schedule import template,validate
from simulation_policy import configure_world
from world_loading import build_new_game
from world_options import WorldOptions


def game():
    g=build_new_game('Monthly',seed=184,options=WorldOptions(15,1,60,60))
    local=g.loc_sys;tribe=local.ensure_collections()[0]
    local.cur_col=tribe['name'];local.cur_plc='Workplace';local.place='Workplace'
    g.output=Mock();g.refresh_stats=Mock();g.update_caravan_markers=Mock()
    g._simulation_failed=g._time_active=False
    return g,tribe['market']


class MonthlyLifeTests(unittest.TestCase):
    def test_month_dates_choose_custom_profiles_and_repeat_pattern(self):
        g,_=game();p=g.player_planner;s=p.state
        key=str(g.year*12+g.month-1)
        s['presets']['My day']=template('Work day')
        s['month_pattern'][0]='Cultivation day'
        self.assertEqual(p.current_slots(),template('Cultivation day'))
        s['months'][key]=[None]*30;s['months'][key][0]='My day'
        self.assertIs(p.current_slots(),s['presets']['My day'])
        g.day=30
        self.assertIs(p.current_slots(),s['slots'])
        self.assertEqual(p.current_slots(1),template('Cultivation day'))
        validate(s)

    def test_unknown_profile_and_invalid_month_rejected(self):
        g,_=game();state=copy.deepcopy(g.player_planner.state)
        state['months']['12']=['Missing']*30
        with self.assertRaises(AssertionError):validate(state)
        state['months']={'bad':[None]*30}
        with self.assertRaises(AssertionError):validate(state)

    def test_only_attendance_accrues_and_pay_waits_until_month_end(self):
        g,market=game();local=g.loc_sys
        employment.hire(g);salary=local.employment['job']['monthly']
        local.working=True;local.dtp=[1]*24
        before=local.primeval_stones;treasury=market.coins
        local.work(4*3600+1800)
        self.assertEqual(local.primeval_stones,before)
        self.assertEqual(market.coins,treasury)
        key=local.employment['job']['employer'];row=local.employment['claims'][key]
        self.assertEqual(row['seconds'],4*3600+1800)
        local.cur_plc='Home';local.work(3600)
        self.assertEqual(row['seconds'],4*3600+1800)
        local.economy_time=local.employment['next_payday'];g.day=1;g.month+=1
        market.coins=1000
        with patch.object(local.caravans,'settle_dependencies'),patch.object(local.caravans,'invalidate_settlements'):
            employment.settle(g)
            expected=int((4*3600+1800)*salary*1_000_000/employment.WORK_MONTH)/1_000_000
            self.assertAlmostEqual(local.primeval_stones,before+expected)
            self.assertAlmostEqual(market.coins,1000-expected)
            employment.settle(g)
            self.assertAlmostEqual(local.primeval_stones,before+expected)

    def test_quitting_preserves_claim_and_underfunded_pay_becomes_arrears(self):
        g,market=game();local=g.loc_sys
        employment.hire(g);employment.accrue(local,240*3600)
        key=local.employment['job']['employer'];owed=local.employment['job']['monthly']
        employment.quit_job(g);market.coins=.25
        local.economy_time=local.employment['next_payday'];g.day=1;g.month+=1
        with patch.object(local.caravans,'settle_dependencies'),patch.object(local.caravans,'invalidate_settlements'):
            employment.settle(g)
        self.assertEqual(local.employment['last_paid'],.25)
        self.assertEqual(local.employment['claims'][key]['units'],int((owed-.25)*1_000_000)*employment.WORK_MONTH)
        self.assertIsNone(local.employment['job'])

    def test_hire_uses_the_village_service_without_street_travel(self):
        g,_=game();g.loc_sys.cur_plc='Home'
        g.plan_action('hire');decision=g.player_planner.decision()
        self.assertFalse(g.loc_sys.ttt)
        self.assertEqual(g.loc_sys.employment['job']['workplace'],'Workplace')
        g.player_planner.decision()
        self.assertIsNotNone(g.loc_sys.employment['job'])
        self.assertFalse(g.daily_schedule['orders'])

    def test_npc_monthly_transfer_conserves_cash_including_bonus_escrow(self):
        g,market=game();pop=market.population;s=market.payroll
        market.coins=100;s['earned_units']=30*20_000_000;s['bonus_escrow']=3.5
        before=market.coins+pop.household_stones+s['bonus_escrow']
        with patch.object(market,'purchase_for_households',return_value=0):
            payroll.household_market(market,29)
            self.assertEqual(s['last_paid'],0)
            payroll.household_market(market,30)
            self.assertEqual(s['last_paid'],23.5)
            self.assertEqual(before,market.coins+pop.household_stones+s['bonus_escrow'])
            paid=pop.household_stones
            payroll.household_market(market,30)
            self.assertEqual(pop.household_stones,paid)

    def test_npc_payroll_excludes_slaves_and_counts_only_living_fed_workers(self):
        g,market=game();pop=market.population;gu=market.resident_gu
        with patch('economy._native',None):
            expected={}
            for c in pop.cohorts:
                if c.status!='Clansman' or not payroll.rate(c.rank,c.job):continue
                count=sum(1 for serial in range(c.first,c.first+c.count) if not c.rank or gu.ready(serial))
                expected[c.rank,c.job]=expected.get((c.rank,c.job),0)+count
            units,count=payroll.workforce(market,0)
            self.assertEqual(count,sum(expected.values()))
            self.assertEqual(units,sum(payroll.rate(*key)*value for key,value in expected.items()))

    def test_monthly_policy_still_initializes_every_village(self):
        g,_=game();network=g.loc_sys.caravans
        self.assertEqual(g.simulation_policy,'monthly')
        for key in network.assignments:
            self.assertIsNotNone(network.market(key).payroll)
            self.assertIn(key,g.gu.state['markets'])
            self.assertIn(key,g.teams.villages)


if __name__=='__main__':unittest.main()
