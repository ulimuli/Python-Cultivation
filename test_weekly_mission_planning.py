"""Weekly councils reduce decisions while exact journeys and escorts keep time."""
import copy
import unittest
from test_mission_hall import resident_funds
from unittest.mock import patch

import economy
from economy import DAY
from simulation_policy import next_due,settlement_phase
from test_mission_hall import hall_game


def calendar_game():
    game,key,tribe=hall_game()
    game.simulation_policy='calendar'
    game.teams.configure_planning()
    return game,key,tribe


class WeeklyMissionPlanningTests(unittest.TestCase):
    def test_weekly_dates_are_stable_staggered_and_saved_as_plain_data(self):
        game,_,_=calendar_game();teams=game.teams
        dates=[]
        for key,village in teams.villages.items():
            seed=game.loc_sys.caravans.market(key).population.seed
            self.assertEqual(village['next_dispatch'],next_due(0,seed,7))
            self.assertIn(village['next_dispatch'],range(1,8))
            dates.append(village['next_dispatch'])
        self.assertGreater(len(set(dates)),1)
        state=teams.to_state()
        self.assertTrue(all(type(village) is dict for village in state['villages'].values()))
        expected={key:row['next_dispatch'] for key,row in state['villages'].items()}
        teams.restore(state)
        self.assertEqual({key:row['next_dispatch'] for key,row in teams.villages.items()},expected)

    def test_quiet_days_do_not_refresh_idle_boards_or_advance_group_cursors(self):
        game,key,tribe=calendar_game();teams=game.teams;hall=game.missions.hall
        due=teams.villages[key]['next_dispatch']
        for other,village in teams.villages.items():
            if other!=key: village['next_dispatch']=30
        before=copy.deepcopy(teams.villages)
        with patch.object(hall,'refresh',wraps=hall.refresh) as refresh:
            teams.tick(due-1)
            refresh.assert_not_called()
            self.assertEqual(teams.villages,before)
            teams.tick(due)
            self.assertEqual([call.args[0] for call in refresh.call_args_list],[key])
        village=teams.villages[key]
        self.assertEqual(village['next_dispatch'],due+7)
        self.assertEqual(len(village['tasks']),4)

    def test_work_and_report_resolve_before_the_next_council(self):
        game,key,tribe=calendar_game();hall=game.missions.hall
        offer=next(offer for offer in hall.available(key) if offer['kind']=='watch')
        group=game.teams._choose(key,'Gu',detailed=False)
        self.assertTrue(hall._claim(key,offer,group,0))
        ident,task=next(iter(game.teams.villages[key]['tasks'].items()))
        work,returned=task['work_end'],task['return_at']
        money=resident_funds(tribe['market'].population)
        for village in game.teams.villages.values(): village['next_dispatch']=7
        self.assertEqual(game.teams.next_event(),1)
        self.assertEqual(hall.due_event_keys(1),{key})
        hall.advance_local(work)
        self.assertTrue(task['work_done']);self.assertIn(ident,game.teams.villages[key]['tasks'])
        self.assertEqual(resident_funds(tribe['market'].population),money)
        hall.advance_local(returned)
        self.assertNotIn(ident,game.teams.villages[key]['tasks'])
        self.assertEqual(resident_funds(tribe['market'].population),money+offer['reward'])

    def test_public_planning_date_edits_update_the_due_index(self):
        game,key,_=calendar_game();teams=game.teams
        for village in teams.villages.values(): village['next_dispatch']=20
        village=teams.villages[key]
        village.update(next_dispatch=3)
        self.assertEqual(teams.next_event(),3)
        self.assertEqual(teams.due_planning_keys(2),[])
        self.assertEqual(teams.due_planning_keys(3),[key])
        village|={'next_dispatch':9}
        self.assertEqual(teams.next_event(),9)
        self.assertEqual(teams.due_planning_keys(3),[])

    def test_urgent_convoys_recruit_only_escorts_and_keep_the_normal_weekday(self):
        game,_,_=calendar_game();network=game.loc_sys.caravans;teams=game.teams;hall=game.missions.hall
        route=next(iter(network.routes.values()));home=route['hub']
        seed=network.market(home).population.seed
        day=1 if settlement_phase(seed,7)!=1 else 2
        network.day=day;game.loc_sys.economy_time=day*DAY
        for village in teams.villages.values(): village['next_dispatch']=30
        # Use the public reference claim path here; the native parity replay
        # separately verifies its scheduling callback after a rebuild.
        with patch.object(economy._native,'mission_claim',None),patch.object(economy._native,'mission_dispatch',None):
            network._dispatch_hub(route)
            shipment=next(iter(network.shipments.values()))
            roster=teams.roster(network.market(home),'Gu')
            row=next(row for row in teams.rows(home,limit=100)
                     if row['rank']>=2 and len(row['members'])>=3
                     and shipment['leader'] not in [p['serial'] for p in row['members']])
            index=next(i for i,(first,last) in enumerate(roster.intervals) if first<=row['bucket']<=last)
            teams.villages[home]['gu_cursor']=(roster.ends[index-1] if index else 0)+row['bucket']-roster.intervals[index][0]
            mortal_cursor=teams.villages[home]['mortal_cursor']
            self.assertTrue(teams.request_dispatch(home,day))
            self.assertIn(home,teams.due_planning_keys(day))
            hall.tick(day)
        tasks=teams.villages[home]['tasks']
        self.assertTrue(tasks)
        self.assertTrue(all(task['offer']['kind']=='escort' for task in tasks.values()))
        self.assertEqual(teams.villages[home]['mortal_cursor'],mortal_cursor)
        self.assertEqual(teams.villages[home]['next_dispatch'],next_due(day,seed,7))
        self.assertEqual(hall.next_legacy_event(),next(iter(tasks.values()))['finish_day'])

    def test_worker_boundaries_cover_active_history_player_and_wounds(self):
        game,key,_=calendar_game();teams=game.teams;village=teams.villages[key]
        village['tasks']['probe']=dict(start_day=2,finish_day=4,members=[])
        self.assertEqual(teams.next_worker_event(key,0),3)
        self.assertEqual(teams.next_worker_event(key,3),5)
        self.assertIsNone(teams.next_worker_event(key,5))
        village['tasks'].clear()
        village['history'].append(dict(local_mission_version=1,start_at=0,return_at=2*DAY+1,members=[]))
        self.assertEqual(teams.next_worker_event(key,1),4)
        village['history'].clear()
        game.missions.active=dict(clan=key,accepted=DAY+1,deadline=5*DAY,team=[])
        self.assertEqual(teams.next_worker_event(key,0),2)
        self.assertEqual(teams.next_worker_event(key,2),6)
        game.missions.active=None
        game.academy.update(home=key,journey={'wounds':{'4':2*DAY}})
        self.assertEqual(teams.next_worker_event(key,1),3)


if __name__=='__main__':
    unittest.main()
