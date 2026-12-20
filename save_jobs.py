"""Serialize authorized disk writes across game sessions, independently of Tk."""
from concurrent.futures import ThreadPoolExecutor
from threading import Lock, current_thread, main_thread
from tkinter import TclError
import gc

_lock = Lock()
_executor = None
_tail = None
_retired_ui = []


def submit_save(path, snapshot, writer):
    global _executor, _tail
    with _lock:
        if _executor is None:
            _executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='save-writer')
        previous = _tail
        def write():
            if previous is not None:
                try:
                    previous.result()
                except Exception:
                    pass
            return writer(path, snapshot)
        _tail = _executor.submit(write)
        return _tail


def retain_ui_until_saved(future, owner):
    # Retired Tk sessions must not become garbage while writer allocations are
    # running: their variables must be disposed on the main thread.
    if future is not None and not future.done() and not any(
            old_future is future and old_owner is owner for old_future, old_owner in _retired_ui):
        _retired_ui.append((future, owner))
        # The old game may be replaced by a menu with no further save requests.
        # Release its large world and Tk variables on the UI thread as soon as
        # the authorized write finishes, rather than retaining it indefinitely.
        root = owner.root
        job = None
        destroyed = False
        def stop_when_destroyed(event):
            nonlocal destroyed, job
            if event.widget is not root: return
            destroyed = True
            if job is not None:
                try: root.after_cancel(job)
                except TclError: pass
                job = None
        binding = root.bind('<Destroy>',stop_when_destroyed,add='+')
        def release_when_done():
            nonlocal job
            job = None
            if destroyed: return
            if future.done():
                root.unbind('<Destroy>',binding)
                release_finished_ui()
                return
            try:
                if root.winfo_exists(): job = root.after(150,release_when_done)
            except TclError:
                pass  # A destroyed interpreter will dispose on app shutdown.
        try:
            job = root.after(150,release_when_done)
        except TclError:
            pass


def release_finished_ui():
    if current_thread() is not main_thread():
        raise RuntimeError('Retired UI sessions must be released on the main thread.')
    prior = len(_retired_ui)
    _retired_ui[:] = [(future, owner) for future, owner in _retired_ui if not future.done()]
    if len(_retired_ui) != prior:
        gc.collect()


def shutdown_saves():
    """Stop accepting jobs on this executor; complete every authorized write."""
    global _executor
    with _lock:
        executor, _executor = _executor, None
    if executor is not None:
        executor.shutdown(wait=False, cancel_futures=False)
