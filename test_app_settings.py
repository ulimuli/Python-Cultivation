"""Preferences persist independently of save slots and survive failed writes."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app_settings import AppSettings, load_settings, save_settings
from world_options import WorldOptions


class AppSettingsTests(unittest.TestCase):
    def test_roundtrip_and_missing_file(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as directory:
            path=Path(directory)/'saves'/'settings.json'
            self.assertEqual(load_settings(path),(AppSettings(),''))
            custom=AppSettings(WorldOptions(100,1000,32000,64000),0,20,'Fast')
            save_settings(path,custom)
            self.assertEqual(load_settings(path),(custom,''))
            self.assertEqual(custom.preview_limit,12000)

    def test_invalid_or_future_options_fall_back_without_replacing_the_file(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as directory:
            path=Path(directory)/'settings.json'
            for contents in ('{bad', '{"version":2}', 'x'*16385, '\udcff'):
                original=contents.encode('utf-8',errors='surrogateescape')
                path.write_bytes(original)
                settings,notice=load_settings(path)
                self.assertEqual(settings,AppSettings())
                self.assertIn('using defaults',notice)
                self.assertEqual(path.read_bytes(),original)

    def test_failed_replace_preserves_previous_preferences_and_removes_temporary_file(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as directory:
            path=Path(directory)/'settings.json'
            save_settings(path,AppSettings())
            previous=path.read_bytes()
            with patch('app_settings.os.replace',side_effect=PermissionError('Cannot write options')):
                with self.assertRaises(PermissionError): save_settings(path,AppSettings(seed=12))
            self.assertEqual(path.read_bytes(),previous)
            self.assertEqual(list(path.parent.glob('.options-*.tmp')),[])

    def test_preferences_reject_values_the_generator_or_renderer_cannot_use(self):
        for values in ({'seed':True},{'seed':-1},{'seed':2**63},{'map_font_size':5},
                       {'map_font_size':33},{'map_font_size':12.0},{'map_detail':'Unknown'},
                       {'map_detail':[]},{'world':{}}):
            with self.subTest(values=values),self.assertRaises(ValueError): AppSettings(**values)
        with self.assertRaises(ValueError): WorldOptions(settlements=10001)
        state=AppSettings().to_state(); state['version']=True
        with self.assertRaises(ValueError): AppSettings.from_state(state)


if __name__=='__main__': unittest.main()
