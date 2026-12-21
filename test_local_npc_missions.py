"""Exact NPC hall/site/hall travel, physical work and escrow settlement."""
import copy
import unittest
from test_mission_hall import resident_funds
from unittest.mock import patch

from economy import resource
from hall_state import validate_hall
from test_mission_hall import funds, hall_game


def claim(kind='watch'):
    game, key, tribe = hall_game()
    hall = game.missions.hall
    offer = next(offer for offer in hall.available(key) if offer['kind'] == kind)
    group = game.teams._choose(key, 'Gu' if kind in ('watch', 'patrol', 'discovery') else 'Mortal')
    before = funds(game)
    assert hall._claim(key, offer, group, 0)
    ident, task = next(iter(game.teams.villages[key]['tasks'].items()))
    return game, key, tribe, ident, task, before


def hall_snapshot(game):
    tiles = []
    villages = {}
    for coord, entries in game.loc_sys.tiles_col.items():
        rows = []
        for tribe in entries:
            market = tribe['market']
            row = dict(name=tribe['name'], specialty=market.specialty, rank=market.rank,
                       rarity=market.product['rarity'], population=market.population.to_state(),
                       market=dict(goods=copy.deepcopy(market.goods)))
            from clans import clan_key
            villages[clan_key(coord, tribe['name'])] = row
            rows.append(row)
        tiles.append(dict(coord=list(coord), entries=rows))
    return dict(missions=game.missions.to_state(), teams=game.teams.to_state(),
                local=dict(economy_time=game.loc_sys.economy_time),
                caravans=game.loc_sys.caravans.to_state(), tribes=tiles), villages


