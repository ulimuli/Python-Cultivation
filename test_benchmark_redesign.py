"""A fast but divergent/partial simulation must not pass the speedup gate."""
import contextlib
import copy
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from benchmark_redesign import (compare_results, fingerprint, first_difference, freeze_engine,
                               native_source_verification,year_target)
from build_simulation_native import native_source_fingerprint


def result(milliseconds=300):
    return dict(completed=True, options=dict(settlements=3000, density=100,
        world_size=64000, seed=184, days=1, skip_days=7), world=dict(residents=7_000_000_000),
        fingerprint=dict(sha256='source', files={'economy.py': 'hash'}),
        fingerprint_after=dict(sha256='source', files={'economy.py': 'hash'}),
        measurements=[dict(operation='prepare_world', wall_ms=300),
                      dict(operation='world_day_1', wall_ms=milliseconds),
                      dict(operation='world_skip_7_days', wall_ms=milliseconds*7)],
        checkpoints=[dict(day=0, state=dict(sha256='initial', records={'world': 'a'})),
                     dict(day=1, state=dict(sha256='final', records={'world': 'b'})),
                     dict(day=8, state=dict(sha256='skip', records={'world': 'c'}))])


class RedesignBenchmarkTests(unittest.TestCase):
    def test_under_ten_second_gate_requires_a_complete_large_world_year(self):
        options=dict(days=1,skip_days=359);world=dict(settlements=3000,residents=7_000_000_000)
        rows=[dict(operation='prepare_world',wall_ms=80000),dict(operation='world_day_1',wall_ms=200),
              dict(operation='world_skip_359_days',wall_ms=8800)]
        self.assertTrue(year_target(options,world,rows)['target_met'])
        for smaller in (dict(settlements=30,residents=7_000_000_000),dict(settlements=3000,residents=1000)):
            self.assertFalse(year_target(options,smaller,rows)['target_met'])
        self.assertFalse(year_target(dict(days=1,skip_days=7),world,rows)['target_met'])
        for elapsed in (9800,12000,float('nan'),float('inf')):
            invalid=copy.deepcopy(rows);invalid[-1]['wall_ms']=elapsed
            self.assertFalse(year_target(options,world,invalid)['target_met'])

    def test_stale_native_header_cannot_certify_speedup(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)
            (root/'simulation_native.cpp').write_text('// extension')
            (root/'native').mkdir()
            header=root/'native'/'kernel.h';header.write_text('// version one')
            native=SimpleNamespace(_source_hash=native_source_fingerprint(root)['sha256'])
            proof=native_source_verification(root,native)
            self.assertTrue(proof['matches'])
            header.write_text('// version two')
            stale=native_source_verification(root,native)
            self.assertFalse(stale['matches'])
            before,after=result(),result(1)
            after['backend']=dict(source_verification=stale)
            report=self.report(before,after)
            self.assertFalse(report['all_time_targets_met'])
            self.assertEqual(report['first_difference']['reason'],'native_source_mismatch')

    def test_compiler_and_benchmark_stamps_match_unicode_paths_and_ignore_outputs(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)
            (root/'simulation_native.cpp').write_text('// extension')
            (root/'native').mkdir()
            (root/'native'/'材料.h').write_text('// native source')
            native=SimpleNamespace(_source_hash=native_source_fingerprint(root)['sha256'])
            (root/'native_build').mkdir()
            (root/'native_build'/'source_stamp.h').write_text('// generated output')
            self.assertTrue(native_source_verification(root,native)['matches'])

    def test_historical_unstamped_native_results_remain_readable(self):
        self.assertEqual(native_source_verification(Path('missing-engine'),None),dict(available=False))
        self.assertEqual(native_source_verification(Path('missing-engine'),SimpleNamespace()),dict(available=False))

    def test_new_source_tree_cannot_reuse_unstamped_old_binary(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)
            (root/'simulation_native.cpp').write_text('// exports SIMULATION_SOURCE_HASH')
            proof=native_source_verification(root,SimpleNamespace())
            self.assertTrue(proof['required'])
            self.assertFalse(proof['available'])
            before,after=result(),result(1)
            after['backend']=dict(source_verification=proof)
            report=self.report(before,after)
            self.assertFalse(report['all_time_targets_met'])
            self.assertEqual(report['first_difference']['reason'],'missing_native_source_stamp')

    def test_frozen_engine_verifies_sources_native_files_and_excludes_player_saves(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);source=root/'source';source.mkdir()
            (source/'economy.py').write_text('value=1')
            (source/'native').mkdir();(source/'native'/'kernel.h').write_text('// exact')
            (source/'saves').mkdir();(source/'saves'/'settings.json').write_text('{}')
            (source/'saves'/'slot_1.json').write_text('private player save')
            manifest=freeze_engine(source,root/'snapshot')
            self.assertTrue(manifest['source_stable'])
            self.assertEqual(fingerprint(source),fingerprint(root/'snapshot'))
            self.assertTrue((root/'snapshot'/'saves'/'settings.json').exists())
            self.assertFalse((root/'snapshot'/'saves'/'slot_1.json').exists())
            with self.assertRaises(FileExistsError):
                freeze_engine(source,root/'snapshot')

    def test_concurrent_source_edit_rejects_snapshot(self):
        import shutil
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);source=root/'source';source.mkdir()
            file=source/'economy.py';file.write_text('value=1')
            original=shutil.copy2
            def edit_after_copy(*args):
                result=original(*args)
                file.write_text('value=2')
                return result
            with patch('benchmark_redesign.shutil.copy2',side_effect=edit_after_copy):
                with self.assertRaisesRegex(ValueError,'changed while being copied'):
                    freeze_engine(source,root/'snapshot')

    def report(self, before, after):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name, value in [('old', before), ('new', after)]:
                (root/f'{name}.json').write_text(json.dumps(value), encoding='utf-8')
            args = SimpleNamespace(baseline_result=root/'old.json',
                redesigned_result=root/'new.json', target=30, output=root/'report.json')
            with contextlib.redirect_stdout(io.StringIO()):
                compare_results(args)
            return json.loads(args.output.read_text(encoding='utf-8'))

    def test_fast_different_state_fails_thirty_times_gate(self):
        before = result(); after = result(1)
        after['checkpoints'][1]['state'] = dict(sha256='wrong', records={'world': 'different'})
        report = self.report(before, after)
        self.assertFalse(report['states_match'])
        self.assertFalse(report['all_time_targets_met'])
        self.assertEqual(report['first_difference']['day'], 1)
        self.assertEqual(report['first_difference']['records'], ['world'])

    def test_matching_state_and_thirty_times_faster_passes(self):
        report = self.report(result(), result(10))
        self.assertTrue(report['states_match'])
        self.assertTrue(report['all_time_targets_met'])
        self.assertEqual(report['speedups'][1]['speedup'], 30)
        # Startup is deliberately outside the time-advancement gate.
        self.assertFalse(report['speedups'][0]['target_met'])

    def test_matching_state_below_thirty_times_fails(self):
        report = self.report(result(), result(20))
        self.assertTrue(report['states_match'])
        self.assertFalse(report['all_time_targets_met'])

    def test_different_population_settings_cannot_claim_speedup(self):
        before = result(); after = result(1)
        after['options']['density'] = 1
        report = self.report(before, after)
        self.assertFalse(report['all_time_targets_met'])
        self.assertEqual(report['first_difference']['reason'], 'different_benchmark_options')

    def test_incomplete_run_cannot_claim_speedup(self):
        after = result(1); after['completed'] = False
        with self.assertRaisesRegex(ValueError, 'completed'):
            self.report(result(), after)

    def test_missing_or_different_day_checkpoint_is_detected(self):
        before = result(); after = copy.deepcopy(before)
        after['checkpoints'].pop()
        self.assertEqual(first_difference(before, after)['reason'], 'checkpoint_count')
        after = copy.deepcopy(before); after['checkpoints'][1]['day'] = 2
        self.assertEqual(first_difference(before, after)['reason'], 'checkpoint_day')

    def test_both_missing_skip_checkpoints_cannot_pass(self):
        before, after = result(), result(1)
        before['checkpoints'].pop(); after['checkpoints'].pop()
        report = self.report(before, after)
        self.assertFalse(report['all_time_targets_met'])
        self.assertEqual(report['first_difference']['reason'], 'checkpoint_day')

    def test_missing_source_provenance_cannot_pass(self):
        before, after = result(), result(1)
        after.pop('fingerprint_after')
        report = self.report(before, after)
        self.assertFalse(report['all_time_targets_met'])
        self.assertEqual(report['first_difference']['reason'], 'changed_or_missing_engine_provenance')

    def test_changed_source_provenance_cannot_pass(self):
        before, after = result(), result(1)
        after['fingerprint_after']['files']['economy.py'] = 'different'
        report = self.report(before, after)
        self.assertFalse(report['all_time_targets_met'])

    def test_mismatched_initial_population_cannot_pass(self):
        before, after = result(), result(1)
        after['world']['residents'] -= 1
        report = self.report(before, after)
        self.assertFalse(report['all_time_targets_met'])
        self.assertEqual(report['first_difference']['reason'], 'different_initial_world')

    def test_duplicate_or_missing_measurements_cannot_pass(self):
        before, after = result(), result(1)
        after['measurements'].append(after['measurements'][-1].copy())
        report = self.report(before, after)
        self.assertFalse(report['all_time_targets_met'])
        self.assertEqual(report['first_difference']['reason'], 'measurement_schedule')
        after = result(1)
        after['measurements'].pop()
        report = self.report(before, after)
        self.assertFalse(report['all_time_targets_met'])
        self.assertEqual(report['first_difference']['reason'], 'measurement_schedule')

    def test_nonpositive_or_nonfinite_timing_cannot_pass(self):
        for invalid in (0, -1, float('inf'), float('nan')):
            with self.subTest(invalid=invalid):
                before, after = result(), result(1)
                after['measurements'][1]['wall_ms'] = invalid
                report = self.report(before, after)
                self.assertFalse(report['all_time_targets_met'])
                self.assertEqual(report['first_difference']['reason'], 'invalid_timing')

    def test_native_headers_are_fingerprinted_without_reading_save_directories(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root/'native').mkdir()
            header = root/'native'/'roster.hpp'
            header.write_text('original', encoding='utf-8')
            (root/'performance_results').mkdir()
            (root/'performance_results'/'save.json').write_text('{}', encoding='utf-8')
            before = fingerprint(root)
            self.assertIn('native/roster.hpp', before['files'])
            self.assertNotIn('performance_results/save.json', before['files'])
            header.write_text('changed', encoding='utf-8')
            self.assertNotEqual(before['sha256'], fingerprint(root)['sha256'])


if __name__ == '__main__':
    unittest.main()
