"""Build optional exact simulation kernels using an installed C++ compiler.

Windows: python build_simulation_native.py (Visual Studio C++ Build Tools).
The game always retains its arbitrary-precision Python implementation.
"""
from pathlib import Path
import hashlib
import json
import os
import shutil
import subprocess
import sys
import sysconfig


def native_source_fingerprint(root):
    """Hash the exact named C++ inputs stamped into the compiled extension."""
    root = Path(root).resolve()
    paths = [root/'simulation_native.cpp']
    if (root/'native').is_dir():
        paths.extend((root/'native').rglob('*.h'))
    files = {path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
             for path in sorted(paths)}
    encoded = json.dumps(files, sort_keys=True, separators=(',', ':'), ensure_ascii=False,
                         allow_nan=False).encode('utf-8')
    return dict(sha256=hashlib.sha256(encoded).hexdigest(), files=files)


def write_manifest(path, value):
    temporary = path.with_suffix('.json.tmp')
    temporary.write_text(json.dumps(value, indent=2)+'\n', encoding='utf-8')
    os.replace(temporary, path)


def main():
    root = Path(__file__).resolve().parent
    build = root / 'native_build'
    build.mkdir(exist_ok=True)
    module_name=os.environ.get('CULTIVATION_NATIVE_MODULE','_simulation_monthly_native')
    if not module_name.isidentifier():raise SystemExit('Invalid native module name.')
    if module_name.startswith('_simulation_monthly_native'):
        module_name+='_'+native_source_fingerprint(root)['sha256'][:10]
        build=build/(module_name+('_free_threaded' if sysconfig.get_config_var('Py_GIL_DISABLED') else ''));build.mkdir(exist_ok=True)
    output = root / (module_name + sysconfig.get_config_var('EXT_SUFFIX'))
    source = root / 'simulation_native.cpp'
    before = native_source_fingerprint(root)
    stamp = build/'source_stamp.h'
    stamp.write_text('#define SIMULATION_SOURCE_HASH "'+before['sha256']+'"\n'+
        '#define SIMULATION_MODULE_NAME "'+module_name+'"\n'+
        '#define PyInit__simulation_native PyInit_'+module_name+'\n',encoding='ascii')
    if sys.platform == 'win32':
        program_files = os.environ.get('ProgramFiles(x86)', r'C:\Program Files (x86)')
        vswhere = Path(program_files) / 'Microsoft Visual Studio/Installer/vswhere.exe'
        if not vswhere.exists():
            raise SystemExit('Install Visual Studio C++ Build Tools, or use the Python kernels.')
        installed = subprocess.check_output([str(vswhere), '-latest', '-products', '*',
            '-requires', 'Microsoft.VisualStudio.Component.VC.Tools.x86.x64',
            '-property', 'installationPath'], text=True).strip()
        environment = Path(installed) / 'VC/Auxiliary/Build/vcvars64.bat'
        if not installed or not environment.exists():
            raise SystemExit('No installed x64 Visual Studio C++ toolchain was found.')
        arguments = ['cl', '/nologo', '/O2', '/LD', '/EHsc', '/std:c++17',
            '/I' + sysconfig.get_path('include'), '/FI' + str(stamp), str(source),
            '/Fo' + str(build / 'simulation_native.obj'), '/link',
            '/LIBPATH:' + str(Path(sys.base_prefix) / 'libs'), '/OUT:' + str(output),
            '/IMPLIB:' + str(build / 'simulation_native.lib')]
        if sysconfig.get_config_var('Py_GIL_DISABLED'):arguments.insert(1,'/DPy_GIL_DISABLED=1')
        batch = build / 'compile.cmd'
        batch.write_text('@echo off\ncall ' + subprocess.list2cmdline([str(environment)]) +
            ' >nul\nif errorlevel 1 exit /b %errorlevel%\n' + subprocess.list2cmdline(arguments) +
            '\nexit /b %errorlevel%\n', encoding='utf-8')
        subprocess.run([os.environ.get('COMSPEC', 'cmd.exe'), '/d', '/c', str(batch)],
                       cwd=build, check=True)
    else:
        compiler = shutil.which('c++')
        if not compiler:
            raise SystemExit('Install a C++ compiler, or use the Python kernels.')
        arguments = [compiler, '-O3', '-shared', '-std=c++17', '-fPIC',
                     '-I' + sysconfig.get_path('include'), '-include', str(stamp),
                     str(source), '-o', str(output)]
        if sys.platform == 'darwin': arguments += ['-undefined', 'dynamic_lookup']
        subprocess.run(arguments, check=True)
    after = native_source_fingerprint(root)
    manifest = dict(format_version=1, python=sys.version, cache_tag=sys.implementation.cache_tag,
                    extension_suffix=sysconfig.get_config_var('EXT_SUFFIX'),
                    source_before=before, source_after=after, source_stable=before==after,
                    binary=str(output), binary_sha256=hashlib.sha256(output.read_bytes()).hexdigest())
    write_manifest(build/'build_manifest.json', manifest)
    if before != after:
        raise SystemExit('Native sources changed during compilation. Rebuild before benchmarking this extension.')
    print(output)


if __name__ == '__main__':
    main()
