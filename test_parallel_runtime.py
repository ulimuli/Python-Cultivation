"""The launcher only selects a verified, source-matched local runtime."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import parallel_runtime
from build_simulation_native import native_source_fingerprint


class ParallelRuntimeTests(unittest.TestCase):
    def test_source_edits_disable_an_outdated_local_native_environment(self):
        target=Path('native_build/test_tmp').resolve();target.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=target) as directory:
            root=Path(directory);script=root/'main.py';script.write_text('# game')
            source=root/'simulation_native.cpp';source.write_text('// original')
            env=root/'native_build/parallel-env';executable=env/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
            executable.parent.mkdir(parents=True);executable.touch();(env/'game-runtime.ready').touch()
            fingerprint=native_source_fingerprint(root)['sha256'][:10]
            (root/('_simulation_monthly_native_'+fingerprint+'.cp314t-win_amd64.pyd')).touch()
            with patch.object(parallel_runtime,'__file__',str(root/'parallel_runtime.py')), \
                 patch.object(parallel_runtime.sys,'_is_gil_enabled',return_value=True), \
                 patch.object(parallel_runtime.os,'execv') as execute,patch.dict(os.environ,{'CULTIVATION_PARALLEL_RUNTIME':'1'}):
                parallel_runtime.maybe_relaunch(script)
                execute.assert_called_once();self.assertEqual(execute.call_args.args[0],str(executable))
                execute.reset_mock();source.write_text('// edited')
                parallel_runtime.maybe_relaunch(script);execute.assert_not_called()

    def test_explicit_opt_out_does_not_replace_the_interpreter(self):
        with patch.dict(os.environ,{'CULTIVATION_PARALLEL_RUNTIME':'0'}),patch.object(parallel_runtime.os,'execv') as execute:
            parallel_runtime.maybe_relaunch('main.py');execute.assert_not_called()


if __name__=='__main__':unittest.main()
