"""Install this game's map dependencies locally, without administrator rights."""
from pathlib import Path
import subprocess
import sys

from runtime_dependencies import package_directory


def main():
    requirements = Path(__file__).resolve().parent / 'requirements.txt'
    target = package_directory()
    print(f'Python: {sys.executable}', flush=True)
    print(f'Installing game dependencies in {target}', flush=True)
    subprocess.check_call([sys.executable, '-m', 'pip', 'install', '--upgrade',
                           '--only-binary=:all:', '--target', str(target),
                           '-r', str(requirements)])
    print('Setup complete. Start main.py with this Python.', flush=True)


if __name__ == '__main__':
    main()
