"""Text-based title screen and session navigation."""
import tkinter as tk
from tkinter import ttk, messagebox
from concurrent.futures import ThreadPoolExecutor
from queue import Empty, Queue
from threading import Event
import gc
from pathlib import Path
from app_settings import AppSettings, MAP_DETAILS, WORLD_SIZES, load_settings, save_settings
from world_options import WorldOptions
from character import GENDERS, APPEARANCE, ORIGINS, APTITUDES, make_character
from saves import SAVE_DIR

class Starting:
    def __init__(self, parent=None, save_dir=SAVE_DIR):
        self._owns_root=parent is None
        if self._owns_root:
            from ui_theme import configure_dpi
            configure_dpi()
        self.parent=parent or tk.Tk()
        self.save_dir=Path(save_dir)
        self.settings_path=self.save_dir / 'settings.json'
        self.settings,self.settings_notice=load_settings(self.settings_path)
        self.game=None
        self._loading_executor=None
        self._loading_future=None
        self._loading_after=None
        self._loading_token=0
        self._loading_cancel=None
        self.slot=tk.IntVar(self.parent,value=1)
        self.name=tk.StringVar(self.parent,value='Qing He')
        self.parent.title('Python Cultivation - Gu Master')
        self.parent.geometry('1000x760')
        self.parent.minsize(760,600)
        from ui_theme import theme_for
        self.ui_theme=theme_for(self.parent,self.settings)
        self.parent.protocol('WM_DELETE_WINDOW',self.quit)
        from ui_bindings import bind_owned
        for key in ('<F11>','<Alt-Return>'):
            bind_owned(self,self.parent,key,lambda event:self.toggle_fullscreen())

    def toggle_fullscreen(self):
        self.parent.attributes('-fullscreen',not bool(self.parent.attributes('-fullscreen')))
        return 'break'

    def path(self):
        return self.save_dir / f'slot_{self.slot.get()}.json'

    def clear(self):
        self.cancel_world_loading()
        if self.game is not None:
            self.game.cancel_time_advance()
            self.game.close_time_jobs()
            self.game.close_save_jobs()
            self.game.close_map_render()
        for widget in self.parent.winfo_children(): widget.destroy()

    def starting_screen(self):
        self.clear()
        self.game=None
        from save_jobs import release_finished_ui
        release_finished_ui()
        colors=self.ui_theme.colors
        self.parent.configure(bg=colors['bg'])
        from ui_layout import ScrollPane
        viewport=ScrollPane(self.parent,horizontal=True)
        viewport.pack(fill='both',expand=True)
        frame=tk.Frame(viewport.content,bg=colors['bg'])
        frame.pack(fill='both',expand=True,padx=20,pady=20)
        title='''+--------------------------------------------------+
|              PYTHON CULTIVATION                  |
|                 THE GU WORLD                     |
+--------------------------------------------------+
       /\\             /\\          /\\
  ____/  \\____   _____/  \\________/  \\____
       A thousand paths. One life to cultivate.
'''
        tk.Label(frame,text=title,font=('Courier New',15),fg=colors['accent'],bg=colors['bg'],justify='left').pack(pady=12)
        tk.Label(frame,text='Choose where to save this life',font=('Courier New',13),fg=colors['fg'],bg=colors['bg']).pack(pady=8)
        for slot in range(1,4):
            path=self.save_dir / f'slot_{slot}.json'
            label='Empty'
            if path.exists():
                label='Saved game'
            tk.Radiobutton(frame,text=f'Slot {slot}  -  {label}',variable=self.slot,value=slot,
                           bg=colors['bg'],fg=colors['fg'],selectcolor=colors['selected'],activebackground=colors['selected'],
                           activeforeground=colors['fg'],anchor='w').pack(fill='x',pady=5)
        buttons=ttk.Frame(frame); buttons.pack(pady=10)
        for index,(label,command) in enumerate([('New Game',self.new_game),('Load Game',self.load_game),
                                                ('Options',self.options_screen),('Quit',self.quit)]):
            ttk.Button(buttons,text=label,command=command,width=18).grid(
                row=index//2,column=index%2,padx=6,pady=4)
        ttk.Button(buttons,text='Load autosave',command=lambda:self.load_game(self.save_dir/'autosave.json'),
                   state='normal' if (self.save_dir/'autosave.json').exists() else 'disabled').grid(
            row=2,column=0,columnspan=2,padx=6,pady=4,sticky='ew')
        tk.Label(frame,text='Ctrl+S: save · WASD / arrows: travel',
                 fg=colors['muted'],bg=colors['bg']).pack(pady=15)

    def options_screen(self, return_to_creator=False):
        self.clear()
        self._options_return=(lambda:self.character_creator(preserve=True)) if return_to_creator else self.starting_screen
        frame=ttk.Frame(self.parent,padding=20)
        frame.pack(fill='both',expand=True)
        buttons=ttk.Frame(frame); buttons.pack(side='bottom',pady=8)
        ttk.Button(buttons,text='Apply and back',command=self.apply_options).pack(side='left',padx=6)
        ttk.Button(buttons,text='Restore defaults',command=lambda:self._fill_options(AppSettings())).pack(side='left',padx=6)
        ttk.Button(buttons,text='Cancel',command=self._options_return).pack(side='left',padx=6)
        ttk.Label(frame,text='[ OPTIONS ]',font=('Courier New',17)).pack(pady=8)
        self.options_error=ttk.Label(frame,text=self.settings_notice,foreground='#b53d3d',wraplength=680)
        self.options_error.pack(fill='x',pady=4)
        tabs=ttk.Notebook(frame); tabs.pack(fill='both',expand=True,pady=8)
        from ui_layout import ScrollPane
        world_scroll=ScrollPane(tabs);world=ttk.Frame(world_scroll.content,padding=15)
        world.pack(fill='both',expand=True)
        advanced=ttk.Frame(tabs,padding=15)
        advanced.columnconfigure(1,weight=1)
        display=ttk.Frame(tabs,padding=15)
        tabs.add(world_scroll,text='World'); tabs.add(advanced,text='Advanced world'); tabs.add(display,text='Map')
        self.options_vars={key:tk.StringVar(self.parent) for key in
                           ('width','height','settlements','population_multiplier','seed','map_font_size','map_detail')}
        self.options_preset=tk.StringVar(self.parent)
        for form in (world,display): form.columnconfigure(1,weight=1)
        ttk.Label(world,text='World size preset:').grid(row=0,column=0,sticky='w',padx=(0,15),pady=6)
        presets=ttk.Combobox(world,textvariable=self.options_preset,values=tuple(WORLD_SIZES)+('Custom',),
                             state='readonly',width=29)
        presets.grid(row=0,column=1,sticky='ew',pady=6)
        def choose_size(event=None):
            size=WORLD_SIZES.get(self.options_preset.get())
            if size is not None:
                self.options_vars['width'].set(str(size[0]))
                self.options_vars['height'].set(str(size[1]))
        presets.bind('<<ComboboxSelected>>',choose_size)
        def field(form,row,label,key,values=None,limits=None,help_text=''):
            ttk.Label(form,text=label+':').grid(row=row,column=0,sticky='w',padx=(0,15),pady=(6,0))
            if limits is not None:
                widget=ttk.Spinbox(form,from_=limits[0],to=limits[1],textvariable=self.options_vars[key],width=29)
            elif values is not None:
                widget=ttk.Combobox(form,textvariable=self.options_vars[key],values=values,
                                     state='readonly' if key=='map_detail' else 'normal',width=29)
            else:
                widget=ttk.Entry(form,textvariable=self.options_vars[key],width=31)
            widget.grid(row=row,column=1,sticky='ew',pady=(6,0))
            ttk.Label(form,text=help_text,wraplength=640,justify='left').grid(
                row=row+1,column=0,columnspan=2,sticky='w',pady=(2,3))
        field(advanced,1,'Map width (tiles)','width',limits=(24,100000),help_text='24–100,000 tiles. Each tile spans 10 km.')
        field(advanced,3,'Map height (tiles)','height',limits=(24,100000),help_text='Set width and height independently for a custom world.')
        field(advanced,5,'Settlements','settlements',values=('100','500','1000','3000','5000','10000'),
              help_text='5–10,000 villages and market cities, spread across the five regions.')
        field(advanced,7,'Population multiplier','population_multiplier',values=('1','2','5','10','25','50','100','500','1000'),
              help_text='1–1,000× the usual village population. Every settlement runs its full economy.')
        field(world,9,'World seed','seed',help_text='Leave blank for a random world. The same seed and world settings repeat its geography.')
        self.options_summary=ttk.Label(world,wraplength=640,justify='left')
        self.options_summary.grid(row=11,column=0,columnspan=2,sticky='w',pady=10)
        ttk.Label(world,text='Larger worlds take longer to create and advance. Existing worlds stay the same.',wraplength=640,justify='left').grid(
                      row=12,column=0,columnspan=2,sticky='w',pady=3)
        field(display,0,'Map letter size','map_font_size',limits=(6,32),
              help_text='6–32 points. This is your starting letter size and the main map’s 100% zoom.')
        field(display,2,'Distant map detail','map_detail',values=tuple(MAP_DETAILS),
              help_text='Fast redraws distant terrain with fewer samples. Detailed shows finer terrain; Balanced is the default.')
        ttk.Label(display,text='Applies to all games. Ctrl + wheel zooms the map.',
                  wraplength=640,justify='left').grid(row=4,column=0,columnspan=2,sticky='w',pady=15)
        for key in ('width','height','settlements','population_multiplier'):
            self.options_vars[key].trace_add('write',self._update_options_summary)
        from preferences_ui import add_tabs
        add_tabs(tabs,self.options_vars,self.settings)
        self._fill_options(self.settings)

    def _fill_options(self, settings):
        values={**settings.world.to_state(),**{key:value for key,value in settings.to_state().items() if key not in ('world','version')},
                'seed':'' if settings.seed is None else str(settings.seed)}
        for key,value in values.items(): self.options_vars[key].set(str(value))
        self.options_error.config(text=self.settings_notice)

    def _update_options_summary(self, *args):
        try:
            width,height=(int(self.options_vars[key].get()) for key in ('width','height'))
            self.options_preset.set(next((name for name,size in WORLD_SIZES.items() if size==(width,height)),'Custom'))
            count=int(self.options_vars['settlements'].get())
            density=int(self.options_vars['population_multiplier'].get())
            self.options_summary.config(text=f'{width:,} × {height:,} tiles | {width*height:,} world tiles\n'
                                        f'{count:,} settlements | {density:,}× population')
        except ValueError:
            self.options_preset.set('Custom')
            self.options_summary.config(text='Enter whole numbers for world size, settlements and population.')

    def apply_options(self):
        try:
            values={key:var.get().strip() for key,var in self.options_vars.items()}
            numbers={}
            for key in ('width','height','settlements','population_multiplier','map_font_size'):
                try: numbers[key]=int(values[key])
                except ValueError: raise ValueError(f'{key.replace("_"," ").capitalize()} must be a whole number.') from None
            seed=values['seed']
            try: seed=int(seed) if seed else None
            except ValueError: raise ValueError('World seed must be a whole number or blank.') from None
            from preferences_ui import extra_values
            settings=AppSettings(WorldOptions(**{key:numbers[key] for key in
                                     ('width','height','settlements','population_multiplier')}),
                                 seed,numbers['map_font_size'],values['map_detail'],**extra_values(self.options_vars))
            save_settings(self.settings_path,settings)
        except (ValueError,OSError) as exc:
            self.options_error.config(text=str(exc))
            return
        self.settings=settings
        self.settings_notice=''
        from ui_theme import apply_window
        self.ui_theme.apply(settings)
        apply_window(self.parent,settings)
        self._options_return()

    def launch(self, data=None, character=None):
        if not self._renderer_ready():
            return
        from gu_catalogue import catalogue, CatalogueError
        try:
            catalogue()
        except CatalogueError as exc:
            messagebox.showerror('Gu catalogue error',str(exc),parent=self.parent)
            return
        self.clear()
        if data is None:
            self.game=None
            self._launch_new_world(character)
            return
        from main import Game
        self.game=Game()
        self.game.nm=self.name.get().strip()[:40] or 'Wanderer'
        if character is not None:
            self.game.character=character
            self.game.nm=character['name']
            self.game.gs=character['gender']
        self.game.save_path=self.path()
        self._attach_game(self.game, snapshot=data)

    def _renderer_ready(self):
        """Keep the current screen intact if this Python cannot draw the maps."""
        from runtime_dependencies import RendererUnavailable, ensure_renderer
        try:
            ensure_renderer()
        except RendererUnavailable as exc:
            messagebox.showerror('Map renderer unavailable',str(exc),parent=self.parent)
            return False
        return True

    def _attach_game(self, game, snapshot=None, *, prepared=False):
        """Recover from UI initialization failures instead of leaving half a game."""
        self.game = game
        try:
            game.window(False,root=self.parent,controller=self,
                        snapshot=snapshot,prepared=prepared)
        except Exception as exc:
            import traceback
            traceback.print_exc()
            self.starting_screen()
            messagebox.showerror('Cannot open game',
                f'The game window could not start.\n\n{type(exc).__name__}: {exc}\n\n'
                'Returned to the main menu. Your save files have not been changed.',
                parent=self.parent)

    def _launch_new_world(self, character):
        self._launch_world(character=character)

    def _launch_world(self, character=None, load_path=None):
        from world_loading import build_new_game, build_loaded_game
        # Dispose of cycles belonging to the previous Tk session on its owning
        # thread, before background allocations can trigger garbage collection.
        gc.collect()
        frame=ttk.Frame(self.parent,padding=30)
        frame.pack(fill='both',expand=True)
        title='''+--------------------------------------------------+
|                THE FIVE REGIONS                  |
|          Mountains. Rivers. A thousand clans.     |
+--------------------------------------------------+'''
        ttk.Label(frame,text=title,font=('Courier New',15),justify='left').pack(pady=(70,30))
        self._loading_is_saved=load_path is not None
        self.loading_status=ttk.Label(frame,text='Loading the saved world...' if self._loading_is_saved else
                                     'Preparing the world...',wraplength=700,justify='center')
        self.loading_status.pack(pady=10)
        self.loading_progress=ttk.Progressbar(frame,mode='indeterminate',length=500)
        self.loading_progress.pack(pady=15)
        self.loading_progress.start(25)
        explanation=('Restoring every village, inventory and caravan journey.\nYour saved life will resume shortly.'
                     if self._loading_is_saved else
                     'Every village receives its people, resources, Gu and caravan routes.\n'
                     'The complete economy is prepared before your life begins.')
        ttk.Label(frame,text=explanation,justify='center').pack(pady=15)
        ttk.Button(frame,text='Back to main menu',command=self.starting_screen).pack(pady=10)
        self._loading_queue=Queue()
        self._loading_path=load_path if self._loading_is_saved else self.path()
        self._loading_cancel=Event()
        if self._loading_executor is None:
            self._loading_executor=ThreadPoolExecutor(max_workers=1,thread_name_prefix='world-loader')
        if self._loading_is_saved:
            self._loading_future=self._loading_executor.submit(build_loaded_game,load_path,
                progress=self._loading_queue.put,cancel=self._loading_cancel,ui_only=True)
        else:
            self._loading_future=self._loading_executor.submit(build_new_game,
                self.name.get().strip()[:40] or 'Wanderer',character,
                progress=self._loading_queue.put,cancel=self._loading_cancel,
                options=self.settings.world,seed=self.settings.seed)
        token=self._loading_token
        self._loading_after=self.parent.after(75,lambda:self._poll_world_loading(token))

    def _poll_world_loading(self, token):
        self._loading_after=None
        if token != self._loading_token or self._loading_future is None:
            return
        try:
            if not self.parent.winfo_exists():
                self.cancel_world_loading(shutdown=True)
                return
            while True:
                self.loading_status.config(text=self._loading_queue.get_nowait())
        except Empty:
            pass
        except tk.TclError:
            self.cancel_world_loading(shutdown=True)
            return
        if not self._loading_future.done():
            self._loading_after=self.parent.after(75,lambda:self._poll_world_loading(token))
            return
        future=self._loading_future
        save_path=self._loading_path
        saved=self._loading_is_saved
        self._loading_future=None
        try:
            result=future.result()
            game,snapshot=result if saved else (result,None)
        except Exception as exc:
            self.starting_screen()
            messagebox.showerror('Cannot load game' if saved else 'Cannot prepare world',str(exc),parent=self.parent)
            return
        self.clear()
        self.game=game
        game.save_path=save_path
        self._attach_game(game, snapshot=snapshot, prepared=True)

    def cancel_world_loading(self, shutdown=False):
        """Discard pending results without waiting for the worker on the UI thread."""
        self._loading_token+=1
        if self._loading_cancel is not None:
            self._loading_cancel.set()
            self._loading_cancel=None
        if self._loading_after is not None:
            try: self.parent.after_cancel(self._loading_after)
            except tk.TclError: pass
            self._loading_after=None
        if self._loading_future is not None:
            self._loading_future.cancel()
            self._loading_future=None
        if shutdown and self._loading_executor is not None:
            self._loading_executor.shutdown(wait=False,cancel_futures=True)
            self._loading_executor=None
        progress=getattr(self,'loading_progress',None)
        if progress is not None:
            try: progress.stop()
            except tk.TclError: pass

    def new_game(self):
        if self.path().exists() and not messagebox.askyesno('Occupied slot',
                'This slot already has a save. Starting a new game keeps it until you save, then replaces it. Continue?',parent=self.parent):
            return
        self.character_creator()

    def character_creator(self, preserve=False):
        self.clear()
        frame=ttk.Frame(self.parent,padding=15)
        frame.pack(fill='both',expand=True)
        # Reserve the action row before packing the form, including at the
        # minimum window size and with larger system fonts.
        buttons=ttk.Frame(frame); buttons.pack(side='bottom',pady=6)
        ttk.Button(buttons,text='Back',command=self.starting_screen).pack(side='left',padx=10)
        ttk.Button(buttons,text='Begin life',command=self.begin_character).pack(side='left',padx=10)
        ttk.Label(frame,text='CREATE YOUR CHARACTER',style='Title.TLabel',wraplength=680).pack(pady=4)
        ttk.Label(frame,text=f'Slot {self.slot.get()} | Awakening ceremony, then a year in the clan academy.',wraplength=680).pack(pady=4)
        from ui_layout import ScrollPane
        viewport=ScrollPane(frame,horizontal=True);viewport.pack(fill='both',expand=True)
        content=viewport.content
        fields=ttk.Frame(content); fields.pack(pady=5)
        if not preserve or not hasattr(self,'creator_gender'):
            self.creator_gender=tk.StringVar(self.parent,value='Unspecified')
            self.creator_age=tk.StringVar(self.parent,value='15')
            self.creator_origin=tk.StringVar(self.parent,value='Random')
            self.creator_aptitude=tk.StringVar(self.parent,value='Random')
            self.creator_appearance={key:tk.StringVar(self.parent,value=values[0]) for key,values in APPEARANCE.items()}
        entries=[('Given name',self.name,None),('Starting age',self.creator_age,None),
                 ('Gender',self.creator_gender,GENDERS), ('Aptitude',self.creator_aptitude,APTITUDES)]+[(key,var,APPEARANCE[key]) for key,var in self.creator_appearance.items()]
        for row,(label,variable,values) in enumerate(entries):
            ttk.Label(fields,text=label+':').grid(row=row,column=0,sticky='w',padx=10,pady=2)
            if values is not None:
                widget=ttk.Combobox(fields,textvariable=variable,values=values,state='readonly',width=28)
            elif label=='Starting age':
                widget=ttk.Spinbox(fields,from_=15,to=60,textvariable=variable,width=28)
            else: widget=ttk.Entry(fields,textvariable=variable,width=30)
            widget.grid(row=row,column=1,padx=10,pady=2)
        def roll_name():
            import random
            from naming import given_name, GIVEN_COUNT
            self.name.set(given_name(random.randrange(GIVEN_COUNT)))
        ttk.Button(fields,text='Random name',command=roll_name).grid(row=0,column=2,padx=5)
        world_row = len(entries)
        options=self.settings.world
        ttk.Label(fields,text=f'World: {options.width:,} × {options.height:,} tiles | {options.settlements:,} settlements\n'
                  f'Population: {options.population_multiplier:,}× | Seed: {self.settings.seed if self.settings.seed is not None else "Random"}',
                  justify='left').grid(row=world_row,column=0,columnspan=2,sticky='w',padx=10,pady=6)
        ttk.Button(fields,text='World options',command=lambda:self.options_screen(return_to_creator=True)).grid(
            row=world_row,column=2,padx=5)
        from world_rules import VISIBILITY,DEATH,OPTIONS,DENSITY
        if not preserve or not hasattr(self,'world_visibility'):
            self.world_visibility=tk.StringVar(self.parent,value='Open')
            self.world_death=tk.StringVar(self.parent,value='Succession')
            self.world_tuning={key:tk.StringVar(self.parent,value='Normal') for key in OPTIONS}
        settings=[('World visibility',self.world_visibility,VISIBILITY),('After death',self.world_death,DEATH)]
        settings.extend((label,self.world_tuning[key],DENSITY) for key,label in OPTIONS.items())
        for index,(label,var,choices) in enumerate(settings,1):
            ttk.Label(fields,text=label).grid(row=world_row+index,column=0,sticky='w',padx=10)
            ttk.Combobox(fields,textvariable=var,values=choices,state='readonly',width=28).grid(row=world_row+index,column=1)
        ttk.Label(content,text='Survey reveals terrain. Fog hides unexplored land. Travel reveals two tiles around you.\nPermanent saves the end of this life to the active slot. Reload only allows earlier saves.',wraplength=660).pack()
        family=ttk.LabelFrame(content,text='Birth and family',padding=12); family.pack(fill='x',pady=10)
        for origin in ORIGINS:
            ttk.Radiobutton(family,text=origin,variable=self.creator_origin,value=origin).pack(side='left',padx=10)
        ttk.Label(content,text="Your birth clan supplies your shared surname. Both backgrounds start in a village.\n"
                  "Gu Master's family: 30 primeval stones and 10 clan relations.\n"
                  "Mortal family: 10 primeval stones and 0 clan relations.\n"
                  "Random: an equal chance of either family. Appearance is cosmetic.\n"
                  "Awaken your aperture, then learn as an academy student. Aptitude sets natural limits.\n"
                  "D/ordinary C: Rank 2; strong C: Rank 3 initial; B: Rank 4; A: Rank 5.\n"
                  "Random favors ordinary talent; 100% extreme physiques are not ordinary aptitude.",
                  justify='left',wraplength=690).pack(pady=8)
        self.creator_error=ttk.Label(content,text='',foreground='#b53d3d')
        self.creator_error.pack()

    def begin_character(self):
        try:
            character=make_character(self.name.get(),self.creator_age.get(),self.creator_gender.get(),
                                     {key:var.get() for key,var in self.creator_appearance.items()},self.creator_origin.get(),
                                     aptitude=self.creator_aptitude.get())
        except ValueError as exc:
            self.creator_error.config(text=str(exc))
            return
        character['world_rules']=dict(visibility=self.world_visibility.get(),death=self.world_death.get())
        character['world_rules'].update({key:var.get() for key,var in self.world_tuning.items()})
        self.launch(character=character)

    def load_game(self, path=None):
        if not self._renderer_ready():
            return
        path=self.path() if path is None else Path(path)
        self.clear()
        self.game=None
        self._launch_world(load_path=path)

    def can_leave(self):
        if self.game is None: return True
        if self.game._simulation_failed: return True
        if not self.settings.confirm_exit:return True
        choice=messagebox.askyesnocancel('Leave game', 'Save your progress before leaving?',parent=self.parent)
        if choice is None: return False
        return self.game.save_game() if choice else True

    def main_menu(self):
        if self.game is not None and self.game.defer_until_time_idle(self.main_menu): return
        if self.game is not None:
            self.game.cancel_time_advance()
        if self.can_leave(): self.starting_screen()

    def quit(self):
        if self.game is not None and self.game.defer_until_time_idle(self.quit): return
        if self.game is not None:
            self.game.cancel_time_advance()
        if self.can_leave():
            self.cancel_world_loading(shutdown=True)
            if self.game is not None:
                self.game.close_save_jobs()
            from save_jobs import shutdown_saves
            shutdown_saves()
            self.parent.destroy()

    def run(self):
        from ui_theme import apply_window
        apply_window(self.parent,self.settings)
        self.starting_screen()
        try:
            self.parent.mainloop()
        finally:
            self.cancel_world_loading(shutdown=True)
            if self.game is not None:
                self.game.close_save_jobs()
            from save_jobs import shutdown_saves
            shutdown_saves()
