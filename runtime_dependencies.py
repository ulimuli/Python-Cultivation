"""Find the map renderer's dependencies for this project's Python runtime."""
from importlib import import_module
from pathlib import Path
import sys
import sysconfig


class RendererUnavailable(RuntimeError):
    """The current interpreter cannot load a required map library."""


def package_directory():
    # Native wheels must never be shared between Python versions/architectures.
    tag = f'{sys.implementation.cache_tag}-{sysconfig.get_platform()}'
    if sysconfig.get_config_var('Py_GIL_DISABLED'):tag+='-free-threaded'
    return Path(__file__).resolve().parent / '.runtime' / tag


def ensure_renderer():
    """Prefer project-local wheels; normal installed packages also work.

    This performs no installation or network access. A local package directory
    makes editor launches independent of user-site or global Python settings.
    """
    directory = package_directory()
    if directory.is_dir() and str(directory) not in sys.path:
        sys.path.insert(0, str(directory))
    try:
        for module in ('numpy', 'PIL.Image', 'PIL.ImageTk'):
            import_module(module)
    except (ImportError, OSError) as exc:
        setup = Path(__file__).resolve().parent / 'setup_game.py'
        command = f'& "{sys.executable}" "{setup}"' if sys.platform == 'win32' else f'"{sys.executable}" "{setup}"'
        raise RendererUnavailable(
            'The letter maps need NumPy and Pillow, but this Python cannot load them.\n\n'
            f'Python: {sys.executable}\nError: {exc}\n\n'
            'Install the project dependencies using this command, then restart the game:\n'
            f'{command}'
        ) from exc
