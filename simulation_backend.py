"""Prefer the current kernel while an older running game can retain its DLL."""
import os
import importlib
from pathlib import Path

native=None
if os.environ.get('CULTIVATION_PYTHON_KERNELS')!='1':
    from build_simulation_native import native_source_fingerprint
    expected=native_source_fingerprint(Path(__file__).parent)['sha256']
    for name in ('_simulation_monthly_native_'+expected[:10],'_simulation_native'):
        try:
            candidate=importlib.import_module(name)
            if getattr(candidate,'_source_hash',None)==expected:native=candidate;break
        except ImportError:pass
