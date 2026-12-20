"""Packed work/report events conserve the same assets without UI record copies."""
import copy
import functools
import unittest
from unittest.mock import patch

import economy
from economy import DAY,resource
from test_mission_hall import hall_game
from teams import task_member_ids


def snapshot(game):
    network=game.loc_sys.caravans
    return copy.deepcopy(dict(teams=game.teams.to_state(),missions=game.missions.to_state(),
        caravans=network.to_state(),gu=game.gu.to_state(),academy=game.academy,
        markets={key:dict(goods=(m:=network.market(key)).goods,coins=m.coins,
                         population=m.population.to_state(),resident_gu=m.resident_gu.to_state())
                 for key in network.assignments}))


@unittest.skipUnless(hasattr(economy._native,'mission_work'),'Native mission events are not built')
class NativeMissionEventTests(unittest.TestCase):
    def claimed(self,kind):
        game,key,tribe=hall_game()
        market=tribe['market'];hall=game.missions.hall
        if kind=='provisions':
            market.population.food=market.population.total*10
            name=resource('Food path')['item'];market.goods[name]['amount']=market.reserve(name)+10000
        if kind=='discovery':
            record=game.gu.state['markets'][key]
            record['wild'].update(dict.fromkeys(record['wild'],0))
            ident=next(ident for ident,spec in game.gu.data['worms'].items()
                       if spec['rank']==1 and spec['path']==market.specialty)
            record['wild'][ident]=1;record['stock'][ident]=0
        offer=next(o for o in hall.available(key) if o['kind']==kind)
        group=game.teams._choose(key,'Gu' if kind in ('watch','patrol','discovery') else 'Mortal',detailed=False)
        self.assertTrue(hall._claim(key,offer,group,0))
        ident,task=next(iter(game.teams.villages[key]['tasks'].items()))
        self.assertTrue(economy._native.task_info(task)['packed'])
        return game,key,tribe,ident,task

    def advance(self,game,at,reference=False):
        game.loc_sys.economy_time=at
        if reference:
            with patch.object(economy._native,'mission_work',None),patch.object(economy._native,'mission_finish',None):
                game.missions.hall.advance_local(at)
        else:game.missions.hall.advance_local(at)

    def test_all_physical_kinds_match_reference_and_stay_packed_through_payment(self):
        for kind in ('watch','patrol','repair','provisions','discovery'):
            with self.subTest(kind=kind):
                fast=self.claimed(kind);reference=self.claimed(kind)
                game,key,tribe,ident,task=fast
                other,*_=reference
                work,returned=task['work_end'],task['return_at']
                self.assertEqual(snapshot(game),snapshot(other))
                self.assertTrue(economy._native.task_info(task)['packed'])
                self.advance(game,work);self.advance(other,work,True)
                self.assertEqual(snapshot(game),snapshot(other))
                self.assertTrue(economy._native.task_info(task)['packed'])
                self.advance(game,returned);self.advance(other,returned,True)
                self.assertEqual(snapshot(game),snapshot(other))
                self.assertTrue(economy._native.task_info(task)['packed'])
                self.assertNotIn(ident,game.teams.villages[key]['tasks'])

    def test_failed_living_crew_checks_refund_exact_stocks_and_escrow(self):
        for kind in ('watch','repair','discovery'):
            with self.subTest(kind=kind):
                fast,reference=self.claimed(kind),self.claimed(kind)
                for game,key,tribe,_,task in (fast,reference):
                    ids=task_member_ids(game.teams.villages[key]['tasks'])
                    if kind=='repair':
                        for cohort in tribe['market'].population.cohorts:
                            if any(cohort.first<=serial<cohort.first+cohort.count for serial in ids):cohort.job='Servant'
                        tribe['market'].population._sync_demographics()
                    else:
                        for band in tribe['market'].resident_gu.primary:
                            if any(band['first']<=serial<band['first']+band['count'] for serial in ids):band['missed_since']=DAY
                game,_,_,_,task=fast;other=reference[0]
                work,returned=task['work_end'],task['return_at']
                self.advance(game,work);self.advance(other,work,True)
                self.assertFalse(task['work_success'])
                self.assertTrue(economy._native.task_info(task)['packed'])
                self.advance(game,returned);self.advance(other,returned,True)
                self.assertEqual(snapshot(game),snapshot(other))

    def test_custom_combat_uses_public_resolver(self):
        game,key,_,_,task=self.claimed('watch')
        at=task['work_end']
        with patch('field_combat.npc_patrol',return_value=False) as combat:
            self.advance(game,at)
        combat.assert_called_once()
        self.assertFalse(task['work_success'])
        self.assertFalse(economy._native.task_info(task)['packed'])

    def test_wrapped_custom_combat_remains_observable(self):
        import field_combat
        game,_,_,_,task=self.claimed('watch')
        calls=[]
        @functools.wraps(field_combat.npc_patrol)
        def wrapped(*args):
            calls.append(args)
            return False
        with patch.object(field_combat,'npc_patrol',wrapped):
            self.advance(game,task['work_end'])
        self.assertEqual(len(calls),1)
        self.assertFalse(task['work_success'])
        self.assertFalse(economy._native.task_info(task)['packed'])

    def test_home_academy_patrol_keeps_its_finite_encounter(self):
        from field_combat import initial
        fast,reference=self.claimed('patrol'),self.claimed('patrol')
        for game,key,_,_,_ in (fast,reference):
            game.academy.update(home=key,journey=initial())
        game,_,_,_,task=fast;other=reference[0]
        work,returned=task['work_end'],task['return_at']
        self.advance(game,work);self.advance(other,work,True)
        self.assertEqual(snapshot(game),snapshot(other))
        self.assertFalse(economy._native.task_info(task)['packed'])
        self.advance(game,returned);self.advance(other,returned,True)
        self.assertEqual(snapshot(game),snapshot(other))

    def test_successful_repair_is_not_recreated_after_a_failed_return(self):
        fast,reference=self.claimed('repair'),self.claimed('repair')
        game,_,_,_,task=fast;other=reference[0]
        work,returned=task['work_end'],task['return_at']
        self.advance(game,work);self.advance(other,work,True)
        for game,key,tribe,_,_ in (fast,reference):
            ids=task_member_ids(game.teams.villages[key]['tasks'])
            for cohort in tribe['market'].population.cohorts:
                if any(cohort.first<=serial<cohort.first+cohort.count for serial in ids):cohort.job='Servant'
            tribe['market'].population._sync_demographics()
        self.advance(fast[0],returned);self.advance(other,returned,True)
        self.assertEqual(snapshot(fast[0]),snapshot(other))
        self.assertTrue(economy._native.task_info(task)['packed'])

    def test_escort_success_and_failure_move_the_existing_freight_escrow(self):
        def escort(failure):
            game,_,_=hall_game();network=game.loc_sys.caravans;hall=game.missions.hall
            route=next(iter(network.routes.values()));home=route['hub']
            network._dispatch_hub(route);shipment=next(iter(network.shipments.values()))
            offer=next(o for o in hall.available(home) if o['kind']=='escort')
            group=next(row for row in game.teams.rows(home,limit=100)
                       if len(row['members'])>=3 and row['rank']>=2
                       and shipment['leader'] not in [person['serial'] for person in row['members']])
            self.assertTrue(hall._claim(home,offer,group,0))
            ident,task=next(iter(game.teams.villages[home]['tasks'].items()))
            network._trade_stop(shipment)
            if failure:shipment['lost']=shipment['original']
            return game,home,ident,task,route['days']+1
        for failure in (False,True):
            fast,reference=escort(failure),escort(failure)
            game,home,ident,task,day=fast
            self.assertTrue(economy._native.task_info(task)['packed'])
            self.assertTrue(game.missions.hall._finish(home,ident,task,day))
            other,key,other_ident,other_task,other_day=reference
            with patch.object(economy._native,'mission_finish',None):
                self.assertTrue(other.missions.hall._finish(key,other_ident,other_task,other_day))
            self.assertEqual(snapshot(game),snapshot(other))
            self.assertTrue(economy._native.task_info(task)['packed'])

    def test_unrepresentable_day_or_edited_task_falls_back_without_changes(self):
        game,key,_,ident,task=self.claimed('watch')
        before=snapshot(game)
        self.assertIs(economy._native.mission_finish(game.missions.hall,key,ident,task,10**30,None),NotImplemented)
        self.assertEqual(snapshot(game),before)
        task['extra']='editor extension'
        before=snapshot(game)
        self.assertIs(economy._native.mission_work(game.missions.hall,key,task),NotImplemented)
        self.assertEqual(snapshot(game),before)


if __name__=='__main__':
    unittest.main()
