"""Graphical aperture integration: real overlays, readable controls and bounded work."""
from dataclasses import replace
import gc
import time
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import patch

from character import APPEARANCE, make_character
from world_loading import build_new_game
from world_options import WorldOptions


def descendants(widget):
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)


class _UnreadGu(dict):
    """A renderer cannot accidentally walk thousands of owned Gu."""
    def __iter__(self):
        raise AssertionError('Aperture rendering enumerated the Gu inventory')

    items = values = __iter__


class AperturePanelTests(unittest.TestCase):
    def setUp(self):
        gc.collect()
        self.game = build_new_game('Aperture UI', seed=184,
                                   options=WorldOptions(15,1,60,60))
        self.game.window(False, prepared=True)
        self.root = self.game.root
        self.root.state('normal')
        self.root.geometry('1280x800')
        self.errors = []
        self.root.report_callback_exception = lambda *args:self.errors.append(args)
        self.game.academy['status'] = 'Legacy'
        self.game.aperture.update(awakened=True, essence=28.0)
        self.game.character = make_character('River',15,'Woman',
            {key:values[0] for key,values in APPEARANCE.items()},'Mortal family',aptitude=44)
        self.game.gu.state['enriched'] = 0.0
        self.game.close_overlay()
        self.pump()

    def tearDown(self):
        self.game.close_time_jobs()
        self.game.close_save_jobs()
        self.game.close_map_render()
        self.root.destroy()
        self.game = self.root = None
        gc.collect()
        self.assertEqual(self.errors, [])

    def pump(self, seconds=.12):
        end = time.monotonic()+seconds
        while time.monotonic() < end:
            self.root.update()
            time.sleep(.003)

    def show(self):
        self.game.show_aperture()
        self.pump()
        return self.game.aperture_view

    def button(self, prefix):
        return next(widget for widget in descendants(self.game.overlay)
                    if isinstance(widget,ttk.Button)
                    and str(widget.cget('text')).startswith(prefix))

    def text(self):
        return '\n'.join(str(widget.cget('text')) for widget in descendants(self.game.overlay)
                         if isinstance(widget,(ttk.Label,ttk.Button)))

    def test_embedded_graphical_panel_does_not_enumerate_owned_gu(self):
        original = self.game.gu.state['worms']
        self.game.gu.state['worms'] = _UnreadGu(dict.fromkeys(map(str,range(10000)),{}))
        try:
            view = self.show()
            self.assertIs(view.canvas.winfo_toplevel(),self.root)
            self.assertFalse(any(isinstance(widget,tk.Text) for widget in descendants(self.game.overlay)))
            self.assertTrue(self.game.academy['inspected'])
            self.assertIn('28',self.text())
            self.assertIn('44',self.text())
            self.assertLess(len(view.canvas.find_all()),120)
            self.button('Gu worms')
        finally:
            self.game.gu.state['worms'] = original

    def test_aperture_uses_schedule_instead_of_rest_and_nurture_actions(self):
        view=self.show()
        self.assertNotIn('nurture',view.buttons);self.assertNotIn('rest',view.buttons)
        before=self.game.time_engine.now
        with patch.object(self.game,'plan_action') as plan:
            self.button('Plan stone').invoke();plan.assert_called_once_with('stone')
        with patch.object(self.game,'time_manager') as planner:
            self.show();self.button('Schedule').invoke();planner.assert_called_once_with()
        self.assertEqual(self.game.time_engine.now,before)

    def test_unawakened_and_immortal_states_have_no_mortal_practice_controls(self):
        self.game.aperture['awakened']=False
        self.show()
        text=self.text().lower()
        self.assertIn('awakening',text)
        self.assertFalse(any(isinstance(widget,ttk.Button) and str(widget.cget('text')).startswith('Nurture')
                             for widget in descendants(self.game.overlay)))
        self.game.aperture['awakened']=True
        self.game.rea=21
        self.show()
        self.assertIn('immortal',self.text().lower())
        self.assertFalse(any(isinstance(widget,ttk.Button) and str(widget.cget('text')).startswith('Absorb')
                             for widget in descendants(self.game.overlay)))

    def test_compact_scaled_and_large_layouts_keep_controls_reachable(self):
        for width,height,scale in ((760,600,175),(1280,800,100),(1920,1080,100)):
            with self.subTest(width=width,height=height,scale=scale):
                self.game.apply_display_settings(replace(self.game.display_settings,ui_scale=scale))
                self.root.state('normal')
                self.root.geometry(f'{width}x{height}')
                self.pump()
                view=self.show()
                self.assertGreater(view.canvas.winfo_width(),100)
                self.assertGreater(view.canvas.winfo_height(),100)
                for prefix in ('Schedule','Plan stone','Gu worms'):
                    # A scrollable compact page may require scrolling to its
                    # actions. Assert it can reveal them without sideways loss.
                    scroll=getattr(self.game.overlay,'_scroll_body',None)
                    if scroll is not None:
                        scroll.canvas.yview_moveto(1)
                        self.pump(.18)
                    # Crossing the compact/docked threshold can replace the
                    # panel during the debounced layout. Inspect the live button.
                    button=self.button(prefix)
                    x=button.winfo_rootx()-self.root.winfo_rootx()
                    y=button.winfo_rooty()-self.root.winfo_rooty()
                    self.assertGreaterEqual(x,0)
                    self.assertGreaterEqual(y,0)
                    self.assertLessEqual(x+button.winfo_width(),self.root.winfo_width()+1)
                    self.assertLessEqual(y+button.winfo_height(),self.root.winfo_height()+1)

    def test_aperture_uses_standard_panel_size_and_leaves_the_map_visible(self):
        for width,height in ((1440,1000),(1920,1080)):
            with self.subTest(width=width,height=height):
                self.root.geometry(f'{width}x{height}')
                self.pump(.2)
                self.game.show_character()
                self.pump()
                other=self.game.overlay
                expected=(other.master,other.winfo_x(),other.winfo_y(),
                          other.winfo_width(),other.winfo_height())
                self.show()
                panel=self.game.overlay
                self.assertEqual((panel.master,panel.winfo_x(),panel.winfo_y(),
                                  panel.winfo_width(),panel.winfo_height()),expected)
                self.assertIs(panel.master,self.game.shell.stage)
                self.assertGreaterEqual(panel.master.winfo_width()-panel.winfo_x()-panel.winfo_width(),248)
        # Resizing an already open aperture preserves the standard map margin.
        self.root.geometry('1150x1000')
        self.pump(.3)
        panel=self.game.overlay
        actual=(panel.winfo_width(),panel.winfo_height())
        self.assertGreaterEqual(panel.master.winfo_width()-panel.winfo_x()-panel.winfo_width(),248)
        self.game.show_character()
        self.pump()
        self.assertEqual((self.game.overlay.winfo_width(),self.game.overlay.winfo_height()),actual)

    def test_theme_reopen_enriched_essence_and_close_release_renderer(self):
        self.game.gu.state.update(enriched=6.0,enriched_level=self.game.rea+1)
        def balances():
            game=self.game
            return (game.loc_sys.economy_time,game.loc_sys.primeval_stones,
                    game.aperture['essence'],game.gu.state['enriched'],game.cue,game.rea)
        before=balances()
        for name in ('Jade','Parchment','Midnight'):
            self.game.apply_display_settings(replace(self.game.display_settings,ui_theme=name))
            view=self.show()
            self.assertIn('6',self.text())
            self.assertEqual(view.canvas.cget('background'),self.game.ui_theme.colors['bg'])
            self.game.close_overlay()
            self.pump(.15)
            self.assertFalse(view.canvas.winfo_exists())
            self.assertEqual(balances(),before)

    def test_breakthrough_readiness_and_gu_navigation_remain_existing_actions(self):
        with patch.object(self.game,'realms') as breakthrough,patch.object(self.game,'show_gu') as gu:
            view=self.show()
            self.assertIn('disabled',view.buttons['breakthrough'].state())
            self.game.cue=self.game.acr
            view.refresh()
            self.assertNotIn('disabled',view.buttons['breakthrough'].state())
            view.buttons['breakthrough'].invoke()
            breakthrough.assert_called_once_with()
            view.buttons['gu'].invoke()
            gu.assert_called_once_with()
            self.game.gu.state['strain_until']=self.game.gu.now+3600
            view.refresh()
            self.assertEqual(view.wall_status.cget('text'),'Breakthrough blocked')
            self.assertIn('backlash',view.wall_detail.cget('text'))
            self.assertIn('disabled',view.buttons['breakthrough'].state())

    def test_live_theme_change_preserves_the_open_panel_and_sea_state(self):
        view=self.show()
        before=dict(view.canvas.state)
        initial_background=view.canvas.cget('background')
        self.game.apply_display_settings(replace(self.game.display_settings,
            ui_theme='Parchment',background_color='#ece5d5',accent_color='#7f4925',high_contrast=True))
        self.pump()
        self.assertIs(self.game.aperture_view,view)
        self.assertTrue(view.winfo_exists())
        self.assertNotEqual(view.canvas.cget('background'),initial_background)
        self.assertEqual(view.canvas.cget('background'),self.game.ui_theme.colors['bg'])
        self.assertEqual(view.canvas.itemcget(view.canvas._items['capacity_label'],'fill'),
                         self.game.ui_theme.colors['muted'])
        self.assertEqual(view.canvas.state,before)

    def test_open_panel_survives_live_resize_and_ui_scale_changes(self):
        self.root.geometry('1440x1000')
        self.pump()
        self.show()
        for width,height,scale in ((760,600,175),(1440,1000,100)):
            with self.subTest(width=width,height=height,scale=scale):
                # Resize the existing page; do not explicitly reopen it. Crossing
                # docked/full-window bounds may recreate its controller itself.
                self.root.geometry(f'{width}x{height}')
                self.game.apply_display_settings(replace(self.game.display_settings,ui_scale=scale))
                self.pump(.3)
                view=self.game.aperture_view
                self.assertTrue(view.winfo_exists())
                self.assertTrue(view.canvas.winfo_ismapped())
                self.assertGreater(view.canvas.winfo_width(),100)
                self.assertGreater(view.canvas.winfo_height(),100)
                for kind in ('schedule','stone','gu'):
                    button=view.buttons[kind]
                    x=button.winfo_rootx()-self.root.winfo_rootx()
                    y=button.winfo_rooty()-self.root.winfo_rooty()
                    self.assertGreaterEqual(x,0)
                    self.assertGreaterEqual(y,0)
                    self.assertLessEqual(x+button.winfo_width(),self.root.winfo_width()+1)
                    self.assertLessEqual(y+button.winfo_height(),self.root.winfo_height()+1)
        self.root.focus_force()
        self.root.event_generate('<Escape>')
        self.pump()
        self.assertFalse(self.game.overlay.winfo_exists())


