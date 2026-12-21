"""Disk compaction preserves a validated world's identities and economy."""
import copy
import gzip
import json
import unittest
from unittest.mock import Mock,patch

from save_codec import (compact_chunks,decode_disk,SaveCodecError,FORMAT_MARKER,CODEC_VERSION,
                        MAX_ROWS)
from saves import capture,validate
from world_loading import build_new_game
from world_options import WorldOptions


class SaveCodecTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch('tkinter.Tk',side_effect=AssertionError('Codec test created Tk')):
            game = build_new_game('Codec',seed=184,options=WorldOptions(5,100,width=60,height=60))
        for field,value in (('map_mode','Terrain'),('map_goods','All goods'),('output','Saved life')):
            obj = Mock(); obj.get.return_value = value; setattr(game,field,obj)
        game.loc_sys.economy_time = 2*86400
        game.loc_sys.caravans.advance(2)
        cls.state = validate(capture(game))
        cls.canonical = json.dumps(cls.state,ensure_ascii=False,separators=(',',':')).encode()
        cls.compact = b''.join(compact_chunks(cls.state))

    def disk(self): return json.loads(self.compact)

    def test_world_round_trip_preserves_every_canonical_value(self):
        restored = decode_disk(self.disk())
        self.assertEqual(validate(restored),self.state)
        self.assertEqual(decode_disk(json.loads(gzip.decompress(gzip.compress(self.compact)))),self.state)
        self.assertLess(len(self.compact),len(self.canonical)*0.55)
        population = restored['tribes'][0]['entries'][0]['population']
        self.assertIsInstance(population['cohorts'][0],dict)
        self.assertNotIn(FORMAT_MARKER,restored)

    def test_old_canonical_json_is_returned_untouched(self):
        old = json.loads(self.canonical)
        self.assertIs(decode_disk(old),old)
        self.assertEqual(validate(old),self.state)

    def test_stream_does_not_mutate_or_materialize_a_village_roster(self):
        state = copy.deepcopy(self.state)
        entry = state['tribes'][0]['entries'][0]
        entry['population']['cohorts'] = [entry['population']['cohorts'][0]]*10_000
        import save_codec
        with patch('save_codec._pack',wraps=save_codec._pack) as pack:
            chunks = compact_chunks(state,chunk_size=1)
            self.assertTrue(next(chunks))
            self.assertEqual(pack.call_count,0)
            while pack.call_count == 0: next(chunks)
            self.assertEqual(pack.call_count,1)
            chunks.close()
        self.assertEqual(b''.join(compact_chunks(self.state)),self.compact)
        self.assertEqual(json.dumps(self.state,ensure_ascii=False,separators=(',',':')).encode(),self.canonical)

    def test_marker_and_symbols_are_strict(self):
        for change in (lambda d:d.update({FORMAT_MARKER:True}),
                       lambda d:d.update({FORMAT_MARKER:CODEC_VERSION+1}),
                       lambda d:d.update(extra='ignored'),
                       lambda d:d.pop('state'),
                       lambda d:d['symbols'].append(d['symbols'][0]),
                       lambda d:d['symbols'].__setitem__(0,False),
                       lambda d:d['state'].update(version=15),
                       lambda d:d['state'].update({FORMAT_MARKER:1})):
            with self.subTest(change=change):
                disk = self.disk(); change(disk)
                with self.assertRaises(SaveCodecError): decode_disk(disk)

    def test_malformed_cohort_and_gu_rows_cannot_drop_or_change_fields(self):
        for ledger,index,value in (('cohorts',1,True),('cohorts',3,-1),
                ('cohorts',3,True),('cohorts',5,6),('cohorts',6,1000),
                ('bands',2,3),('bands',5,0),('bands',9,0),('bands',8,-1)):
            with self.subTest(ledger=ledger,index=index,value=value):
                disk = self.disk(); entry = disk['state']['tribes'][0]['entries'][0]
                rows = entry['population'][ledger] if ledger == 'cohorts' else entry['market']['resident_gu'][ledger]
                rows[0][index] = value
                with self.assertRaises(SaveCodecError): decode_disk(disk)
        for change in (lambda rows:rows[0].append('extra'),lambda rows:rows.__setitem__(0,{})):
            disk = self.disk(); rows = disk['state']['tribes'][0]['entries'][0]['population']['cohorts']; change(rows)
            with self.assertRaises(SaveCodecError): decode_disk(disk)

    def test_bounds_are_checked_before_expanding_rows(self):
        disk = self.disk(); rows = disk['state']['tribes'][0]['entries'][0]['population']['cohorts']
        rows[:] = [rows[0]]*(MAX_ROWS+1)
        with self.assertRaises(SaveCodecError): decode_disk(disk)
        with patch('save_codec.MAX_TOTAL_ROWS',1),self.assertRaises(SaveCodecError): decode_disk(self.disk())
        with self.assertRaises(SaveCodecError): b''.join(compact_chunks(self.state,max_bytes=100))
        disk = self.disk(); checkpoints = []
        self.assertEqual(decode_disk(disk,checkpoint=lambda:checkpoints.append(1)),self.state)
        self.assertEqual(len(checkpoints),len(self.state['tribes']))


if __name__ == '__main__': unittest.main()
