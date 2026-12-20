"""Persistent mission records retain current state and ordinary editable copies."""
import copy
import gc
import json
import sys
import unittest
from unittest.mock import patch

import mission_hall
from economy import _native
from teams import task_member_ids
from test_mission_hall import hall_game, funds


@unittest.skipUnless(hasattr(_native,'task_info'),'Native mission records are not built')
class NativeTaskProtocolTests(unittest.TestCase):
    def claim(self,kind='watch'):
        game,key,tribe=hall_game()
        hall=game.missions.hall
        offer=next(o for o in hall.available(key) if o['kind']==kind)
        group=game.teams._choose(key,'Gu' if kind in ('watch','patrol','discovery') else 'Mortal',detailed=False)
        self.assertTrue(hall._claim(key,offer,group,0))
        ident,task=next(iter(game.teams.villages[key]['tasks'].items()))
        self.assertTrue(_native.task_info(task)['packed'])
        return game,key,tribe,ident,task,offer,group

    def test_claim_snapshot_matches_python_records_and_assets(self):
        for kind in ('watch','repair'):
            game,key,tribe,ident,task,offer,group=self.claim(kind)
            reference,refkey,reftribe=hall_game()
            hall=reference.missions.hall
            ref_offer=next(o for o in hall.available(refkey) if o['id']==offer['id'])
            ref_group=reference.teams._choose(refkey,group['kind'],detailed=False)
            with patch.object(mission_hall,'_native',None):
                self.assertTrue(hall._claim(refkey,ref_offer,ref_group,0))
            self.assertEqual(game.teams.to_state(),reference.teams.to_state())
            self.assertEqual(game.missions.to_state(),reference.missions.to_state())
            self.assertEqual(tribe['market'].goods,reftribe['market'].goods)
            self.assertEqual(funds(game),funds(reference))
            self.assertTrue(_native.task_info(task)['packed'])

    def test_scalar_reads_and_saved_snapshots_keep_records_packed(self):
        game,key,tribe,ident,task,offer,group=self.claim()
        expected=copy.deepcopy(task)
        self.assertIs(type(expected),dict)
        self.assertEqual(task['group'],expected['group'])
        self.assertEqual(task.get('finish_day'),expected['finish_day'])
        self.assertEqual(task.get('absent',19),19)
        self.assertEqual(list(task),list(expected))
        self.assertEqual(len(task),len(expected))
        self.assertIn('offer',task)
        self.assertEqual(task,expected)
        self.assertEqual(repr(task),repr(expected))
        self.assertEqual(json.loads(json.dumps(game.teams.to_state()))['villages'][key]['tasks'][ident],expected)
        self.assertTrue(_native.task_info(task)['packed'])
        expected['members'].append(-1)
        self.assertNotEqual(copy.deepcopy(task),expected)

    def test_occupancy_queries_do_not_materialize_tasks(self):
        game,key,tribe,ident,task,offer,group=self.claim()
        tasks=game.teams.villages[key]['tasks']
        expected={p['serial'] for p in group['members']}
        self.assertEqual(task_member_ids(tasks),expected)
        self.assertEqual(task_member_ids(tasks,1),expected)
        self.assertEqual(task_member_ids(tasks,0),set())
        self.assertEqual(_native.task_offer_ids(tasks),{offer['id']})
        self.assertTrue(expected<=game.teams.busy_ids(key))
        game.teams.assigned_workers(key,1)
        game.missions.hall.refresh(key)
        self.assertTrue(_native.task_info(task)['packed'])

    def test_public_mutable_reads_and_writes_use_live_editable_fallback(self):
        game,key,tribe,ident,task,offer,group=self.claim()
        original=copy.deepcopy(task)
        task['members'].pop()
        self.assertFalse(_native.task_info(task)['packed'])
        self.assertEqual(len(task['members']),len(original['members'])-1)
        self.assertEqual(task_member_ids(game.teams.villages[key]['tasks']),set(task['members']))
        task['finish_day']+=4
        self.assertEqual(copy.deepcopy(task)['finish_day'],original['finish_day']+4)
        task.update({'custom':[9]})
        self.assertEqual(task.pop('custom'),[9])
        self.assertNotIn('custom',task)

    def test_shallow_copy_shares_children_and_deepcopy_is_independent(self):
        for copier in (copy.copy,lambda task:task.copy()):
            game,key,tribe,ident,task,offer,group=self.claim()
            shallow=copier(task)
            self.assertIs(type(shallow),dict)
            self.assertFalse(_native.task_info(task)['packed'])
            shallow['members'].append(-1)
            self.assertEqual(task['members'][-1],-1)
            deep=copy.deepcopy(task)
            deep['members'].append(-2)
            self.assertNotEqual(task['members'],deep['members'])

    def test_duplicate_serial_extension_falls_back_before_asset_mutation(self):
        game,key,tribe=hall_game();hall=game.missions.hall
        offer=next(o for o in hall.available(key) if o['kind']=='watch')
        group=game.teams._choose(key,'Gu',detailed=False)
        group['members'][1]['serial']=group['members'][0]['serial']
        before=game.teams.to_state(),funds(game),copy.deepcopy(tribe['market'].goods)
        result=_native.mission_claim(hall,key,offer,group,0,mission_hall.local_journey)
        self.assertIs(result,NotImplemented)
        self.assertEqual((game.teams.to_state(),funds(game),tribe['market'].goods),before)

    def test_heap_type_reference_count_does_not_grow_with_destroyed_tasks(self):
        game,key,tribe,ident,task,offer,group=self.claim()
        kind=type(task);tasks=game.teams.villages[key]['tasks']
        tasks.clear();del task;gc.collect()
        initial=sys.getrefcount(kind)
        for _ in range(200):
            self.assertTrue(game.missions.hall._claim(key,offer,group,0))
            tasks.clear()
        gc.collect()
        self.assertEqual(sys.getrefcount(kind),initial)

    def test_deep_custom_notice_falls_back_before_asset_mutation(self):
        game,key,tribe=hall_game();hall=game.missions.hall
        offer=next(o for o in hall.available(key) if o['kind']=='watch')
        group=game.teams._choose(key,'Gu',detailed=False)
        extension=[]
        for _ in range(80):extension=[extension]
        offer['custom']=extension
        before=game.teams.to_state(),funds(game)
        result=_native.mission_claim(hall,key,offer,group,0,mission_hall.local_journey)
        self.assertIs(result,NotImplemented)
        self.assertEqual((game.teams.to_state(),funds(game)),before)

    def test_editable_cycles_are_visible_to_python_garbage_collection(self):
        game,key,tribe,ident,task,offer,group=self.claim()
        gc.collect()
        kind=type(task);before=sum(type(o) is kind for o in gc.get_objects())
        task['cycle']=task
        game.teams.villages[key]['tasks'].clear()
        del task
        gc.collect()
        self.assertEqual(sum(type(o) is kind for o in gc.get_objects()),before-1)


if __name__=='__main__':
    unittest.main()