class ApertureCanvasTests(unittest.TestCase):
    def setUp(self):
        from aperture_canvas import ApertureCanvas
        self.root=tk.Tk()
        self.root.geometry('640x640')
        self.errors=[]
        self.root.report_callback_exception=lambda *args:self.errors.append(args)
        self.canvas=ApertureCanvas(self.root)
        self.canvas.pack(fill='both',expand=True)
        self.pump()

    def tearDown(self):
        self.root.destroy()
        self.canvas=self.root=None
        gc.collect()
        self.assertEqual(self.errors,[])

    def pump(self,seconds=.12):
        end=time.monotonic()+seconds
        while time.monotonic()<end:
            self.root.update()
            time.sleep(.003)

    def test_sea_uses_whole_aperture_height_and_retains_enriched_layer(self):
        self.canvas.set_state(essence=28,capacity=44,rank=1,stage=0,animate=False)
        self.pump()
        geometry=self.canvas.geometry
        level=(geometry.cy+geometry.radius-geometry.water_y)/(2*geometry.radius)
        self.assertAlmostEqual(level,.28)
        self.assertTrue(self.canvas.find_withtag('capacity'))
        self.canvas.set_state(essence=28,enriched=6,capacity=44,rank=1,stage=0,animate=False)
        self.pump()
        geometry=self.canvas.geometry
        level=(geometry.cy+geometry.radius-geometry.water_y)/(2*geometry.radius)
        self.assertAlmostEqual(level,.34)
        self.assertEqual(self.canvas.state['enriched'],6)

    def test_repeated_state_and_stage_changes_keep_canvas_work_bounded(self):
        for index in range(24):
            self.canvas.set_state(essence=10+index,capacity=60,rank=1+index%5,
                                  stage=index%4,animate=False)
            self.root.update()
            self.assertLess(len(self.canvas.find_all()),120)
            self.assertTrue(self.canvas.find_withtag('wall'))
            self.assertTrue(self.canvas.find_withtag('sea'))
        self.assertEqual(self.errors,[])

    def test_hiding_emptying_and_destroying_stop_animation_callbacks(self):
        self.canvas.set_state(essence=28,capacity=44,rank=1,stage=0,animate=True)
        self.pump(.2)
        self.assertIsNotNone(self.canvas._animation_job)
        self.root.withdraw()
        self.pump()
        self.assertIsNone(self.canvas._animation_job)
        self.root.deiconify()
        self.pump()
        self.assertIsNotNone(self.canvas._animation_job)
        self.canvas.set_state(essence=0,capacity=44,rank=1,stage=0,animate=True)
        self.pump()
        self.assertIsNone(self.canvas._animation_job)
        self.assertTrue(all(self.canvas.itemcget(item,'state')=='hidden'
                            for item in self.canvas.find_withtag('sea')))
        self.canvas.set_state(essence=28,capacity=44,rank=1,stage=0,animate=True)
        self.pump()
        jobs=[self.canvas._animation_job,self.canvas._resize_job]
        self.canvas.destroy()
        self.pump(.2)
        pending=set(self.root.tk.call('after','info'))
        self.assertFalse(any(job in pending for job in jobs if job is not None))


if __name__=='__main__':
    unittest.main()
