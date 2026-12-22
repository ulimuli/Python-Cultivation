"""Contracts for every settlement advancing independently of the map viewport."""
import copy
from decimal import Decimal
import hashlib
import json
import unittest
from unittest.mock import patch

from chunk_world import ChunkTerrain
from economy import DAY
from saves import PLAYER_FIELDS, capture, restore_world, validate
from test_chunk_saves import headless_game


def complete_world():
    def terrain(*args, **kwargs):
        kwargs['settlements'] = 15
        return ChunkTerrain(*args, **kwargs)
    with patch('test_chunk_saves.ChunkTerrain', terrain):
        return headless_game()


def advance(game, day):
    game.loc_sys.economy_time = day * DAY
    game.loc_sys.caravans.advance(day)
    game.gu.tick()


def snapshot(game):
    state = capture(game)
    state.pop('saved_at')
    return state


def all_stones(game):
    """Count finite wallets and freight/task escrow, once each."""
    local = game.loc_sys
    values = [local.primeval_stones]
    for tribes in local.tiles_col.values():
        for tribe in tribes:
            market = tribe['market']
            values.extend((market.primeval_stones, market.population.household_stones))
            values.extend(r['wallet'] for r in market.population.cultivators.values())
            if market.payroll:values.append(market.payroll['bonus_escrow'])
    for shipment in local.caravans.shipments.values():
        values.extend((shipment['fee'], shipment.get('purse', 0)))
    for village in game.teams.villages.values():
        values.extend(task['escrow'] for task in village['tasks'].values())
    if game.missions.active:
        values.append(game.missions.active['escrow'])
    return sum((Decimal(str(value)) for value in values), Decimal())


class FullWorldSimulationTests(unittest.TestCase):
    def test_optimized_simulation_matches_frozen_local_mission_ledgers(self):
        # Includes the existing hall→site→hall NPC lifecycle and report times.
        # Route indexing is also compared with the original scanning scheduler
        # over complete saved worlds in test_time_cadences, independently of hashes.
        # Format 22 includes personal wallets. Verified against daily and batched settlement.
        expected = {
            0:'19d4272db95c41773f564b733fbbaa6e879c164bbfb84bf1542a7d1ba2b37e44',
            1:'d7642268b1a65d77652e0ef61fa7db83ed5379bf3326235435a9471ab9a0632e',
            2:'872f83d1c8df1da233e55570b3d60ac42ccbe5911a0678642c60b4a0ede6aa40',
            3:'67daeb9a3c6c37e8c0bd9f983b9486b9aa6381d4157541a326f97b593704cb26',
            9:'cdd5bd850ef4f048998e2678c6b2b382182ccc897282f01cc32a84a5f6cfcc3a',
            17:'82f7147898bd77808896449d352865d3d2e8f3f3ff8a9bfbefc567d1835e55c6',
            35:'8443a0930733c8b8b9ae63ad460d5048c7e7621a071e597d4fea483a68ce3fb9',
        }
        game = complete_world()
        self.assertEqual(getattr(game,'simulation_policy','daily'),'daily')
        for day,digest in expected.items():
            advance(game,day)
            historical=snapshot(game)
            self.assertEqual(historical['version'],22)
            encoded = json.dumps(historical,sort_keys=True,separators=(',',':')).encode()
            self.assertEqual(hashlib.sha256(encoded).hexdigest(),digest,f'Day {day}')

    def test_capture_is_independent_of_live_world_and_of_other_snapshots(self):
        game = complete_world()
        saved,original = snapshot(game),snapshot(game)
        entry = next(iter(game.loc_sys.tiles_col.values()))[0]
        saved['tribes'][0]['entries'][0]['population']['cohorts'][0]['count'] = 0
        saved['tribes'][0]['entries'][0]['market']['goods'].clear()
        saved['tribes'][0]['entries'][0]['market']['resident_gu']['bands'].clear()
        saved['tribes'][0]['entries'][0]['identity']['surname'] = 'Changed'
        saved['tribes'][0]['entries'][0]['Traits'].append('Changed')
        saved['teams']['villages'].clear(); saved['gu']['markets'].clear()
        saved['caravans']['assignments'].clear(); saved['missions']['hall']['villages'].clear()
        saved['player']['hours'].clear(); saved['local']['cur_col'] = 'Changed'
        self.assertEqual(snapshot(game),original)
        self.assertGreater(entry['market'].population.cohorts[0].count,0)

    def test_every_village_daily_batched_and_saved_continuation_match(self):
        daily, batched = complete_world(), complete_world()
        initial_stones = all_stones(daily)
        initial = snapshot(daily)
        self.assertEqual(len(daily.loc_sys.tiles_col), 15)
        self.assertEqual(set(daily.loc_sys.tiles_col), set(daily.current_map.terrain.settlements))

        for day in range(1, 10):
            advance(daily, day)
        advance(batched, 9)
        self.assertEqual(snapshot(daily), snapshot(batched))

        saved = validate(capture(daily))
        restored = complete_world()
        restored.loc_sys.tiles_col.clear()
        for field in PLAYER_FIELDS:
            setattr(restored, field, copy.deepcopy(saved['player'][field]))
        restore_world(restored, saved)
        self.assertEqual(snapshot(restored), snapshot(daily))

        for day in range(10, 36):
            advance(daily, day)
        advance(batched, 35)
        advance(restored, 35)
        finished = snapshot(daily)
        self.assertEqual(finished, snapshot(batched))
        self.assertEqual(finished, snapshot(restored))
        validate(capture(restored))

        keys = set(daily.loc_sys.caravans.assignments)
        self.assertEqual(len(keys), 15)
        self.assertEqual(set(daily.gu.state['markets']), keys)
        self.assertEqual(set(daily.teams.villages), keys)
        self.assertEqual(set(daily.missions.hall.villages), keys)
        for coord, tribes in daily.loc_sys.tiles_col.items():
            for tribe in tribes:
                market = tribe['market']
                with self.subTest(village=coord):
                    self.assertEqual(market.population.day, 35)
                    self.assertEqual(market.resident_gu.day, 35)
                    self.assertEqual(market.last_day, 35)
                    self.assertGreater(sum(market.resident_gu.consumed.values()), 0)
        self.assertTrue(all(record['last_day'] == 35 for record in daily.gu.state['markets'].values()))
        self.assertGreater(sum(sum(record['births'].values()) for record in daily.gu.state['markets'].values()), 0)
        self.assertGreater(sum(v['completed'] for v in daily.teams.villages.values()), 0)
        self.assertGreater(sum(r['departures'] for r in daily.loc_sys.caravans.routes.values()), 0)
        self.assertNotEqual(finished['tribes'], initial['tribes'])
        self.assertNotEqual(finished['gu']['markets'], initial['gu']['markets'])
        self.assertEqual(all_stones(daily).quantize(Decimal('0.000001')),
                         initial_stones.quantize(Decimal('0.000001')))


if __name__ == '__main__':
    unittest.main()
