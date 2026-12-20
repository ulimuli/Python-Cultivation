"""Real map chrome, preference changes and bounded desktop layout work."""
import copy
from dataclasses import replace
import gc
from pathlib import Path
import tempfile
import time
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import patch

from app_settings import AppSettings, load_settings, save_settings
from map_ui_test_support import wait_for_map
from saves import capture
from ui_theme import contrast
from world_loading import build_new_game
from world_options import WorldOptions


def descendants(widget):
    for child in widget.winfo_children():
        yield child;yield from descendants(child)


class PreferenceModelTests(unittest.TestCase):
    def test_extended_preferences_and_old_preferences_roundtrip(self):
        settings=AppSettings(window_mode='Fullscreen',window_size='1920x1080',ui_scale=125,
            ui_theme='Midnight',accent_color='#E7AA52',background_color='#203040',high_contrast=True,
            show_outliner=False,map_hints=False,pause_on_menus=False,pause_on_gu=False,
            confirm_exit=False,autosave_days=7,default_speed=3)
        self.assertEqual(AppSettings.from_state(settings.to_state()),settings)
        old={key:value for key,value in AppSettings().to_state().items()
             if key in ('world','seed','map_font_size','map_detail')}
        self.assertEqual(AppSettings.from_state(dict(version=1,**old)),AppSettings())

    def test_invalid_display_preferences_are_rejected(self):
        for changes in ({'ui_scale':74},{'ui_scale':176},{'ui_scale':True},{'ui_theme':'missing'},
                        {'accent_color':'red'},{'background_color':'#ffff'},{'window_size':'0x0'},
                        {'show_outliner':1},{'autosave_days':1},{'default_speed':0}):
            with self.subTest(changes=changes),self.assertRaises(ValueError):AppSettings(**changes)
        self.assertEqual(contrast('#ffffff'),'#17201b')
        self.assertEqual(contrast('#000000'),'#f0f0e6')


