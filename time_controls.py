"""Shared Paradox-style controls for the single simulation clock.

The controller never mutates the world itself. It submits bounded requests to
``SimulationTime`` and lets that engine finish each cooperative world step.
"""
import math
import time
import tkinter as tk
import weakref
from tkinter import ttk

from ui_bindings import bind_owned, unbind_owned


SPEED_RATES = (60, 300, 1800, 7200, 86400)
SPEED_LABELS = ('1 min/s', '5 min/s', '30 min/s', '2 h/s', '1 day/s')


class RealtimeController:
    """Convert monotonic wall time into requests without accumulating backlog."""

    POLL_MS = 50
    MAX_WALL_SLICE = .1

    def __init__(self, game, scheduler=None, clock=None):
        self.game = game
        self.scheduler = scheduler if scheduler is not None else game.root
        self.clock = clock if clock is not None else time.monotonic
        self.paused = True
        self.speed = 1
        self.pause_reason = ''
        self._closed = False
        self._job = None
        self._pending = False
        self._last_wall = self.clock()
        self._fraction = 0.0
        self._requested = 0
        self._request_start = 0

    @property
    def engine(self):
        return self.game.time_engine

    @property
    def rate(self):
        return SPEED_RATES[self.speed - 1]

    @property
    def status(self):
        if self.paused:
            if self.engine.busy:
                return 'Pausing after current step…'
            return 'Paused' + (': ' + self.pause_reason if self.pause_reason else '')
        return 'Running' + (' · world step' if self.engine.busy else '')

    def _changed(self):
        """UI subclass hook; model users can inspect state directly."""

    def _cancel_job(self):
        job, self._job = self._job, None
        if job is not None:
            try:
                self.scheduler.after_cancel(job)
            except tk.TclError:
                pass

    def _schedule(self):
        if not self._closed and not self.paused and self._job is None:
            self._job = self.scheduler.after(self.POLL_MS, self._heartbeat)

    def resume(self):
        if self._closed:
            return False
        if not self.paused:
            return True
        if self.engine.busy:
            return False
        guard = getattr(self.game,'time_run_block_reason',None)
        reason = guard() if guard is not None else None
        if reason:
            self.pause_reason = str(reason)
            self._changed()
            return False
        self.paused = False
        self.pause_reason = ''
        self._last_wall = self.clock()
        self._fraction = 0.0
        self._changed()
        self._schedule()
        return True

    def pause(self, reason=None):
        if self._closed:
            return False
        self.paused = True
        if reason is not None:
            self.pause_reason = str(reason)
        self._fraction = 0.0
        self._last_wall = self.clock()
        self._cancel_job()
        if self.engine.busy:
            self.engine.pause()
        self._changed()
        return True

    stop = pause

    def toggle(self):
        return self.resume() if self.paused else self.pause()

    def set_speed(self, speed):
        if isinstance(speed, bool) or not isinstance(speed, int) or speed not in range(1, 6):
            raise ValueError('Time speed must be an integer from 1 to 5.')
        if self._closed:
            return False
        self.speed = int(speed)
        # Time earned at the old rate cannot become a burst at the new rate.
        self._last_wall = self.clock()
        self._fraction = 0.0
        self._changed()
        return True

    def reset_paused(self):
        """Loaded sessions never inherit a running wall clock."""
        self.pause()
        self.pause_reason = ''
        self._changed()

    @staticmethod
    def _result_value(result, name, default=None):
        if isinstance(result, dict):
            return result.get(name, default)
        return getattr(result, name, default)

    def _completed(self, result=None, *args, **kwargs):
        self._pending = False
        # A long world update exerts backpressure instead of creating catch-up
        # work. No wall time spent settling that update is credited later.
        self._last_wall = self.clock()
        if self._closed:
            return
        reason = self._result_value(result, 'stop_reason')
        elapsed = self._result_value(result, 'elapsed', self.engine.now - self._request_start)
        requested = self._result_value(result, 'requested', self._requested)
        if reason:
            self.pause(str(reason))
        elif elapsed <= 0 or elapsed < requested:
            self.pause('Time advance interrupted')

    def _heartbeat(self):
        self._job = None
        if self._closed or self.paused:
            return
        now = self.clock()
        elapsed = now - self._last_wall
        self._last_wall = now
        if self._pending or self.engine.busy:
            self._schedule()
            return
        # A suspended computer or a delayed Tk callback must not advance months
        # when the user returns. Credit at most a tenth of a real second.
        elapsed = min(self.MAX_WALL_SLICE, max(0.0, elapsed))
        amount = self._fraction + elapsed * self.rate
        seconds = math.floor(amount + 1e-9)
        self._fraction = max(0.0, amount - seconds)
        if seconds:
            self._pending = True
            self._requested = seconds
            self._request_start = self.engine.now
            try:
                accepted = self.engine.request_advance(
                    seconds, mode='realtime', on_complete=self._completed)
            except Exception:
                self._pending = False
                self.pause('Time stopped after an error')
                raise
            if accepted is False:
                self._pending = False
                self.pause('Time is unavailable')
                return
        self._schedule()

    def shutdown(self):
        """Retire timers without interrupting an atomic world update."""
        if self._closed:
            return
        self.pause()
        self._closed = True
        self._cancel_job()

    close = shutdown


