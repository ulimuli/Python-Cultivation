import copy
import json
import random
import tkinter as tk
import unittest

from academy import begin, ceremony, attend, study, LESSONS
from aperture import advance, action, drawing
from character import APPEARANCE, make_character, apply_background
from clans import ensure_clans, perform
from economy import DAY, resource
from main import Game
from mao_generator import Map_generator
from naming import clan_identity
from population import VillagePopulation, YEAR
from saves import capture, validate, SaveError
from teams import Roster
from test_worldplay import small_world, money, compact_startup


class SeaTests(unittest.TestCase):
    def game(self, percent=44):
        g = Game(); g.character = {'aptitude':percent,'aptitude_choice':'Random'}
        g.aperture = {'awakened':True,'essence':float(percent)}
        return g

    def test_nurture_spends_essence_rest_and_capacity_are_distinct(self):
        g = self.game(); advance(g,3600,[0]*24)
        self.assertAlmostEqual(g.cue,44/60)
        self.assertEqual(g.aperture['essence'],40)
        advance(g,3600,[2]*24)
        self.assertEqual(g.aperture['essence'],44)
        self.assertAlmostEqual(g.cue,44/60)
        advance(g,100*DAY,[2]*24)
        self.assertEqual(g.aperture['essence'],44)

    def test_empty_sea_limits_practice_and_finished_wall_recovers(self):
        g = self.game(20); g.aperture['essence'] = 0
        advance(g,3600,[0]*24)
        self.assertAlmostEqual(g.cue,(20/60)*2/8)
        self.assertEqual(g.aperture['essence'],0)
        g.cue = g.acr; advance(g,10*DAY,[0]*24)
        self.assertEqual(g.cue,g.acr)
        self.assertEqual(g.aperture['essence'],20)

    def test_random_plans_batch_seconds_and_continuations_match(self):
        rng = random.Random(7)
        for i in range(12):
            percent = rng.randint(20,99); plan = [rng.randrange(5) for _ in range(24)]
            a,b = self.game(percent),self.game(percent)
            a.acr = b.acr = 10000
            a.aperture['essence'] = b.aperture['essence'] = rng.randint(0,percent)
            start = 17*3600+41*60+59; seconds = 8*DAY+4321
            advance(a,seconds,plan,start/3600)
            position = start; left = seconds
            while left:
                span = min(left,rng.randint(1,18000))
                advance(b,span,plan,(position%DAY)/3600)
                position += span; left -= span
            self.assertAlmostEqual(a.cue,b.cue,places=7)
            self.assertAlmostEqual(a.aperture['essence'],b.aperture['essence'],places=7)

    def test_very_long_skip_uses_bounded_daily_cycles(self):
        g = self.game(); g.acr = 10**12
        advance(g,10**9*DAY,[0]*24)
        self.assertGreater(g.cue,0)
        self.assertEqual(g.aperture['essence'],0)

    def test_aperture_letter_art_reflects_sea_and_membrane(self):
        g = self.game(); full = drawing(g)
        g.aperture['essence'] = 0; empty = drawing(g)
        self.assertGreater(''.join(full).count('~'),''.join(empty).count('~'))
        self.assertIn(':',''.join(empty))
        g.rea = 3
        self.assertIn('=',''.join(drawing(g)))


