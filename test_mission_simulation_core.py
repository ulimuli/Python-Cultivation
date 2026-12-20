"""Exact numeric mission reads and bounded workforce-cache invalidation."""
from collections import Counter
import unittest
from unittest.mock import patch

from economy import DAY
from teams import eligible, simulation_resident
from test_mission_hall import hall_game


class MissionSimulationCoreTests(unittest.TestCase):
    def test_simulation_reads_match_rich_eligibility_and_group_roles(self):
        game, key, tribe = hall_game()
        pop = tribe['market'].population
        for kind in ('Gu', 'Mortal'):
            roster = game.teams.roster(tribe['market'], kind)
            for row in roster.page(0, min(30, roster.total)):
                numeric = roster.group(row['bucket'], detailed=False)
                self.assertEqual(numeric['roles'], row['roles'])
                self.assertEqual(numeric['rank'], row['rank'])
                self.assertEqual([p['serial'] for p in numeric['members']],
                                 [p['serial'] for p in row['members']])
                for person in row['members']:
                    self.assertEqual(eligible(simulation_resident(pop, person['serial']),kind),
                                     eligible(person,kind))

    def test_numeric_dispatch_and_readiness_do_not_materialize_residents(self):
        game, key, tribe = hall_game()
        pop = tribe['market'].population
        with patch.object(pop, 'resident', side_effect=AssertionError('UI resident requested')):
            group = game.teams._choose(key, 'Gu', detailed=False)
            self.assertGreaterEqual(len(group['members']), 3)
            task = dict(members=[p['serial'] for p in group['members']], kind='Gu',
                        roles=group['roles'], offer=dict(rank=1))
            self.assertTrue(game.missions.hall._group_ready(pop, task))

    def test_workforce_cache_tracks_direct_assignment_changes_and_gu_loss(self):
        game, key, tribe = hall_game()
        teams, pop = game.teams, tribe['market'].population
        group = teams._choose(key, 'Gu')
        serials = [p['serial'] for p in group['members']]
        tasks = teams.villages[key]['tasks']
        tasks['probe'] = dict(start_day=0,finish_day=3,members=serials)
        expected = Counter(pop.resident(serial)['job'] for serial in serials)
        with patch.object(pop, 'resident', side_effect=AssertionError('UI resident requested')):
            self.assertEqual(teams.assigned_workers(key,1), expected)
            # Returned counters must not expose the shared derived cache.
            leaked = teams.assigned_workers(key,1)
            leaked.clear()
            self.assertEqual(teams.assigned_workers(key,1), expected)
            self.assertEqual(teams.assigned_workers(key,1,1,True), expected)
        band = next(b for b in pop.gu.primary if b['first'] <= serials[0] < b['first']+b['count'])
        band['missed_since'] = DAY
        pop.gu._compact()
        fed = Counter(p['job'] for serial in serials if (p := pop.resident(serial))
                      and any(w['slot'] == 0 and not w['hungry'] and 1 <= w['rank'] <= p['rank'] for w in p['gu']))
        self.assertEqual(teams.assigned_workers(key,1,1,True), fed)
        tasks['probe']['members'] = serials[:1]
        self.assertEqual(sum(teams.assigned_workers(key,1).values()), 1)
        del tasks['probe']
        self.assertEqual(teams.assigned_workers(key,1), {})

    def test_completed_journey_keeps_its_occupied_workday(self):
        game, key, tribe = hall_game()
        teams = game.teams
        group = teams._choose(key, 'Mortal')
        serials = [p['serial'] for p in group['members']]
        self.assertEqual(teams.assigned_workers(key,1), {})
        teams.villages[key]['history'].append(dict(local_mission_version=1,
            members=serials,start_at=60,return_at=DAY-60))
        self.assertEqual(sum(teams.assigned_workers(key,1).values()), len(serials))
        self.assertEqual(teams.assigned_workers(key,2), {})

    def test_atomic_market_scope_reuses_ids_but_keeps_fed_worker_changes_live(self):
        game,key,tribe=hall_game()
        teams,pop=game.teams,tribe['market'].population
        group=teams._choose(key,'Gu')
        serials=[person['serial'] for person in group['members']]
        tasks=teams.villages[key]['tasks']
        tasks['scope-probe']=dict(start_day=0,finish_day=3,members=serials)
        pop._workforce_scope=True
        pop._workforce_epoch=getattr(pop,'_workforce_epoch',0)+1
        try:
            with patch.object(teams,'_assigned_ids',wraps=teams._assigned_ids) as ids:
                for rank in range(4): teams.assigned_workers(key,1,rank,True)
                self.assertEqual(ids.call_count,1)
                band=next(b for b in pop.gu.primary if b['first'] <= serials[0] < b['first']+b['count'])
                band['missed_since']=DAY
                pop.gu._compact()
                expected=Counter(person['job'] for serial in serials
                    if (person:=simulation_resident(pop,serial)) and eligible(person,'Gu'))
                self.assertEqual(teams.assigned_workers(key,1,1,True),expected)
                self.assertEqual(ids.call_count,1)
        finally:
            pop._workforce_scope=False
        del tasks['scope-probe']
        self.assertEqual(teams.assigned_workers(key,1),{})

    def test_custom_eligibility_keeps_python_extension_point(self):
        game,key,tribe=hall_game()
        group=game.teams._choose(key,'Gu')
        task=dict(members=[person['serial'] for person in group['members']],kind='Gu',
                  roles=group['roles'],offer={'rank':1})
        with patch('mission_hall.eligible',return_value=False):
            self.assertFalse(game.missions.hall._group_ready(tribe['market'].population,task))


if __name__ == '__main__':
    unittest.main()