class TimeControls(RealtimeController):
    """Mount mirrored controls in any screen while sharing one controller."""

    UI_MS = 100
    KEY_SEQUENCES = ('<space>', '<Key-1>', '<Key-2>', '<Key-3>', '<Key-4>', '<Key-5>')
    # Shift, Control, Alt/Mod1 and the Windows/meta modifiers. Ignore Num Lock
    # and Caps Lock so their state does not disable the number shortcuts.
    MODIFIERS = 0x0001 | 0x0004 | 0x0008 | 0x0040 | 0x0080 | 0x20000
    INPUT_CLASSES = frozenset(('Entry', 'TEntry', 'Text', 'Spinbox', 'TSpinbox',
                               'TCombobox', 'Combobox'))

    def __init__(self, game, scheduler=None, clock=None):
        super().__init__(game, scheduler, clock)
        self._views = []
        self._ui_job = None
        self._last_render = -math.inf
        self._keys_bound = False
        self._speed_var = None
        self._key_tag = f'CultivationTime{id(self)}'
        self._key_commands = {}
        self._key_widgets = weakref.WeakSet()

    def bind_keys(self):
        if self._closed or self._keys_bound:
            return
        # A toplevel binding runs after Tk's button class binding. Put one
        # private tag first so Space cannot also activate a focused button.
        for sequence in self.KEY_SEQUENCES:
            self._key_commands[sequence] = self.scheduler.bind_class(
                self._key_tag, sequence, self._key)
        bind_owned(self, self.scheduler, '<Map>', self._mapped)
        self._keys_bound = True
        stack = [self.scheduler]
        while stack:
            widget = stack.pop()
            self._install_key_tag(widget)
            stack.extend(widget.winfo_children())

    def _install_key_tag(self, widget):
        try:
            tags = widget.bindtags()
            if self._key_tag not in tags:
                widget.bindtags((self._key_tag,) + tags)
            self._key_widgets.add(widget)
        except tk.TclError:
            pass

    def _mapped(self, event):
        if not self._closed:
            self._install_key_tag(event.widget)

    def _key(self, event):
        if self._closed or getattr(event, 'state', 0) & self.MODIFIERS:
            return None
        try:
            focused = self.scheduler.focus_get()
            if focused is None:
                focused = getattr(event, 'widget', None)
            if focused is not None and focused.winfo_class() in self.INPUT_CLASSES:
                return None
        except tk.TclError:
            return None
        keysym = getattr(event, 'keysym', '')
        if keysym in ('space', ' '):
            self.toggle()
            return 'break'
        if keysym in ('1', '2', '3', '4', '5'):
            self.set_speed(int(keysym))
            return 'break'
        return None

    def calendar_text(self):
        text = getattr(self.engine, 'calendar_text', None)
        if callable(text):
            text = text()
        if text is not None:
            return str(text)
        return (f'{self.game.day:02d}.{self.game.month:02d}.{self.game.year}  '
                f'{self.game.hour:02d}:{self.game.minute:02d}:{self.game.second:02d}')

    def mount(self, parent, compact=False):
        """Return a frame for the caller to pack or grid; create no windows."""
        if self._closed:
            raise RuntimeError('Cannot mount retired time controls.')
        if self._speed_var is None:
            self._speed_var = tk.IntVar(self.scheduler, value=self.speed)
        frame = ttk.Frame(parent, padding=(3, 2))
        frame._compact=compact
        calendar = ttk.Label(frame, width=23)
        if compact: calendar.grid(row=0,column=0,columnspan=6,sticky='w')
        else: calendar.pack(side='left', padx=(2, 5))
        play = ttk.Button(frame, width=14, command=self.toggle)
        if compact:
            play.configure(width=6);play.grid(row=1,column=0,padx=(0,4),sticky='w')
        else: play.pack(side='left', padx=2)
        buttons = []
        for speed in range(1, 6):
            button = ttk.Radiobutton(frame, text=str(speed), width=2,
                                     style='Toolbutton', variable=self._speed_var, value=speed,
                                     command=lambda value=speed: self.set_speed(value))
            if compact: button.grid(row=1,column=speed,padx=1)
            else: button.pack(side='left', padx=1)
            buttons.append(button)
        rate = ttk.Label(frame, width=12)
        if not compact: rate.pack(side='left', padx=4)
        status = ttk.Label(frame, width=1)
        if not compact: status.pack(side='left', fill='x', expand=True, padx=3)
        view = (frame, calendar, play, buttons, rate, status)
        self._views.append(view)
        def unmount(event):
            if event.widget is frame and view in self._views:
                self._views.remove(view)
                if not self._views:
                    self._cancel_ui_job()
        frame.bind('<Destroy>', unmount, add='+')
        self.bind_keys()
        self.refresh(force=True)
        self._schedule_ui()
        return frame

    def _changed(self):
        if self._speed_var is not None:
            self._speed_var.set(self.speed)
        self.refresh(force=True)

    def refresh(self, force=False):
        if self._closed:
            return
        now = self.clock()
        if not force and now - self._last_render < self.UI_MS / 1000 - 1e-9:
            return
        self._last_render = now
        for view in list(self._views):
            frame, calendar, play, buttons, rate, status = view
            try:
                if not frame.winfo_exists():
                    self._views.remove(view)
                    continue
                calendar.configure(text=self.calendar_text())
                play.configure(text=('▶ Play' if self.paused else 'Ⅱ Pause') if getattr(frame,'_compact',False)
                               else ('▶ Play [Space]' if self.paused else 'Ⅱ Pause [Space]'))
                play.state(['disabled'] if self.paused and self.engine.busy else ['!disabled'])
                for index, button in enumerate(buttons, 1):
                    button.state(['selected'] if self.speed == index else ['!selected'])
                rate.configure(text=SPEED_LABELS[self.speed - 1])
                status.configure(text=self.status)
            except tk.TclError:
                if view in self._views:
                    self._views.remove(view)

    def _schedule_ui(self):
        if self._views and not self._closed and self._ui_job is None:
            self._ui_job = self.scheduler.after(self.UI_MS, self._refresh_ui)

    def _refresh_ui(self):
        self._ui_job = None
        if self._closed:
            return
        self.refresh()
        self._schedule_ui()

    def _cancel_ui_job(self):
        job, self._ui_job = self._ui_job, None
        if job is not None:
            try:
                self.scheduler.after_cancel(job)
            except tk.TclError:
                pass

    def shutdown(self):
        if self._closed:
            return
        super().shutdown()
        self._cancel_ui_job()
        if self._keys_bound:
            unbind_owned(self, self.scheduler, '<Map>')
            for widget in list(self._key_widgets):
                try:
                    widget.bindtags(tuple(tag for tag in widget.bindtags() if tag != self._key_tag))
                except tk.TclError:
                    pass
            for sequence, command in self._key_commands.items():
                try:
                    self.scheduler.unbind_class(self._key_tag, sequence)
                    self.scheduler.deletecommand(command)
                except tk.TclError:
                    pass
        self._key_widgets.clear()
        self._key_commands.clear()
        self._keys_bound = False
        self._views.clear()

    close = shutdown