class LocalNpcMissionTests(unittest.TestCase):
    def test_exact_outbound_work_return_and_report_pay_once(self):
        game, key, tribe, ident, task, before = claim()
        hall = game.missions.hall
        village = game.teams.villages[key]
        household = resident_funds(tribe['market'].population)
        security = village['security']
        self.assertEqual(task['start_at'], 0)
        self.assertGreaterEqual(task['work_start'], 60)
        self.assertEqual(task['work_end']-task['work_start'], task['offer']['hours']*3600)
        self.assertEqual(task['return_at']-task['work_end'], task['work_start']-task['start_at'])
        self.assertEqual(hall.next_local_event(), task['work_end'])
        hall.advance_local(task['work_end']-1)
        self.assertFalse(task['work_done'])
        self.assertEqual(village['security'], security)
        hall.advance_local(task['work_end'])
        self.assertTrue(task['work_done'] and task['work_success'])
        self.assertGreater(village['security'], security)
        effect = village['security']
        self.assertEqual(resident_funds(tribe['market'].population), household)
        self.assertTrue(set(task['members']).issubset(game.teams.busy_ids(key)))
        hall.advance_local(task['return_at']-1)
        self.assertIn(ident, village['tasks'])
        self.assertEqual(village['security'], effect)
        self.assertEqual(funds(game), before)
        hall.advance_local(task['return_at'])
        self.assertNotIn(ident, village['tasks'])
        self.assertEqual(resident_funds(tribe['market'].population), household+task['escrow'])
        self.assertEqual(village['history'][-1]['paid'], task['escrow'])
        occupied = game.teams.assigned_workers(key, 1)
        for serial in task['members']:
            person = tribe['market'].population.resident(serial)
            self.assertGreater(occupied[person['job']], 0)
        self.assertFalse(game.teams.assigned_workers(key, 2))
        self.assertEqual(village['security'], effect)
        self.assertEqual(funds(game), before)
        self.assertIsNone(hall.next_local_event())
        state = copy.deepcopy((village, resident_funds(tribe['market'].population)))
        hall.advance_local(task['return_at']+10000)
        self.assertEqual(state, (village, resident_funds(tribe['market'].population)))

    def test_provisions_deliver_at_treasury_but_reward_waits_for_hall(self):
        game, key, tribe = hall_game()
        market = tribe['market']
        food = resource('Food path')['item']
        market.population.food = market.population.total*10
        market.goods[food]['amount'] = market.reserve(food)+10000
        hall = game.missions.hall
        offer = next(o for o in hall.available(key) if o['kind'] == 'provisions')
        group = game.teams._choose(key, 'Mortal')
        total_food = market.population.food+market.goods[food]['amount']
        household = resident_funds(market.population)
        self.assertTrue(hall._claim(key, offer, group, 0))
        ident, task = next(iter(game.teams.villages[key]['tasks'].items()))
        self.assertEqual(total_food, market.population.food+market.goods[food]['amount']+task['cargo'])
        hall.advance_local(task['work_end'])
        self.assertEqual(task['cargo'], 0)
        self.assertEqual(total_food, market.population.food+market.goods[food]['amount'])
        self.assertEqual(resident_funds(market.population), household)
        self.assertIn(ident, game.teams.villages[key]['tasks'])
        game.loc_sys.economy_time = task['work_end']
        data, villages = hall_snapshot(game)
        validate_hall(data, villages)
        hall.advance_local(task['return_at'])
        self.assertEqual(resident_funds(market.population), household+offer['reward'])

    def test_captured_gu_is_carried_back_and_enters_stock_only_at_the_hall(self):
        game, key, tribe = hall_game()
        market = tribe['market']
        definition = 'local_'+market.specialty.removesuffix(' path').lower().replace(' ', '_')+'_1'
        gu = game.gu.state['markets'][key]
        gu['wild'][definition] = 1
        gu['stock'][definition] = 0
        hall = game.missions.hall
        offer = next(o for o in hall.available(key) if o.get('gu_definition') == definition)
        group = game.teams._choose(key, 'Gu')
        self.assertTrue(hall._claim(key, offer, group, 0))
        ident, task = next(iter(game.teams.villages[key]['tasks'].items()))
        self.assertEqual(gu['wild'][definition], 0)
        hall.advance_local(task['work_end'])
        self.assertTrue(task['work_success'])
        self.assertEqual(gu['stock'][definition], 0)
        hall.advance_local(task['return_at']-1)
        self.assertEqual(gu['stock'][definition], 0)
        hall.advance_local(task['return_at'])
        self.assertEqual(gu['stock'][definition], 1)
        self.assertEqual(gu['feeding_clock'][definition], task['return_at'])
        hall.advance_local(task['return_at']+10000)
        self.assertEqual(gu['stock'][definition], 1)

    def test_used_repair_parts_are_not_recreated_after_failed_return(self):
        game, key, tribe, ident, task, before = claim('repair')
        market = tribe['market']
        after_reservation = {name: market.goods[name]['amount'] for name in task['materials']}
        hall = game.missions.hall
        hall.advance_local(task['work_end'])
        self.assertTrue(task['work_success'])
        with patch('mission_hall.eligible', return_value=False):
            hall.advance_local(task['return_at'])
        self.assertEqual(game.teams.villages[key]['history'][-1]['result'], 'Failed')
        for name, amount in after_reservation.items():
            self.assertEqual(market.goods[name]['amount'], amount)
        self.assertEqual(funds(game), before)

    def test_failed_work_returns_reserved_parts_only_after_hall_return(self):
        game, key, tribe, ident, task, before = claim('repair')
        market = tribe['market']
        reserved = {name: market.goods[name]['amount'] for name in task['materials']}
        hall = game.missions.hall
        with patch('mission_hall.eligible', return_value=False):
            hall.advance_local(task['work_end'])
        self.assertFalse(task['work_success'])
        for name, amount in reserved.items():
            self.assertEqual(market.goods[name]['amount'], amount)
        hall.advance_local(task['return_at'])
        for name, amount in reserved.items():
            self.assertEqual(market.goods[name]['amount'], amount+task['materials'][name])
        self.assertEqual(funds(game), before)

    def test_save_rebuilds_due_heap_and_rejects_forged_phase_or_trip(self):
        game, key, tribe, ident, task, before = claim()
        hall = game.missions.hall
        game.loc_sys.economy_time = task['work_end']
        hall.advance_local(task['work_end'])
        data, villages = hall_snapshot(game)
        validate_hall(data, villages)
        for mutate in ('work_done', 'work_start', 'return_at'):
            bad = copy.deepcopy(data)
            record = bad['teams']['villages'][key]['tasks'][ident]
            record[mutate] = False if mutate == 'work_done' else record[mutate]+1
            with self.assertRaises(AssertionError):
                validate_hall(bad, villages)
        other, other_key, other_tribe = hall_game()
        other.missions.restore(data['missions'])
        other.teams.restore(data['teams'])
        self.assertEqual(other.missions.hall.next_local_event(), task['return_at'])
        household = resident_funds(other_tribe['market'].population)
        security = other.teams.villages[key]['security']
        other.missions.hall.advance_local(task['return_at'])
        self.assertEqual(resident_funds(other_tribe['market'].population), household+task['escrow'])
        self.assertEqual(other.teams.villages[key]['security'], security)
        self.assertIsNone(other.missions.hall.next_local_event())

    def test_due_heap_does_not_scan_world_villages_each_clock_step(self):
        game, key, tribe, ident, task, before = claim()

        class NoWorldScan(dict):
            def items(self):
                raise AssertionError('A subday event scanned all villages')

        game.teams.villages = NoWorldScan(game.teams.villages)
        hall = game.missions.hall
        hall.advance_local(task['work_start'])
        hall.advance_local(task['work_end'])
        hall.advance_local(task['return_at'])
        self.assertNotIn(ident, game.teams.villages[key]['tasks'])

    def test_old_active_tasks_keep_their_original_resolution_and_prune_stale_events(self):
        game, key, tribe, ident, task, before = claim()
        # These optional fields did not exist in old saves.  Their original
        # pending job remains valid, rather than being moved into a new trip.
        for field in ('local_mission_version', 'start_at', 'work_start', 'work_end',
                      'return_at', 'work_done', 'work_success'):
            del task[field]
        hall = game.missions.hall
        self.assertIsNone(hall.next_local_event())
        household = resident_funds(tribe['market'].population)
        self.assertTrue(hall._finish(key, ident, task, task['finish_day']))
        self.assertEqual(resident_funds(tribe['market'].population), household+task['escrow'])
        self.assertNotIn('local_mission_version', game.teams.villages[key]['history'][-1])
        self.assertEqual(funds(game), before)
        hall.advance_local(task['finish_day']*86400+10000)
        self.assertEqual(resident_funds(tribe['market'].population), household+task['escrow'])


if __name__ == '__main__':
    unittest.main()
