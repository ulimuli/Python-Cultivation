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
        # Format 17 omits retired player fields and the unused Gu credit. These
        # schema-specific hashes supplement the unchanged feeding oracles and
        # the audit's identical before/after complete economic ledger.
        expected = {
            0:'ef8d1c82b3dddbfe396fcb7f3fc8162591f444c07fc29dc3ce16806d3b4832a9',
            1:'05ae4374cc61e25e27a506615a29f895cf38b6c9fe12d6d13bcb5ed4bc7e9205',
            2:'6976f862e8f282a77fd08b17f9ba23526f08ba8ddda25d77c9a5b1eaa0c4b90e',
            3:'c67ecc9d978f8626a6930d2857664851243746fe6e8b3a4ec9ddfac62b8ca1ec',
            9:'636a106eb6a2ca564044a14e545ffeb6d4793730876d1e93d2834e8d35e03a17',
            17:'24f95f5a64bb8fa5c53da97148b1296bfdab3b29894445cb45f9772718c2bb78',
            35:'90717854946d4628d3ca0caca222e994877368e9cf1aaad4e25060ba759b4ed2',
        }
        game = complete_world()
        self.assertEqual(getattr(game,'simulation_policy','daily'),'daily')
        for day,digest in expected.items():
            advance(game,day)
            historical=snapshot(game)
            self.assertEqual(historical['version'],18)
            historical['version']=17
            # Keep the original format-17 oracle unchanged. These optional
            # calendar fields carry no assets or behavior in this daily world.
            self.assertEqual(historical.pop('simulation_policy'),'daily')
            for tile in historical['tribes']:
                for tribe in tile['entries']:
                    market=tribe['market']
                    self.assertEqual(market['household_interval'],1)
                    self.assertEqual(market['household_pantry'],{})
                    for field in ('household_interval','household_pantry','household_last_trade','household_next_trade'):
                        del market[field]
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
