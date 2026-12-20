"""Build the isolated roster correctness/benchmark extension."""
from pathlib import Path
import os
import subprocess
import sys
import sysconfig


def main():
    root = Path(__file__).resolve().parent
    build = root/'probe_build'
    build.mkdir(exist_ok=True)
    output = root/('_roster_probe'+sysconfig.get_config_var('EXT_SUFFIX'))
    if sys.platform == 'win32':
        vswhere = Path(os.environ.get('ProgramFiles(x86)',r'C:\Program Files (x86)'))/'Microsoft Visual Studio/Installer/vswhere.exe'
        installed = subprocess.check_output([str(vswhere),'-latest','-products','*',
            '-requires','Microsoft.VisualStudio.Component.VC.Tools.x86.x64','-property','installationPath'],text=True).strip()
        environment = Path(installed)/'VC/Auxiliary/Build/vcvars64.bat'
        arguments = ['cl','/nologo','/O2','/LD','/EHsc','/std:c++17','/I'+sysconfig.get_path('include'),
            str(root/'roster_probe.cpp'),'/Fo'+str(build/'roster_probe.obj'),'/link',
            '/LIBPATH:'+str(Path(sys.base_prefix)/'libs'),'/OUT:'+str(output),
            '/IMPLIB:'+str(build/'roster_probe.lib')]
        batch = build/'compile.cmd'
        batch.write_text('@echo off\ncall '+subprocess.list2cmdline([str(environment)])+
            ' >nul\nif errorlevel 1 exit /b %errorlevel%\n'+subprocess.list2cmdline(arguments)+
            '\nexit /b %errorlevel%\n',encoding='utf-8')
        subprocess.run([os.environ.get('COMSPEC','cmd.exe'),'/d','/c',str(batch)],cwd=build,check=True)
    else:
        arguments = ['c++','-O3','-shared','-std=c++17','-fPIC','-I'+sysconfig.get_path('include'),
                     str(root/'roster_probe.cpp'),'-o',str(output)]
        if sys.platform == 'darwin': arguments += ['-undefined','dynamic_lookup']
        subprocess.run(arguments,check=True)
    print(output)


if __name__ == '__main__': main()
