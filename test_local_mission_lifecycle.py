"""Local work is performed once at its site and paid once at the issuing hall."""
import copy
import unittest
from unittest.mock import patch

from economy import DAY, resource
from test_mission_hall import hall_game, funds
from village_missions import place_for_site, resolve_site


class PlayerLocalMissionTests(unittest.TestCase):
    def setUp(self):
        self.game,self.key,self.tribe=hall_game()
        self.local=self.game.loc_sys

    def offer(self,kind):
        return next(o for o in self.game.missions.board() if o['kind']==kind)

    def accept(self,kind='watch'):
        offer=self.offer(kind)
        self.assertIn('accepted',self.game.missions.accept(offer['id']))
        return offer

    def arrive_site(self):
        active=self.game.missions.active
        self.local.cur_plc=place_for_site(active['id'],self.game.missions.required_site(),active['kind'],active['title'])
        self.local.ttt=0

    def work(self):
        def occupy(game,seconds,**kwargs):
            self.local.economy_time+=seconds
        with patch('missions.occupied_time',side_effect=occupy) as elapsed:
            result=self.game.missions.complete()
        return result,elapsed

    def test_accepting_requires_the_real_hall_before_reserving_any_payment(self):
        offer=self.offer('watch'); before=funds(self.game)
        self.local.cur_plc='Clan Hall'
        self.assertIn('Mission Board',self.game.missions.accept(offer['id']))
        self.assertIsNone(self.game.missions.active)
        self.assertEqual(funds(self.game),before)
        self.local.cur_plc='Mission Board'; self.local.ttt=60
        self.assertIn('Mission Board',self.game.missions.accept(offer['id']))
        self.local.ttt=0
        self.assertIn('accepted',self.game.missions.accept(offer['id']))
        self.assertEqual(self.game.missions.active['local_mission_version'],1)

    def test_hall_to_site_to_hall_keeps_escrow_and_never_pays_twice(self):
        before=funds(self.game); offer=self.accept()
        escrow=offer['reward']; treasury=self.tribe['market'].coins
        self.assertIn('local site',self.game.missions.complete())
        self.assertIsNone(self.game.missions.active['work_started'])
        self.arrive_site(); self.local.ttt=1
        self.assertIn('local site',self.game.missions.complete())
        self.local.ttt=0
        message,elapsed=self.work()
        self.assertIn('Return to the Mission Board',message)
        self.assertEqual(elapsed.call_count,1)
        self.assertEqual(self.local.primeval_stones,0)
        self.assertEqual(self.game.missions.active['escrow'],escrow)
        self.assertEqual(self.tribe['market'].coins,treasury)
        self.assertEqual(funds(self.game),before)
        self.assertIn('Return',self.game.missions.report())
        now=self.local.economy_time
        with patch('missions.occupied_time') as again:
            self.assertIn('already completed',self.game.missions.complete())
        again.assert_not_called(); self.assertEqual(self.local.economy_time,now)
        self.local.cur_plc='Mission Board'
        self.assertIn('completed',self.game.missions.report())
        self.assertEqual(self.local.primeval_stones,escrow)
        self.assertIsNone(self.game.missions.active)
        self.assertIn('No active',self.game.missions.report())
        self.assertEqual(self.local.primeval_stones,escrow)
        self.assertEqual(funds(self.game),before)

    def test_repair_materials_and_security_are_applied_once_before_reporting(self):
        offer=self.accept('repair')
        self.game.user_items=[dict(self.tribe['market'].goods[name],amount=amount)
                              for name,amount in offer['materials'].items()]
        self.arrive_site(); self.work()
        self.assertTrue(all(item['amount']==0 for item in self.game.user_items))
        security=self.game.teams.villages[self.key]['security']
        self.game.missions.complete()
        self.assertEqual(self.game.teams.villages[self.key]['security'],security)
        self.local.cur_plc='Mission Board'; self.game.missions.report()
        self.assertEqual(self.game.teams.villages[self.key]['security'],security)

    def test_reported_player_party_does_not_also_produce_a_full_normal_workday(self):
        teams = self.game.teams
        self.assertIn('registered',teams.create('Homeward group'))
        for person in [p for p in teams.candidates(self.key) if p['available']][:4]:
            teams.recruit(person['serial'])
        self.accept(); self.arrive_site(); self.work()
        self.local.cur_plc = 'Mission Board'
        self.game.missions.report()
        self.assertIsNone(self.game.missions.active)
        self.assertEqual(sum(teams.assigned_workers(self.key,1).values()),4)
        self.assertEqual(sum(teams.assigned_workers(self.key,2).values()),0)

    def test_delivery_transfers_real_rations_once_but_payment_waits_for_report(self):
        pop=self.tribe['market'].population
        pop.food=pop.total*10
        food=resource('Food path')['item']
        market=self.tribe['market']; market.goods[food]['amount']=max(50000,market.reserve(food)+10000)
        offer=self.accept('provisions')
        self.game.user_items=[resource('Food path',amount=offer['quantity'])]
        before=pop.food; self.arrive_site(); self.work()
        self.assertEqual(pop.food,before+offer['quantity'])
        self.assertEqual(self.game.user_items[0]['amount'],0)
        self.assertEqual(self.local.primeval_stones,0)
        self.game.missions.complete()
        self.assertEqual(pop.food,before+offer['quantity'])
        self.local.cur_plc='Mission Board'; self.game.missions.report()
        self.assertEqual(pop.food,before+offer['quantity'])
        self.assertEqual(self.local.primeval_stones,offer['reward'])

    def test_finished_work_can_still_expire_without_releasing_a_reward(self):
        wealth=funds(self.game); offer=self.accept()
        self.arrive_site(); self.work()
        self.local.economy_time=offer['deadline']+1
        self.assertIn('expired',self.game.missions.expire())
        self.assertIsNone(self.game.missions.active)
        self.assertEqual(self.local.primeval_stones,0)
        self.assertEqual(funds(self.game),wealth)

    def test_returning_save_state_preserves_done_work_and_held_reward(self):
        self.accept(); self.arrive_site(); self.work()
        before=self.game.missions.to_state()
        self.game.missions.restore(copy.deepcopy(before))
        self.assertEqual(self.game.missions.to_state(),before)
        with patch('missions.occupied_time') as elapsed:
            self.assertIn('already completed',self.game.missions.complete())
        elapsed.assert_not_called()
        self.local.cur_plc='Mission Board'
        self.game.missions.report(); stones=self.local.primeval_stones
        self.game.missions.report()
        self.assertEqual(self.local.primeval_stones,stones)

    def test_old_active_contracts_preserve_their_established_completion(self):
        self.accept()
        for field in ('local_mission_version','local_site','work_done','work_started','work_finished','work_result'):
            self.game.missions.active.pop(field)
        message,_=self.work()
        self.assertIn('completed',message)
        self.assertIsNone(self.game.missions.active)
        self.assertGreater(self.local.primeval_stones,0)

    def test_phase_snapshot_keeps_actual_id_and_work_site_after_work(self):
        from village_layout import VillageLayout
        pop=self.tribe['market'].population; layout=VillageLayout(pop.seed,pop.next_id)
        offer=self.accept('patrol')
        before=resolve_site(self.local,self.tribe,layout,offer['id'])
        self.assertFalse(before.work_done)
        self.arrive_site(); self.work()
        after=resolve_site(self.local,self.tribe,layout,offer['id'])
        self.assertEqual(after.coord,before.coord)
        self.assertEqual(after.status,'Your contract')
        self.assertTrue(after.work_done)
        self.assertIn('Mission Board',after.stage)


if __name__=='__main__': unittest.main()
