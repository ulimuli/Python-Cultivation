import copy
import employment
from concurrent.futures import CancelledError
import gzip
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from caravans import CaravanNetwork
from chunk_world import ChunkTerrain
from gu import GuNetwork
from location import Loc_sys
from main import Game
from Map import Map
from map_modes import WorldEconomy
from missions import ClanMissions
from saves import capture, read_save, restore_world, SaveError, validate, write_save
from teams import TeamNetwork


def headless_game(chunked=True):
    """Exercise the real population, Gu and trade ledgers without opening Tk."""
    game = Game()
    local = Loc_sys.__new__(Loc_sys)
    game.loc_sys = local
    for key, value in dict(renting=None, ctr=0, working=None, ct=0, fmw=None,
                           ttt=0, ch_plc=None, ch_col='', cur_plc='', cur_col='',
                           place='Settlement', place_nr=2, trv_r_time=0,
                           economy_time=0, primeval_stones=10, employment=employment.initial()).items():
        setattr(local, key, value)
    local.game = game
    local.tiles_col = {}
    local.collection_traits = ['welcomes_outsiders', 'values_strength',
                               'values_wealth', 'values_bloodline', 'trade_neutral']
    game.current_map = Map()
    if chunked:
        terrain = ChunkTerrain(143, 64, 64, settlements=5)
        home = terrain.start_position
        terrain[home[0]][home[1]] = '2'
    else:
        terrain = [['0'] * 64 for _ in range(64)]
        for row in (0, 63):
            terrain[row] = ['3'] * 64
        for row in range(64):
            terrain[row][0] = terrain[row][63] = '3'
        for row, col in ((10, 10), (10, 20), (30, 30), (40, 40), (50, 50)):
            terrain[row][col] = '2'
        home = (10, 10)
    game.current_map.terrain = terrain
    game.current_map.player_pos = home
    game.cur_loc = home
    game.loc_nr = 2
    game.place = 'Settlement'
    local.current_map = game.current_map
    local.place_coord = home
    local.world_economy = WorldEconomy(143, 7 if chunked else 4)
    local.world_economy.attach(terrain)
    local.caravans = CaravanNetwork(local)
    game.gu = GuNetwork(game)
    game.teams = TeamNetwork(game)
    game.missions = ClanMissions(game)
    game.map_mode = SimpleNamespace(get=lambda: 'Regions')
    game.map_goods = SimpleNamespace(get=lambda: 'All goods')
    game.output = SimpleNamespace(get=lambda *args: '')
    local.caravans.bootstrap()
    return game