class DesktopShellTests(unittest.TestCase):
    def setUp(self):
        gc.collect()
        self.game=build_new_game('River',seed=143,options=WorldOptions(15,1,64,64))
        self.game.window(False,prepared=True)
        self.root=self.game.root
        self.root.geometry('1280x800')
        self.errors=[]
        self.root.report_callback_exception=lambda *args:self.errors.append(args)
        self.directory=tempfile.TemporaryDirectory()
        self.game.settings_path=Path(self.directory.name)/'settings.json'
        self.root.update();wait_for_map(self.game)

    def tearDown(self):
        import save_jobs
        self.game.close_time_jobs();self.game.close_save_jobs();self.game.close_map_render()
        self.root.destroy()
        for future,owner in tuple(save_jobs._retired_ui):
            if owner.root is self.root:future.result(timeout=10)
        save_jobs.release_finished_ui()
        self.game=self.root=None
        self.directory.cleanup();gc.collect()
        self.assertEqual(self.errors,[])

    def button(self,text,parent=None):
        return next(w for w in descendants(parent or self.root) if isinstance(w,ttk.Button) and w.cget('text')==text)

    def test_hud_fits_resolutions_and_terrain_keeps_its_full_stage(self):
        g=self.game
        for width,height in ((760,600),(1024,768),(1280,800),(1920,1080)):
            self.root.geometry(f'{width}x{height}');self.root.update();g.shell.layout();self.root.update()
            for widget in (g.shell.header,g.shell.navigation,g.shell.mapbar,g.shell.bottom):
                self.assertLessEqual(widget.winfo_rootx()+widget.winfo_width(),self.root.winfo_rootx()+self.root.winfo_width()+1)
            self.assertGreater(g.map.winfo_width(),width-50)
            self.assertGreater(g.map.winfo_height(),height*.5)
            if width>=1280:
                self.assertTrue(g.shell.outliner_scroll.canvas.winfo_ismapped())
                self.assertTrue(g.objective_label.winfo_ismapped())
        bounds=g.map_viewport.bounds
        g.shell.show_context('Selected village');g.shell.hide_context();g.shell.toggle_outliner();self.root.update()
        self.assertEqual(g.map_viewport.bounds,bounds)
        self.assertEqual(g.map.winfo_width(),g.shell.map_frame.winfo_width()-g.world_scrollbars['y'].winfo_width())

    def test_theme_apply_is_atomic_persistent_and_does_not_advance_or_rebuild_terrain(self):
        g=self.game;before=capture(g);raster=g.map._raster
        g.time_controls.set_speed(4)
        g.show_settings();self.root.update()
        g.settings_vars['ui_theme'].set('Parchment')
        g.settings_vars['accent_color'].set('#573293')
        g.settings_vars['background_color'].set('#eef0ee')
        self.button('Apply and close',g.overlay).invoke();self.root.update()
        self.assertEqual(g.display_settings.ui_theme,'Parchment')
        self.assertEqual(load_settings(g.settings_path),(g.display_settings,''))
        self.assertEqual(g.ui_theme.colors['bg'],'#eef0ee')
        self.assertIs(g.map._raster,raster)
        self.assertEqual(g.time_controls.speed,4)
        after=capture(g)
        for key in ('tribes','caravans','teams','missions','player','local'):
            self.assertEqual(before[key],after[key],key)
        self.assertEqual(g.map.cget('background'),'#17201b')

    def test_invalid_custom_color_preserves_live_settings_and_file(self):
        g=self.game;save_settings(g.settings_path,g.display_settings);original=g.settings_path.read_bytes()
        g.show_settings();g.settings_vars['accent_color'].set('invalid')
        with patch('preferences_ui.colorchooser.askcolor',return_value=(None,None)) as picker:
            self.button('Choose…',g.overlay).invoke()
            self.assertEqual(picker.call_args.kwargs['color'],'#ceb37b')
        self.button('Apply and close',g.overlay).invoke()
        self.assertTrue(g.overlay.winfo_exists())
        self.assertEqual(g.settings_path.read_bytes(),original)
        self.assertEqual(g.display_settings,AppSettings())

    def test_live_settings_support_large_text_and_all_settings_tabs_fit(self):
        g=self.game
        for scale,size in ((75,'760x680'),(100,'1024x768'),(150,'1280x900'),(175,'760x600')):
            g.apply_display_settings(replace(g.display_settings,ui_scale=scale))
            self.root.geometry(size);self.root.update();g.show_settings();self.root.update()
            tabs=next(w for w in descendants(g.overlay) if isinstance(w,ttk.Notebook))
            for index in range(len(tabs.tabs())):
                tabs.select(index);self.root.update()
                self.assertTrue(self.button('Apply and close',g.overlay).winfo_ismapped())
                for widget in descendants(tabs):
                    if widget.winfo_ismapped() and isinstance(widget,(ttk.Button,ttk.Combobox,ttk.Checkbutton)):
                        self.assertLessEqual(widget.winfo_rootx()+widget.winfo_width(),self.root.winfo_rootx()+self.root.winfo_width())
                        self.assertLessEqual(widget.winfo_rooty()+widget.winfo_height(),self.root.winfo_rooty()+self.root.winfo_height())
            g.close_overlay()

    def test_location_map_shares_hud_and_inventory_resizes_inside_window(self):
        g=self.game;g.loc();self.root.update()
        self.assertIs(g.loc_sys.canvas.master,g.shell.stage)
        self.assertTrue(g.shell.header.winfo_ismapped())
        self.assertEqual(len(g.time_controls._views),1)
        g.loc_sys.close_inv();g.inventory();self.root.update()
        self.assertIs(g.inv.canvas,g.overlay)
        self.assertGreater(g.inv.tree.winfo_width(),400)
        self.assertFalse(any(isinstance(w,tk.Toplevel) for w in descendants(self.root)))

    def test_outliner_work_is_bounded_and_settings_do_not_change_world_configuration(self):
        g=self.game;world=copy.deepcopy(g.world_options)
        with patch.object(g.loc_sys.caravans,'target_shipments',wraps=g.loc_sys.caravans.target_shipments) as incoming:
            for _ in range(100):g.shell.refresh()
            self.assertLessEqual(incoming.call_count,1)
        g.apply_display_settings(replace(g.display_settings,map_hints=False,show_outliner=False))
        self.assertEqual(g.world_options,world)
        self.assertEqual(g.map_legend.winfo_manager(),'')
        self.assertIsNone(g.shell._autosave_job)

    def test_large_text_panels_scroll_and_release_their_root_bindings(self):
        g=self.game
        g.apply_display_settings(replace(g.display_settings,ui_scale=175))
        self.root.geometry('760x600');self.root.update();g.shell.layout()
        g.shell.toggle_outliner();self.root.update()
        pane=g.shell.outliner_scroll
        self.assertTrue(pane.canvas.winfo_ismapped())
        self.assertGreater(pane.content.winfo_reqheight(),pane.canvas.winfo_height())
        pane.canvas.yview_moveto(1);self.root.update()
        self.assertGreater(pane.canvas.yview()[0],0)
        for view in (g.show_character,g.show_academy,g.show_aperture,g.show_teams):
            view();self.root.update()
            pane=g.overlay._scroll_body
            binding=next(iter(pane._ui_bindings.values()))
            self.assertLessEqual(g.overlay.winfo_height(),self.root.winfo_height())
            self.assertGreater(pane.canvas.winfo_height(),100)
            pane.canvas.yview_moveto(1);pane.canvas.xview_moveto(1);self.root.update()
            self.assertAlmostEqual(pane.canvas.yview()[1],1)
            self.assertAlmostEqual(pane.canvas.xview()[1],1)
            g.close_overlay()
            self.assertFalse(self.root.tk.call('info','commands',binding))

    def test_daily_plan_is_embedded_and_dismissing_invalid_edits_restores_valid_plan(self):
        g=self.game;before=g.hours[:]
        g.time_manager();self.root.update()
        self.assertIs(g.time_manager_overlay,g.overlay)
        self.assertFalse(any(isinstance(w,tk.Toplevel) for w in descendants(self.root)))
        view=g.daily_plan_view
        view.start.set('00:00');view.end.set('24:00');view.activity.set('Work');view.destination.set('Workplace');view.assign()
        g.close_time_manager();self.assertTrue(g.overlay.winfo_exists())
        g.close_overlay();self.assertEqual(g.hours,before)
        self.assertIs(g.loc_sys.dtp,g.hours)

    def test_character_panel_hides_unused_scrollbars_and_shows_needed_ones(self):
        from character import APPEARANCE,make_character
        g=self.game
        g.character=make_character('River',15,'Woman',
            {key:values[0] for key,values in APPEARANCE.items()},'Mortal family',aptitude=57)
        self.root.geometry('1440x1000')
        self.root.update()
        g.show_character()
        self.root.update()
        pane=g.overlay._scroll_body
        self.assertFalse(pane.scroll.winfo_ismapped())
        self.assertFalse(pane.horizontal_scroll.winfo_ismapped())
        g.close_overlay()
        g.apply_display_settings(replace(g.display_settings,ui_scale=175))
        self.root.geometry('760x600')
        self.root.update()
        g.show_character()
        self.root.update()
        pane=g.overlay._scroll_body
        self.assertTrue(pane.scroll.winfo_ismapped())
        pane.canvas.yview_moveto(1)
        self.root.update()
        self.assertGreater(pane.canvas.yview()[0],0)

    def test_autosave_waits_for_settlement_and_never_replaces_manual_slot(self):
        from types import SimpleNamespace
        g=self.game;g.save_path=Path(self.directory.name)/'slot_1.json'
        g.save_path.write_text('manual-slot-preserved',encoding='utf-8')
        g.controller=SimpleNamespace(game=g,settings=g.display_settings)
        g.apply_display_settings(replace(g.display_settings,autosave_days=7))
        g.shell.refresh(force=True)
        g.dtime(7*86400)
        end=time.monotonic()+10
        autosave=g.save_path.parent/'autosave.json'
        while not autosave.exists() and time.monotonic()<end:
            self.root.update();time.sleep(.01)
        self.assertTrue(autosave.exists())
        self.assertEqual(g.save_path.read_text(encoding='utf-8'),'manual-slot-preserved')
        self.assertGreater(g.shell._next_autosave,g.loc_sys.economy_time)

    def test_menu_pause_preference_and_fullscreen_shortcut(self):
        g=self.game;g.apply_display_settings(replace(g.display_settings,pause_on_menus=False))
        self.assertTrue(g.time_controls.resume())
        g.show_character();self.assertFalse(g.time_controls.paused)
        g.close_overlay();g.time_controls.pause()
        original=bool(self.root.attributes('-fullscreen'))
        g.shell.toggle_fullscreen();self.root.update()
        self.assertNotEqual(bool(self.root.attributes('-fullscreen')),original)
        g.shell.toggle_fullscreen();self.root.update()
        self.assertEqual(bool(self.root.attributes('-fullscreen')),original)


if __name__=='__main__':unittest.main()
