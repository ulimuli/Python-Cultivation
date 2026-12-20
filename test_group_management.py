"""Finite player group membership and exact compressed local standings."""
import copy
from types import SimpleNamespace
import unittest

from clans import clan_key, record
from currency import money
from economy import DAY, resource
from group_standings import StandingIndex, base_score
from naming import clan_identity
from population import VillagePopulation
from teams import Roster, TeamNetwork
from test_hub_trade import world


def group_game():
    local = world(); game = local.game
    key = next(key for key in local.caravans.assignments if key not in local.caravans.hubs)
    local.caravans.market(key)
    tribe = local.caravans._villages[key]
    game.character = {'age':17}; game.nm = 'Young clansman'; game.rea = 5
    game.psc = None; game.clans = {'member':key,'records':{}}
    for coord,entries in local.tiles_col.items():
        for entry in entries:
            ident = clan_key(coord,entry['name'])
            game.clans['records'][ident] = record(entry['name'],coord)
            game.clans['records'][ident].update(rank=1,relation=20,merit=0)
    game.academy = {'status':'Legacy'}
    game.missions = SimpleNamespace(active=None,here=lambda:(key,tribe))
    game.teams = TeamNetwork(game)
    for coord in local.tiles_col: game.teams.activate(coord)
    return game,key,tribe


