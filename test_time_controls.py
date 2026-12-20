"""Realtime controls use one clock, apply backpressure, and retire Tk jobs."""
from types import SimpleNamespace
import tkinter as tk
from tkinter import ttk
import unittest

from time_controls import RealtimeController, TimeControls, SPEED_RATES


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


class FakeScheduler:
    def __init__(self):
        self.jobs = {}
        self.next_id = 0

    def after(self, milliseconds, callback):
        self.next_id += 1
        self.jobs[self.next_id] = (milliseconds, callback)
        return self.next_id

    def after_cancel(self, job):
        self.jobs.pop(job, None)

    def fire(self):
        job = next(iter(self.jobs))
        _, callback = self.jobs.pop(job)
        callback()


class FakeEngine:
    def __init__(self):
        self.now = 0
        self.busy = False
        self.requests = []
        self.callback = None
        self.pauses = 0
        self.accept = True
        self.calendar_text = '01.01.103  00:00:00'

    def request_advance(self, seconds, *, mode, on_complete):
        self.requests.append((seconds, mode))
        if not self.accept:
            return False
        if self.busy:
            raise AssertionError('Concurrent time request')
        self.busy = True
        self.callback = on_complete
        return True

    def complete(self, elapsed=None, reason=None):
        requested = self.requests[-1][0]
        elapsed = requested if elapsed is None else elapsed
        self.now += elapsed
        self.busy = False
        callback, self.callback = self.callback, None
        callback(SimpleNamespace(requested=requested, elapsed=elapsed, stop_reason=reason))

    def pause(self):
        self.pauses += 1


class RealtimeControllerTests(unittest.TestCase):
    def setUp(self):
        self.scheduler = FakeScheduler()
        self.clock = FakeClock()
        self.engine = FakeEngine()
        self.game = SimpleNamespace(time_engine=self.engine, root=self.scheduler)
        self.controls = RealtimeController(self.game, clock=self.clock)

    def tick(self, seconds=.05):
        self.clock.advance(seconds)
        self.scheduler.fire()

    def test_default_and_reset_are_paused(self):
        self.assertTrue(self.controls.paused)
        self.assertEqual(self.controls.speed, 1)
        self.assertFalse(self.scheduler.jobs)
        self.controls.resume()
        self.controls.reset_paused()
        self.assertTrue(self.controls.paused)
        self.assertEqual(self.controls.pause_reason, '')
        self.assertFalse(self.scheduler.jobs)

    def test_all_speeds_submit_exact_rate_to_shared_engine(self):
        for speed, rate in enumerate(SPEED_RATES, 1):
            with self.subTest(speed=speed):
                self.controls.set_speed(speed)
                self.controls.resume()
                self.tick(.1)
                self.assertEqual(self.engine.requests[-1], (int(rate * .1), 'realtime'))
                self.engine.complete()
                self.controls.pause()

    def test_fractional_seconds_accumulate_without_rounding_loss(self):
        self.controls.resume()
        for _ in range(5):
            self.tick(.002)
        self.assertEqual(self.engine.requests, [])
        self.tick(.01)
        self.assertEqual(self.engine.requests, [(1, 'realtime')])
        self.engine.complete()

    def test_fraction_survives_completed_requests(self):
        self.controls.resume()
        for _ in range(20):
            self.tick(.025)
            self.engine.complete()
        self.assertEqual(self.engine.now, 30)

    def test_slow_world_step_drops_backlog_and_never_overlaps_requests(self):
        self.controls.set_speed(5)
        self.controls.resume()
        self.tick(.1)
        for _ in range(4):
            self.tick(30)
        self.assertEqual(len(self.engine.requests), 1)
        self.engine.complete()
        self.tick(.05)
        self.assertEqual(self.engine.requests[-1], (4320, 'realtime'))
        self.assertEqual(len(self.engine.requests), 2)

    def test_delayed_callback_caps_wall_time_credit(self):
        self.controls.resume()
        self.tick(600)
        self.assertEqual(self.engine.requests, [(6, 'realtime')])

    def test_pause_requests_safe_stop_and_prevents_new_work(self):
        self.controls.resume()
        self.tick()
        self.controls.pause()
        self.assertEqual(self.engine.pauses, 1)
        self.assertTrue(self.controls.paused)
        self.assertFalse(self.scheduler.jobs)
        self.assertFalse(self.controls.resume())
        self.engine.complete(reason='Paused')
        self.assertEqual(len(self.engine.requests), 1)
        self.assertTrue(self.controls.resume())

    def test_important_events_and_clipped_progress_auto_pause(self):
        for reason, elapsed in (('Gu needs feeding', None), ('Contract deadline', None),
                                ('Breakthrough ready', None), ('Arrived', None),
                                (None, 0), (None, 1)):
            with self.subTest(reason=reason, elapsed=elapsed):
                self.controls.resume()
                self.tick(.1)
                self.engine.complete(elapsed=elapsed, reason=reason)
                self.assertTrue(self.controls.paused)
                self.assertFalse(self.scheduler.jobs)
                if reason:
                    self.assertEqual(self.controls.pause_reason, reason)

    def test_speed_change_does_not_revalue_elapsed_time(self):
        self.controls.resume()
        self.clock.advance(10)
        self.controls.set_speed(5)
        self.tick(.05)
        self.assertEqual(self.engine.requests[-1][0], 4320)
        self.controls.pause()
        self.engine.complete()
        self.controls.set_speed(3)
        self.assertTrue(self.controls.paused)

    def test_rejected_request_pauses(self):
        self.engine.accept = False
        self.controls.resume()
        self.tick()
        self.assertTrue(self.controls.paused)
        self.assertFalse(self.scheduler.jobs)

    def test_failed_request_pauses_before_error_is_reported(self):
        def fail(*args, **kwargs):
            raise RuntimeError('World failure')
        self.engine.request_advance = fail
        self.controls.resume()
        with self.assertRaisesRegex(RuntimeError, 'World failure'):
            self.tick()
        self.assertTrue(self.controls.paused)
        self.assertFalse(self.scheduler.jobs)

    def test_invalid_speeds_and_backward_wall_clock(self):
        for speed in (0, 6, True, '2', 1.0, 1.5):
            with self.subTest(speed=speed), self.assertRaises(ValueError):
                self.controls.set_speed(speed)
        self.controls.resume()
        self.tick(-1)
        self.assertFalse(self.engine.requests)

    def test_shutdown_cancels_callbacks_and_ignores_late_completion(self):
        self.controls.resume()
        self.tick()
        self.controls.shutdown()
        self.controls.shutdown()
        self.engine.complete(reason='World event')
        self.assertTrue(self.controls.paused)
        self.assertFalse(self.scheduler.jobs)
        self.assertFalse(self.controls.resume())
        self.assertFalse(self.controls.set_speed(2))


class TimeControlsWidgetTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.engine = FakeEngine()
        self.clock = FakeClock()
        self.game = SimpleNamespace(time_engine=self.engine, root=self.root)
        self.controls = TimeControls(self.game, clock=self.clock)

    def tearDown(self):
        self.controls.shutdown()
        self.root.destroy()

    def event(self, keysym, state=0, widget=None):
        return SimpleNamespace(keysym=keysym, state=state, widget=widget or self.root)

    def test_mounted_views_mirror_model_and_calendar(self):
        first = self.controls.mount(self.root)
        second = self.controls.mount(self.root)
        first.pack(); second.pack()
        self.controls.set_speed(4)
        self.assertEqual(len(self.controls._views), 2)
        for frame, calendar, play, buttons, rate, status in self.controls._views:
            self.assertEqual(calendar.cget('text'), self.engine.calendar_text)
            self.assertTrue(buttons[3].instate(['selected']))
            self.assertTrue(buttons[0].instate(['!selected']))
            self.assertEqual(status.cget('text'), 'Paused')
        self.engine.calendar_text = '02.01.103  01:02:03'
        self.clock.advance(.1)
        self.controls.refresh()
        for view in self.controls._views:
            self.assertEqual(view[1].cget('text'), self.engine.calendar_text)
        first.destroy()
        self.assertEqual(len(self.controls._views), 1)
        second.destroy()
        self.assertEqual(self.controls._views, [])
        self.assertIsNone(self.controls._ui_job)

    def test_input_focus_and_modifiers_leave_shortcuts_for_widgets(self):
        self.controls.bind_keys()
        for widget in (tk.Entry(self.root), ttk.Entry(self.root), tk.Text(self.root),
                       tk.Spinbox(self.root), ttk.Combobox(self.root)):
            with self.subTest(widget=widget.winfo_class()):
                self.assertIsNone(self.controls._key(self.event('space', widget=widget)))
                self.assertIsNone(self.controls._key(self.event('5', widget=widget)))
                self.assertTrue(self.controls.paused)
                self.assertEqual(self.controls.speed, 1)
        for state in (0x0001, 0x0004, 0x0008, 0x0040, 0x0080, 0x20000):
            self.assertIsNone(self.controls._key(self.event('5', state)))
        self.assertEqual(self.controls.speed, 1)
        self.assertEqual(self.controls._key(self.event('5', 0x0002)), 'break')
        self.assertEqual(self.controls.speed, 5)
        self.assertEqual(self.controls._key(self.event('space')), 'break')
        self.assertFalse(self.controls.paused)

    def test_space_preempts_focused_button_class_bindings(self):
        self.controls.mount(self.root).pack()
        calls = []
        other = ttk.Button(self.root, text='Other action', command=lambda: calls.append(True))
        other.pack()
        self.root.deiconify()
        self.root.update()
        for widget in (self.controls._views[0][2], other):
            widget.focus_force()
            self.root.update()
            widget.event_generate('<KeyPress-space>')
            widget.event_generate('<KeyRelease-space>')
            self.assertFalse(self.controls.paused)
            widget.event_generate('<KeyPress-space>')
            self.assertTrue(self.controls.paused)
        self.assertEqual(calls, [])

    def test_shutdown_releases_only_its_bindings_and_all_timers(self):
        foreign = self.root.bind('<space>', lambda event: None, add='+')
        self.controls.mount(self.root)
        owned = list(self.controls._ui_bindings.values()) + list(self.controls._key_commands.values())
        self.controls.resume()
        self.controls.shutdown()
        self.assertEqual(self.controls._ui_bindings, {})
        self.assertIsNone(self.controls._job)
        self.assertIsNone(self.controls._ui_job)
        self.assertTrue(self.root.tk.call('info', 'commands', foreign))
        for ident in owned:
            self.assertFalse(self.root.tk.call('info', 'commands', ident))
        self.root.unbind('<space>', foreign)

    def test_periodic_rendering_is_limited_to_ten_per_second(self):
        self.controls.mount(self.root)
        self.engine.calendar_text = 'new clock'
        self.clock.advance(.05)
        self.controls.refresh()
        self.assertNotEqual(self.controls._views[0][1].cget('text'), 'new clock')
        self.clock.advance(.05)
        self.controls.refresh()
        self.assertEqual(self.controls._views[0][1].cget('text'), 'new clock')



if __name__ == '__main__':
    unittest.main()
