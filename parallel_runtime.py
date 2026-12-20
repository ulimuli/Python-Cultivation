"""Launch the installed project-local parallel runtime, without global changes."""
from pathlib import Path
import os
import sys


def maybe_relaunch(script):
    if os.environ.get('CULTIVATION_PARALLEL_RUNTIME')=='0':return
    if callable(getattr(sys,'_is_gil_enabled',None)) and not sys._is_gil_enabled():return
    root=Path(__file__).resolve().parent
    environment=root/'native_build'/'parallel-env'
    executable=environment/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
    if not executable.is_file() or not (environment/'game-runtime.ready').is_file():return
    from build_simulation_native import native_source_fingerprint
    source_hash=native_source_fingerprint(root)['sha256'][:10]
    if not any('314t' in path.name for path in root.glob('_simulation_monthly_native_'+source_hash+'.*')):return
    os.execv(str(executable),[str(executable),str(Path(script).resolve()),*sys.argv[1:]])
