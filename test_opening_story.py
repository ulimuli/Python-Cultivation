"""Novel-aligned opening decisions use real money, people, time and saved state."""
import copy
import gc
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from academy import ceremony,attend
from character import APPEARANCE,make_character
from world_loading import build_new_game,build_loaded_game
from world_options import WorldOptions
from economy import DAY
from saves import capture,validate,write_save,SaveError
from test_early_game import stones
import test_early_game
import opening_story as story


class OpeningStoryTests(unittest.TestCase):
    def setUp(self):
        gc.collect()
        profile=make_character('River',15,'Woman',{k:v[0] for k,v in APPEARANCE.items()},'Mortal family',aptitude=44)
        self.g=build_new_game('River',character=profile,seed=143,options=WorldOptions(15,1,64,64))
        self.g.window(False,prepared=True);self.g.root.withdraw()
        self.errors=[];self.g.root.report_callback_exception=lambda *args:self.errors.append(args)
        self.s=story.state(self.g)
        story.perform(self.g,'ambition','independence')
        for _ in range(4):ceremony(self.g)
        self.tribe=self.g.loc_sys.active_tribe()

    def tearDown(self):
        test_early_game.EarlyGameTests.close_game(self.g);self.g=None;gc.collect();self.assertEqual(self.errors,[])

    def at(self,place):
        self.g.loc_sys.cur_plc=place;self.g.loc_sys.place=place

    def first_gu(self,refined=False):
        self.at('Clan Academy');ident=next(iter(self.g.gu.state['school']['choices']))
        self.assertIn('Obtained',self.g.gu.buy(ident,free=True));uid=next(iter(self.g.gu.state['worms']))
        if refined:
            self.g.gu.state['worms'][uid]['refinement']=100
            self.g.gu.state['vital']=uid;self.g.gu.state['vital_chosen']=True
            self.g.gu.state['school']['refined']=True
        return uid

    def test_any_character_uses_real_clan_students_without_creating_residents(self):
        before=self.tribe['market'].population.total
        self.assertEqual(len(self.s['rivals']),3)
        for rival in self.s['rivals']:
            person=self.tribe['market'].population.resident(rival['serial'])
            self.assertEqual(person['job'],'Academy student')
            self.assertTrue(person['name'].startswith(self.tribe['identity']['surname']+' '))
        self.assertEqual(self.tribe['market'].population.total,before)
        self.assertNotIn('Fang Yuan',self.g.nm)
        self.assertEqual(story.scene(self.g),'inspection')
        self.assertEqual(self.g.character['aptitude'],44)

    def test_first_refinement_prize_is_funded_physical_and_paid_once(self):
        self.first_gu(refined=True);self.at('Home');before=stones(self.g)
        self.assertTrue(story.perform(self.g,'report_first').startswith('Blocked:'))
        self.at('Clan Academy');wallet=self.g.loc_sys.primeval_stones;treasury=self.tribe['market'].coins
        story.perform(self.g,'report_first')
        self.assertEqual(self.g.loc_sys.primeval_stones,wallet+20)
        self.assertEqual(self.tribe['market'].coins,treasury-20)
        self.assertEqual(stones(self.g),before)
        saved=copy.deepcopy(self.s);story.perform(self.g,'report_first');self.assertEqual(saved,self.s)
        validate(capture(self.g))

    def test_rival_assessment_resolves_at_deadline_without_inspection_rewards(self):
        for i,r in enumerate(self.s['rivals']):r['first_due']=(i+1)*DAY
        before=stones(self.g)
        self.g.dtime(DAY,stop_for_gu=False)
        self.assertTrue(self.s['first']['settled']);self.assertNotEqual(self.s['first']['winner'],'player')
        self.assertEqual(stones(self.g),before)
        old=copy.deepcopy(self.s)
        for _ in range(3):self.g.show_journal();self.g.root.update_idletasks()
        self.assertEqual(old,self.s)

    def test_sponsorship_debt_and_default_do_not_mint_money_or_repeat_penalties(self):
        self.at('Clan Hall');before=stones(self.g);wallet=self.g.loc_sys.primeval_stones
        story.perform(self.g,'sponsor')
        self.assertEqual(self.g.loc_sys.primeval_stones,wallet+6);self.assertEqual(self.s['debt'],8)
        self.assertEqual(stones(self.g),before)
        self.s['debt_due']=3600
        relation=self.g.clans['records'][self.g.academy['home']]['relation']
        self.g.dtime(7200,stop_for_gu=False)
        self.assertTrue(self.s['defaulted'])
        self.assertEqual(self.g.clans['records'][self.g.academy['home']]['relation'],relation-5)
        story.tick(self.g);self.assertEqual(self.g.clans['records'][self.g.academy['home']]['relation'],relation-5)
        self.at('Clan Hall');story.perform(self.g,'repay');self.assertEqual(self.s['debt'],0)
        self.assertEqual(stones(self.g),before);validate(capture(self.g))

    def test_new_journal_orders_walk_then_stop_at_a_real_decision(self):
        self.at('Home');self.g.academy['inspected']=True
        self.g.plan_action('academy',label='Record aperture inspection')
        self.g.plan_action('opening',{'action':'pause'},label='Next decision')
        self.g.player_planner.decision();travel=self.g.loc_sys.trv_r_time
        self.assertEqual(travel,0);self.assertEqual(self.g.loc_sys.cur_plc,'Clan Academy')
        self.g.dtime(7*DAY,stop_for_gu=False)
        self.assertEqual(self.g.loc_sys.cur_plc,'Clan Academy')
        self.assertEqual(self.g.time_engine.now,travel+3600)
        self.assertEqual(self.g.academy['lesson'],1)
        self.assertEqual(story.scene(self.g),'claim')
        self.assertFalse(self.g.daily_schedule['orders'])

    def test_save_reload_preserves_prize_debt_rivals_and_future_results(self):
        self.first_gu(refined=True);story.perform(self.g,'report_first');self.at('Clan Hall');story.perform(self.g,'sponsor')
        data=validate(capture(self.g));folder=Path('native_build/test_tmp').resolve()
        with tempfile.TemporaryDirectory(dir=folder) as directory:
            path=Path(directory)/'opening.json';write_save(path,data);other,_=build_loaded_game(path)
        try:
            self.assertEqual(story.state(other),self.s)
            # The headless restored model owns the same dated decisions; no Tk
            # initialization or a second character/academy begin is necessary.
            for game in (self.g,other):
                game.loc_sys.economy_time=8*DAY;game.loc_sys.caravans.advance(8);story.tick(game)
            self.assertEqual(story.state(other),self.s)
        finally:other.loc_sys.caravans.settlement_calendar().workers.close()
        bad=copy.deepcopy(data);bad['player']['academy']['opening']['debt']=-1
        with self.assertRaises(SaveError):validate(bad)
        bad=copy.deepcopy(data);bad['player']['academy']['opening']['rivals'][0]['serial']=10**30
        with self.assertRaises(SaveError):validate(bad)

    def test_guided_week_stops_for_a_real_opportunity(self):
        self.g._opening_guided=True
        for rival in self.s['rivals']:rival['first_due']=DAY
        self.g.dtime(7*DAY,stop_for_gu=False)
        self.assertEqual(self.g.time_engine.now,DAY)
        self.assertIn('opportunity',self.g.time_engine.last_stop_reason)

    def test_real_async_journal_callback_completes_and_releases_guided_mode(self):
        import opening_ui as ui
        self.g.academy['inspected']=True
        ui.plan(self.g,'academy')
        deadline=time.monotonic()+15
        while self.g.time_busy() and time.monotonic()<deadline:self.g.root.update()
        self.g.root.update()
        self.assertFalse(self.g.time_busy())
        self.assertFalse(self.g._opening_guided)
        self.assertEqual(self.g.academy['lesson'],1)
        self.assertEqual(story.scene(self.g),'claim')
        self.assertFalse(self.g.daily_schedule['orders'])

    def test_allowance_dispute_and_class_office_have_funded_consequences(self):
        g=self.g;self.first_gu(refined=True);story.perform(g,'report_first')
        self.s['middle_report']=0
        # Isolate the council rules at a committed future date; the complete
        # year test separately exercises economic advancement and graduation.
        g.loc_sys.economy_time=90*DAY
        story.tick(g)
        self.assertEqual(self.s['office'],'Class monitor')
        self.assertEqual(story.allowance(g),10)
        self.assertEqual(self.s['pressure'],'pending')
        before=stones(g);wallet=g.loc_sys.primeval_stones
        story.perform(g,'pay')
        self.assertEqual(g.loc_sys.primeval_stones,wallet-1)
        self.assertEqual(stones(g),before)
        story.perform(g,'pay');self.assertEqual(g.loc_sys.primeval_stones,wallet-1)
        self.assertEqual(self.s['pressure'],'resolved')

    def test_scaled_journal_keeps_navigation_visible_without_horizontal_scroll(self):
        from dataclasses import replace
        from tkinter import ttk
        g=self.g;g.root.deiconify()
        for width,height,scale in ((760,600,175),(1280,800,100),(1920,1080,100)):
            g.apply_display_settings(replace(g.display_settings,ui_scale=scale))
            g.root.state('normal');g.root.geometry(f'{width}x{height}');g.show_journal();g.root.update()
            view=g.opening_view
            self.assertFalse(g.overlay._scroll_body.horizontal)
            for page in view.pages:self.assertFalse(page.horizontal)
            footer=[w for w in g.overlay.winfo_children() if isinstance(w,ttk.Frame) and any(
                isinstance(c,ttk.Button) and c.cget('text')=='Location' for c in w.winfo_children())][0]
            for button in footer.winfo_children():
                self.assertTrue(button.winfo_ismapped())
                self.assertGreaterEqual(button.winfo_rootx(),g.root.winfo_rootx())
                self.assertLessEqual(button.winfo_rootx()+button.winfo_width(),g.root.winfo_rootx()+g.root.winfo_width()+1)
                self.assertLessEqual(button.winfo_rooty()+button.winfo_height(),g.root.winfo_rooty()+g.root.winfo_height()+1)

    def test_journal_sequence_refines_before_nurture_and_remains_playable(self):
        import opening_ui as ui
        import field_combat as field
        from simulation_schedule import HOUR
        g=self.g
        def advance(seconds,on_complete=None,**kwargs):
            g.dtime(seconds,stop_for_gu=False)
            if on_complete:on_complete()
        with patch.object(g,'request_time',side_effect=advance):
            g.show_aperture();ui.plan(g,'academy')
            self.assertEqual(story.scene(g),'claim')
            ident=min(g.gu.state['school']['choices'],key=lambda k:g.gu.data['worms'][k]['refinement']['essence'])
            ui.plan(g,'buy_gu',dict(ident=ident,academy=True))
            self.assertEqual(story.scene(g),'refinement')
            for _ in range(200):
                if story.scene(g)!='refinement':break
                ui.refinement_cycle(g)
            self.assertEqual(story.scene(g),'report',g.daily_schedule['blocked'])
            self.assertEqual(g.academy['lesson'],1)
            ui.choice(g,'report_first');self.assertEqual(story.scene(g),'practice')
            uid,_=story.focused_gu(g)
            ui.recover_for_practice(g);ui.plan(g,'use',dict(uid=uid),place='Clan Academy')
            self.assertIn(story.scene(g),('feeding','spar'))
            if story.scene(g)=='feeding':ui.plan(g,'feed',dict(uid=uid),place='Clan Academy')
            self.assertEqual(story.scene(g),'spar')
            self.assertIn('rounds',field.start_spar(g))
            for _ in range(40):
                if not field.active(g):break
                field.turn(g,'counter' if field.intent(field.state(g)['battle'])=='lunging' else 'guard')
            self.assertEqual(story.scene(g),'nurture')
            if not g.academy['practiced']:ui.plan(g,'cultivate',dict(seconds=HOUR))
            for answer in (None,None,None,'guard','merit'):
                if g.academy['lesson']==2 and not g.academy['rested']:ui.plan(g,'rest',dict(seconds=HOUR))
                ui.plan(g,'academy',dict(answer=answer))
            self.assertEqual(g.academy['lesson'],6,g.daily_schedule['blocked'])
            self.assertEqual(story.scene(g),'field')
            ui.plan(g,'academy')
            self.assertEqual(g.academy['lesson'],7)
            self.assertEqual(len(g.teams.player['members']),4)
            validate(capture(g))
            g.teams.player['members'].pop()
            self.assertEqual(story.scene(g),'group')
            ui.choice(g,'regroup')
            self.assertTrue(g.teams.ready(g.academy['home'])[0])
            self.assertEqual(story.scene(g),'field')
            self.assertIn(ui.HEADINGS['field'][1],g.objective_label.cget('text'))
            validate(capture(g))


if __name__=='__main__':unittest.main()
