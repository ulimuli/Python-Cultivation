"""Real title-menu controls configure new worlds without changing loaded worlds."""
import gc
from pathlib import Path
import tempfile
import time
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import patch

from app_settings import AppSettings, WORLD_SIZES, load_settings
from map_ui_test_support import wait_for_map
from saves import capture, write_save
from start import Starting
from world_options import WorldOptions


def descendants(widget):
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)


class StartOptionsTests(unittest.TestCase):
    def setUp(self):
        self.root=tk.Tk()
        self.directory=tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.app=Starting(self.root,Path(self.directory.name))
        self.errors=[]
        self.root.report_callback_exception=lambda *args:self.errors.append(args)
        self.games=[]

    def tearDown(self):
        self.app.cancel_world_loading(shutdown=True)
        for game in self.games:
            game.close_time_jobs(); game.close_save_jobs(); game.close_map_render()
        self.root.destroy()
        self.directory.cleanup()
        self.app=self.root=None
        gc.collect()

    def button(self,label):
        return next(widget for widget in descendants(self.root)
                    if isinstance(widget,ttk.Button) and widget.cget('text')==label)

    def set_options(self,**values):
        for key,value in values.items(): self.app.options_vars[key].set(str(value))

    def assert_inside(self,widget):
        x=widget.winfo_rootx()-self.root.winfo_rootx()
        y=widget.winfo_rooty()-self.root.winfo_rooty()
        self.assertGreater(widget.winfo_width(),5)
        self.assertGreater(widget.winfo_height(),5)
        self.assertGreaterEqual(x,0); self.assertGreaterEqual(y,0)
        self.assertLessEqual(x+widget.winfo_width(),self.root.winfo_width())
        self.assertLessEqual(y+widget.winfo_height(),self.root.winfo_height())

    def await_game(self):
        deadline=time.monotonic()+20
        while self.app.game is None and time.monotonic()<deadline:
            self.root.update(); time.sleep(.01)
        self.assertIsNotNone(self.app.game)
        self.games.append(self.app.game)
        self.root.update(); wait_for_map(self.app.game)
        self.assertEqual(self.errors,[])
        return self.app.game

    def test_options_button_and_both_tabs_fit_minimum_window_in_same_root(self):
        self.root.geometry('760x680')
        self.app.starting_screen(); self.root.update()
        for label in ('New Game','Load Game','Options','Quit'): self.assert_inside(self.button(label))
        self.button('Options').invoke(); self.root.update()
        tabs=next(widget for widget in descendants(self.root) if isinstance(widget,ttk.Notebook))
        for index in (0,1):
            tabs.select(index); self.root.update()
            for widget in descendants(tabs):
                if widget.winfo_ismapped(): self.assert_inside(widget)
            for label in ('Apply and back','Restore defaults','Cancel'): self.assert_inside(self.button(label))
        self.assertFalse(any(isinstance(widget,tk.Toplevel) for widget in descendants(self.root)))

    def test_presets_custom_validation_apply_persistence_and_cancel(self):
        self.app.options_screen(); self.root.update()
        preset=next(widget for widget in descendants(self.root) if isinstance(widget,ttk.Combobox)
                    and 'Compact (4,000 × 4,000)' in widget.cget('values'))
        name=next(name for name,size in WORLD_SIZES.items() if size==(32000,32000))
        self.app.options_preset.set(name); preset.event_generate('<<ComboboxSelected>>')
        self.root.update()
        self.assertEqual(self.app.options_vars['width'].get(),'32000')
        self.assertEqual(self.app.options_vars['height'].get(),'32000')
        self.set_options(height=64000,settlements=10001)
        self.assertEqual(self.app.options_preset.get(),'Custom')
        self.button('Apply and back').invoke()
        self.assertIn('10,000',self.app.options_error.cget('text'))
        self.assertFalse(self.app.settings_path.exists())
        self.set_options(settlements=100,population_multiplier=1000,seed=0,map_font_size=20,map_detail='Fast')
        self.button('Apply and back').invoke()
        expected=AppSettings(WorldOptions(100,1000,32000,64000),0,20,'Fast')
        self.assertEqual(self.app.settings,expected)
        self.assertEqual(load_settings(self.app.settings_path),(expected,''))
        reloaded=Starting(self.root,Path(self.directory.name))
        self.assertEqual(reloaded.settings,expected)
        self.app.options_screen()
        self.set_options(width=8000,population_multiplier=1)
        self.button('Restore defaults').invoke()
        self.assertEqual(self.app.options_vars['settlements'].get(),'3000')
        self.assertEqual(self.app.options_vars['seed'].get(),'')
        self.button('Cancel').invoke()
        self.assertEqual(self.app.settings,expected)
        self.assertEqual(load_settings(self.app.settings_path),(expected,''))

    def test_all_preference_tabs_remain_reachable_with_large_text(self):
        from dataclasses import replace
        self.app.settings=replace(self.app.settings,ui_scale=175)
        self.app.ui_theme.apply(self.app.settings)
        self.root.geometry('760x680')
        self.app.options_screen();self.root.update()
        tabs=next(widget for widget in descendants(self.root) if isinstance(widget,ttk.Notebook))
        reached=set()
        for x in range(0,tabs.winfo_width(),5):
            try:reached.add(tabs.index(f'@{x},12'))
            except tk.TclError:pass
        self.assertEqual(reached,set(range(len(tabs.tabs()))))
        for index in reached:
            tabs.select(index);self.root.update()
            self.assert_inside(self.button('Apply and back'))
        self.root.focus_force();self.root.update()
        original=bool(self.root.attributes('-fullscreen'))
        self.root.event_generate('<F11>');self.root.update()
        self.assertNotEqual(bool(self.root.attributes('-fullscreen')),original)
        self.root.event_generate('<F11>');self.root.update()
        self.assertEqual(bool(self.root.attributes('-fullscreen')),original)
        self.app.character_creator();self.root.update()
        self.assert_inside(self.button('Begin life'))
        self.assert_inside(self.button('Back'))
        from ui_layout import ScrollPane
        pane=next(widget for widget in descendants(self.root) if isinstance(widget,ScrollPane))
        self.assertTrue(pane.canvas.winfo_ismapped())
        self.assertGreater(pane.content.winfo_reqheight(),pane.canvas.winfo_height())
        pane.canvas.yview_moveto(1);self.root.update()
        self.assertAlmostEqual(pane.canvas.yview()[1],1)

    def test_failed_write_keeps_options_open_without_changing_live_preferences(self):
        self.app.options_screen(); self.set_options(settlements=100,seed=12)
        with patch('start.save_settings',side_effect=PermissionError('Cannot write options')):
            self.button('Apply and back').invoke()
        self.assertEqual(self.app.settings,AppSettings())
        self.assertEqual(self.app.options_vars['settlements'].get(),'100')
        self.assertIn('Cannot write options',self.app.options_error.cget('text'))

    def test_world_options_return_to_creator_preserves_character_choices(self):
        self.app.character_creator()
        self.app.name.set('River'); self.app.creator_age.set('22')
        self.app.creator_gender.set('Woman'); self.app.creator_origin.set("Gu Master's family")
        self.app.creator_aptitude.set('Random')
        appearance={key:var.get() for key,var in self.app.creator_appearance.items()}
        self.button('World options').invoke()
        self.set_options(settlements=500,population_multiplier=25)
        self.button('Apply and back').invoke()
        self.assertEqual(self.app.name.get(),'River')
        self.assertEqual(self.app.creator_age.get(),'22')
        self.assertEqual(self.app.creator_gender.get(),'Woman')
        self.assertEqual(self.app.creator_origin.get(),"Gu Master's family")
        self.assertEqual({key:var.get() for key,var in self.app.creator_appearance.items()},appearance)
        self.assertEqual(self.app.settings.world,WorldOptions(500,25))
        self.assertTrue(any('500 settlements' in str(widget.cget('text'))
                            for widget in descendants(self.root) if isinstance(widget,ttk.Label)))

    def test_new_game_uses_options_and_loaded_game_keeps_saved_world_with_current_display(self):
        self.app.options_screen()
        self.set_options(width=96,height=80,settlements=15,population_multiplier=3,
                         seed=184,map_font_size=18,map_detail='Fast')
        self.button('Apply and back').invoke()
        self.app.launch()
        game=self.await_game()
        terrain=game.current_map.terrain
        self.assertEqual((terrain.width,terrain.height,len(terrain.settlements),terrain.seed),(96,80,15,184))
        self.assertEqual(game.loc_sys.population_multiplier,3)
        self.assertEqual(len(game.loc_sys.tiles_col),15)
        self.assertEqual(game.map_zoom.initial_size,18)
        self.assertEqual(game.map_zoom.font.cget('size'),18)
        self.assertEqual(game._map_base_previous[0].preview_limit,12000)
        game.map_zoom.set_level(16); game.map_zoom.reset()
        self.assertEqual(game.zoom_reset.cget('text'),'100%')
        snapshot=capture(game); write_save(self.app.path(),snapshot)
        self.app.starting_screen(); self.app.options_screen()
        self.set_options(width=120,height=110,settlements=20,population_multiplier=7,
                         seed=99,map_font_size=9,map_detail='Detailed')
        self.button('Apply and back').invoke()
        self.app.load_game()
        loaded=self.await_game()
        self.assertEqual(loaded.world_options,WorldOptions(15,3,96,80).to_state())
        self.assertEqual(loaded.current_map.terrain.descriptor(),terrain.descriptor())
        self.assertEqual(loaded.loc_sys.population_multiplier,3)
        self.assertEqual(loaded.map_zoom.initial_size,9)
        self.assertEqual(loaded._map_base_previous[0].preview_limit,96000)
        self.assertEqual(capture(loaded)['tribes'],snapshot['tribes'])
        loaded.show_world_overview(); self.root.update()
        text=next(widget for widget in descendants(loaded.overlay)
                  if hasattr(widget,'_world_overview_cells'))
        deadline=time.monotonic()+10
        while not hasattr(text,'_world_overview_latest_request') and time.monotonic()<deadline:
            self.root.update(); time.sleep(.01)
        self.assertEqual(text._map_zoom_controller.initial_size,9)
        self.assertEqual(text._world_overview_latest_request.preview_limit,96000)
        loaded.close_overlay()
        self.assertEqual(self.errors,[])


if __name__=='__main__': unittest.main()