class GroupManagementTests(unittest.TestCase):
    def test_rank_two_group_management_reserves_real_residents(self):
        game,key,tribe = group_game(); teams = game.teams
        game.rea = 1
        self.assertIn('Rank 2',teams.create('Reed group'))
        self.assertIsNone(teams.player)
        game.rea = 5
        self.assertIn('registered',teams.create('Reed group'))
        self.assertEqual(teams.player['player_role'],'leader')
        self.assertFalse(teams.ready(key)[0])
        candidates = teams.candidates(key,0,40)
        recruits = [p['serial'] for p in candidates if p['available']][:4]
        self.assertEqual(len(recruits),4)
        for serial in recruits: self.assertIn('Recruited',teams.recruit(serial))
        self.assertEqual(teams.player['members'],recruits)
        self.assertTrue(teams.ready(key)[0])
        self.assertTrue(set(recruits).issubset(teams.busy_ids(key)))
        self.assertEqual(set(teams.player['roles'].values()),{'frontline','scout','support','defense'})
        for _ in range(20):
            row = teams._choose(key,'Gu')
            if row: self.assertFalse(set(recruits).intersection(p['serial'] for p in row['members']))
        self.assertIn('five-person',teams.recruit(teams.candidates(key,40,40)[0]['serial']))
        self.assertIn('assigned',teams.set_role(recruits[0],'scout'))
        self.assertEqual(set(teams.player['roles'].values()),{'frontline','scout','support','defense'})
        self.assertIn('Cautious',teams.set_policy('Cautious'))
        effects = teams.group_effects(key)
        self.assertEqual(effects['duration_multiplier'],1.25)
        self.assertGreaterEqual(effects['route_security'],3)
        before = tribe['market'].population.household_stones
        self.assertIn('released',teams.dismiss(recruits[0]))
        self.assertNotIn(recruits[0],teams.player['members'])
        self.assertFalse(teams.ready(key)[0])
        self.assertEqual(tribe['market'].population.household_stones,before)

    def test_active_contract_prevents_membership_and_role_changes(self):
        game,key,tribe = group_game(); teams = game.teams
        teams.create('Reed group'); person = next(p for p in teams.candidates(key) if p['available'])
        teams.recruit(person['serial']); before = copy.deepcopy(teams.player)
        game.missions.active = {'clan':key}
        for result in (teams.create('Other group'),teams.recruit(person['serial']),teams.dismiss(person['serial']),
                       teams.set_role(person['serial'],'scout'),teams.set_policy('Ambitious'),teams.leave()):
            self.assertIn('mission',result)
        self.assertEqual(teams.player,before)

    def test_scout_and_support_assignments_use_actual_fed_gu(self):
        game,key,tribe = group_game(); teams = game.teams
        pop = tribe['market'].population
        def person(job, rank):
            return next(pop.resident(c.first) for c in pop.cohorts if c.job == job and c.rank == rank
                        and pop.resident(c.first)['age'] >= 16 and pop.gu.ready(c.first))
        frontline = person('Gu guard',1); scout = person('Gu guard',2)
        support = person('Resource keeper',1); defense = person('Gu farmer',1)
        teams.create('Balanced Gu group')
        for member in (frontline,scout,support,defense):
            self.assertIn('Recruited',teams.recruit(member['serial']))
        before = teams.group_effects(key)['route_security']
        self.assertEqual(before,5)
        teams.set_role(frontline['serial'],'scout')
        self.assertEqual(teams.group_effects(key)['route_security'],before-2)

    def test_mission_workers_stop_producing_without_changing_population_or_money(self):
        a,key,tribe = group_game(); b,other,baseline = group_game()
        market,control = tribe['market'],baseline['market']
        pop = market.population; roster = a.teams.roster(market,'Gu')
        row = next(row for offset in range(0,roster.total,100) for row in roster.page(offset,100)
                   if len(row['members']) >= 3 and any(p['job'] == 'Gu artisan' for p in row['members']))
        before = pop.summary(day=1); total = money(market.coins+pop.household_stones)
        market.coins -= 9
        task = dict(group=row['id'],kind='Gu',job='Workshop watch',members=[p['serial'] for p in row['members']],
                    start_day=0,finish_day=1,deadline=14,escrow=9)
        a.teams.villages[key]['tasks']['0'] = task
        assigned = a.teams.assigned_workers(key,1)
        assigned_fed = a.teams.assigned_workers(key,1,1,True)
        after = pop.summary(day=1)
        self.assertEqual(after['jobs'],before['jobs'])
        self.assertEqual(after['total'],before['total'])
        self.assertEqual(before['normal_output']-after['normal_output'],20*assigned['Gu artisan'])
        self.assertEqual(before['harvest']-after['harvest'],8*assigned['Gu farmer'])
        self.assertEqual(pop.working_jobs(1,1,True).get('Resource keeper',0),
                         pop.gu.active_jobs(1).get('Resource keeper',0)-assigned_fed['Resource keeper'])
        normal = resource(market.specialty)['item']
        market.advance(DAY); control.advance(DAY)
        self.assertEqual(control.goods[normal]['amount']-market.goods[normal]['amount'],20*assigned['Gu artisan'])
        self.assertEqual(money(market.coins+pop.household_stones+task['escrow']),total)
        self.assertEqual(a.teams.assigned_workers(key,2),{})

    def test_idle_group_members_keep_their_jobs_and_player_mission_removes_labor(self):
        game,key,tribe = group_game(); teams = game.teams; pop = tribe['market'].population
        teams.create('Workshop group')
        person = next(pop.resident(c.first) for c in pop.cohorts if c.job == 'Gu artisan' and c.rank == 1
                      and pop.resident(c.first)['age'] >= 16 and pop.gu.ready(c.first))
        teams.recruit(person['serial'])
        before = pop.summary(day=1)
        self.assertEqual(teams.assigned_workers(key,1),{})
        game.missions.active = dict(clan=key,accepted=0,deadline=3*DAY,team=[person['serial']])
        after = pop.summary(day=1)
        self.assertEqual(after['jobs'],before['jobs'])
        self.assertEqual(before['normal_output']-after['normal_output'],20)
        self.assertEqual(teams.assigned_workers(key,4),{})

    def test_elite_join_requirements_and_service_change_local_rank(self):
        game,key,tribe = group_game(); teams = game.teams
        rows = teams.rows(key,'Gu',0,100)
        candidate = next(row for row in rows if len(row['members']) >= 4 and row['requirements']['merit'] > 0)
        self.assertIn('requires',teams.join(candidate['id']))
        game.clans['records'][key]['merit'] = 200; game.rea = 9
        self.assertIn('Joined',teams.join(candidate['id']))
        self.assertEqual(teams.player['source_group'],candidate['id'])
        self.assertEqual(len(teams.player['members']),4)
        self.assertEqual(len(set(teams.player['roles'].values())|{teams.player['player_role']}),5)
        party = copy.deepcopy(teams.player)
        self.assertIn('already',teams.join(candidate['id']))
        self.assertEqual(teams.player,party)
        current = next(row for row in teams.rows(key,'Gu',0,100) if row['id'] == candidate['id'])
        self.assertEqual(sum(p['serial'] == -1 for p in current['members']),1)
        self.assertEqual({p['serial'] for p in current['members'] if p['serial'] >= 0},set(party['members']))
        teams.leave()
        lower = teams.rows(key,'Gu',len(rows)-1,1)[0]
        before = lower['position']
        teams.record_result(key,lower['id'],True,10,100)
        bucket = int(lower['id'].split(':')[1])
        updated = teams._decorate(key,teams.roster(tribe['market'],'Gu').group(bucket))
        self.assertLess(updated['position'],before)
        self.assertEqual(updated['completed'],1)
        self.assertEqual(updated['earned'],10)

    def test_group_save_roundtrip_keeps_partial_recruits_and_roles(self):
        game,key,tribe = group_game(); teams = game.teams
        teams.create('River reed group'); person = next(p for p in teams.candidates(key) if p['available'])
        teams.recruit(person['serial']); teams.set_role(person['serial'],'support')
        teams.set_policy('Ambitious')
        teams.record_result(key,'Player',True,12,3)
        saved = teams.to_state()
        clone = TeamNetwork(game); clone.restore(saved)
        self.assertEqual(clone.to_state(),saved)
        self.assertEqual(clone.player['roles'][str(person['serial'])],'support')
        self.assertFalse(clone.ready(key)[0])

    def test_billion_resident_standings_are_exact_without_group_objects(self):
        pop = VillagePopulation(912,10**9,clan_identity(912,'Wood path'))
        roster = Roster(pop,'Gu'); index = StandingIndex(roster,{})
        self.assertGreater(index.total,10000000)
        self.assertLess(len(index.spans),len(pop.cohorts)*8)
        last = index.page(index.total-1,1)[0]
        self.assertEqual(last['position'],index.total)
        self.assertEqual(index.position(last['bucket']),index.total)
        first = index.page(0,20)
        self.assertTrue(all(a['score'] >= b['score'] for a,b in zip(first,first[1:])))
        small = VillagePopulation(912,700,clan_identity(912,'Wood path'))
        small_roster = Roster(small,'Gu'); exact = StandingIndex(small_roster,{})
        buckets = [bucket for start,end in small_roster.intervals for bucket in range(start,end+1)]
        expected = sorted(buckets,key=lambda b:(-base_score(small_roster.group(b)['members']),b))
        actual = [row['bucket'] for row in exact.page(0,100)]
        self.assertEqual(actual,expected[:100])


if __name__ == '__main__': unittest.main()