class ChunkSaveTests(unittest.TestCase):
    def test_descriptor_capture_validate_restore_preserves_all_world_ledgers(self):
        game = headless_game()
        terrain = game.current_map.terrain
        with patch.object(ChunkTerrain, '__iter__', side_effect=AssertionError('whole world iteration')):
            data = capture(game)
            self.assertEqual(data['world_generation'], 7)
            from saves import SAVE_VERSION
            self.assertEqual(data['version'], SAVE_VERSION)
            self.assertEqual(data['terrain'], terrain.descriptor())
            self.assertEqual(validate(data), data)
            other = headless_game()
            other.loc_sys.tiles_col.clear()
            restore_world(other, data)
            self.assertTrue(other.current_map.terrain.is_chunked)
            self.assertEqual(other.current_map.terrain.descriptor(), data['terrain'])
            restored = capture(other)
        for key in ('terrain', 'position', 'economy_seed', 'world_generation',
                    'travel_version', 'tribes', 'gu', 'teams', 'caravans', 'missions'):
            self.assertEqual(restored[key], data[key], key)

    def test_compressed_real_world_disk_roundtrip_and_plain_json_compatibility(self):
        data = capture(headless_game())
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as directory:
            compressed = Path(directory) / 'world.json'
            write_save(compressed, data)
            self.assertEqual(compressed.read_bytes()[:2], b'\x1f\x8b')
            self.assertEqual(read_save(compressed), data)
            from save_codec import decode_disk
            self.assertEqual(decode_disk(json.loads(gzip.decompress(compressed.read_bytes()))), data)
            legacy_gzip = Path(directory) / 'old-compressed-world.json'
            legacy_gzip.write_bytes(gzip.compress(json.dumps(data).encode()))
            self.assertEqual(read_save(legacy_gzip), data)
            plain = Path(directory) / 'old-world.json'
            old = capture(headless_game(False))
            plain.write_text(json.dumps(old), encoding='utf-8')
            self.assertEqual(read_save(plain), old)
            old['log'] = 'An ordinary clan trade ledger entry.\n' * 30000
            large_dense = Path(directory) / 'large-old-world.json'
            write_save(large_dense, old)
            self.assertEqual(large_dense.read_bytes()[:2], b'\x1f\x8b')
            self.assertEqual(read_save(large_dense), old)

    def test_invalid_descriptor_and_world_coordinates_are_rejected(self):
        data = capture(headless_game())
        changes = (lambda d: d['terrain'].update(width=0),
                   lambda d: d['terrain'].update(seed=999),
                   lambda d: d['terrain'].update(version=True),
                   lambda d: d['terrain'].update(generation=6),
                   lambda d: d.update(position=[64, 10]),
                   lambda d: d['terrain']['settlements'].append(d['terrain']['settlements'][0]),
                   lambda d: d['terrain']['overrides'].append([2, 2, '2']),
                   lambda d: d['tribes'].pop())
        for change in changes:
            with self.subTest(change=change):
                damaged = copy.deepcopy(data)
                change(damaged)
                with self.assertRaises(SaveError):
                    validate(damaged)

    def test_gzip_decoded_limit_stops_bomb_before_validation(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as directory:
            path = Path(directory) / 'oversized.json'
            path.write_bytes(gzip.compress(b' ' * 8192))
            with patch('saves.MAX_DECODED_SAVE_BYTES', 4096), patch('saves.validate') as checker:
                with self.assertRaisesRegex(SaveError, 'Decoded save'):
                    read_save(path)
            checker.assert_not_called()
            with patch('saves.MAX_SAVE_BYTES', 8), patch('saves.validate') as checker:
                with self.assertRaisesRegex(SaveError, 'too large'):
                    read_save(path)
            checker.assert_not_called()

    def test_cancelled_load_stops_during_stream_decode(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as directory:
            path = Path(directory) / 'cancelled.json'
            path.write_bytes(gzip.compress(b' ' * 900000))
            calls = 0
            def checkpoint():
                nonlocal calls
                calls += 1
                if calls == 3:
                    raise CancelledError()
            with patch('saves.json.loads') as parser:
                with self.assertRaises(CancelledError):
                    read_save(path, checkpoint=checkpoint)
            parser.assert_not_called()

    def test_cancelled_validation_stops_before_remaining_ledgers(self):
        data = capture(headless_game())
        previous = copy.deepcopy(data)
        calls = 0
        def checkpoint():
            nonlocal calls
            calls += 1
            if calls == 4:
                raise CancelledError()
        with patch('world_state.validate_ledgers') as checker:
            with self.assertRaises(CancelledError):
                validate(data, checkpoint=checkpoint)
        checker.assert_not_called()
        self.assertEqual(data, previous)

    def test_atomic_failure_and_size_limit_leave_previous_compressed_save_intact(self):
        data = capture(headless_game())
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as directory:
            path = Path(directory) / 'world.json'
            write_save(path, data)
            previous = path.read_bytes()
            with patch('saves.os.replace', side_effect=OSError('disk failure')):
                with self.assertRaises(OSError):
                    write_save(path, data)
            self.assertEqual(path.read_bytes(), previous)
            with patch('saves.MAX_SAVE_BYTES', 16):
                with self.assertRaises(SaveError):
                    write_save(path, data)
            self.assertEqual(path.read_bytes(), previous)
            with patch('saves.MAX_DECODED_SAVE_BYTES', 16):
                with self.assertRaises(SaveError):
                    write_save(path, data)
            self.assertEqual(path.read_bytes(), previous)
            self.assertEqual(list(Path(directory).glob('*.tmp')), [])

    def test_truncated_gzip_is_reported_as_save_error(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as directory:
            path = Path(directory) / 'broken.json'
            path.write_bytes(gzip.compress(b'{}')[:-5])
            with self.assertRaises(SaveError):
                read_save(path)


if __name__ == '__main__':
    unittest.main()
