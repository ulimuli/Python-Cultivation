"""Install an isolated multicore runtime and build this game's exact kernels."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import re


def main():
    root=Path(__file__).resolve().parent;build=root/'native_build';build.mkdir(exist_ok=True)
    uv=shutil.which('uv')
    if not uv:raise SystemExit('Install uv first, then rerun: python setup_parallel.py')
    runtimes=build/'python-free-threaded';environment=build/'parallel-env'
    subprocess.run([uv,'python','install','3.14t','--install-dir',str(runtimes),'--no-bin','--no-registry'],check=True)
    candidates=list(runtimes.glob('cpython-3.14.*+freethreaded-*/python.exe')) if os.name=='nt' else list(runtimes.glob('cpython-3.14.*+freethreaded-*/bin/python3.14t'))
    candidates.sort(key=lambda path:tuple(map(int,re.search(r'cpython-(\d+)\.(\d+)\.(\d+)',str(path)).groups())))
    if not candidates:raise SystemExit('The downloaded free-threaded runtime was not found.')
    python=environment/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
    if not python.is_file():subprocess.run([uv,'venv',str(environment),'--python',str(candidates[-1])],check=True)
    subprocess.run([uv,'pip','install','--python',str(python),'-r',str(root/'requirements.txt')],check=True)
    env=dict(os.environ,CULTIVATION_NATIVE_MODULE='_simulation_monthly_native')
    subprocess.run([str(python),str(root/'build_simulation_native.py')],cwd=root,env=env,check=True)
    subprocess.run([str(python),'-c','import economy,sys;from runtime_dependencies import ensure_renderer;ensure_renderer();assert economy._native is not None;assert not sys._is_gil_enabled()'],cwd=root,check=True)
    (environment/'game-runtime.ready').write_text('Project-local free-threaded runtime and matching native kernels.\n',encoding='utf-8')
    print('Parallel runtime ready. Start main.py normally; it selects this environment automatically.')


if __name__=='__main__':main()
