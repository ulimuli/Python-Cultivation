"""Renderer setup works without relying on a user's Python site packages."""
from pathlib import Path
import sys
import sysconfig
import tempfile
import unittest
from unittest.mock import patch

import runtime_dependencies as runtime


class RuntimeDependencyTests(unittest.TestCase):
    def test_local_packages_are_scoped_to_the_running_python_and_platform(self):
        expected = (Path(runtime.__file__).resolve().parent / '.runtime' /
                    (f'{sys.implementation.cache_tag}-{sysconfig.get_platform()}'+
                     ('-free-threaded' if sysconfig.get_config_var('Py_GIL_DISABLED') else '')))
        self.assertEqual(runtime.package_directory(), expected)
        self.assertTrue(runtime.package_directory().is_absolute())

    def test_missing_local_directory_still_accepts_available_system_packages(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / 'not-installed'
            original_path = list(sys.path)
            with patch.object(runtime, 'package_directory', return_value=missing), \
                    patch.object(runtime, 'import_module') as load, \
                    patch.object(sys, 'path', original_path.copy()):
                runtime.ensure_renderer()
                self.assertEqual([call.args[0] for call in load.call_args_list],
                                 ['numpy', 'PIL.Image', 'PIL.ImageTk'])
                self.assertEqual(sys.path, original_path)
            self.assertFalse(missing.exists())

    def test_local_directory_is_available_before_import_and_is_added_once(self):
        with tempfile.TemporaryDirectory() as directory:
            local = Path(directory)
            imports = []
            def load(name):
                self.assertEqual(sys.path[0], str(local))
                imports.append(name)
            with patch.object(runtime, 'package_directory', return_value=local), \
                    patch.object(runtime, 'import_module', side_effect=load), \
                    patch.object(sys, 'path', list(sys.path)):
                runtime.ensure_renderer()
                runtime.ensure_renderer()
                self.assertEqual(sys.path.count(str(local)), 1)
                self.assertEqual(imports,
                                 ['numpy', 'PIL.Image', 'PIL.ImageTk'] * 2)

    def test_numpy_failure_identifies_the_running_interpreter_and_repair_script(self):
        original = ModuleNotFoundError("No module named 'numpy'")
        self.assert_helpful_error(original, failing_module='numpy')

    def test_pillow_failure_reports_the_actual_dependency_error(self):
        original = ModuleNotFoundError("No module named 'PIL.Image'")
        self.assert_helpful_error(original, failing_module='PIL.Image')

    def test_missing_tk_bridge_is_detected_before_a_map_is_created(self):
        original = ImportError('PIL.ImageTk requires the _imagingtk module')
        self.assert_helpful_error(original, failing_module='PIL.ImageTk')

    def test_broken_native_package_reports_dll_failure_with_repair_instructions(self):
        original = OSError('The specified NumPy DLL could not be loaded')
        self.assert_helpful_error(original, failing_module='numpy')

    def assert_helpful_error(self, original, *, failing_module):
        def load(name):
            if name == failing_module:
                raise original
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / 'not-installed'
            with patch.object(runtime, 'package_directory', return_value=missing), \
                    patch.object(runtime, 'import_module', side_effect=load):
                with self.assertRaises(runtime.RendererUnavailable) as raised:
                    runtime.ensure_renderer()
        message = str(raised.exception)
        self.assertIn(str(original), message)
        self.assertIn(sys.executable, message)
        self.assertIn(str(Path(runtime.__file__).resolve().with_name('setup_game.py')),
                      message)


if __name__ == '__main__':
    unittest.main()