class GroupRosterTests(unittest.TestCase):
    def test_rosters_use_existing_people_and_support_billion_scale_pages(self):
        pop = VillagePopulation('large',2_000_000_000,clan_identity(42))
        for kind in ('Gu','Mortal'):
            roster = Roster(pop,kind)
            self.assertLess(len(roster.intervals),2000)
            rows = roster.page(max(0,roster.total-5),5)
            self.assertEqual(len(rows),5)
            for row in rows:
                self.assertTrue(1 <= len(row['members']) <= 5)
                for p in row['members']:
                    self.assertEqual(p,pop.resident(p['serial']))
                    self.assertEqual(p['serial']//5,row['bucket'])
            self.assertLess(len(json.dumps(pop.to_state())),240000)

    def test_fifteen_year_old_students_graduate_without_rerolling_people(self):
        pop = VillagePopulation('school',6000,clan_identity(42))
        student = next(c for c in pop.cohorts if c.job == 'Academy student')
        old = pop.resident(student.first)
        self.assertEqual((old['age'],old['rank']),(15,1))
        pop.advance(YEAR)
        new = pop.resident(old['serial'])
        self.assertEqual((new['id'],new['name'],new['rank']),(old['id'],old['name'],1))
        self.assertEqual(new['age'],16)
        self.assertNotEqual(new['job'],'Academy student')

    def test_old_age_fifteen_cohorts_migrate_preserving_assets(self):
        pop = VillagePopulation('old-school',6000,clan_identity(42))
        data = pop.to_state(); data['version'] = 3
        for c in data['cohorts']:
            if (pop.day-c['born'])//YEAR == 15: c.update(job='Child',rank=0)
        before = copy.deepcopy(data)
        restored = VillagePopulation.from_state(data,pop.identity)
        self.assertEqual(data,before)
        self.assertGreater(restored.summary()['jobs'].get('Academy student',0),0)
        for field in ('total','next_id','food','farmland','household_stones'):
            self.assertEqual(getattr(restored,field),getattr(pop,field))


class OpeningIntegrationTests(unittest.TestCase):
    def setUp(self):
        compact_startup(self)
        self.game = Game(); self.game.window(False); self.game.root.withdraw()
        self.tribe,self.key = small_world(self.game)
        # These tests exercise saved village-owned legacy convoys/academy
        # histories. Full-world city circuits have separate integration tests.
        from unittest.mock import patch
        self.legacy_world = patch('caravans.CaravanNetwork.bootstrap')
        self.legacy_world.start()
        self.addCleanup(self.legacy_world.stop)
        starter_food = resource('Light path',1,amount=3000)
        self.tribe['market'].goods[starter_food['item']] = starter_food
        for route in self.game.loc_sys.caravans.routes.values(): route['security'] = 25
        self.game.character = make_character('River',15,'Woman',{k:v[0] for k,v in APPEARANCE.items()},
                                             'Mortal family',aptitude=44)
        self.game.gs = 'Woman'
        apply_background(self.game); begin(self.game)
        # These legacy tests call occupied-time services directly. Their saved
        # hourly plan must not also dispatch the modern academy appointments.
        self.game.daily_schedule['enabled'] = False
        self.game.teams.enabled = True; self.game.teams.activate(self.game.cur_loc)
        self.game.refresh_stats()
        self.errors = []
        self.game.root.report_callback_exception = lambda *a:self.errors.append(a)

    def tearDown(self):
        self.game.root.destroy()
        self.assertFalse(self.errors)

    def awaken(self):
        for _ in range(4): ceremony(self.game)
        self.game.loc_sys.cur_plc = 'Clan Academy'

    def clone(self):
        g = Game(); g.window(False,snapshot=validate(capture(self.game))); g.root.withdraw()
        return g

    def test_ceremony_is_resumable_and_cannot_reroll_or_cultivate_early(self):
        g = self.game; ceremony(g); ceremony(g)
        g.dtime(3600)
        self.assertEqual((g.cue,g.cp,g.aperture['essence']),(0,0,0))
        old = self.clone()
        try:
            self.assertEqual(old.academy['ceremony'],2)
            clock = old.loc_sys.economy_time
            old.request_time(50*360*DAY)
            self.assertEqual(old.loc_sys.economy_time,clock)
            ceremony(old); ceremony(old)
            self.assertTrue(old.aperture['awakened'])
            self.assertEqual(old.aperture['essence'],44)
            self.assertEqual(old.character['aptitude'],44)
            before = capture(old)['player']; ceremony(old)
            self.assertEqual(before,capture(old)['player'])
        finally: old.root.destroy()

    def test_complete_academy_course_with_real_costs_and_graduation_gate(self):
        self.awaken(); g = self.game
        self.assertIn('Open Aperture',attend(g))
        g.show_aperture(); attend(g)
        action(g,'nurture'); attend(g)
        action(g,'rest'); attend(g)
        attend(g)
        from player_schedule import template
        self.assertEqual(g.hours.count(0),sum(slot['kind']=='cultivate' for slot in template('Academy day'))//4)
        self.assertIn('corrects',attend(g,'rush'))
        self.assertEqual(g.academy['lesson'],4)
        chosen = next(iter(g.gu.state['school']['choices']))
        self.assertIn('Obtained',g.gu.buy(chosen,free=True))
        uid = next(iter(g.gu.state['worms']))
        while g.gu.state['worms'][uid]['refinement'] < 100:
            if g.gu.energy() < 12: action(g,'rest')
            else: g.gu.refine(uid)
        while g.gu.energy() < 10: action(g,'rest')
        g.dtime(max(0,g.gu.state['worms'][uid]['next_feed']-g.gu.now))
        g.gu.use(uid)
        attend(g,'guard'); attend(g,'merit'); attend(g)
        self.assertEqual(len(g.teams.player['members']),4)
        before = money(g); food = next(i for i in g.user_items if i['category'] == 'Food path')
        quantity = food['amount']; attend(g)
        self.assertEqual(food['amount'],quantity-1000)
        self.assertEqual(money(g),before)
        self.assertTrue(g.academy['field_done'])
        self.assertIn('year',attend(g,'team'))
        # The course must carry feeding materials through its occupied year.
        spec = g.gu.spec(uid)
        feeding = resource(spec['path'],spec['rank'],spec['rarity'],amount=1000)
        held = next(i for i in g.user_items if i['item'] == feeding['item'])
        held['amount'] += feeding['amount']
        for _ in range(12): study(g)
        self.assertIn('middle stage',attend(g,'team'))
        g.realms()
        self.assertIn('Graduated',attend(g,'team'))
        self.assertEqual(g.academy['lesson'],len(LESSONS))
        validate(capture(g))

    def test_aperture_actions_no_free_stones_or_charge_at_full_sea(self):
        self.awaken(); g = self.game
        before = (g.loc_sys.primeval_stones,g.loc_sys.economy_time)
        self.assertIn('No stone',action(g,'stone'))
        self.assertEqual(before,(g.loc_sys.primeval_stones,g.loc_sys.economy_time))
        g.aperture['essence'] = 0
        action(g,'stone')
        self.assertEqual(g.loc_sys.primeval_stones,before[0]-1)
        self.assertEqual(g.loc_sys.economy_time,before[1]+1800)
        self.assertGreater(g.aperture['essence'],0)

    def test_students_cannot_take_adult_contracts_or_leave_the_course(self):
        from clan_offices import perform_office
        self.awaken(); g = self.game
        offers = g.missions.board()
        self.assertTrue(offers)
        self.assertIn('Graduate',g.missions.accept(offers[0]['id']))
        self.assertIn('academy',perform(g,self.key,'leave'))
        old = g.current_map.player_pos; g.close_overlay(); g.travel(1,'right')
        self.assertEqual(g.current_map.player_pos,old)
        g.loc_sys.cur_plc = 'Caravan Hall'
        self.assertIn('Graduate',perform_office(g,'Caravan Hall','provisions'))

    def test_npc_assignments_use_actual_teams_funds_stocks_and_survive_load(self):
        self.awaken(); g = self.game
        pop = self.tribe['market'].population
        pop.food = pop.total*10
        self.tribe['market'].goods[resource('Food path')['item']]['amount'] = 20000
        other = self.clone()
        def funds(game):
            return money(game)+sum(t['escrow'] for v in game.teams.villages.values() for t in v['tasks'].values())
        initial = funds(g)
        try:
            g.dtime(9*DAY)
            for day in range(9):
                other.dtime(DAY)
                if day == 0:
                    snapshot = capture(other); other.root.destroy()
                    other = Game(); other.window(False,snapshot=validate(snapshot)); other.root.withdraw()
            self.assertEqual(g.teams.to_state(),other.teams.to_state())
            self.assertEqual(capture(g)['tribes'],capture(other)['tribes'])
            self.assertEqual(funds(g),initial)
            records = g.teams.villages[self.key]['history']
            self.assertTrue(any(t['job'] == 'Granary delivery' for t in records))
            self.assertTrue(any(t['job'] == 'Road patrol' for t in records))
            self.assertTrue(any(t['job'] == 'Road repairs' for t in records))
            for t in records:
                self.assertGreaterEqual(len(t['members']),3)
                self.assertTrue(all(pop.resident(i) is not None for i in t['members']))
            validate(capture(g))
        finally: other.root.destroy()

    def test_group_patrol_splits_rewards_and_has_real_teammate_relations(self):
        self.awaken(); g = self.game
        from academy import legacy
        g.academy = legacy()
        g.gu.state['school']['required'] = False
        rows = g.teams.roster(self.tribe['market'],'Gu').page(0,40)
        row = next(r for r in rows if len(r['members']) >= 4 and not any(p['serial'] in g.teams.busy_ids(self.key) for p in r['members']))
        self.assertIn('Joined',g.teams.join(row['id']))
        mission = next(m for m in g.missions.board() if m['kind'] == 'patrol')
        entry = ensure_clans(g)['records'][self.key]
        coins,merit = g.loc_sys.primeval_stones,entry['merit']
        g.missions.accept(mission['id']); g.missions.complete()
        self.assertEqual(g.loc_sys.primeval_stones,coins+2)
        self.assertEqual(entry['merit'],merit+2)
        self.assertEqual(g.teams.player['completed'],1)
        for serial in g.teams.player['members']:
            person = self.tribe['market'].population.resident(serial)
            self.assertEqual(entry['people'][person['id']],2)
        validate(capture(g))

    def test_corrupt_sea_school_and_group_ledgers_rejected(self):
        self.awaken(); self.game.teams.student_group(self.key)
        data = capture(self.game)
        bad = copy.deepcopy(data); bad['player']['aperture']['essence'] = 100
        with self.assertRaises(SaveError): validate(bad)
        bad = copy.deepcopy(data); bad['player']['academy']['lesson'] = 99
        with self.assertRaises(SaveError): validate(bad)
        bad = copy.deepcopy(data); bad['teams']['player']['members'] *= 2
        with self.assertRaises(SaveError): validate(bad)
        self.game.dtime(DAY); data = capture(self.game)
        bad = copy.deepcopy(data)
        task = next(iter(bad['teams']['villages'][self.key]['tasks'].values()))
        task['members'] = [10**30]*5
        with self.assertRaises(SaveError): validate(bad)

    def test_group_escort_uses_reserved_freight_and_divides_actual_wages(self):
        self.awaken(); g = self.game
        from academy import legacy
        g.academy = legacy(); g.gu.state['school']['required'] = False; g.dtime(DAY)
        rows = g.teams.roster(self.tribe['market'],'Gu').page(0,40)
        row = next(r for r in rows if len(r['members']) >= 4 and not any(p['serial'] in g.teams.busy_ids(self.key) for p in r['members']))
        g.teams.join(row['id'])
        mission = next(m for m in g.missions.board() if m['kind'] == 'escort')
        self.assertIn('accepted',g.missions.accept(mission['id']))
        g.loc_sys.cur_plc = 'Caravan Hall'
        coins = g.loc_sys.primeval_stones
        result = g.missions.complete()
        self.assertIn('Convoy delivered',result)
        self.assertEqual(g.loc_sys.primeval_stones,coins+(mission['reward']+4)//5)
        self.assertEqual(g.teams.player['completed'],1)
        self.assertIsNone(g.missions.active)
        validate(capture(g))


    def test_new_panels_fit_minimum_window_and_stay_embedded(self):
        g = self.game; g.root.geometry('760x680'); g.root.deiconify()
        for view in (g.show_academy,g.show_aperture):
            view(); g.root.update()
            self.assertEqual(g.overlay.winfo_toplevel(),g.root)
            self.assertLessEqual(g.overlay.winfo_reqheight(),680)
        self.awaken()
        for view in (g.show_academy,g.show_aperture,g.show_teams):
            view(); g.root.update()
            self.assertLessEqual(g.overlay.winfo_reqheight(),680)
        self.assertFalse(any(isinstance(w,tk.Toplevel) for w in g.root.winfo_children()))


class RiverTests(unittest.TestCase):
    def test_wide_rivers_without_passes_or_bridges_keep_all_towns_reachable(self):
        from geography import Geography
        generator = Map_generator(90,90,cities=3,seed=77,generation=6)
        world = generator.generate()
        start = generator.start_position
        world[start[0]][start[1]] = '2'
        self.assertGreater(sum(row.count('5') for row in world),90*3)
        self.assertTrue(any('55555' in ''.join(row) for row in world))
        self.assertFalse(any('6' in row for row in world))
        self.assertFalse(any(tile in '78' for row in world for tile in row))
        geo = Geography(world,77)
        for town in geo.settlements:
            self.assertIsNotNone(geo.route(start,town))

    def test_old_riverless_world_restores_water_without_changing_journeys(self):
        from geography import Geography
        from mao_generator import restore_missing_river
        world = [list('3'*90)] + [list('3'+'0'*88+'3') for _ in range(88)] + [list('3'*90)]
        for r,c in ((45,45),(45,8),(70,70)):
            world[r][c] = '2'
        world[40][33] = '1'
        original = copy.deepcopy(world)
        geo = Geography(world,71,travel_version=1)
        routes = [dict(start=[45,45],end=[45,8])]
        visited = ((40,33),)
        restored = restore_missing_river(world,71,(45,45),visited,routes,travel_version=1)
        self.assertEqual(world,original)
        self.assertGreater(sum(row.count('5') for row in restored),300)
        self.assertEqual(restored[40][33],'1')
        new_geo = Geography(restored,71,travel_version=1)
        for town in geo.settlements:
            self.assertEqual(geo.route((45,45),town),new_geo.route((45,45),town))
        self.assertEqual(restored,restore_missing_river(restored,71,(45,45),visited,routes,travel_version=1))


if __name__ == '__main__': unittest.main()
