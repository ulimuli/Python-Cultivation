"""Play the opening against physical journeys, real residents and saved ledgers."""
import copy
import gc
from decimal import Decimal
from tkinter import ttk
import unittest
from unittest.mock import patch

from academy import attend, ceremony, replace_classmates
from aperture import action
from character import APPEARANCE, make_character
from economy import DAY
from early_game_ui import objective, visit
import field_combat as field
from main import Game
from saves import capture, validate, SaveError
from village_missions import mission_sites
from world_loading import build_new_game
from world_options import WorldOptions


def stones(game):
    local = game.loc_sys
    values = [local.primeval_stones]
    for entries in local.tiles_col.values():
        for tribe in entries:
            values.extend((tribe['market'].primeval_stones,tribe['market'].population.household_stones))
            values.extend(r['wallet'] for r in tribe['market'].population.cultivators.values())
            if tribe['market'].payroll:values.append(tribe['market'].payroll['bonus_escrow'])
    values.extend(s['fee']+s.get('purse',0) for s in local.caravans.shipments.values())
    values.extend(t['escrow'] for v in game.teams.villages.values() for t in v['tasks'].values())
    values.append((game.missions.active or {}).get('escrow',0))
    return sum((Decimal(str(v)) for v in values),Decimal())


class EarlyGameTests(unittest.TestCase):
    def setUp(self):
        from save_jobs import release_finished_ui
        release_finished_ui()
        gc.collect()
        profile = make_character('River',15,'Woman',{k:v[0] for k,v in APPEARANCE.items()},'Mortal family',aptitude=44)
        self.g = build_new_game('River',character=profile,seed=143,options=WorldOptions(15,1,64,64))
        self.g.window(False,prepared=True); self.g.root.withdraw()
        self.errors = []
        self.g.root.report_callback_exception = lambda *args:self.errors.append(args)
        for _ in range(4): ceremony(self.g)
        self.g.close_overlay()
        self.key = self.g.academy['home']
        self.tribe = self.g.loc_sys.active_tribe()

    def tearDown(self):
        self.close_game(self.g)
        self.g = None
        gc.collect()
        self.assertFalse(self.errors)

    @staticmethod
    def close_game(game):
        import save_jobs
        game.close_time_jobs(); game.close_save_jobs(); game.close_map_render()
        game.root.destroy()
        # Drain this test's retired renderers before another worker can collect
        # their Tk variables. Production releases them through its event loop.
        for future, owner in tuple(save_jobs._retired_ui):
            if owner.root is game.root:
                future.result(timeout=10)
        save_jobs.release_finished_ui()

    def walk(self,place):
        visit(self.g,place)
        if self.g.loc_sys.ttt: self.g.dtime(self.g.loc_sys.trv_r_time)

    def prepare(self,weakest=False):
        g = self.g; self.walk('Clan Academy')
        g.show_aperture(); self.assertIn('Lesson recorded',attend(g))
        action(g,'nurture'); attend(g)
        action(g,'rest'); attend(g); attend(g)
        choices = g.gu.state['school']['choices']
        self.assertTrue(choices)
        choose = min if weakest else max
        chosen = choose(choices,key=lambda ident:g.gu.data['worms'][ident]['use']['power'])
        self.assertIn('Obtained',g.gu.buy(chosen,free=True))
        uid = next(iter(g.gu.state['worms']))
        for _ in range(200):
            if g.gu.state['worms'][uid]['refinement'] >= 100: break
            cost = g.gu.essence_cost(g.gu.spec(uid),g.gu.spec(uid)['refinement']['essence'])
            if g.gu.energy() < cost: action(g,'rest')
            else: g.gu.refine(uid)
        self.assertTrue(g.gu.usable(uid))
        self.assertIn('Fed the Gu',g.gu.feed(uid))
        while g.gu.energy() < 12: action(g,'rest')
        g.gu.use(uid)
        return uid

    def spar(self):
        self.assertIn('rounds',field.start_spar(self.g))
        self.assertFalse(field.active(self.g))
        for _ in range(40):
            if not field.active(self.g): break
            b = field.state(self.g)['battle']
            choice = 'counter' if field.intent(b)=='lunging' else 'guard'
            field.turn(self.g,choice)
        self.assertTrue(field.state(self.g)['sparred'])

    def ready_for_patrol(self):
        self.prepare(); self.spar()
        for answer in ('guard','merit',None):
            self.assertIn('Lesson recorded',attend(self.g,answer))
        self.assertEqual(self.g.academy['lesson'],7)
        self.walk('Mission Board')
        offer = field.student_offer(self.g)
        self.assertIsNotNone(offer)
        self.assertIn('accepted',self.g.missions.accept(offer['id']))
        return self.g.missions.active

    def arrive_at_site(self):
        self.walk('site')
        # Pause inside the resolver to exercise interruption and recovery paths.
        with patch.object(field,'resolve',return_value='Pending'):
            self.assertEqual('Pending',self.g.missions.complete())
        self.assertTrue(field.active(self.g))

    def win_patrol(self):
        for _ in range(40):
            if not field.active(self.g): break
            battle = field.state(self.g)['battle']
            field.turn(self.g,'counter' if field.intent(battle)=='lunging' else 'guard')
        self.assertTrue(self.g.missions.active['work_done'])

    def test_complete_opening_roundtrip_pays_once_and_unlocks_student_service(self):
        before = stones(self.g)
        mission = self.ready_for_patrol()
        self.assertEqual(stones(self.g),before)
        site = tuple(mission['local_site'])
        self.assertIn('Travel',self.g.missions.complete())
        self.assertFalse(field.active(self.g))
        self.arrive_at_site()
        names = [self.tribe['market'].population.resident(s)['name'] for s in mission['team']]
        self.assertEqual(len(names),4)
        self.win_patrol()
        self.assertEqual(field.state(self.g)['pack'],0)
        self.assertIn('Return',self.g.missions.report())
        self.walk('Mission Board')
        purse = self.g.loc_sys.primeval_stones
        self.assertIn('Report accepted',self.g.missions.report())
        self.assertEqual(self.g.loc_sys.primeval_stones,purse+2)
        self.assertEqual(stones(self.g),before)
        self.assertEqual(self.g.missions.report(),'No active contract.')
        self.assertIsNone(field.student_offer(self.g))
        self.walk('Clan Academy'); self.assertIn('clearance',attend(self.g))
        self.assertEqual(self.g.academy['status'],'Student')
        self.assertIn('year',attend(self.g,'team'))
        self.assertTrue(field.state(self.g)['cleared'])
        self.assertTrue(self.g.missions.board())
        self.assertEqual(site,tuple(mission['local_site']))
        validate(capture(self.g))

    def test_retreat_keeps_wounds_wolves_site_and_returns_real_escrow(self):
        before = stones(self.g); mission = self.ready_for_patrol(); site=mission['local_site'][:]
        self.arrive_at_site(); field.turn(self.g,'strike')
        hp = field.state(self.g)['pack_hp']
        self.assertLess(hp,120)
        field.turn(self.g,'retreat')
        self.assertIsNone(self.g.missions.active)
        self.assertEqual(stones(self.g),before)
        self.assertEqual(len(field.injured(self.g,self.key)),2)
        self.assertFalse(self.g.teams.ready(self.key)[0])
        scene = self.g.loc_sys.village_scene(self.tribe)
        injured = field.injured(self.g,self.key)[0]
        person = scene.life.resident_state(injured,self.g.loc_sys.economy_time)
        self.assertEqual(person['activity'],'Recovering from patrol injuries')
        self.walk('Clan Academy')
        members = self.g.teams.player['members'][:]
        self.assertIn('injured',replace_classmates(self.g))
        self.assertEqual(self.g.teams.player['members'],members)
        field.recover(self.g)
        self.assertTrue(self.g.teams.ready(self.key)[0])
        self.walk('Mission Board')
        self.g.missions.accept(field.student_offer(self.g)['id'])
        self.assertEqual(self.g.missions.active['local_site'],site)
        self.arrive_at_site()
        self.assertEqual(field.state(self.g)['battle']['enemy_hp'],hp)
        validate(capture(self.g))

    def test_active_battle_save_load_preserves_next_turn_and_blocks_free_time(self):
        self.ready_for_patrol(); self.arrive_at_site(); field.turn(self.g,'guard')
        clock = self.g.loc_sys.economy_time
        self.g.dtime(DAY)
        self.assertEqual(self.g.loc_sys.economy_time,clock)
        self.assertIn('encounter',action(self.g,'rest'))
        data = validate(capture(self.g))
        other = Game(); other.window(False,snapshot=data); other.root.withdraw()
        try:
            self.assertEqual(field.state(other),field.state(self.g))
            self.assertEqual(field.turn(other,'counter'),field.turn(self.g,'counter'))
            self.assertEqual(field.state(other),field.state(self.g))
        finally:
            self.close_game(other)

    def test_deadline_withdrawal_refunds_contract_without_free_attack_or_gu_cost(self):
        self.ready_for_patrol(); self.arrive_at_site()
        mission = self.g.missions.active
        mission['deadline'] = field.now(self.g)+30
        before = stones(self.g)
        hp = field.state(self.g)['pack_hp']
        essence = self.g.gu.energy()
        clock = field.now(self.g)
        self.assertIn('deadline',field.turn(self.g,'gu'))
        self.assertIsNone(self.g.missions.active)
        self.assertFalse(field.active(self.g))
        self.assertEqual(field.state(self.g)['pack_hp'],hp)
        self.assertEqual(self.g.gu.energy(),essence)
        self.assertEqual(field.now(self.g),clock)
        self.assertEqual(stones(self.g),before)
        validate(capture(self.g))

    def test_abandoning_cleared_patrol_keeps_site_clear_without_repeat_loot(self):
        self.ready_for_patrol(); self.arrive_at_site(); self.win_patrol()
        site = self.g.missions.active['local_site'][:]
        self.g.missions.abandon()
        self.assertFalse(field.state(self.g)['cleared'])
        self.walk('Mission Board')
        self.assertIn('accepted',self.g.missions.accept(field.student_offer(self.g)['id']))
        self.assertEqual(self.g.missions.active['local_site'],site)
        self.walk('site')
        items = copy.deepcopy(self.g.user_items)
        self.assertIn('clear',self.g.missions.complete())
        self.assertEqual(items,self.g.user_items)
        self.assertFalse(field.active(self.g))
        self.assertIn('already completed',self.g.missions.complete())
        validate(capture(self.g))
        self.walk('Mission Board')
        self.assertIn('Report accepted',self.g.missions.report())
        self.assertTrue(field.state(self.g)['cleared'])

    def test_students_can_replace_unavailable_classmates_after_field_clearance(self):
        self.ready_for_patrol(); self.arrive_at_site(); self.win_patrol()
        self.walk('Mission Board'); self.g.missions.report()
        self.walk('Clan Academy'); attend(self.g)
        self.assertEqual(self.g.academy['lesson'],8)
        self.g.teams.player['members'].pop()
        self.assertEqual(objective(self.g)[2],'group')
        self.walk('Mission Board')
        self.assertIn('Travel to the Clan Academy',replace_classmates(self.g))
        self.assertEqual(len(self.g.teams.player['members']),3)
        self.walk('Clan Academy')
        self.assertIn('re-formed',replace_classmates(self.g))
        self.assertTrue(self.g.teams.ready(self.key)[0])
        self.assertNotEqual(objective(self.g)[2],'group')
        validate(capture(self.g))

    def test_markers_and_journal_inspection_do_not_change_any_ledger(self):
        self.ready_for_patrol()
        before = capture(self.g); before.pop('saved_at')
        scene = self.g.loc_sys.village_scene(self.tribe)
        sites = mission_sites(self.g.loc_sys,self.tribe,scene.layout)
        self.assertTrue(any(s.id == self.g.missions.active['id'] for s in sites))
        for _ in range(3):
            self.g.show_journal(); objective(self.g); field.health(self.g)
        after=capture(self.g); after.pop('saved_at')
        self.assertEqual(before,after)

    def test_corrupt_encounters_or_cross_clan_injuries_are_rejected(self):
        self.ready_for_patrol(); self.arrive_at_site()
        data = capture(self.g)
        for mutate in (lambda j:j.update(pack_hp=999),lambda j:j.update(hp=True),
                       lambda j:j['battle'].update(mission='foreign'),
                       lambda j:j['battle'].update(term=12),
                       lambda j:j.update(wounds={'9999999999999':100000}),
                       lambda j:j['battle'].update(status='unknown')):
            bad=copy.deepcopy(data); mutate(bad['player']['academy']['journey'])
            with self.assertRaises(SaveError): validate(bad)

    def test_first_teaching_meal_consumes_food_once_without_waiting_a_day(self):
        self.prepare()
        uid = next(iter(self.g.gu.state['worms']))
        food = self.g.gu.food_resource(self.g.gu.spec(uid))
        amount = self.g.gu.resource_count(food)
        self.assertIn('still full',self.g.gu.feed(uid))
        self.assertEqual(self.g.gu.resource_count(food),amount)
        self.assertLess(self.g.loc_sys.economy_time,DAY*2)

    def test_full_year_final_spar_and_first_breakthrough_required_for_graduation(self):
        self.ready_for_patrol(); self.arrive_at_site(); self.win_patrol()
        self.walk('Mission Board'); self.g.missions.report()
        self.walk('Clan Academy'); attend(self.g)
        uid = next(iter(self.g.gu.state['worms']))
        material = self.g.gu.food_resource(self.g.gu.spec(uid))
        held = next(i for i in self.g.user_items if i['item'] == material['item'])
        held['amount'] += 1000  # Isolate academic progression from food shortages.
        self.g.dtime(30*DAY)
        self.assertEqual(objective(self.g)[2],'breakthrough')
        self.g.realms()
        self.g.dtime(3600)
        self.assertEqual(self.g.rea,2)
        self.assertEqual(objective(self.g)[2],'assessment')
        self.walk('Clan Academy')
        before = stones(self.g); purse = self.g.loc_sys.primeval_stones
        self.spar()
        self.assertEqual(field.state(self.g)['exams'],[1])
        self.assertEqual(self.g.loc_sys.primeval_stones,purse+2)
        self.assertEqual(stones(self.g),before)
        self.spar()
        self.assertEqual(self.g.loc_sys.primeval_stones,purse+2)
        self.assertIn('year',attend(self.g,'team'))
        self.g.dtime(360*DAY-(self.g.loc_sys.economy_time-self.g.academy['enrolled']))
        self.walk('Clan Academy')
        self.assertIn('final academy spar',attend(self.g,'team'))
        self.spar()
        self.assertIn('Graduated',attend(self.g,'team'))
        import opening_ui,opening_story
        if opening_story.state(self.g):
            opening_story.perform(self.g,'ambition','independence')
            opening_story.perform(self.g,'ambition','cultivation')
            self.assertEqual(opening_story.state(self.g)['ambition'],'cultivation')
            view=opening_ui.panel(self.g)
            self.assertEqual(view.book.tab(1,'text'),'History')
            self.assertFalse(any('360 / 360' in label.cget('text') for label in view.labels))
        validate(capture(self.g))

    def test_planned_patrol_waits_for_combat_then_returns_and_reports(self):
        mission=self.ready_for_patrol();g=self.g
        g.plan_action('mission',{'ident':mission['id']})
        purse=g.loc_sys.primeval_stones
        g.dtime(DAY)
        self.assertFalse(field.active(g))
        self.assertEqual(field.state(g)['battle']['status'],'won')
        self.assertIsNone(g.missions.active);self.assertFalse(g.daily_schedule['orders'])
        self.assertEqual(g.loc_sys.primeval_stones,purse+2)

    def test_npc_patrols_resolve_finite_packs_without_creating_repeat_loot(self):
        offer = next(o for o in self.g.missions.hall.available(self.key) if o['kind']=='patrol')
        group = self.g.teams._choose(self.key,'Gu')
        self.assertIsNotNone(group)
        from teams import member_roles
        task = dict(offer=offer,group=group['id'],members=[p['serial'] for p in group['members']],
                    roles=member_roles(group['members']),work_end=field.now(self.g))
        before = stones(self.g)
        self.assertTrue(field.npc_patrol(self.g,task))
        goods = copy.deepcopy(self.tribe['market'].goods)
        self.assertTrue(field.npc_patrol(self.g,task))
        self.assertEqual(goods,self.tribe['market'].goods)
        self.assertEqual(stones(self.g),before)
        self.assertEqual(len(field.state(self.g)['npc_history']),1)
        validate(capture(self.g))

    def test_journal_and_combat_controls_fit_small_window(self):
        self.g.root.geometry('760x680'); self.g.root.deiconify()
        self.g.show_journal(); self.g.root.update()
        def widgets(parent):
            for child in parent.winfo_children():
                yield child; yield from widgets(child)
        def check():
            self.g.root.update()
            for widget in widgets(self.g.overlay):
                if isinstance(widget,ttk.Button) and widget.winfo_ismapped():
                    # A mapped child may be clipped by a scroll viewport. Check
                    # that every action can actually be brought into view.
                    parent=widget.master
                    from ui_layout import ScrollPane
                    while parent is not self.g.root:
                        if isinstance(parent,ScrollPane):
                            canvas=parent.canvas
                            top=widget.winfo_rooty()-canvas.winfo_rooty()
                            if top<0 or top+widget.winfo_height()>canvas.winfo_height():
                                content=parent.content.winfo_height()
                                canvas.yview_moveto(max(0,(canvas.canvasy(0)+top-4)/max(1,content)))
                                self.g.root.update()
                        parent=parent.master
                    bottom = widget.winfo_rooty()+widget.winfo_height()
                    self.assertLessEqual(bottom,self.g.root.winfo_rooty()+self.g.root.winfo_height(),widget.cget('text'))
        check()
        self.prepare(); self.g.show_journal(); check()
        field.start_spar(self.g); self.g.show_journal(); check()

    def test_lowest_aptitude_and_weak_gu_can_pass_by_reading_the_opponent(self):
        self.g.character.update(aptitude=20,aptitude_choice='D grade')
        self.g.aperture['essence'] = 20.0
        self.prepare(weakest=True)
        before = self.g.gu.energy()
        self.spar()
        self.assertGreater(field.state(self.g)['battle']['hp'],0)
        self.assertGreaterEqual(self.g.gu.energy(),before)
        validate(capture(self.g))


if __name__ == '__main__': unittest.main()
